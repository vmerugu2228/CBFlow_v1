#!/usr/bin/env python3
"""opensky_riscv2_top SoC test images for the P0 UVM testbench: riscv-arch-test suites and the
directed tests relinked for the SoC memory map (Spike references made on the same map), plus
the C programs that exercise the bus, the peripherals and the interrupts.

  build_soc.py build --suite I,M,C,privilege,pmp,Zifencei,hints,directed,c|all|everything [-j N] --out <dir>
  build_soc.py list  --suite ...

Ported from opensky_risc P3 (tb/sw/soc/build_soc.py) for opensky_riscv2 (spec F1-F21):
  ISA      RV32IMC + Zicsr + Zifencei (+ Zicntr / Zihpm per the spec), M + U modes, 8 PMP entries,
           G = 0 — no A extension (F3 dropped): no A suite, no atomics directed tests,
           -march=rv32imc_zicsr_zifencei
  core     Ibex: misaligned loads / stores are split by the LSU (spec F5): the arch tests run the
           `hw_data_misaligned_support = True` cases; mtvec is vectored only, 256-byte aligned
           (env/model_test.h, env/dir_common.h)
  result   GPIO DIRECT_OUT (OpenTitan gpio, 0x4000_3014) [13:8] = 0x2A pass / 0x15 fail
           ([7:0] = check number), then tohost

Layouts (env/link_*.ld, c/link_*.ld):
  xip   arch tests: code in the QSPI flash (0x8000_0000, boot_sel = 0), data / signature /
        tohost in the ITCM (the testbench reads the signature back through the Wishbone loader)
  itcm  directed tests: code + data in the ITCM (boot_sel = 1), stack / tohost in the DTCM;
        a table too large for the ITCM goes to the flash (.rodata.flash)
  c     C programs (c/*.c + ../systest/sys_*.c): ITCM, or flash when tagged `@xip`; no Spike
        reference (they check the hardware themselves)

Output (<out>, in the project workarea): <suite>/<test>/{<test>.elf,.dis,flash.hex,itcm.hex,
ref.sig|ref.spike,build.log} and manifest.txt, one line per test:
  <suite> <test> <layout> <boot_sel> <flash words> <itcm words> <sig_begin> <sig_end> <tohost>
(hex addresses; sig_begin = sig_end = 0 for directed tests and C programs).

The riscv-arch-test checkout (branch old-framework-3.x, commit 9bceaf5c0) comes from
$CBFLOW_ARCH_TEST (the directory that holds riscv-test-suite/). Runs inside the CBflow
open-source tool container (re-executes itself through cbflow-oss when gcc / spike are not
on PATH).
"""
import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
from multiprocessing.pool import ThreadPool

HERE = os.path.dirname(os.path.realpath(__file__))
ENV = os.path.join(HERE, 'env')
DIRECTED = os.path.join(HERE, 'directed')
C_DIR = os.path.join(HERE, 'c')
SYSTEST = os.path.realpath(os.path.join(HERE, '..', 'systest'))
ARCH_ROOT = os.environ.get('CBFLOW_ARCH_TEST') or \
    '/Users/vmerugu/projects/opensky_risc/workarea/opensky_risc_top/spec2rtl/core_tests/riscv-arch-test'
ARCH = os.path.join(ARCH_ROOT, 'riscv-test-suite')

GCC = 'riscv64-unknown-elf-gcc'
OBJCOPY = 'riscv64-unknown-elf-objcopy'
OBJDUMP = 'riscv64-unknown-elf-objdump'
NM = 'riscv64-unknown-elf-nm'
MARCH = 'rv32imc_zicsr_zifencei'
MABI = 'ilp32'

FLASH_BASE, FLASH_SIZE = 0x80000000, 0x100000
ITCM_BASE, ITCM_SIZE = 0x10000000, 0x2000
DTCM_BASE, DTCM_SIZE = 0x20000000, 0x2000
GPIO_PAGE = 0x40003000

