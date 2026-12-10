#!/usr/bin/env python3
"""cbflow run summary — the detailed summary of one run, any flow / discipline.

Printed on the terminal and written to <run_dir>/<design_name>.summary.
Sources (read-only; nothing is recomputed):
  run env (.run.cbflow.env)           design / project / phase / flow / run name
  node config                         tool vendor / name / version
  RACE DB (jobs, run_info,            stage status from the latest attempt of
           checklist_results,         every job, runtime, host, peak memory,
           release_info)              retries; checklist; releases
  work/<FLOW>/<stage>/                <stage>_validate.json, <log>.rusage, the
                                      flows' own result reports (QOR_FILES)
  log_triage                          first error of every failed stage
"""
import collections
import datetime
import glob
import json
import os
import re
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core.db import COMPLETED_STATES, find_race_db_from_run_dir   # noqa: E402

FAIL_STATES = {'FAIL', 'FAILED', 'ERROR', 'KILLED', 'TIMEOUT'}
RUN_STATES = {'RUNNING', 'SUBMITTED', 'QUEUED'}
# checklist_metrics.rpt rows shown in the cross-stage QoR table (PD), in order
STAGE_METRICS = ['Instances', 'Design area um2', 'Utilization', 'Setup WNS', 'Setup TNS', 'Setup NVP',
                 'Hold WNS', 'Hold TNS', 'Hold NVP', 'Max slew violations', 'Max cap violations',
                 'Clock skew ps', 'Routing completion', 'DRC violations', 'Shorts', 'Open nets',
                 'Total overflow', 'Illegal cells']


# ── small helpers ───────────────────────────────────────────────────────────
def read_env(run_dir):
    env = {}
    p = os.path.join(run_dir, '.run.cbflow.env')
    if os.path.isfile(p):
        for ln in open(p, errors='replace'):
            ln = ln.strip()
            if ln.startswith('export '):
                ln = ln[7:]
            if ln and not ln.startswith('#') and '=' in ln:
                k, v = ln.split('=', 1)
                env[k] = v.strip().strip('"').strip("'")
    return env


def ts(s):
    try:
        return datetime.datetime.fromisoformat(str(s).replace(' ', 'T'))
    except (TypeError, ValueError):
        return None


def dur(sec):
    if sec is None:
        return '-'
    sec = int(round(sec))
    h, r = divmod(sec, 3600)
    m, s = divmod(r, 60)
    return f'{h}h{m:02d}m{s:02d}s' if h else (f'{m}m{s:02d}s' if m else f'{s}s')


def mem(mb):
    return '-' if not mb else (f'{mb / 1024:.1f} GB' if mb >= 1024 else f'{mb:.0f} MB')


def table(headers, rows, aligns=None):
    """plain text table; aligns: 'l' / 'r' per column"""
    rows = [[str(c) for c in r] for r in rows]
    w = [max([len(h)] + [len(r[i]) for r in rows]) for i, h in enumerate(headers)]
    aligns = aligns or ['l'] * len(headers)
    fmt = lambda r: '  '.join(c.rjust(w[i]) if aligns[i] == 'r' else c.ljust(w[i]) for i, c in enumerate(r))
    return [fmt(headers), '  '.join('-' * x for x in w)] + [fmt(r) for r in rows]


def kv_colon(path, limit=40):
    """'Key : value' lines of a report"""
    out = []
    for ln in open(path, errors='replace'):
        m = re.match(r'\s*([A-Za-z][\w ./%+()-]{0,40}?)\s+:\s+(.+?)\s*$', ln)
        if m:
            out.append((m.group(1), m.group(2)))
        if len(out) >= limit:
            break
    return out


def kv_space(path, keys):
    """'key value' lines of a report, for the given keys"""
    out = []
    for ln in open(path, errors='replace'):
        p = ln.split(None, 1)
        if len(p) == 2 and p[0] in keys:
            out.append((p[0], p[1].strip()))
    return out


def metrics_rpt(path):
    """checklist_metrics.rpt -> {key: value}"""
    return {k: v for k, v in kv_colon(path, limit=400)}


