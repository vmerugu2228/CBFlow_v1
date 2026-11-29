#!/usr/bin/env python3
"""First real error of a CBflow job log, compact — the skills read this, not the raw log.

    log_triage.py <log> [<log> ...]          one or more logs
    log_triage.py --run <run_dir> [--node <node>]   every job log of the run (or of one node),
                                             failing ones first
    options: --context N (lines before / after the first error, default 6 / 12)
             --max-lines N (default 60)   --full (print the whole failing log — the fallback
             when the summary is not enough; nothing is ever hidden, only not printed)

Per log: size; the flow step (flow_proc) executing at the error; the first error
line with context (tool codes [ERROR XXX-nnnn], Tcl `error` / `while executing`
call chain, Python tracebacks, yosys / verilator / KLayout / magic / netgen
errors, CBflow ERROR / FAILED lines, "child process exited abnormally");
the error count; the top warning codes. A log with no error says so (and shows
its tail) so a failing job is never reported clean silently.
"""
import argparse
import collections
import glob
import os
import re
import sys

ERR = re.compile(
    r'\[ERROR [A-Z]+-\d+\]|^Error[: ]|^ERROR[: ]|^%Error|^Traceback \(most recent call last\)|'
    r'^\s*while executing$|child process exited abnormally|^FAILED[: ]|\bFATAL\b|^\s*\*\*ERROR|'
    r'^ERROR \(|Segmentation fault|Killed$|^terminate called', re.M)
WARN = re.compile(r'\[WARNING ([A-Z]+-\d+)\]|^%Warning-(\w+)|^Warning: (.{0,60})', re.M)
STEP = re.compile(r'Executing flow procedure: (\S+)')
CHAIN = re.compile(r'^\s*\((?:procedure|file) "([^"]+)" line (\d+)\)|^\s*invoked from within$|^"(.{1,160})"$')


def triage(path, ctx_b, ctx_a, max_lines, full):
    try:
        txt = open(path, errors='replace').read()
    except OSError as e:
        return [f'== {path}: cannot read ({e})'], False
    lines = txt.splitlines()
    out = [f'== {path}  ({len(lines)} lines, {len(txt) // 1024} KB)']
    errs = [i for i, l in enumerate(lines) if ERR.search(l)]
    warn = collections.Counter()
    for m in WARN.finditer(txt):
        warn[next(g for g in m.groups() if g)] += 1
    if not errs:
        out.append('no error found — tail:')
        out += ['  ' + l for l in lines[-8:]]
        if warn:
            out.append('warnings: ' + ', '.join(f'{k} x{v}' for k, v in warn.most_common(6)))
        return out, False
    i = errs[0]
    step = None
    for j in range(i, -1, -1):
        m = STEP.search(lines[j])
        if m:
            step = m.group(1)
            break
    out.append(f'flow step at the error: {step or "-"}   error lines: {len(errs)}')
    if full:
        out += lines
        return out, True
    lo, hi = max(0, i - ctx_b), min(len(lines), i + ctx_a + 1)
    out.append(f'first error (line {i + 1}):')
    out += [f'{"> " if k == i else "  "}{lines[k]}' for k in range(lo, hi)]
    # Tcl call chain after the error (procedure / file + line) — where it failed
    chain = []
    for l in lines[i:i + 60]:
        m = CHAIN.match(l)
        if m and m.group(1):
            chain.append(f'{m.group(1)}:{m.group(2)}')
    if chain:
        out.append('call chain: ' + ' <- '.join(dict.fromkeys(chain)))
    others = sorted({lines[k].strip()[:140] for k in errs[1:] if lines[k].strip() != lines[i].strip()})
    if others:
        out.append(f'other distinct error lines ({len(others)}):')
        out += ['  ' + o for o in others[:5]]
    if warn:
        out.append('warnings: ' + ', '.join(f'{k} x{v}' for k, v in warn.most_common(6)))
    if len(out) > max_lines:
        out = out[:max_lines] + [f'... (cut at {max_lines} lines — --max-lines / --full)']
    return out, True


def run_logs(run, node):
    pat = os.path.join(run, 'work', '*', node or '*', 'run', '*.log')
    return sorted(glob.glob(pat))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('logs', nargs='*')
    ap.add_argument('--run')
    ap.add_argument('--node')
    ap.add_argument('--context', type=int, nargs=2, default=[6, 12], metavar=('BEFORE', 'AFTER'))
    ap.add_argument('--max-lines', type=int, default=60)
    ap.add_argument('--full', action='store_true')
    a = ap.parse_args()
    logs = list(a.logs)
    if a.run:
        logs += run_logs(a.run, a.node)
    if not logs:
        ap.error('no log given / found')
    res = [triage(p, a.context[0], a.context[1], a.max_lines, a.full) for p in logs]
    if a.run and not a.logs:
        # failing logs first; clean ones listed in one line each
        bad = [r for r in res if r[1]]
        good = [r for r in res if not r[1]]
        for o, _ in bad:
            print('\n'.join(o) + '\n')
        if good:
            print(f'{len(good)} log(s) without errors: ' + ', '.join(os.path.basename(o[0].split()[1]) for o, _ in good))
        return 1 if bad else 0
    for o, _ in res:
        print('\n'.join(o) + '\n')
    return 1 if any(b for _, b in res) else 0


if __name__ == '__main__':
    sys.exit(main())