# ---- the platform, as riscof would describe it (drives RVTEST_CASE selection) ------------
# RV32IMC + Zicsr + Zifencei, M and U modes, no S-mode, no A. C without F/D is exactly Zca.
ISA = 'RV32IMCUZicsr_Zifencei_Zca'
PLATFORM = {
    'hw_data_misaligned_support': True,        # Ibex LSU splits misaligned accesses (spec F5)
    'PMP': {'implemented': True, 'pmp-grain': 0, 'pmp-count': 8, 'pmp-writable': 8},
}
ARCH_SUITES = ['I', 'M', 'C', 'Zicsr', 'Zifencei', 'privilege', 'pmp', 'hints']
SPIKE_TIMEOUT = 120
# Spike on the SoC map: ITCM, DTCM, the GPIO page (the result-marker store), the flash window;
# everything else (outside Spike's CLINT at 0x0200_0000) is a bus error, as in the SoC.
# env/spike_soc.dtb (dtc of env/spike_soc.dts, made by `build`): Spike's device tree without
# its ns16550 UART, which would sit on the ITCM at 0x1000_0000
# Zicclsm: Spike executes misaligned loads / stores (as the Ibex LSU) instead of trapping; it must
# also be in the dtb's riscv,isa (Spike takes the ISA from there when --dtb is given)
SPIKE = ['spike', '--isa=rv32imc_zicsr_zifencei_zicntr_zihpm_zicclsm', '--priv=mu', '--pmpregions=8',
         '--pmpgranularity=4', '--dtb=' + os.path.join(ENV, 'spike_soc.dtb'),
         '-m0x%x:0x%x,0x%x:0x%x,0x%x:0x1000,0x%x:0x%x' % (ITCM_BASE, ITCM_SIZE, DTCM_BASE, DTCM_SIZE,
                                                        GPIO_PAGE, FLASH_BASE, FLASH_SIZE)]
# tests the SoC cannot run (reason)
NO_SOC = {'Fencei': 'rewrites its own code (needs it in RAM) and its 4 KB-aligned data: more than '
                    'the 8 KB ITCM'}
# PMP arch tests that store into / fetch from regions inside their own code: on the SoC the
# code sits in the read-only XIP flash (more than the 8 KB ITCM), so the stores fault where
# Spike (flash mapped as RAM) writes (as in opensky_risc P3)
_PMP_CODE_RAM = ['pmpm_cfg_A_off_all', 'pmpm_na4_legal_lwxr', 'pmpm_cfg_A_tor_bot', 'pmpm_priority',
                 'pmpm_napot_legal_lwxr', 'pmpzca_legal_lxwr', 'pmpzaamo_cfg_wr', 'pmpu_mprv_check-01',
                 'pmpu_mprv_check-02', 'pmpm_cfg_XWR_all-01', 'pmpm_cfg_XWR_all-02', 'pmpm_cfg_XWR_all-03',
                 'pmpm_cfg_XWR_all-04', 'pmpm_cfg_L_access_all', 'pmpm_cfg_tor_check-01',
                 'pmpm_cfg_tor_check-02', 'pmpm_cfg_tor_check-03', 'pmpm_cfg_A_tor_zero', 'pmpm_tor_legal_lwxr']
NO_SOC.update({t: 'needs its code region writable (read-only XIP on the SoC, more than the 8 KB ITCM)'
               for t in _PMP_CODE_RAM})
# Ibex WARL / implementation choices the arch-test framework (old-framework-3.x) and Spike do not
# model (approved by vmerugu 2026-12-06; covered by directed/dir_traps.S instead):
#   mtval = 0 on ebreak / c.ebreak: the trap handler adjusts mtval as an address, finds 0 in no
#   region and ends the test early; mtvec MODE reads 01 (vectored only): ecall's trap signature
#   records the mode bits (0x8b3 vs Spike 0x8d3)
NO_SOC.update({'ebreak': 'Ibex mtval = 0 on ebreak (handler treats mtval as an address); dir_traps covers it',
               'cebreak-01': 'Ibex mtval = 0 on c.ebreak (handler treats mtval as an address); dir_traps covers it',
               'ecall': 'Ibex mtvec MODE reads 01 (vectored only): trap signature differs from Spike; dir_traps covers it'})
# source patches for the SoC layout: {test: [(old, new)]}
#   dir_muldiv: the 34 KB result table (read only) goes to the flash
#   dir_pmp:    `reg` aligned to 2 KB instead of 4 KB (its regions stay below reg + 0x500),
#               so code + reg fit the 8 KB ITCM
PATCH = {'dir_muldiv': [('  .data\n  .balign 4\nmd_table:',
                         '  .section .rodata.flash,"a",@progbits\n  .balign 4\nmd_table:')],
         'dir_pmp': [('  .data\n  .balign 4096\nreg:', '  .data\n  .balign 2048\nreg:')]}
