#!/usr/bin/env python3
"""cbflow run monitor — follow a run live until its final node, then summarise.

    run_monitor.py --run <run_dir> [--interval S] [--no-wait]

Polls the run's RACE DB. For every node it prints a launch line, and when the
node ends a digest: status, wall time, peak memory, validation verdict, key
QoR (checklist_metrics.rpt / the flow's result reports, as run_summary), the
first error of its logs and the warning codes counted in its logs and
reports — errors highlighted red, warnings yellow. When every node is final
(the release node done) or the run stops on a failure, it writes
<run>/<design>.summary (run_summary) and waits for the user to close it.
`cbflow run monitor` opens this in its own xterm (--here: this terminal).
"""
import argparse
import collections
import glob
import os
import re
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import log_triage    # noqa: E402
import run_summary   # noqa: E402

RED, YEL, GRN, BLU, DIM, BOLD, RST = '\033[31m', '\033[33m', '\033[32m', '\033[34m', '\033[2m', '\033[1m', '\033[0m'
if not sys.stdout.isatty() or os.environ.get('NO_COLOR'):
    RED = YEL = GRN = BLU = DIM = BOLD = RST = ''
# symbols: plain ASCII by default. A terminal's real UTF-8 support cannot be
# detected (the locale may say UTF-8 while the xterm is 8-bit, which reads the
# UTF-8 bytes 0x80-0x9F as control codes — 0x9A in "⚠" even makes xterm type an
# identify reply into the window). CBFLOW_UNICODE=1 turns Unicode symbols on.
UTF8 = os.environ.get('CBFLOW_UNICODE') == '1' and \
    (getattr(sys.stdout, 'encoding', '') or '').lower().replace('-', '') == 'utf8'
SYM = ({'DONE': '✔', 'FAIL': '✖', 'BYPASSED': '↷', 'RETRACED': '↺', 'run': '▶', 'warn': '⚠', 'err': '✖',
        'ok': '✔', 'dot': '·', 'times': '×', 'more': '…', 'dash': '—'} if UTF8 else
       {'DONE': 'OK  ', 'FAIL': 'FAIL', 'BYPASSED': 'BYP ', 'RETRACED': 'RTR ', 'run': '>', 'warn': '!',
        'err': 'x', 'ok': 'ok', 'dot': '|', 'times': 'x', 'more': '...', 'dash': '-'})
FINAL = {'DONE', 'BYPASSED', 'FAIL'}           # RETRACED / PENDING / READY are still to run
BAD_NAME = re.compile(r'violation|error|open nets|shorts|overflow|fail|unproven|non_equivalent|mismatch', re.I)


def now():
    return datetime.now().strftime('%H:%M:%S')


_ASCII = str.maketrans({'—': '-', '–': '-', '·': '|', '…': '...', '✔': 'ok', '✓': 'ok', '✖': 'x', '✕': 'x',
                        '⚠': '!', '▶': '>', '↷': '>>', '↺': '<>', '×': 'x', '≥': '>=', '≤': '<=', '→': '->',
                        '•': '*', '║': '|', '═': '=', '╔': '+', '╗': '+', '╚': '+', '╝': '+', '╠': '+', '╣': '+'})


def say(msg):
    if not UTF8:                    # an 8-bit terminal: never send UTF-8 bytes 0x80-0x9F
        msg = msg.translate(_ASCII).encode('ascii', 'replace').decode('ascii')
    print(msg, flush=True)


# ── node digest ─────────────────────────────────────────────────────────────
def _num(v):
    m = re.match(r'\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)', str(v))
    return float(m.group(1)) if m else None


def judge(name, value):
    """'' | 'warn' | 'error' for a reported metric"""
    v = str(value).strip()
    if re.search(r'\b(FAIL|FAILED|BLOCKED|NOT EQUIVALENT|mismatch)\b', v, re.I) and not re.search(r'\b0 mismatch', v):
        return 'error'
    x = _num(v)
    if x is None:
        return ''
    if re.search(r'\b(WNS|TNS)\b', name) and x < 0:
        return 'error'
    if BAD_NAME.search(name) and x > 0:
        return 'error' if re.search(r'error|unproven|non_equivalent', name, re.I) else 'warn'
    return ''


