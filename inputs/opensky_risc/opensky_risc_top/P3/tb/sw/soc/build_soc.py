#!/usr/bin/env python3
"""opensky_risc_top SoC test images for the P3 UVM testbench: the sr_core arch suites
(riscv-arch-test) and directed tests, relinked for the SoC memory map, with Spike
references made on the same map.

  build_soc.py build --suite I,M,A,C,privilege,pmp,Zifencei,hints,directed,c|all|everything [-j N] --out <dir>
  build_soc.py list  --suite ...

Layouts (env/link_*.ld):
  xip   arch tests: code in the QSPI flash (0x8000_0000, boot_sel = 0), data / signature /
        tohost in the ITCM (the testbench reads the signature back through the Wishbone loader)
  itcm  directed tests: code + data + tohost in the ITCM (boot_sel = 1), stack in the DTCM;
        a table too large for the ITCM goes to the flash (.rodata.flash)
  c     C programs (tb/sw/soc/c/*.c + the system tests ../systest/sys_*.c): ITCM, or flash
        when tagged `@xip` (c/crt0*.S, c/link_*.ld); no Spike reference (they check the
        peripherals themselves)
End of test: GPIO OUT[13:8] = 0x2A pass / 0x15 fail ([7:0] = fail code), then tohost.

Output (<out>, in the project workarea): <suite>/<test>/{<test>.elf,.dis,flash.hex,itcm.hex,
ref.sig|ref.spike,build.log} and manifest.txt, one line per test that has a reference:
  <suite> <test> <layout> <boot_sel> <flash words> <itcm words> <sig_begin> <sig_end> <tohost>
(hex addresses; sig_begin = sig_end = 0 for directed tests).

Test discovery, the RVTEST_CASE selection and the directed-test tags come from the sr_core
runner (../../core/run_arch.py); the riscv-arch-test checkout from CBFLOW_CORE_TB_WORK.
Runs inside the CBflow open-source tool container (re-executes itself through cbflow-oss).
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
CORE = os.path.realpath(os.path.join(HERE, '..', '..', 'core'))
sys.path.insert(0, CORE)
import run_arch as ra                                   # noqa: E402

FLASH_BASE, FLASH_SIZE = 0x80000000, 0x100000
ITCM_BASE, ITCM_SIZE = 0x10000000, 0x2000
DTCM_BASE, DTCM_SIZE = 0x20000000, 0x2000
GPIO_PAGE = 0x40003000
# Spike on the SoC map: ITCM, DTCM, the GPIO page (the pass marker store), the flash window;
# everything else (outside Spike's CLINT at 0x0200_0000) is a bus error, as in the SoC.
# env/spike_soc.dtb (dtc of env/spike_soc.dts): Spike's device tree without its ns16550
# UART, which sits at 0x1000_0000 — the ITCM
SPIKE = ['spike', '--isa=rv32imac_zicsr_zifencei_zicntr_zihpm', '--priv=mu', '--pmpregions=8',
         '--pmpgranularity=4', '--dtb=' + os.path.join(ENV, 'spike_soc.dtb'),   # no UART on the ITCM
         '-m0x%x:0x%x,0x%x:0x%x,0x%x:0x1000,0x%x:0x%x' % (ITCM_BASE, ITCM_SIZE, DTCM_BASE, DTCM_SIZE,
                                                        GPIO_PAGE, FLASH_BASE, FLASH_SIZE)]
# directed tests the SoC cannot run: they need the sr_core testbench's test device
NO_SOC = {'dir_irq': 'needs the sr_core testbench test device (SoC interrupts: dir_clint / dir_plic)',
          'dir_atomics_impl': 'needs the sr_core testbench test device',
          'Fencei': 'rewrites its own code (needs it in RAM) and its 4 KB-aligned data: more than the '
                    '8 KB ITCM; run by the sr_core testbench'}
# PMP tests that store into / fetch from regions inside their own code: on the SoC the code
# sits in the read-only XIP flash (10-17 KB, more than the 8 KB ITCM), so the stores fault
# where Spike (flash mapped as RAM) writes. All 52 PMP tests pass in the sr_core testbench.
_PMP_CODE_RAM = ['pmpm_cfg_A_off_all', 'pmpm_na4_legal_lwxr', 'pmpm_cfg_A_tor_bot', 'pmpm_priority',
                 'pmpm_napot_legal_lwxr', 'pmpzca_legal_lxwr', 'pmpzaamo_cfg_wr', 'pmpu_mprv_check-01',
                 'pmpu_mprv_check-02', 'pmpm_cfg_XWR_all-01', 'pmpm_cfg_XWR_all-02', 'pmpm_cfg_XWR_all-03',
                 'pmpm_cfg_XWR_all-04', 'pmpm_cfg_L_access_all', 'pmpm_cfg_tor_check-01',
                 'pmpm_cfg_tor_check-02', 'pmpm_cfg_tor_check-03', 'pmpm_cfg_A_tor_zero', 'pmpm_tor_legal_lwxr']
NO_SOC.update({t: 'needs its code region writable (read-only XIP on the SoC, more than the 8 KB ITCM); '
                  'run by the sr_core testbench' for t in _PMP_CODE_RAM})
# source patches for the SoC layout: {test: [(old, new)]}
#   dir_muldiv: the 34 KB result table (read only) goes to the flash
#   dir_pmp:    `reg` aligned to 2 KB instead of 4 KB (its regions stay below reg + 0x500),
#               so code + reg fit the 8 KB ITCM
PATCH = {'dir_muldiv': [('  .data\n  .balign 4\nmd_table:',
                         '  .section .rodata.flash,"a",@progbits\n  .balign 4\nmd_table:')],
         'dir_pmp': [('  .data\n  .balign 4096\nreg:', '  .data\n  .balign 2048\nreg:')]}
# arch tests that write their own code (fence.i) need it in RAM: ITCM layout
ITCM_ARCH = {'Zifencei'}


C_DIR = os.path.join(HERE, 'c')
SYSTEST = os.path.realpath(os.path.join(HERE, '..', 'systest'))
# C programs: tb/sw/soc/c/*.c and the system tests; first lines tag the layout (`@xip`, else ITCM)
C_EXTRA = [os.path.join(SYSTEST, 'sys_basic.c'), os.path.join(SYSTEST, 'sys_xip.c')]


def layout_of(t):
    if t.suite == 'c':
        return 'xip' if '@xip' in open(t.src).read(2000) or t.name == 'sys_xip' else 'itcm'
    return 'itcm' if t.suite == 'directed' or t.suite in ITCM_ARCH else 'xip'


def discover_c():
    srcs = sorted(os.path.join(C_DIR, f) for f in os.listdir(C_DIR) if f.endswith('.c')) + C_EXTRA
    return [ra.Test('c', os.path.basename(f)[:-2], f) for f in srcs]


def sections(elf):
    """{name: (vma, lma, size, loaded)} of the allocated sections"""
    out = subprocess.run([ra.OBJDUMP, '-h', elf], capture_output=True, text=True).stdout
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
        if ra.sh([ra.OBJCOPY, '-O', 'binary', '-j', name, elf, binf], log) != 0:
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
    log = os.path.join(bdir, 'build.log')
    open(log, 'w').close()
    for f in os.listdir(bdir):
        if f != 'build.log':
            os.remove(os.path.join(bdir, f))
    lay = layout_of(t)
    src = t.src
    if t.suite == 'directed':                            # "dir_common.h" must resolve to the SoC one
        txt = open(t.src).read()
        for a, b in PATCH.get(t.name, []):
            if txt.count(a) != 1:
                return t, 'build_fail', 'source patch does not apply', None
            txt = txt.replace(a, b)
        src = os.path.join(bdir, t.name + '.S')
        open(src, 'w').write(txt)
        for h in ('dir_irq_common.h',):
            if os.path.exists(os.path.join(ENV, h)):
                shutil.copy2(os.path.join(ENV, h), bdir)
        for f in os.listdir(ra.DIRECTED):                # tables / includes next to the test
            if f.endswith('.inc'):
                shutil.copy2(os.path.join(ra.DIRECTED, f), bdir)
        shutil.copy2(os.path.join(ENV, 'dir_common.h'), bdir)
    elf = os.path.join(bdir, t.name + '.elf')
    inc = ['-I', ENV, '-I', os.path.join(ra.ARCH, 'env')]
    if t.suite == 'c':
        cmd = [ra.GCC, '-march=' + ra.MARCH, '-mabi=' + ra.MABI, '-O2', '-g', '-ffreestanding', '-nostdlib',
               '-nostartfiles', '-I', C_DIR, '-T', os.path.join(C_DIR, 'link_%s.ld' % lay),
               os.path.join(C_DIR, 'crt0_xip.S' if lay == 'xip' else 'crt0.S'), t.src, '-lgcc', '-o', elf]
    else:
        cmd = [ra.GCC, '-march=' + ra.MARCH, '-mabi=' + ra.MABI, '-static', '-mcmodel=medany',
           '-fvisibility=hidden', '-nostdlib', '-nostartfiles', '-g',
           '-T', os.path.join(ENV, 'link_%s.ld' % lay), '-DXLEN=32'] + inc + \
        ['-D' + d for d in t.defs] + [src, '-o', elf]
    if ra.sh(cmd, log) != 0:
        return t, 'build_fail', 'compile / link error, see ' + log, None
    with open(elf[:-4] + '.dis', 'w') as fh:
        subprocess.run([ra.OBJDUMP, '-d', '-M', 'no-aliases,numeric', elf], stdout=fh, stderr=subprocess.STDOUT)
    secs = sections(elf)
    try:
        nf = write_hex(image(elf, secs, FLASH_BASE, FLASH_SIZE, bdir, log), os.path.join(bdir, 'flash.hex'))
        ni = write_hex(image(elf, secs, ITCM_BASE, ITCM_SIZE, bdir, log), os.path.join(bdir, 'itcm.hex'))
    except RuntimeError as e:
        return t, 'build_fail', str(e), None
    for name, (vma, lma, n, loaded) in secs.items():
        if DTCM_BASE <= vma < DTCM_BASE + DTCM_SIZE and vma + n > DTCM_BASE + DTCM_SIZE:
            return t, 'build_fail', '%s does not fit the DTCM' % name, None
    syms = ra.symbols(elf)
    entry = syms.get('rvtest_entry_point', syms.get('_start'))
    if entry != (FLASH_BASE if lay == 'xip' else ITCM_BASE):
        return t, 'build_fail', 'entry point 0x%x is not the %s base' % (entry or 0, lay), None
    if t.suite == 'c':                                   # peripherals: no Spike reference
        man = [t.suite, t.name, lay, '0' if lay == 'xip' else '1', str(nf), str(ni), '0', '0', '0']
        return t, 'ok', 'built (%s)' % lay, ' '.join(man)
    if 'tohost' not in syms:
        return t, 'build_fail', 'no tohost symbol', None
    man = [t.suite, t.name, lay, '0' if lay == 'xip' else '1', str(nf), str(ni)]
    if t.suite == 'directed':
        ref = os.path.join(bdir, 'ref.spike')
        if t.nospike:
            open(ref, 'w').write('SKIP sr_core design-spec behaviour (not modelled by Spike)\n')
            st, msg = 'ok', 'not run on Spike (design-spec behaviour)'
        else:
            rc = ra.sh(SPIKE + [elf], log, timeout=ra.SPIKE_TIMEOUT)
            open(ref, 'w').write('PASS\n' if rc == 0 else 'FAIL rc=%d\n' % rc)
            if rc != 0:
                return t, 'ref_fail', 'Spike exit code %d (= failing check number)' % rc, None
            st, msg = 'ok', 'passes on Spike'
        man += ['0', '0', '%x' % syms['tohost']]
        return t, st, msg, ' '.join(man)
    if 'begin_signature' not in syms or 'end_signature' not in syms:
        return t, 'build_fail', 'no signature symbols', None
    ref = os.path.join(bdir, 'ref.sig')
    rc = ra.sh(SPIKE + ['+signature=' + ref, '+signature-granularity=4', elf], log, timeout=ra.SPIKE_TIMEOUT)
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
    sel = arg.split(',')
    if 'c' in sel or 'everything' in sel:
        tests += discover_c()
        arg = ','.join(x for x in sel if x != 'c') or None
    for suite in (ra.suites_of(arg) if arg else []):
        ts, ex = ra.discover(suite)
        for t in ts:
            if t.name in NO_SOC:
                excl[t.id] = NO_SOC[t.name]
            else:
                tests.append(t)
        excl.update({suite + '/' + n: w for n, w in ex.items()})
    return tests, excl


def cmd_build(a):
    out = os.path.realpath(a.out)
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
    for t, st, msg, man in res:
        keep.pop((t.suite, t.name), None)
        if man:
            keep[(t.suite, t.name)] = man
    with open(man_path, 'w') as fh:
        fh.write('\n'.join(v for _, v in sorted(keep.items())) + '\n')
    bad = [r for r in res if r[1] != 'ok']
    for t, st, msg, _ in bad:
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
    if not (shutil.which(ra.GCC) and shutil.which('spike')):
        if os.environ.get('SR_IN_CONTAINER'):
            ra.die('riscv64-unknown-elf-gcc / spike not found inside the container')
        root = os.environ.get('CBFLOW_ROOT', '/Users/vmerugu/projects/CBflow_clone')
        mounts = {HERE, CORE, ra.WORK} | ({os.path.realpath(a.out)} if c_out(a) else set())
        mounts |= {p for p in os.environ.get('CBFLOW_OSS_MOUNTS', '').split(':') if p}
        env = dict(os.environ, CBFLOW_OSS_MOUNTS=':'.join(sorted(mounts)))
        cmd = ' '.join(['SR_IN_CONTAINER=1', 'CBFLOW_CORE_TB_WORK=' + shlex.quote(ra.WORK), 'python3'] +
                       [shlex.quote(x) for x in [os.path.realpath(__file__)] + sys.argv[1:]])
        r = subprocess.run([os.path.join(root, 'global', 'bin', 'cbflow-oss'), 'exec', '--', 'bash', '-c', cmd],
                           env=env, cwd=root)
        sys.exit(r.returncode)
    sys.exit(cmd_build(a) if a.cmd == 'build' else cmd_list(a))


def c_out(a):
    return getattr(a, 'out', None)


if __name__ == '__main__':
    main()