# arch tests that write their own code (fence.i) need it in RAM: ITCM layout
ITCM_ARCH = {'Zifencei'}
# C programs: c/*.c and the system tests; first lines tag the layout (`@xip`, else ITCM)
C_EXTRA = [os.path.join(SYSTEST, 'sys_basic.c'), os.path.join(SYSTEST, 'sys_xip.c')]


def die(msg):
    print('ERROR: ' + msg, file=sys.stderr)
    sys.exit(2)


class Test:
    def __init__(self, suite, name, src):
        self.suite, self.name, self.src = suite, name, src
        self.defs = []            # -D macros (RVTEST_CASE)
        self.nospike = False      # directed: implementation behaviour Spike does not model

    @property
    def id(self):
        return '%s/%s' % (self.suite, self.name)


_case_re = re.compile(r'RVTEST_CASE\(\s*\w+\s*,\s*"(.*?)"', re.S)


def case_defs(src):
    """Evaluate the RVTEST_CASE conditions as riscof does; return the macros to define
    (empty: no case applies to this platform -> the test is not applicable)."""
    text = open(src, errors='replace').read()
    defs = []
    for cond in _case_re.findall(text):
        ok, local = True, []
        for part in cond.replace('//', '').split(';'):
            part = part.strip()
            if not part:
                continue
            m = re.match(r'check\s+ISA\s*:=\s*regex\((.*)\)\s*$', part)
            if m:
                ok &= re.match(m.group(1), ISA) is not None
                continue
            m = re.match(r'check\s+(\w+)\s*:=\s*(\w+)\s*$', part)
            if m:
                ok &= str(PLATFORM.get(m.group(1))) == m.group(2)
                continue
            m = re.match(r'verify\s*(.*)$', part)
            if m:
                try:
                    ok &= bool(eval(m.group(1), {}, dict(PLATFORM)))
                except Exception:
                    ok = False
                continue
            m = re.match(r'def\s+(\w+)\s*=\s*(\w+)\s*$', part)
            if m:
                local.append('%s=%s' % (m.group(1), m.group(2)))
                continue
            if part.startswith('mac '):
                continue                      # coverage macros (riscv-isac only)
            ok = False                        # unknown condition: be conservative
        if ok:
            for d in local:
                if d not in defs:
                    defs.append(d)
    return defs


def discover(suite):
    """-> (tests, excluded {name: reason})"""
    tests, excl = [], {}
    if suite == 'directed':
        for f in sorted(os.listdir(DIRECTED)):
            if f.endswith('.S'):
                t = Test('directed', f[:-2], os.path.join(DIRECTED, f))
                t.nospike = '@nospike' in open(t.src).read(4000)
                tests.append(t)
        return tests, excl
    if suite == 'c':
        srcs = sorted(os.path.join(C_DIR, f) for f in os.listdir(C_DIR) if f.endswith('.c')) + C_EXTRA
        return [Test('c', os.path.basename(f)[:-2], f) for f in srcs], excl
    d = os.path.join(ARCH, 'rv32i_m', suite, 'src')
    if not os.path.isdir(d):
        return tests, excl
    for f in sorted(os.listdir(d)):
        if not f.endswith('.S'):
            continue
        t = Test(suite, f[:-2], os.path.join(d, f))
        t.defs = case_defs(t.src)
        if not t.defs:
            excl[t.name] = 'no RVTEST_CASE applies to ' + ISA + ' / platform'
            continue
        tests.append(t)
    return tests, excl


def suites_of(arg):
    out = []
    for s in arg.split(','):
        if s == 'all':
            out += ARCH_SUITES
        elif s == 'everything':
            out += ARCH_SUITES + ['directed', 'c']
        elif s in ARCH_SUITES or s in ('directed', 'c'):
            out.append(s)
        else:
            die('unknown suite %s (choose from %s, directed, c, all, everything)' % (s, ', '.join(ARCH_SUITES)))
    return list(dict.fromkeys(out))


def sh(cmd, log, timeout=None):
    with open(log, 'a') as fh:
        fh.write('$ ' + ' '.join(shlex.quote(c) for c in cmd) + '\n')
        fh.flush()
        try:
            return subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            fh.write('TIMEOUT after %s s\n' % timeout)
            return 124