# ── QoR collectors: (glob under work/<FLOW>/<stage>, parser) ────────────────
def q_status(p):
    first = open(p, errors='replace').readline().strip()
    return [(os.path.basename(p), first or '(empty)')]


def q_lec(p):
    return kv_space(p, {'compare_points', 'proven', 'unproven', 'non_equivalent', 'result'})


def q_pv(p):
    out = []
    sec = ''
    for ln in open(p, errors='replace'):
        m = re.match(r'==\s*(\S+)', ln)
        if m:
            sec = m.group(1)
        pr = ln.split(None, 1)
        if len(pr) == 2 and (pr[0] in ('result', 'engine') or pr[0].endswith(('_errors', '_violations'))):
            out.append((f'{sec} {pr[0]}'.strip(), pr[1].strip()))
    return out


def q_sta(p):
    # the whole summary: per scenario, then per path group (setup / hold)
    return [('', ln.rstrip()) for ln in open(p, errors='replace') if ln.strip()][:120]


# path groups (<flow>(oss,path_groups)) in report order; others after, by name
GROUP_ORDER = ['R2R', 'I2R', 'R2O', 'I2O', 'CG', 'MEM_IN', 'MEM_OUT']


def group_worst(path):
    """checklist_metrics.rpt '# scenario:' sections -> {(check, group): (wns, tns, nvp, scenario)}:
    each path group's worst scenario for setup and for hold ('N/A' groups have nothing in the design)"""
    vals, scen = collections.defaultdict(dict), None
    rx = re.compile(r'^(Setup|Hold) (\S+) (WNS|TNS|NVP)\s*:\s*(\S+)')
    for ln in open(path, errors='replace'):
        if ln.startswith('# scenario:'):
            scen = ln.split(':', 1)[1].strip()
            continue
        m = rx.match(ln)
        if scen and m:
            vals[(m.group(1), m.group(2), scen)][m.group(3)] = m.group(4)
    worst = {}
    for (chk, grp, sc), v in vals.items():
        try:
            w = float(v.get('WNS', ''))
        except ValueError:
            worst.setdefault((chk, grp), None)
            continue
        if worst.get((chk, grp)) is None or w < worst[(chk, grp)][0]:
            worst[(chk, grp)] = (w, v.get('TNS', '-'), v.get('NVP', '-'), sc)
    return worst


def group_key(g):
    return (GROUP_ORDER.index(g) if g in GROUP_ORDER else len(GROUP_ORDER), g)


def q_synth(p):
    t = open(p, errors='replace').read()
    out = []
    m = re.search(r"Chip area for (?:top )?module '\\?([^']+)':\s*([\d.]+)", t)
    if m:
        out.append(('Chip area', f'{float(m.group(2)):.1f} ({m.group(1)})'))
    m = re.search(r'^\s*(\d+)\s+\S+\s+cells\s*$', t, re.M) or re.search(r'Number of cells:\s*(\d+)', t)
    if m:
        out.append(('Cells', m.group(1)))
    return out


def q_dv(p):
    try:
        d = json.load(open(p))
    except ValueError:
        return []
    keys = ['milestone', 'tests', 'tests_passing', 'runs', 'runs_passed', 'pass_rate', 'code_coverage',
            'functional_coverage']
    return [(k, d[k]) for k in keys if k in d]


def q_signoff(p):
    return kv_colon(p, limit=16)


QOR_FILES = [
    ('outputs/*.status', q_status),
    ('reports/*signoff*.rpt', q_signoff),
    ('reports/*_check.rpt', q_signoff),           # spec / scan checks
    ('reports/ports.rpt', q_signoff),             # RTL vs spec ports
    ('reports/*census*.rpt', q_signoff),
    ('outputs/lec.rpt', q_lec),
    ('outputs/verification_summary.rpt', q_pv),
    ('outputs/sta_summary.rpt', q_sta),
    ('reports/synthesis_stat.rpt', q_synth),
    ('outputs/metrics.json', q_dv),
]