def _count_warnings(counter, txt):
    for m in log_triage.WARN.finditer(txt):
        code, vwarn, plain = m.groups()
        key = code or vwarn or ' '.join(re.sub(r'[\d:,.]+', ' ', plain).split()[:3])
        counter[key[:40]] += 1


def _signal(ec):
    if isinstance(ec, int) and ec < 0:
        import signal
        try:
            return f' (killed by {signal.Signals(-ec).name})'
        except ValueError:
            return f' (killed by signal {-ec})'
    return ''


def group_qor(path):
    """checklist_metrics.rpt '# scenario:' sections -> [(check, group, wns, tns, nvp, scenario)]:
    per path group (R2R I2R R2O I2O CG MEM_IN MEM_OUT) its worst scenario for setup and for hold."""
    worst, scen = {}, None
    rx = re.compile(r'^(Setup|Hold) (\S+) (WNS|TNS|NVP)\s*:\s*(\S+)')
    vals = collections.defaultdict(dict)
    for ln in open(path, errors='replace'):
        if ln.startswith('# scenario:'):
            scen = ln.split(':', 1)[1].strip()
            continue
        m = rx.match(ln)
        if scen and m and m.group(4) != 'N/A':
            vals[(m.group(1), m.group(2), scen)][m.group(3)] = m.group(4)
    for (chk, grp, sc), v in vals.items():
        try:
            w = float(v['WNS'])
        except (KeyError, ValueError):
            continue
        if (chk, grp) not in worst or w < worst[(chk, grp)][0]:
            worst[(chk, grp)] = (w, v.get('TNS', '-'), v.get('NVP', '-'), sc)
    return [(c, g) + worst[(c, g)] for c, g in sorted(worst, key=lambda k: (k[0] != 'Setup', run_summary.group_key(k[1])))]


def design_checks(path):
    """checklist_metrics.rpt '# category: structure|constraints' -> [(name, count)] (SYNTH check_design)."""
    out, cat = [], None
    for ln in open(path, errors='replace'):
        if ln.startswith('# category:'):
            cat = ln.split(':', 1)[1].strip()
            continue
        if cat in ('structure', 'constraints') and ':' in ln:
            k, v = (x.strip() for x in ln.split(':', 1))
            if v.isdigit():
                out.append((k, int(v)))
    return out


def node_digest(work, stage):
    """{errors: [lines], warnings: Counter, qor: [(name, value, level)], findings: [(file, name, value, level)],
    validate: (verdict, [failing checks])}"""
    sd = os.path.join(work, stage)
    d = {'errors': [], 'warnings': collections.Counter(), 'qor': [], 'findings': [], 'validate': None}
    logs = sorted(glob.glob(os.path.join(sd, 'run', '*.log')), key=lambda p: (p.endswith('_run.log'), p))
    for lg in logs:
        try:
            txt = open(lg, errors='replace').read()
        except OSError:
            continue
        _count_warnings(d['warnings'], txt)
        if not d['errors'] and log_triage.ERR.search(txt):
            out, bad = log_triage.triage(lg, 1, 2, 10, False)
            if bad:
                first = next((l for l in out if l.startswith('> ')), '')
                step = next((l for l in out if l.startswith('flow step')), '')
                d['errors'] = [f'{os.path.basename(lg)}: {first[2:].strip()[:150]}', step]
    rpts = glob.glob(os.path.join(sd, 'reports', '*.rpt')) + glob.glob(os.path.join(sd, 'reports', '*.log'))
    for rp in rpts:
        try:
            txt = open(rp, errors='replace').read()
        except OSError:
            continue
        _count_warnings(d['warnings'], txt)
    cm = os.path.join(sd, 'reports', 'checklist_metrics.rpt')
    if os.path.isfile(cm):
        m = run_summary.metrics_rpt(cm)
        for k in run_summary.STAGE_METRICS:
            if k in m:
                d['qor'].append((k, m[k], judge(k, m[k])))
        d['groups'] = group_qor(cm)
        d['checks'] = design_checks(cm)
    for pat, fn in run_summary.QOR_FILES:
        for p in sorted(glob.glob(os.path.join(sd, pat))):
            try:
                items = fn(p)
            except (OSError, ValueError):
                continue
            for k, v in items:
                if k:
                    d['findings'].append((os.path.basename(p), k, v, judge(k, v)))
    vj = os.path.join(sd, 'run', f'{stage}_validate.json')
    if os.path.isfile(vj):
        import json
        try:
            v = json.load(open(vj))
            bad = [f'{c.get("check")}: {c.get("detail", "")[:90]}' for c in v.get('checks', [])
                   if c.get('status') not in ('PASS', 'WAIVED', 'SKIP')]
            d['validate'] = (v.get('verdict', '?'), bad)
        except ValueError:
            d['validate'] = ('unreadable', [])
    return d