def symbols(elf):
    out = subprocess.run([NM, elf], capture_output=True, text=True).stdout
    syms = {}
    for line in out.splitlines():
        p = line.split()
        if len(p) == 3:
            syms[p[2]] = int(p[0], 16)
    return syms


def layout_of(t):
    if t.suite == 'c':
        return 'xip' if '@xip' in open(t.src).read(2000) else 'itcm'
    return 'itcm' if t.suite == 'directed' or t.suite in ITCM_ARCH else 'xip'


def sections(elf):
    """{name: (vma, lma, size, loaded)} of the allocated sections"""
    out = subprocess.run([OBJDUMP, '-h', elf], capture_output=True, text=True).stdout
    secs = {}
    for m in re.finditer(r'^\s*\d+\s+(\S+)\s+([0-9a-f]+)\s+([0-9a-f]+)\s+([0-9a-f]+)\s+[0-9a-f]+\s+\S+\n\s+(.*)$',
                         out, re.M):
        if 'ALLOC' in m.group(5) and int(m.group(2), 16):
            secs[m.group(1)] = (int(m.group(3), 16), int(m.group(4), 16), int(m.group(2), 16),
                                'LOAD' in m.group(5))
    return secs


def image(elf, secs, base, size, bdir, log):
    """bytes of the [base, base + size) window from the ELF's loadable sections, placed at their
    load address (a C program's startup copies .data / .itcm from there)"""
    img = bytearray()
    for name, (vma, lma, n, loaded) in sorted(secs.items(), key=lambda x: x[1][1]):
        if not loaded or not (base <= lma < base + size):
            continue                                     # NOLOAD (.bss) / another window
        if lma + n > base + size:
            raise RuntimeError('%s (0x%x + %d) does not fit the 0x%x window' % (name, lma, n, base))
        binf = os.path.join(bdir, '_sec.bin')
        if sh([OBJCOPY, '-O', 'binary', '-j', name, elf, binf], log) != 0:
            raise RuntimeError('objcopy %s failed' % name)
        data = open(binf, 'rb').read()
        os.remove(binf)
        off = lma - base
        if len(img) < off:
            img += b'\0' * (off - len(img))
        img[off:off + len(data)] = data
    img += b'\0' * (-len(img) % 4)
    return bytes(img)


def write_hex(data, path):
    with open(path, 'w') as fh:
        for i in range(0, len(data), 4):
            fh.write('%08x\n' % int.from_bytes(data[i:i + 4], 'little'))
    return len(data) // 4