# ── the summary ─────────────────────────────────────────────────────────────
def latest_jobs(db):
    con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
    con.row_factory = sqlite3.Row
    cols = {r[1] for r in con.execute('pragma table_info(jobs)')}
    latest = {}
    for r in con.execute('select * from jobs order by id'):
        latest[r['job_name']] = dict(r)
    attempts = collections.Counter(r[0] for r in con.execute('select job_name from jobs'))
    info = dict(con.execute('select key, value from run_info').fetchall())
    ckl, rel = [], []
    try:
        ckl = [dict(r) for r in con.execute(
            'select milestone, check_id, check_name, status, severity, metric_value, threshold, evaluated_at '
            'from checklist_results order by id')]
    except sqlite3.Error:
        pass
    try:
        rel = [dict(r) for r in con.execute(
            'select release_tag, milestone, phase, release_dir, released_by, released_at, status '
            'from release_info order by id')]
    except sqlite3.Error:
        pass
    con.close()
    return latest, attempts, info, ckl, rel, cols


def stage_status(jobs):
    st = [j['status'] for j in jobs]
    sent = next((j['status'] for j in jobs if j.get('subnode') == '_sentinel'), None)
    if any(s in FAIL_STATES for s in st):
        return 'FAIL'
    if any(s in RUN_STATES for s in st):
        return 'RUNNING'
    if sent and sent.startswith('BYPASSED'):
        return 'BYPASSED'
    if st and all(s in COMPLETED_STATES for s in st):
        return 'BYPASSED' if all(s.startswith('BYPASSED') for s in st) else 'DONE'
    if any(s == 'INVALIDATED' for s in st):
        return 'RETRACED'
    return 'PENDING'


def rusage_peak(stage_dir):
    """peak RSS (MB) and non-zero exits from the tools' <log>.rusage files"""
    peak, bad = 0.0, []
    for p in glob.glob(os.path.join(stage_dir, 'run', '*.rusage')):
        t = open(p, errors='replace').read()
        m = re.search(r'Maximum resident set size \(kbytes\):\s*(\d+)', t)
        if m:
            peak = max(peak, int(m.group(1)) / 1024)
        m = re.search(r'Exit status:\s*(\d+)', t)
        if m and m.group(1) != '0':
            bad.append(f'{os.path.basename(p)[:-7]} exit {m.group(1)}')
    return peak, bad


