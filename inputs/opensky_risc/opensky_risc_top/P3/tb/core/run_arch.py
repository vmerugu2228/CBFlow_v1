#!/usr/bin/env python3
"""sr_core test runner: riscv-arch-test signature compare against Spike, and
directed self-checking tests (tohost pass / fail).

  run_arch.py build --suite I|M|A|C|Zicsr|Zifencei|privilege|pmp|hints|all|directed [-j N]
      compile every applicable test to ELF + hex (build/<suite>/<test>/) and make the
      Spike reference: arch suites -> ref/<suite>/<test>.sig, directed -> ref/directed/<test>.spike
  run_arch.py run   --suite ... --rtl <dir> | --files a.sv b.sv ... [--slow <seed>] [--rvfi]
      build the testbench once with Verilator, run every test, compare, print a table and
      `PASS <n>/<n>` or `FAIL <test> ...` lines + a summary.
  run_arch.py list  --suite ...          list tests / exclusions without building

The tools (riscv64-unknown-elf-gcc, spike, verilator) live in the CBflow open-source tool
container. When they are not on PATH the script re-runs itself inside the container through
$CBFLOW_ROOT/global/bin/cbflow-oss (CBFLOW_OSS_MOUNTS makes this directory and the RTL
directory visible there).
"""
import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
from multiprocessing.pool import ThreadPool

CORE = os.path.dirname(os.path.realpath(__file__))          # sources: testbench, env, directed tests
# generated data (riscv-arch-test checkout, ELF / hex builds, Spike references, sim
# outputs) goes to CBFLOW_CORE_TB_WORK (passed into the tool container): the project
# workarea, not the repo
WORK = os.environ.get('CBFLOW_CORE_TB_WORK') or CORE
ARCH = os.path.join(WORK, 'riscv-arch-test', 'riscv-test-suite')
ENV = os.path.join(CORE, 'env')
BUILD = os.path.join(WORK, 'build')
REF = os.path.join(WORK, 'ref')
OUT = os.path.join(WORK, 'out')
DIRECTED = os.path.join(CORE, 'directed')

GCC = 'riscv64-unknown-elf-gcc'
OBJCOPY = 'riscv64-unknown-elf-objcopy'
OBJDUMP = 'riscv64-unknown-elf-objdump'
NM = 'riscv64-unknown-elf-nm'
MARCH = 'rv32imac_zicsr_zifencei'
MABI = 'ilp32'

# ---- the platform, as riscof would describe it (drives RVTEST_CASE selection) ----------
# RV32IMAC + Zicsr + Zifencei, M and U modes, no S-mode. C without F/D is exactly Zca; A is
# Zaamo + Zalrsc.
ISA = 'RV32IMACUZicsr_Zifencei_Zaamo_Zalrsc_Zca'
PLATFORM = {
    'hw_data_misaligned_support': False,       # misaligned loads / stores trap (uarch / spec sec. 2)
    'PMP': {'implemented': True, 'pmp-grain': 0, 'pmp-count': 8, 'pmp-writable': 8},
}
# Spike: same ISA, M+U only, 8 PMP entries, G=0, RAM = exactly the TB's 4 MB so that every
# address outside it (and outside Spike's CLINT at 0x0200_0000) is a bus error as in the TB.
MEM_BASE = 0x80000000
MEM_SIZE = 0x400000
SPIKE = ['spike', '--isa=rv32imac_zicsr_zifencei_zicntr_zihpm', '--priv=mu', '--pmpregions=8',
         '--pmpgranularity=4', '-m0x%x:0x%x' % (MEM_BASE, MEM_SIZE)]
SPIKE_TIMEOUT = 120

ARCH_SUITES = ['I', 'M', 'A', 'C', 'Zicsr', 'Zifencei', 'privilege', 'pmp', 'hints']
# Tests excluded by hand (on top of the RVTEST_CASE selection): {suite/test: reason}
EXCLUDE = {
}


def die(msg):
    print('ERROR: ' + msg, file=sys.stderr)
    sys.exit(2)