def build_one(job):
    t, out = job
    bdir = os.path.join(out, t.suite, t.name)
    os.makedirs(bdir, exist_ok=True)
    for f in os.listdir(bdir):
        os.remove(os.path.join(bdir, f))
    log = os.path.join(bdir, 'build.log')
    open(log, 'w').close()
    lay = layout_of(t)
    src = t.src
    if t.suite == 'directed':                            # the SoC headers next to the source
        txt = open(t.src).read()
        for a, b in PATCH.get(t.name, []):
            if txt.count(a) != 1:
                return t, 'build_fail', 'source patch does not apply', None
            txt = txt.replace(a, b)
        src = os.path.join(bdir, t.name + '.S')
        open(src, 'w').write(txt)
        for f in os.listdir(DIRECTED):                   # tables / includes next to the test
            if f.endswith('.inc'):
                shutil.copy2(os.path.join(DIRECTED, f), bdir)
        for h in ('dir_common.h', 'dir_irq_common.h'):
            shutil.copy2(os.path.join(ENV, h), bdir)
    elf = os.path.join(bdir, t.name + '.elf')
    if t.suite == 'c':
        cmd = [GCC, '-march=' + MARCH, '-mabi=' + MABI, '-O2', '-g', '-ffreestanding', '-nostdlib',
               '-nostartfiles', '-Wall', '-Wno-unused-function', '-I', C_DIR,
               '-T', os.path.join(C_DIR, 'link_%s.ld' % lay),
               os.path.join(C_DIR, 'crt0_xip.S' if lay == 'xip' else 'crt0.S'), t.src, '-lgcc', '-o', elf]
    else:
        inc = ['-I', ENV, '-I', os.path.join(ARCH, 'env')]
        cmd = [GCC, '-march=' + MARCH, '-mabi=' + MABI, '-static', '-mcmodel=medany',
               '-fvisibility=hidden', '-nostdlib', '-nostartfiles', '-g',
               '-T', os.path.join(ENV, 'link_%s.ld' % lay), '-DXLEN=32'] + inc + \
            ['-D' + d for d in t.defs] + [src, '-o', elf]
    if sh(cmd, log) != 0:
        return t, 'build_fail', 'compile / link error, see ' + log, None
    with open(elf[:-4] + '.dis', 'w') as fh:
        subprocess.run([OBJDUMP, '-d', '-M', 'no-aliases,numeric', elf], stdout=fh, stderr=subprocess.STDOUT)
    secs = sections(elf)
    try:
        nf = write_hex(image(elf, secs, FLASH_BASE, FLASH_SIZE, bdir, log), os.path.join(bdir, 'flash.hex'))
        ni = write_hex(image(elf, secs, ITCM_BASE, ITCM_SIZE, bdir, log), os.path.join(bdir, 'itcm.hex'))
    except RuntimeError as e:
        return t, 'build_fail', str(e), None
    for name, (vma, lma, n, loaded) in secs.items():
        if DTCM_BASE <= vma < DTCM_BASE + DTCM_SIZE and vma + n > DTCM_BASE + DTCM_SIZE:
            return t, 'build_fail', '%s does not fit the DTCM' % name, None
        if ITCM_BASE <= vma < ITCM_BASE + ITCM_SIZE and vma + n > ITCM_BASE + ITCM_SIZE:
            return t, 'build_fail', '%s does not fit the ITCM' % name, None
    syms = symbols(elf)
    entry = syms.get('rvtest_entry_point', syms.get('_start'))
    if entry != (FLASH_BASE if lay == 'xip' else ITCM_BASE):
        return t, 'build_fail', 'entry point 0x%x is not the %s base' % (entry or 0, lay), None
    man = [t.suite, t.name, lay, '0' if lay == 'xip' else '1', str(nf), str(ni)]
    size = 'flash %d B, itcm %d B' % (4 * nf, 4 * ni)
    if t.suite == 'c':                                   # self-checking: no Spike reference
        return t, 'ok', 'built (%s; %s)' % (lay, size), ' '.join(man + ['0', '0', '0'])
    if 'tohost' not in syms:
        return t, 'build_fail', 'no tohost symbol', None
    if t.suite == 'directed':
        ref = os.path.join(bdir, 'ref.spike')
        if t.nospike:
            open(ref, 'w').write('SKIP implementation behaviour (not modelled by Spike)\n')
            st, msg = 'ok', 'not run on Spike (@nospike)'
        else:
            rc = sh(SPIKE + [elf], log, timeout=SPIKE_TIMEOUT)
            open(ref, 'w').write('PASS\n' if rc == 0 else 'FAIL rc=%d\n' % rc)
            if rc != 0:
                return t, 'ref_fail', 'Spike exit code %d (= (check << 1) | 1, see dir_common.h)' % rc, None
            st, msg = 'ok', 'passes on Spike'
        return t, st, msg, ' '.join(man + ['0', '0', '%x' % syms['tohost']])
    if 'begin_signature' not in syms or 'end_signature' not in syms:
        return t, 'build_fail', 'no signature symbols', None
    ref = os.path.join(bdir, 'ref.sig')
    rc = sh(SPIKE + ['+signature=' + ref, '+signature-granularity=4', elf], log, timeout=SPIKE_TIMEOUT)
    if rc != 0 or not os.path.exists(ref):
        return t, 'ref_fail', 'Spike exit code %d' % rc, None
    n = sum(1 for _ in open(ref))
    if n != (syms['end_signature'] - syms['begin_signature']) // 4 or n == 0:
        return t, 'ref_fail', 'signature has %d words, expected %d' % (
            n, (syms['end_signature'] - syms['begin_signature']) // 4), None
    man += ['%x' % syms['begin_signature'], '%x' % syms['end_signature'], '%x' % syms['tohost']]
    return t, 'ok', '%d signature words' % n, ' '.join(man)


def tests_of(arg):
    tests, excl = [], {}
    for suite in suites_of(arg):
        ts, ex = discover(suite)
        for t in ts:
            if t.name in NO_SOC:
                excl[t.id] = NO_SOC[t.name]
            else:
                tests.append(t)
        excl.update({suite + '/' + n: w for n, w in ex.items()})
    return tests, excl


def cmd_build(a):
    out = os.path.realpath(a.out)
    os.makedirs(out, exist_ok=True)
    dtb = os.path.join(ENV, 'spike_soc.dtb')
    if not os.path.exists(dtb) or os.path.getmtime(dtb) < os.path.getmtime(dtb[:-1] + 's'):
        if subprocess.run(['dtc', '-I', 'dts', '-O', 'dtb', '-o', dtb, dtb[:-1] + 's']).returncode != 0:
            die('dtc failed on env/spike_soc.dts')
    tests, excl = tests_of(a.suite)
    with ThreadPool(a.jobs) as pool:
        res = pool.map(build_one, [(t, out) for t in tests])
    man_path = os.path.join(out, 'manifest.txt')
    keep = {}
    if os.path.exists(man_path):                         # other suites built earlier stay
        for line in open(man_path):
            p = line.split()
            if len(p) >= 2:
                keep[(p[0], p[1])] = line.rstrip('\n')
    for i in excl:                                       # excluded since an earlier build
        keep.pop(tuple(i.split('/', 1)), None)
    for t, st, msg, man in res:
        keep.pop((t.suite, t.name), None)
        if man:
            keep[(t.suite, t.name)] = man
    with open(man_path, 'w') as fh:
        fh.write('\n'.join(v for _, v in sorted(keep.items())) + '\n')
    bad = [r for r in res if r[1] != 'ok']
    for t, st, msg, _ in res:
        if st != 'ok' or a.verbose or t.suite in ('directed', 'c'):
            print('  %-34s %-10s %s' % (t.id, st, msg))
    by = {}
    for t, st, msg, _ in res:
        by.setdefault(t.suite, [0, 0])[0 if st == 'ok' else 1] += 1
    for s, (ok, nb) in by.items():
        print('%-10s ok %3d  errors %d' % (s, ok, nb))
    for i, w in sorted(excl.items()):
        if a.verbose or i.startswith('directed/'):
            print('  %-34s excluded   %s' % (i, w))
    print('manifest: %s (%d tests)' % (man_path, len(keep)))
    return 1 if bad else 0


def cmd_list(a):
    tests, excl = tests_of(a.suite)
    for t in tests:
        print('%-36s %-5s %s' % (t.id, layout_of(t), ' '.join(t.defs)))
    for i, w in sorted(excl.items()):
        print('%-36s EXCLUDED: %s' % (i, w))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sp = ap.add_subparsers(dest='cmd', required=True)
    for c in ('build', 'list'):
        p = sp.add_parser(c)
        p.add_argument('--suite', required=True)
        p.add_argument('-v', '--verbose', action='store_true')
        if c == 'build':
            p.add_argument('--out', required=True)
            p.add_argument('-j', '--jobs', type=int, default=os.cpu_count() or 4)
    a = ap.parse_args()
    if not (shutil.which(GCC) and shutil.which('spike')):
        if os.environ.get('SR_IN_CONTAINER'):
            die('riscv64-unknown-elf-gcc / spike not found inside the container')
        root = os.environ.get('CBFLOW_ROOT', '/Users/vmerugu/projects/CBflow_clone')
        mounts = {HERE, SYSTEST, os.path.realpath(ARCH_ROOT)}
        if getattr(a, 'out', None):
            os.makedirs(os.path.realpath(a.out), exist_ok=True)
            mounts.add(os.path.realpath(a.out))
        mounts |= {p for p in os.environ.get('CBFLOW_OSS_MOUNTS', '').split(':') if p}
        env = dict(os.environ, CBFLOW_OSS_MOUNTS=':'.join(sorted(mounts)))
        argv = list(sys.argv[1:])                        # --out as an absolute path
        for i in range(len(argv) - 1):
            if argv[i] == '--out':
                argv[i + 1] = os.path.realpath(argv[i + 1])
        cmd = ' '.join(['SR_IN_CONTAINER=1', 'CBFLOW_ARCH_TEST=' + shlex.quote(os.path.realpath(ARCH_ROOT)),
                        'python3'] + [shlex.quote(x) for x in [os.path.realpath(__file__)] + argv])
        r = subprocess.run([os.path.join(root, 'global', 'bin', 'cbflow-oss'), 'exec', '--', 'bash', '-c', cmd],
                           env=env, cwd=root, stdin=subprocess.DEVNULL)
        sys.exit(r.returncode)
    sys.exit(cmd_build(a) if a.cmd == 'build' else cmd_list(a))


if __name__ == '__main__':
    main()