def build(run_dir, stages_order=None, tool=None):
    """-> (lines, data) for the run"""
    run_dir = os.path.abspath(run_dir)
    env = read_env(run_dir)
    design = env.get('CBFLOW_DESIGN_NAME')
    flow = env.get('CBFLOW_FLOW_TYPE')
    if not design or not flow:
        raise ValueError(f'{run_dir}: CBFLOW_DESIGN_NAME / CBFLOW_FLOW_TYPE missing in .run.cbflow.env')
    db = find_race_db_from_run_dir(run_dir)
    latest, attempts, info, ckl, rel = {}, collections.Counter(), {}, [], []
    if db:
        latest, attempts, info, ckl, rel, _ = latest_jobs(db)
    by_stage = collections.OrderedDict()
    for s in stages_order or []:
        by_stage[s] = []
    for j in latest.values():
        by_stage.setdefault(j['stage'], []).append(j)
    work = os.path.join(run_dir, 'work', flow)

    L = []
    sep = '=' * 78
    L += [sep, f'  CBflow run summary — {design}  ({flow})', sep]
    starts = [ts(j['start_time']) for j in latest.values() if j.get('start_time')]
    ends = [ts(j['end_time']) for j in latest.values() if j.get('end_time')]
    starts, ends = [x for x in starts if x], [x for x in ends if x]
    t0, t1 = (min(starts) if starts else None), (max(ends) if ends else None)
    rows = [('Design', design), ('Project', env.get('CBFLOW_PROJECT_NAME', '-')),
            ('Block', env.get('CBFLOW_BLOCK_NAME', '-')), ('Phase', env.get('CBFLOW_PROJECT_PHASE', '-')),
            ('Flow', flow), ('Run name', env.get('CBFLOW_RUN_NAME', '-')), ('Run dir', run_dir),
            ('Tool', tool or '-'), ('Owner', info.get('owner', '-')),
            ('Created', info.get('created_at', '-')), ('First job start', t0.isoformat(sep=' ', timespec='seconds') if t0 else '-'),
            ('Last job end', t1.isoformat(sep=' ', timespec='seconds') if t1 else '-'),
            ('Span', dur((t1 - t0).total_seconds()) if t0 and t1 and t1 >= t0 else '-'),
            ('Engine result', info.get('result', '-')), ('RACE DB', db or '(none — no stage run yet)')]
    L += [f'  {k:<16}: {v}' for k, v in rows]

    # ── stages ──
    srows, stats, failed, st_of = [], collections.Counter(), [], {}
    vrows = []
    cpu_total = 0.0
    for s, jobs in by_stage.items():
        status = stage_status(jobs) if jobs else 'PENDING'
        st_of[s] = status
        stats[status] += 1
        subs = [j for j in jobs if j.get('subnode') not in ('_sentinel',)]
        ok = sum(1 for j in subs if j['status'] in COMPLETED_STATES)
        st = [ts(j['start_time']) for j in jobs if j.get('start_time')]
        en = [ts(j['end_time']) for j in jobs if j.get('end_time')]
        st, en = [x for x in st if x], [x for x in en if x]
        wall = (max(en) - min(st)).total_seconds() if st and en and status not in ('PENDING', 'BYPASSED') else None
        cpu_total += sum(float(j.get('runtime_sec') or 0) for j in jobs if j['status'] in COMPLETED_STATES | FAIL_STATES)
        sd = os.path.join(work, s)
        peak_db = max([float(j.get('mem_peak_mb') or 0) for j in jobs] + [0])
        peak_ru, bad_exit = rusage_peak(sd)
        runs = max([attempts[j['job_name']] for j in jobs] + [0])   # times the stage ran (retraces / retries)
        host = sorted({j.get('hostname') or '' for j in jobs} - {''})
        vj = os.path.join(sd, 'run', f'{s}_validate.json')
        verdict = '-'
        if os.path.isfile(vj):
            try:
                v = json.load(open(vj))
                verdict = v.get('verdict', '?')
                bad = [c for c in v.get('checks', []) if c.get('status') not in ('PASS', 'WAIVED', 'SKIP')]
                vrows += [(s, c.get('check', ''), c.get('status', ''), c.get('detail', '')[:70]) for c in bad]
            except ValueError:
                verdict = 'unreadable'
        srows.append((s, status, f'{ok}/{len(subs)}' if subs else '-', dur(wall), mem(max(peak_db, peak_ru)),
                       runs or '-', verdict, ','.join(host)[:24] or '-'))
        if status == 'FAIL':
            failed.append((s, [j for j in jobs if j['status'] in FAIL_STATES], bad_exit))
    L += ['', f'STAGES  ({len(by_stage)}: ' + ', '.join(f'{v} {k}' for k, v in stats.most_common()) +
          f';  job time {dur(cpu_total)})']
    L += ['  ' + x for x in table(['stage', 'status', 'jobs ok', 'wall', 'peak mem', 'runs', 'validate', 'host'],
                                  srows, ['l', 'l', 'r', 'r', 'r', 'r', 'l', 'l'])]

    # ── failures ──
    if failed:
        import log_triage
        L += ['', 'FAILURES']
        for s, jobs, bad_exit in failed:
            for j in jobs[:3]:
                ec = j.get('exit_code')
                sig = ''
                if isinstance(ec, int) and ec < 0:
                    import signal
                    try:
                        sig = f' (killed by {signal.Signals(-ec).name})'
                    except ValueError:
                        sig = f' (killed by signal {-ec})'
                msg = ' '.join((j.get('error_msg') or '').split())
                L.append(f'  {j["job_name"]}: {j["status"]} exit {ec}{sig}' + (f' — {msg[:120]}' if msg else ''))
            for b in bad_exit:
                L.append(f'  tool {b}')
            # the tool logs first (newest first), the launch wrapper logs (*_run.log) last
            logs = sorted(glob.glob(os.path.join(work, s, 'run', '*.log')),
                          key=lambda p: (p.endswith('_run.log'), -os.path.getmtime(p)))
            for lg in logs:
                out, has_err = log_triage.triage(lg, 3, 6, 18, False)
                if has_err:
                    L += ['    ' + x for x in out]
                    break
            else:
                L.append(f'    no error line in the stage logs — see {os.path.join(work, s, "run")}')
    if vrows:
        L += ['', 'VALIDATION — checks not passing']
        L += ['  ' + x for x in table(['stage', 'check', 'status', 'detail'], vrows)]

    # ── QoR: PD cross-stage metrics ──
    pd = collections.OrderedDict()
    for s in by_stage:
        p = os.path.join(work, s, 'reports', 'checklist_metrics.rpt')
        if os.path.isfile(p):
            pd[s] = metrics_rpt(p)
    if pd:
        keys = [k for k in STAGE_METRICS if any(k in m for m in pd.values())]
        L += ['', 'QoR BY STAGE  (reports/checklist_metrics.rpt)']
        L += ['  ' + x for x in table(['metric'] + list(pd), [[k] + [pd[s].get(k, '-') for s in pd] for k in keys],
                                      ['l'] + ['r'] * len(pd))]
        # path groups: WNS (NVP) of each group's worst scenario, per stage
        gw = {s: group_worst(os.path.join(work, s, 'reports', 'checklist_metrics.rpt')) for s in pd}
        gw = {s: g for s, g in gw.items() if g}
        if gw:
            rows = []
            for chk in ('Setup', 'Hold'):
                for g in sorted({k[1] for d in gw.values() for k in d if k[0] == chk}, key=group_key):
                    cells = []
                    for s in gw:
                        v = gw[s].get((chk, g), '-')
                        cells.append('N/A' if v is None else v if v == '-' else f'{v[0]:.3f} ({v[2]})')
                    rows.append([f'{chk} {g}'] + cells)
            L += ['', 'PATH GROUPS BY STAGE  (WNS (NVP), worst scenario; N/A = nothing in the design; '
                      'per-group paths: reports/<stage>_<setup|hold>_<group>_<scenario>.rpt, '
                      'table: reports/<stage>_path_groups.rpt)']
            L += ['  ' + x for x in table(['group'] + list(gw), rows, ['l'] + ['r'] * len(gw))]
    # ── QoR: the flows' own result reports ──
    qor, stale = [], set()
    for s in by_stage:
        for pat, fn in QOR_FILES:
            for p in sorted(glob.glob(os.path.join(work, s, pat))):
                try:
                    items = fn(p)
                except (OSError, ValueError):
                    continue
                if items:
                    qor.append((s, os.path.relpath(p, os.path.join(work, s)), items))
                    if st_of.get(s) != 'DONE':
                        stale.add(s)
    if qor:
        L += ['', 'RESULTS  (the flow\'s own result reports)']
        for s, rel_p, items in qor:
            L.append(f'  [{s}] {rel_p}' + ('   (STALE — stage is ' + st_of.get(s, '?') + '; from an earlier pass)'
                                             if s in stale else ''))
            for k, v in items:
                L.append(f'      {v}' if k == '' else f'      {k:<28} {v}')

    # ── checklist ──
    if ckl:
        last = {}
        for r in ckl:
            last[(r['milestone'], r['check_id'] or r['check_name'])] = r
        per = collections.defaultdict(collections.Counter)
        fails = []
        for (ms, _), r in last.items():
            per[ms][(r['status'] or '?').upper()] += 1
            if (r['status'] or '').upper() == 'FAIL':
                fails.append(r)
        L += ['', 'CHECKLIST']
        for ms, c in per.items():
            ev = [ts(r['evaluated_at']) for (m, _), r in last.items() if m == ms and r.get('evaluated_at')]
            ev = max([x for x in ev if x], default=None)
            old = ev and t1 and ev.replace(tzinfo=None) < t1.replace(tzinfo=None)
            L.append(f'  {ms:<16} ' + '  '.join(f'{k} {v}' for k, v in sorted(c.items()))
                     + (f'   evaluated {ev:%Y-%m-%d %H:%M}' if ev else '')
                     + ('  — STALE: before the last stage ran; re-run `cbflow run checklist`' if old else ''))
        for r in fails[:15]:
            L.append(f'    FAIL {r["check_id"] or "":<9} {r["check_name"][:40]:<40} {r["metric_value"] or "":>10} '
                     f'(threshold {r["threshold"] or "-"}) {r["severity"] or ""}')
        if len(fails) > 15:
            L.append(f'    … {len(fails) - 15} more failing checks — cbflow flow checklist status')

    # ── releases ──
    rel_rows = []
    for s in by_stage:
        mf = os.path.join(work, s, 'outputs', 'release.manifest')
        if os.path.isfile(mf):
            kv = dict(kv_space(mf, {'release_dir', 'milestone', 'source_node', 'status'}))
            rd = kv.get('release_dir', '')
            st = 'RELEASE_COMPLETE' if rd and os.path.exists(os.path.join(rd, 'RELEASE_COMPLETE')) else '-'
            if st_of.get(s) not in ('DONE',):
                st += f' (stage {st_of.get(s, "?")} — earlier pass)'
            rel_rows.append((s, kv.get('milestone', '-'), kv.get('source_node', '-'), st, rd or '-'))
    if rel_rows or rel:
        L += ['', 'RELEASES']
        if rel_rows:
            L += ['  ' + x for x in table(['node', 'milestone', 'source', 'state', 'release dir'], rel_rows)]
        for r in rel:
            L.append(f'  {r["release_tag"]} {r["milestone"] or ""} {r["status"] or ""} {r["released_at"] or ""} '
                     f'{r["release_dir"] or ""}')

    # ── outputs of the stages ──
    orows = []
    for s in by_stage:
        files = [f for f in glob.glob(os.path.join(work, s, 'outputs', '*')) if os.path.isfile(f)]
        if files:
            size = sum(os.path.getsize(f) for f in files)
            names = ', '.join(sorted(os.path.basename(f) for f in files)[:5]) + (' …' if len(files) > 5 else '')
            orows.append((s if st_of.get(s) in ('DONE', 'BYPASSED') else f'{s} (stale)', len(files), f'{size / 1048576:.1f} MB' if size > 1048576 else f'{size // 1024} KB', names))
    if orows:
        L += ['', 'OUTPUTS']
        L += ['  ' + x for x in table(['stage', 'files', 'size', 'files (first 5)'], orows, ['l', 'r', 'r', 'l'])]

    # ── verdict ──
    if stats.get('FAIL'):
        verdict = 'FAIL'
    elif stats.get('RUNNING'):
        verdict = 'RUNNING'
    elif by_stage and all(k in ('DONE', 'BYPASSED') for k in stats):
        verdict = 'PASS' if not vrows else 'PASS (validation findings)'
    else:
        verdict = 'INCOMPLETE'
    L += ['', sep, f'  RUN VERDICT: {verdict}   stages {stats.get("DONE", 0)} done / {stats.get("FAIL", 0)} failed / '
                   f'{stats.get("BYPASSED", 0)} bypassed / '
                   f'{sum(v for k, v in stats.items() if k not in ("DONE", "FAIL", "BYPASSED"))} not run', sep]
    data = {'design': design, 'flow': flow, 'run_dir': run_dir, 'verdict': verdict, 'stages': [
        dict(zip(['stage', 'status', 'jobs_ok', 'wall', 'peak_mem', 'runs', 'validate', 'host'], r)) for r in srows],
        'qor_by_stage': pd, 'results': [{'stage': s, 'file': f, 'items': i} for s, f, i in qor],
        'generated': datetime.datetime.now().isoformat(timespec='seconds')}
    return L, data