# --------------------------------------------------------------------------------------
# container re-exec
# --------------------------------------------------------------------------------------
def ensure_tools(argv, extra_mounts):
    if shutil.which(GCC) and shutil.which('spike'):
        return
    if os.environ.get('SR_IN_CONTAINER'):
        die('riscv64-unknown-elf-gcc / spike not found inside the container')
    root = os.environ.get('CBFLOW_ROOT', '/Users/vmerugu/projects/CBflow_clone')
    oss = os.path.join(root, 'global', 'bin', 'cbflow-oss')
    if not os.path.exists(oss):
        die('no RISC-V tools on PATH and %s not found (set CBFLOW_ROOT)' % oss)
    mounts = {CORE, WORK} | {os.path.realpath(m) for m in extra_mounts}
    mounts |= {p for p in os.environ.get('CBFLOW_OSS_MOUNTS', '').split(':') if p}
    env = dict(os.environ, CBFLOW_OSS_MOUNTS=':'.join(sorted(mounts)))
    cmd = 'SR_IN_CONTAINER=1 python3 ' + ' '.join(shlex.quote(a) for a in [os.path.realpath(__file__)] + argv)
    r = subprocess.run([oss, 'exec', '--', 'bash', '-c', cmd], env=env, cwd=root)
    sys.exit(r.returncode)


# --------------------------------------------------------------------------------------
# test discovery
# --------------------------------------------------------------------------------------
class Test:
    def __init__(self, suite, name, src):
        self.suite, self.name, self.src = suite, name, src
        self.defs = []            # -D macros
        self.device = False       # directed: needs the TB test device (not runnable on Spike)
        self.nospike = False      # directed: design-spec behaviour Spike does not model
        self.keep_tcm = False     # needs single-cycle (TCM) data memory also in slow mode
        self.fast_only = False    # exact cycle-level counts that assume single-cycle fetch: skipped in slow mode
        self.spike_args = []
        self.bdir = os.path.join(BUILD, suite, name)
        self.elf = os.path.join(self.bdir, name + '.elf')
        self.hex = os.path.join(self.bdir, name + '.hex')
        self.ref = os.path.join(REF, suite, name + ('.spike' if suite == 'directed' else '.sig'))

    @property
    def id(self):
        return '%s/%s' % (self.suite, self.name)


_case_re = re.compile(r'RVTEST_CASE\(\s*\w+\s*,\s*"(.*?)"', re.S)