def print_digest(stage, status, info, d):
    col = {'DONE': GRN, 'FAIL': RED, 'BYPASSED': DIM, 'RETRACED': YEL}.get(status, '')
    mark = SYM.get(status, '*')
    head = f'[{now()}] {col}{BOLD}{mark} {stage} {status}{RST}'
    extra = [x for x in (info.get('wall'), info.get('mem')) if x and x != '-']
    if d['validate']:
        vv = d['validate'][0]
        extra.append(f'validate {GRN if vv.startswith("PASS") else RED}{vv}{RST}')
    say(head + (f'  {DIM}{SYM["dot"]}{RST} ' + f' {DIM}{SYM["dot"]}{RST} '.join(extra) if extra else ''))
    if status == 'BYPASSED':
        return
    if d['qor']:
        say('      QoR  ' + '  '.join(f'{(RED if lv == "error" else YEL if lv == "warn" else "")}{k} {v}{RST}'
                                     for k, v, lv in d['qor']))
    for chk in ('Setup', 'Hold'):
        gs = [g for g in d.get('groups', []) if g[0] == chk]
        if gs:
            say(f'      {chk:<5} ' + '  '.join(
                f'{RED if w < 0 else ""}{g} {w:.3f}/{nvp}{RST} {DIM}{sc}{RST}' for _, g, w, _tns, nvp, sc in gs)
                + f'   {DIM}(group WNS/NVP, worst scenario){RST}')
    if d.get('checks'):
        bad = [(k, v) for k, v in d['checks'] if v and k not in ('Dangling nets', 'Assign statements')]
        info = [(k, v) for k, v in d['checks'] if v and k in ('Dangling nets', 'Assign statements')]
        say('      Checks ' + ('  '.join(f'{YEL}{k} {v}{RST}' for k, v in bad) if bad else f'{GRN}structure + constraints clean{RST}')
            + ('  ' + '  '.join(f'{DIM}{k} {v}{RST}' for k, v in info) if info else ''))
    shown = 0
    for f, k, v, lv in d['findings']:
        if lv or shown < 4:
            c = RED if lv == 'error' else YEL if lv == 'warn' else ''
            say(f'      {DIM}{f}{RST}  {c}{k}: {v}{RST}')
            shown += 1
        if shown >= 8:
            break
    for fj in d.get('fails', [])[:3]:
        say(f'      {RED}{SYM["err"]} {fj}{RST}')
    for e in d['errors']:
        if e:
            say(f'      {RED}{SYM["err"]} {e}{RST}')
    if status == 'FAIL' and not d['errors']:
        say(f'      {RED}{SYM["err"]} no error line in the logs - the job ended abnormally (see the exit above){RST}')
    if d['validate'] and d['validate'][1]:
        for b in d['validate'][1][:4]:
            say(f'      {RED}{SYM["err"]} validate {b}{RST}')
    if d['warnings']:
        n = sum(d['warnings'].values())
        top = ', '.join(f'{k} {SYM["times"]}{v}' for k, v in d['warnings'].most_common(5))
        say(f'      {YEL}{SYM["warn"]} {n} warning(s): {top}{RST}')


# ── monitor loop ────────────────────────────────────────────────────────────
def snapshot(run_dir, order):
    db = run_summary.find_race_db_from_run_dir(run_dir)
    if not db:
        return None, {}
    latest, attempts, info, _, _, _ = run_summary.latest_jobs(db)
    by = collections.OrderedDict((s, []) for s in order)
    for j in latest.values():
        by.setdefault(j['stage'], []).append(j)
    st = {}
    for s, jobs in by.items():
        status = run_summary.stage_status(jobs) if jobs else 'PENDING'
        running = [j for j in jobs if j['status'] in run_summary.RUN_STATES]
        subs = [j for j in jobs if j.get('subnode') not in ('_sentinel',)]
        starts = [run_summary.ts(j['start_time']) for j in jobs if j.get('start_time') and j['status'] != 'INVALIDATED']
        ends = [run_summary.ts(j['end_time']) for j in jobs if j.get('end_time')]
        starts, ends = [x for x in starts if x], [x for x in ends if x]
        fails = [f'{j["job_name"]} exit {j.get("exit_code")}{_signal(j.get("exit_code"))}'
                 + (f' — {" ".join((j.get("error_msg") or "").split())[:100]}' if j.get('error_msg') else '')
                 for j in jobs if j['status'] in run_summary.FAIL_STATES]
        st[s] = {'status': status, 'running': len(running), 'subs': len(subs), 'fails': fails,
                 'subs_done': sum(1 for j in subs if j['status'] in run_summary.COMPLETED_STATES),
                 'start': min(starts) if starts else None, 'end': max(ends) if ends else None,
                 'host': sorted({j.get('hostname') or '' for j in jobs} - {''})}
    return info, st


def monitor(run_dir, interval, wait_close):
    env = run_summary.read_env(run_dir)
    design, flow = env.get('CBFLOW_DESIGN_NAME'), env.get('CBFLOW_FLOW_TYPE')
    if not design or not flow:
        say(f'{RED}{run_dir}: not a CBflow run directory (.run.cbflow.env){RST}')
        return 1
    os.environ.update({k: v for k, v in env.items() if v})
    order = []
    try:
        from tcl_config_parser import get_flow_stages
        order = list(get_flow_stages(flow, run_dir=run_dir))
    except Exception:
        pass
    work = os.path.join(run_dir, 'work', flow)
    title = f'CBflow monitor - {design} {flow} ({os.path.basename(run_dir)})'
    sys.stdout.write(f'\033]0;{title}\007' if RST else '')
    say(f'{BOLD}{BLU}{title}{RST}\n{DIM}polling every {interval}s {SYM["dot"]} Ctrl-C stops monitoring (the run continues){RST}')
    seen, reported, started_at, st = {}, set(), time.time(), {}
    last_beat = 0
    try:
        while True:
            info, st = snapshot(run_dir, order)
            if info is None:
                say(f'[{now()}] {DIM}no RACE DB yet — waiting for the run to start (cbflow run all){RST}')
                time.sleep(interval)
                continue
            first_poll = not seen                 # catch up: digest every node already final
            for s, x in st.items():
                prev = seen.get(s, {}).get('status')
                if x['status'] == 'RUNNING' and prev != 'RUNNING':
                    host = f' on {",".join(x["host"])}' if x['host'] else ''
                    subs = f' ({x["subs"]} jobs)' if x['subs'] > 1 else ''
                    say(f'[{now()}] {BLU}{SYM["run"]} {s} started{RST}{host}{subs}')
                elif x['status'] == 'RUNNING' and prev == 'RUNNING' and x['subs'] > 4 and \
                        x['subs_done'] != seen[s].get('subs_done'):
                    say(f'[{now()}] {DIM}  {s}: {x["subs_done"]}/{x["subs"]} jobs done{RST}')
                key = (s, x['status'], x['end'])
                if x['status'] in FINAL and key not in reported and (prev is not None or first_poll):
                    reported.add(key)
                    wall = (x['end'] - x['start']).total_seconds() if x['start'] and x['end'] else None
                    peak = run_summary.rusage_peak(os.path.join(work, s))[0]
                    dg = node_digest(work, s)
                    dg['fails'] = x.get('fails', [])
                    print_digest(s, x['status'], {'wall': run_summary.dur(wall), 'mem': run_summary.mem(peak)}, dg)
                seen[s] = x
            running = [s for s, x in st.items() if x['status'] == 'RUNNING']
            failed = [s for s, x in st.items() if x['status'] == 'FAIL']
            pending = [s for s, x in st.items() if x['status'] not in FINAL and x['status'] != 'RUNNING']
            if st and not running and not pending:
                say(f'\n[{now()}] {BOLD}every node is final{RST}')
                break
            if st and not running and failed:
                say(f'\n[{now()}] {RED}{BOLD}run stopped: {", ".join(failed)} failed - '
                    f'{len(pending)} node(s) not run{RST}')
                break
            if time.time() - last_beat > 300 or not last_beat:
                last_beat = time.time()
                el = run_summary.dur(time.time() - started_at)
                if running:
                    say(f'[{now()}] {DIM}{SYM["more"]} running: {", ".join(running)} (monitoring {el}){RST}')
                else:
                    say(f'[{now()}] {DIM}{SYM["more"]} waiting: {len(pending)} node(s) not started - '
                        f'start the run (cbflow run all) or Ctrl-C (monitoring {el}){RST}')
            time.sleep(interval)
    except KeyboardInterrupt:
        say(f'\n{YEL}monitoring stopped by user — the run is not affected{RST}')
    finish(run_dir, order, work, st, wait_close)
    return 0