def case_defs(src):
    """Evaluate the RVTEST_CASE conditions as riscof does; return the list of macros to define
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
            if not f.endswith('.S'):
                continue
            t = Test('directed', f[:-2], os.path.join(DIRECTED, f))
            head = open(t.src).read(4000)
            t.device = '@device' in head
            t.nospike = '@nospike' in head
            t.keep_tcm = '@keep_tcm' in head
            t.fast_only = '@fast_only' in head
            tests.append(t)
        return tests, excl
    d = os.path.join(ARCH, 'rv32i_m', suite, 'src')
    if not os.path.isdir(d):
        return tests, excl
    for f in sorted(os.listdir(d)):
        if not f.endswith('.S'):
            continue
        t = Test(suite, f[:-2], os.path.join(d, f))
        if t.id in EXCLUDE:
            excl[t.name] = EXCLUDE[t.id]
            continue
        t.defs = case_defs(t.src)
        if not t.defs:
            excl[t.name] = 'no RVTEST_CASE applies to ' + ISA + ' / platform'
            continue
        t.keep_tcm = suite == 'A' or 'zaamo' in t.name
        tests.append(t)
    return tests, excl


def suites_of(arg):
    out = []
    for s in arg.split(','):
        if s == 'all':
            out += ARCH_SUITES
        elif s == 'everything':
            out += ARCH_SUITES + ['directed']
        elif s in ARCH_SUITES or s == 'directed':
            out.append(s)
        else:
            die('unknown suite %s (choose from %s, directed, all, everything)' % (s, ', '.join(ARCH_SUITES)))
    return list(dict.fromkeys(out))


# --------------------------------------------------------------------------------------
# build
# --------------------------------------------------------------------------------------
def sh(cmd, log, timeout=None, cwd=None):
    with open(log, 'a') as fh:
        fh.write('$ ' + ' '.join(shlex.quote(c) for c in cmd) + '\n')
        fh.flush()
        try:
            r = subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT, timeout=timeout, cwd=cwd)
            return r.returncode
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


def write_hex(binfile, hexfile):
    data = open(binfile, 'rb').read()
    if len(data) > MEM_SIZE:
        raise RuntimeError('image larger than the %d byte RAM' % MEM_SIZE)
    data += b'\0' * (-len(data) % 4)
    with open(hexfile, 'w') as fh:
        for i in range(0, len(data), 4):
            fh.write('%08x\n' % int.from_bytes(data[i:i + 4], 'little'))


def build_one(t):
    """-> (test, status, message); status in ok / build_fail / ref_fail / noref"""
    os.makedirs(t.bdir, exist_ok=True)
    os.makedirs(os.path.dirname(t.ref), exist_ok=True)
    log = os.path.join(t.bdir, 'build.log')
    open(log, 'w').close()
    for f in (t.elf, t.hex, t.ref):
        if os.path.exists(f):
            os.remove(f)
    inc = ['-I', ENV, '-I', os.path.join(ARCH, 'env'), '-I', DIRECTED]
    cmd = [GCC, '-march=' + MARCH, '-mabi=' + MABI, '-static', '-mcmodel=medany', '-fvisibility=hidden',
           '-nostdlib', '-nostartfiles', '-g', '-T', os.path.join(ENV, 'link.ld'), '-DXLEN=32'] + inc + \
          ['-D' + d for d in t.defs] + [t.src, '-o', t.elf]
    if sh(cmd, log) != 0:
        return t, 'build_fail', 'compile error, see ' + log
    binf = t.elf[:-4] + '.bin'
    if sh([OBJCOPY, '-O', 'binary', t.elf, binf], log) != 0:
        return t, 'build_fail', 'objcopy error'
    try:
        write_hex(binf, t.hex)
    except RuntimeError as e:
        return t, 'build_fail', str(e)
    os.remove(binf)
    with open(t.elf[:-4] + '.dis', 'w') as fh:
        subprocess.run([OBJDUMP, '-d', '-M', 'no-aliases,numeric', t.elf], stdout=fh, stderr=subprocess.STDOUT)
    syms = symbols(t.elf)
    if 'tohost' not in syms:
        return t, 'build_fail', 'no tohost symbol'
    if syms.get('_start', syms.get('rvtest_entry_point')) != MEM_BASE:
        return t, 'build_fail', 'entry point is not 0x%x' % MEM_BASE
    # ---- Spike reference
    if t.suite == 'directed':
        if t.device or t.nospike:
            why = 'needs the testbench test device' if t.device else 'sr_core design-spec behaviour (not modelled by Spike)'
            open(t.ref, 'w').write('SKIP ' + why + '\n')
            return t, 'noref', 'not run on Spike: ' + why
        rc = sh(SPIKE + t.spike_args + [t.elf], log, timeout=SPIKE_TIMEOUT)
        open(t.ref, 'w').write(('PASS\n' if rc == 0 else 'FAIL rc=%d\n' % rc))
        if rc != 0:
            return t, 'ref_fail', 'Spike exit code %d (failing check number = rc, see directed/dir_common.h)' % rc
        return t, 'ok', 'passes on Spike'
    if 'begin_signature' not in syms or 'end_signature' not in syms:
        return t, 'build_fail', 'no signature symbols'
    rc = sh(SPIKE + ['+signature=' + t.ref, '+signature-granularity=4', t.elf], log, timeout=SPIKE_TIMEOUT)
    if rc != 0 or not os.path.exists(t.ref):
        if os.path.exists(t.ref):
            os.remove(t.ref)
        return t, 'ref_fail', 'Spike exit code %d' % rc
    n = sum(1 for _ in open(t.ref))
    if n != (syms['end_signature'] - syms['begin_signature']) // 4 or n == 0:
        return t, 'ref_fail', 'signature has %d words, expected %d' % (
            n, (syms['end_signature'] - syms['begin_signature']) // 4)
    return t, 'ok', '%d words' % n


def cmd_build(args):
    rc = 0
    for suite in suites_of(args.suite):
        tests, excl = discover(suite)
        if not tests and not excl:
            print('%-10s no tests in this riscv-arch-test release (see README: exclusions)' % suite)
            continue
        with ThreadPool(args.jobs) as pool:
            res = pool.map(build_one, tests)
        ok = [r for r in res if r[1] == 'ok']
        noref = [r for r in res if r[1] == 'noref']
        bad = [r for r in res if r[1] not in ('ok', 'noref')]
        for t, st, msg in bad:
            print('  %-34s %-10s %s' % (t.id, st, msg))
        if args.verbose or suite == 'directed':
            for t, st, msg in ok + noref:
                print('  %-34s %-10s %s' % (t.id, st, msg))
        for n, why in sorted(excl.items()):
            if args.verbose:
                print('  %-34s excluded   %s' % (suite + '/' + n, why))
        print('%-10s tests %3d  reference ok %3d  no-reference %d  errors %d  excluded %d' % (
            suite, len(tests), len(ok), len(noref), len(bad), len(excl)))
        rc |= 1 if bad else 0
    return rc


def cmd_list(args):
    for suite in suites_of(args.suite):
        tests, excl = discover(suite)
        for t in tests:
            print('%-36s %s%s' % (t.id, ' '.join(t.defs), ' @device' if t.device else ''))
        for n, why in sorted(excl.items()):
            print('%-36s EXCLUDED: %s' % (suite + '/' + n, why))
    return 0


# --------------------------------------------------------------------------------------
# run against RTL
# --------------------------------------------------------------------------------------
def rtl_files(args):
    files = []
    if args.rtl:
        d = os.path.realpath(args.rtl)
        if not os.path.isdir(d):
            die('no RTL directory ' + d)
        fs = sorted(f for f in os.listdir(d) if f.endswith('.sv') or f.endswith('.v'))
        fs = [f for f in fs if 'pkg' in f] + [f for f in fs if 'pkg' not in f]     # packages first
        files += [os.path.join(d, f) for f in fs]
    files += [os.path.realpath(f) for f in (args.files or [])]
    if not files:
        die('give --rtl <dir> and / or --files <file ...>')
    return files


def build_sim(args, files, mode):
    obj = os.path.join(OUT, mode, 'obj_dir')
    os.makedirs(obj, exist_ok=True)
    log = os.path.join(OUT, mode, 'verilator.log')
    open(log, 'w').close()
    incs = sorted({os.path.dirname(f) for f in files})
    cmd = ['verilator', '--binary', '--timing', '-Wno-fatal', '-Wno-lint', '-Wno-style', '-O2',
           '--top-module', 'sr_core_tb', '--Mdir', obj, '-o', 'sr_core_tb_sim', '-j', str(args.jobs)]
    cmd += ['+incdir+' + i for i in incs]
    if args.rvfi:
        cmd.append('-DRVFI')
    cmd += args.vflag or []
    cmd += [os.path.join(CORE, 'sr_core_tb.sv')] + files
    if sh(cmd, log, timeout=3600) != 0:
        print(open(log).read()[-6000:])
        print('FAIL verilator build (log: %s)' % log)
        sys.exit(1)
    return os.path.join(obj, 'sr_core_tb_sim')


def run_one(job):
    t, sim, mode, args = job
    if args.slow is not None and t.fast_only:
        return t, 'SKIP', 'fast mode only (@fast_only: counts assume single-cycle fetch)'
    odir = os.path.join(OUT, mode, t.suite, t.name)
    os.makedirs(odir, exist_ok=True)
    log = os.path.join(odir, 'sim.log')
    sig = os.path.join(odir, 'dut.sig')
    for f in (log, sig):
        if os.path.exists(f):
            os.remove(f)
    if not os.path.exists(t.hex):
        return t, 'FAIL', 'not built (run_arch.py build --suite %s)' % t.suite
    if t.suite != 'directed' and not os.path.exists(t.ref):
        return t, 'FAIL', 'no reference signature'
    syms = symbols(t.elf)
    cmd = [sim, '+hex=' + t.hex, '+tohost=%x' % syms['tohost'], '+max_cycles=%d' % args.max_cycles,
           '+name=' + t.id]
    if t.suite != 'directed':
        cmd += ['+sig_begin=%x' % syms['begin_signature'], '+sig_end=%x' % syms['end_signature'], '+sig=' + sig]
    if args.slow is not None:
        cmd.append('+slow=%d' % args.slow)
        if t.keep_tcm or args.keep_tcm:
            cmd.append('+slow_keep_tcm')
    if args.rvfi and args.trace:
        cmd.append('+trace=' + os.path.join(odir, 'trace.log'))
    rc = sh(cmd, log, timeout=args.timeout)
    out = open(log, errors='replace').read().splitlines()
    fails = [l for l in out if l.startswith('FAIL')]
    passed = [l for l in out if l.startswith('PASS')]
    if rc == 124:
        return t, 'FAIL', 'simulator wall-clock timeout'
    if fails or len(passed) != 1:
        if fails:
            msg = fails[0][5:]
            return t, 'FAIL', msg[len(t.id) + 1:] if msg.startswith(t.id + ' ') else msg
        return t, 'FAIL', 'no PASS line (rc=%d)' % rc
    if t.suite == 'directed':
        return t, 'PASS', ''
    if not os.path.exists(sig):
        return t, 'FAIL', 'no signature written'
    a = open(t.ref).read().split()
    b = open(sig).read().split()
    if a == b:
        return t, 'PASS', ''
    n = sum(1 for x, y in zip(a, b) if x != y) + abs(len(a) - len(b))
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return t, 'FAIL', 'signature mismatch: %d of %d words, first at word %d (0x%08x): ref %s dut %s' % (
                n, len(a), i, syms['begin_signature'] + 4 * i, x, y)
    return t, 'FAIL', 'signature length: ref %d words, dut %d' % (len(a), len(b))


def cmd_run(args):
    files = rtl_files(args)
    mode = 'fast' if args.slow is None else 'slow%d' % args.slow
    if args.tag:
        mode = args.tag + '_' + mode
    sim = build_sim(args, files, mode)
    jobs = []
    for suite in suites_of(args.suite):
        tests, _ = discover(suite)
        for t in tests:
            if args.test and not any(re.search(p, t.name) for p in args.test):
                continue
            jobs.append((t, sim, mode, args))
    if not jobs:
        die('no tests selected')
    with ThreadPool(args.jobs) as pool:
        res = pool.map(run_one, jobs)
    print('%-38s %s' % ('test', 'result'))
    for t, st, msg in res:
        print('%-38s %s' % (t.id, {'PASS': 'ok', 'SKIP': 'skipped'}.get(st, 'failed')))
    bad = [r for r in res if r[1] not in ('PASS', 'SKIP')]
    skipped = [r for r in res if r[1] == 'SKIP']
    per = {}
    for t, st, _ in res:
        p = per.setdefault(t.suite, [0, 0])
        p[0] += st == 'PASS'
        p[1] += st != 'SKIP'
    print('mode %s, logs under %s' % (mode, os.path.join(OUT, mode)))
    for s, (p, n) in per.items():
        print('suite %-10s %d/%d' % (s, p, n))
    for t, st, msg in skipped:
        print('SKIP %s %s' % (t.id, msg))
    for t, st, msg in bad:
        print('FAIL %s %s' % (t.id, msg))
    if bad:
        print('SUMMARY %d of %d tests failed' % (len(bad), len(res)))
        return 1
    print('PASS %d/%d' % (len(res) - len(skipped), len(res) - len(skipped)))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in ('build', 'run', 'list'):
        p = sub.add_parser(name)
        p.add_argument('--suite', default='all', help='comma list: %s, directed, all (arch suites), everything' %
                       ', '.join(ARCH_SUITES))
        p.add_argument('-j', '--jobs', type=int, default=os.cpu_count() or 4)
        p.add_argument('-v', '--verbose', action='store_true')
        if name == 'run':
            p.add_argument('--rtl', help='directory: every *.sv / *.v in it is compiled (packages first)')
            p.add_argument('--files', nargs='+', help='explicit RTL files (in addition to --rtl)')
            p.add_argument('--slow', type=int, metavar='SEED', help='slow-memory mode with this random seed')
            p.add_argument('--keep-tcm', action='store_true',
                           help='slow mode: keep dr_tcm / dm_tcm = 1 for every test (random fetch delays only)')
            p.add_argument('--rvfi', action='store_true', help='compile with -DRVFI')
            p.add_argument('--trace', action='store_true', help='with --rvfi: write trace.log per test')
            p.add_argument('--test', nargs='+', metavar='REGEX', help='only tests whose name matches')
            p.add_argument('--max-cycles', type=int, default=5000000)
            p.add_argument('--timeout', type=int, default=1800, help='wall-clock seconds per test')
            p.add_argument('--tag', help='prefix of the output directory out/<tag>_<mode>')
            p.add_argument('--vflag', action='append', help='extra Verilator argument (repeatable)')
    args = ap.parse_args()
    mounts = []
    if args.cmd == 'run':
        if args.rtl:
            mounts.append(args.rtl)
        mounts += [os.path.dirname(os.path.realpath(f)) for f in (args.files or [])]
        # absolute paths survive the container re-exec
        argv = []
        it = iter(sys.argv[1:])
        for a in it:
            argv.append(a)
            if a == '--rtl':
                argv.append(os.path.realpath(next(it)))
            elif a == '--files':
                pass
        argv = [os.path.realpath(a) if (os.path.exists(a) and not a.startswith('-')) else a for a in argv]
    else:
        argv = sys.argv[1:]
    ensure_tools(argv, mounts)
    sys.exit({'build': cmd_build, 'run': cmd_run, 'list': cmd_list}[args.cmd](args))


if __name__ == '__main__':
    main()