def _tool(flow, run_dir):
    try:
        from tcl_config_parser import _load_node_config
        nc = _load_node_config(flow, run_dir=run_dir)
        return '/'.join(x for x in (nc.get(f'tool,{k}', '').strip('"') for k in ('vendor', 'name', 'version')) if x)
    except Exception:
        return None


def finish(run_dir, order, work, st, wait_close):
    flow = run_summary.read_env(run_dir).get('CBFLOW_FLOW_TYPE')
    lines, data = run_summary.build(run_dir, order, _tool(flow, run_dir))
    out = os.path.join(run_dir, f'{data["design"]}.summary')
    with open(out, 'w') as fh:
        fh.write('\n'.join(lines) + '\n')
    say('')
    for ln in lines:
        c = RED if 'FAIL' in ln else GRN if 'RUN VERDICT: PASS' in ln else ''
        say(f'{c}{ln}{RST}' if c else ln)
    # every error / warning, by node
    errs, warns = [], []
    for s in st:
        if st[s]['status'] in ('PENDING', 'BYPASSED'):
            continue
        d = node_digest(work, s)
        for fj in st[s].get('fails', [])[:2]:
            errs.append(f'{s}: FAILED — {fj}')
        for e in d['errors'][:1]:
            errs.append(f'{s}: {e}')
        for b in (d['validate'] or ('', []))[1][:3]:
            errs.append(f'{s}: validate {b}')
        for f, k, v, lv in d['findings']:
            if lv == 'error':
                errs.append(f'{s}: {f} {k} {v}')
            elif lv == 'warn':
                warns.append(f'{s}: {f} {k} {v}')
        for k, v, lv in d['qor']:
            if lv:
                (errs if lv == 'error' else warns).append(f'{s}: {k} {v}')
        if d['warnings']:
            warns.append(f'{s}: {sum(d["warnings"].values())} log/report warning(s) - '
                         + ', '.join(f'{k} {SYM["times"]}{v}' for k, v in d['warnings'].most_common(4)))
    say(f'\n{BOLD}HIGHLIGHTS{RST}')
    for e in errs or ['no errors']:
        say(f'  {RED if errs else GRN}{SYM["err"] if errs else SYM["ok"]} {e}{RST}')
    for w in warns:
        say(f'  {YEL}{SYM["warn"]} {w}{RST}')
    with open(out, 'a') as fh:
        fh.write('\nHIGHLIGHTS\n' + '\n'.join(f'  ERROR   {e}' for e in errs) + ('\n' if errs else '') +
                 '\n'.join(f'  WARNING {w}' for w in warns) + '\n')
    say(f'\nsummary written: {out}')
    if wait_close:
        try:
            input(f'{BOLD}Review the summary above - press Enter to close this window{RST} ')
        except EOFError:
            pass


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--run', required=True)
    ap.add_argument('--interval', type=float, default=10.0)
    ap.add_argument('--no-wait', action='store_true', help='do not wait for Enter at the end')
    a = ap.parse_args()
    return monitor(os.path.abspath(a.run), a.interval, not a.no_wait)


if __name__ == '__main__':
    sys.exit(main())
