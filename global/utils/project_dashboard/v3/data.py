"""SmartGrid v3 — read-only data layer.

Every value comes from the sources the classic SmartGrid, SmartGrid v2 and
`cbflow run summary` already read; nothing is recomputed and nothing is
hardcoded:

  master_projects.json      project registry (status, tapeout date)
  project config            phases, current phase, hierarchy, paths (dash_config)
  tracker.db                published runs, run_checklist, waivers (read-only)
  release tree              <project(release,path)>/<phase>/<block>/<FLOW>/<tag>
  RACE DBs                  project(race,db_path): run_info, design_info, jobs,
                            dag_structure, job_order, checklist_results
  run dirs                  work/<FLOW>/<stage>/run/<stage>_validate.json,
                            <log>.rusage, reports/checklist_metrics.rpt,
                            STA merge_reports1/outputs/sta_summary.rpt,
                            DV outputs/metrics.json
  log_triage / run_summary  first error of a stage, rusage peaks, path-group parsing
  ~/.claude/cbflow_mcp_usage.jsonl and <CBFLOW_ROOT>/.mcp_cache/approvals/
                            agent activity and the approval queue (preview)

Results are cached briefly (TTL) and per RACE DB by mtime, so a request never
rescans what has not changed.
"""
import collections
import glob
import json
import os
import pwd
import re
import sqlite3
import sys
import threading
import time
from datetime import datetime, timezone, date

HERE = os.path.dirname(os.path.abspath(__file__))
PD_DIR = os.path.dirname(HERE)                         # global/utils/project_dashboard
UTILS = os.path.dirname(PD_DIR)                        # global/utils
CMDS = os.path.join(UTILS, 'commands')
for _p in (PD_DIR, UTILS, CMDS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import dash_config                                     # noqa: E402
import releases                                        # noqa: E402
import state_paths                                     # noqa: E402
from core import registry, release_exits               # noqa: E402
from core.db import COMPLETED_STATES                   # noqa: E402
import run_summary                                     # noqa: E402  (read-only helpers)
import log_triage                                      # noqa: E402

FAIL_STATES = run_summary.FAIL_STATES
RUN_STATES = run_summary.RUN_STATES
GROUP_ORDER = run_summary.GROUP_ORDER
NAME_RE = re.compile(r'^[A-Za-z0-9_.-]+$')

# ── caching ─────────────────────────────────────────────────────────────────
_lock = threading.RLock()
_ttl_cache = {}
_db_cache = {}


def cached(key, ttl, fn):
    now = time.time()
    with _lock:
        hit = _ttl_cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
    val = fn()
    with _lock:
        _ttl_cache[key] = (now, val)
    return val


def _iso(ts):
    if not ts:
        return ''
    try:
        d = datetime.fromisoformat(str(ts).replace('Z', '+00:00').replace(' ', 'T'))
    except ValueError:
        return str(ts)
    if d.tzinfo is None:
        d = d.astimezone()
    return d.astimezone(timezone.utc).isoformat(timespec='seconds')


def _epoch(ts):
    if not ts:
        return None
    try:
        d = datetime.fromisoformat(str(ts).replace('Z', '+00:00').replace(' ', 'T'))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.astimezone()
    return d.timestamp()


def me():
    """the uid login (never $USER), as the access rules use"""
    try:
        return pwd.getpwuid(os.getuid()).pw_name
    except KeyError:
        return ''


# ── projects ────────────────────────────────────────────────────────────────
def registry_projects():
    path = os.path.join(registry.root(), 'global', 'config', 'master_projects.json')
    try:
        with open(path) as fh:
            return json.load(fh).get('projects', {})
    except (OSError, ValueError):
        return {}


def known_project(p):
    return bool(p and NAME_RE.match(p) and p in registry_projects() and dash_config.has_project_config(p))


def tracker_path(project):
    """tracker.db of a project without creating its state dir"""
    return os.path.join(os.path.expanduser(dash_config.smartgrid('state_dir')), project, 'tracker.db')


def _ro(db):
    con = sqlite3.connect(f'file:{db}?mode=ro', uri=True, timeout=2)
    con.row_factory = sqlite3.Row
    return con


def published_rows(project):
    db = tracker_path(project)
    if not os.path.isfile(db):
        return []

    def load():
        try:
            con = _ro(db)
            rows = [dict(r) for r in con.execute(
                'SELECT id, block, phase, milestone, flow, discipline, verdict, release_tag, release_dir, '
                'published_by, published_at, run_dir FROM published_runs ORDER BY published_at')]
            ck = collections.defaultdict(dict)
            for r in con.execute('SELECT published_run_id pid, status, count(*) n FROM run_checklist GROUP BY 1, 2'):
                ck[r['pid']][r['status'] or '?'] = r['n']
            con.close()
        except sqlite3.Error:
            return []
        for r in rows:
            r['checks'] = ck.get(r['id'], {})
            r['published_at'] = _iso(r['published_at'])
        return rows
    return cached(('pub', project, os.path.getmtime(db)), 30, load)


def project_header(project):
    info = dash_config.project_info(project)
    phases = info.get('phases') or []
    current = info.get('current_phase') or (phases[-1] if phases else '')
    reg = registry_projects().get(project, {})
    tapeout = info.get('tapeout_date') or reg.get('tapeout_date') or ''
    return {'project': project, 'description': reg.get('description', ''), 'status': reg.get('status', ''),
            'phases': phases, 'current_phase': current, 'tapeout_date': tapeout,
            'technology': info.get('technology') or '', 'metal_stack': info.get('metal_stack') or '',
            'lib_config_tag': info.get('lib_config_tag') or '', 'cbflow_release': info.get('cbflow_release') or '',
            'overdue': _overdue(tapeout, reg.get('status', '')), 'days_to_tapeout': _days_to(tapeout),
            **dash_config.header(project)}


def _days_to(iso):
    try:
        return (date.fromisoformat(str(iso)[:10]) - date.today()).days
    except ValueError:
        return None


def _overdue(iso, status):
    d = _days_to(iso)
    return d is not None and d < 0 and (status or '').lower() not in ('completed', 'done', 'taped_out', 'archived')


def _status_bucket(s):
    s = (s or '').lower()
    if s in ('completed', 'done', 'taped_out', 'archived', 'closed'):
        return 'completed'
    if s in ('on_hold', 'on hold', 'hold', 'paused', 'suspended'):
        return 'on_hold'
    return 'in_progress'


def _verdict_state(v):
    v = (v or '').upper()
    if v == 'PASS':
        return 'pass'
    if v in ('BLOCKED', 'FAIL'):
        return 'fail'
    return 'part'


def projects_home():
    def build():
        out = []
        for name, reg in registry_projects().items():
            if not NAME_RE.match(name):
                continue
            ent = {'project': name, 'description': reg.get('description', ''), 'status': reg.get('status', ''),
                   'bucket': _status_bucket(reg.get('status')), 'configured': False, 'blocks': [],
                   'tapeout_date': reg.get('tapeout_date', ''), 'technology': reg.get('technology', '')}
            try:
                configured = dash_config.has_project_config(name)
            except Exception:
                configured = False
            if configured:
                try:
                    h = project_header(name)
                    ent.update({k: h[k] for k in ('phases', 'current_phase', 'tapeout_date', 'technology',
                                                  'overdue', 'days_to_tapeout')})
                    ent['configured'] = True
                    hier = dash_config.hierarchy(name)
                    pubs = [r for r in published_rows(name) if r['phase'] == h['current_phase']]
                    for b in hier:
                        rs = [r for r in pubs if r['block'] == b]
                        if not rs:
                            st, ms = 'none', ''
                        else:
                            last = rs[-1]
                            st = max((_verdict_state(r['verdict']) for r in rs),
                                     key=lambda s: {'fail': 2, 'part': 1, 'pass': 0}[s])
                            ms = last['milestone']
                        ent['blocks'].append({'name': b, 'level': hier[b]['level'], 'state': st, 'milestone': ms})
                    ent['published'] = len(published_rows(name))
                except Exception as e:                       # a broken config shows as such
                    ent['error'] = f'{type(e).__name__}: {e}'
            ent['overdue'] = ent.get('overdue', _overdue(ent['tapeout_date'], ent['status']))
            out.append(ent)
        counts = collections.Counter(p['bucket'] for p in out)
        return {'projects': out, 'counts': {'all': len(out), 'in_progress': counts['in_progress'],
                                            'completed': counts['completed'], 'on_hold': counts['on_hold']}}
    return cached(('home',), 30, build)


# ── RACE run index ──────────────────────────────────────────────────────────
def _flow_disc(flow):
    try:
        return registry.flow_discipline(flow)
    except Exception:
        return ''


def _parse_run_dir_name(run_dir, flow):
    """<phase>_run_<FLOW>_<block>_<run> -> (phase, rest)"""
    b = os.path.basename(run_dir or '')
    m = re.match(r'^([A-Za-z0-9]+)_run_' + re.escape(flow or '') + r'_(.+)$', b)
    return (m.group(1), m.group(2)) if m else ('', '')


def _rusage_peak(run_dir, flow, stage):
    sd = os.path.join(run_dir or '', 'work', flow or '', stage)
    if not run_dir or not os.path.isdir(sd):
        return 0.0
    return run_summary.rusage_peak(sd)[0]


def _read_run_db(db):
    con = _ro(db)
    try:
        info = dict(con.execute('SELECT key, value FROM run_info').fetchall())
        try:
            dinfo = {r[0]: r[1] for r in con.execute('SELECT key, value FROM design_info')}
        except sqlite3.Error:
            dinfo = {}
        cols = {r[1] for r in con.execute('pragma table_info(jobs)')}
        want = [c for c in ('job_name', 'stage', 'subnode', 'job_type', 'status', 'start_time', 'end_time',
                            'runtime_sec', 'mem_peak_mb', 'hostname', 'exit_code', 'error_msg', 'log_file')
                if c in cols]
        jobs = [dict(r) for r in con.execute(
            f'SELECT {", ".join(want)} FROM jobs WHERE id IN (SELECT MAX(id) FROM jobs GROUP BY job_name)')]
        attempts = dict(con.execute('SELECT stage, MAX(c) FROM (SELECT stage, job_name, count(*) c FROM jobs '
                                    'GROUP BY stage, job_name) GROUP BY stage').fetchall())
        order = []
        try:
            order = [r[0] for r in con.execute('SELECT stage, MIN(seq) s FROM job_order GROUP BY stage ORDER BY s')]
        except sqlite3.Error:
            pass
        dag = []
        try:
            dag = [dict(r) for r in con.execute('SELECT job_name, stage, deps, node_type, branch_name FROM dag_structure')]
        except sqlite3.Error:
            pass
        ckl = {}
        try:
            for r in con.execute('SELECT status, count(*) n FROM checklist_results GROUP BY 1'):
                ckl[r[0] or '?'] = r[1]
        except sqlite3.Error:
            pass
        rel = []
        try:
            rel = [dict(r) for r in con.execute(
                'SELECT release_tag, milestone, phase, release_dir, released_by, released_at, status '
                'FROM release_info ORDER BY id')]
        except sqlite3.Error:
            pass
    finally:
        con.close()

    flow = info.get('flow_type') or dinfo.get('flow_type', '')
    run_dir = info.get('run_dir', '')
    ph_dir, rest = _parse_run_dir_name(run_dir, flow)
    phase = dinfo.get('phase') or ph_dir
    block = dinfo.get('block_name') or dinfo.get('design_name') or ''
    run_name = info.get('run_name') or ''
    job_stage = {d['job_name']: d['stage'] for d in dag}
    node_type = {}
    deps = collections.defaultdict(set)
    for d in dag:
        node_type.setdefault(d['stage'], d.get('node_type') or '')
        try:
            ds = json.loads(d.get('deps') or '[]')
        except ValueError:
            ds = []
        for x in ds:
            st = job_stage.get(x, x)
            if st != d['stage']:
                deps[d['stage']].add(st)
    by_stage = collections.OrderedDict((s, []) for s in order)
    for j in jobs:
        by_stage.setdefault(j['stage'], []).append(j)
    stages = []
    for s, js in by_stage.items():
        if not js:
            continue
        is_input = all(j.get('job_type') == 'stage' and j.get('subnode') != '_sentinel' for j in js)
        status = run_summary.stage_status(js)
        st = [_epoch(j.get('start_time')) for j in js if j.get('start_time')]
        en = [_epoch(j.get('end_time')) for j in js if j.get('end_time')]
        st, en = [x for x in st if x], [x for x in en if x]
        wall = (max(en) - min(st)) if st and en and status not in ('PENDING', 'BYPASSED', 'RUNNING') else None
        subs = [j for j in js if j.get('subnode') != '_sentinel']
        err = next((' '.join((j.get('error_msg') or '').split())[:240] for j in js if j.get('error_msg')), '')
        stages.append({
            'stage': s, 'node_type': node_type.get(s, ''), 'input': is_input, 'status': status,
            'deps': sorted(deps.get(s, ())),
            'start': datetime.fromtimestamp(min(st), timezone.utc).isoformat(timespec='seconds') if st else '',
            'end': datetime.fromtimestamp(max(en), timezone.utc).isoformat(timespec='seconds') if en else '',
            'wall': wall, 'cpu': sum(float(j.get('runtime_sec') or 0) for j in js),
            'mem_mb': max([float(j.get('mem_peak_mb') or 0) for j in js] + [_rusage_peak(run_dir, flow, s)]),
            'jobs': len(subs), 'jobs_ok': sum(1 for j in subs if j['status'] in COMPLETED_STATES),
            'runs': attempts.get(s, 0), 'error': err,
            'hosts': sorted({j.get('hostname') or '' for j in js} - {''})[:3],
        })
    real = [s for s in stages if not s['input']]
    cnt = collections.Counter(s['status'] for s in real)
    ends = [s['end'] for s in stages if s['end']]
    starts = [s['start'] for s in stages if s['start']]
    try:
        mt = max(os.path.getmtime(p) for p in (db, db + '-wal') if os.path.exists(p))
    except OSError:
        mt = 0
    return {
        'db': db, 'run_dir': run_dir, 'run': os.path.basename(run_dir), 'run_name': run_name,
        'project': info.get('project') or dinfo.get('project_name', ''), 'flow': flow, 'disc': _flow_disc(flow),
        'block': block, 'phase': phase, 'owner': info.get('owner') or info.get('user', ''),
        'created': _iso(info.get('created_at')), 'started': _iso(info.get('started')),
        'completed': _iso(info.get('completed')), 'result': info.get('result', ''),
        'first_start': min(starts) if starts else '', 'last_end': max(ends) if ends else '',
        'touched': datetime.fromtimestamp(mt, timezone.utc).isoformat(timespec='seconds') if mt else '',
        'stages': stages, 'counts': dict(cnt), 'n_stages': len(real),
        'running': cnt['RUNNING'] > 0, 'failed': cnt['FAIL'], 'checklist': ckl, 'releases': rel,
        'exists': os.path.isdir(run_dir),
    }


def _race_root(project):
    return dash_config.project_value(project, 'race,db_path') or ''


def run_index(project):
    """[run record] for every RACE DB of the project (cached per DB mtime)"""
    def build():
        root = _race_root(project)
        if not root or not os.path.isdir(root):
            return []
        out = []
        for db in glob.glob(os.path.join(root, '**', '*.db'), recursive=True):
            try:
                mt = max(os.path.getmtime(p) for p in (db, db + '-wal') if os.path.exists(p))
            except (OSError, ValueError):
                continue
            hit = _db_cache.get(db)
            if hit and hit[0] == mt:
                rec = hit[1]
            else:
                try:
                    rec = _read_run_db(db)
                except sqlite3.Error:
                    continue
                with _lock:
                    _db_cache[db] = (mt, rec)
            if rec['project'] and rec['project'] != project:
                continue
            out.append(rec)
        out.sort(key=lambda r: r['last_end'] or r['first_start'] or r['created'], reverse=True)
        return out
    return cached(('runs', project), 15, build)


def _lite(r):
    return {k: r[k] for k in ('run', 'run_dir', 'run_name', 'flow', 'disc', 'block', 'phase', 'owner', 'created',
                              'first_start', 'last_end', 'result', 'counts', 'n_stages', 'running', 'failed',
                              'exists')}


def find_run(project, run_dir):
    return next((r for r in run_index(project) if r['run_dir'] == run_dir), None)


# ── board status ────────────────────────────────────────────────────────────
def _validate(run_dir, flow, stage):
    p = os.path.join(run_dir, 'work', flow, stage, 'run', f'{stage}_validate.json')
    try:
        with open(p) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def board_states(run, with_validate=False):
    """stage -> board state: passed | advisory | failed | running | blocked | stale | skipped | notrun"""
    st = {s['stage']: s for s in run['stages']}
    out = {}

    def state(name, seen=()):
        if name in out:
            return out[name]
        s = st.get(name)
        if not s:
            return 'notrun'
        k = s['status']
        if k == 'FAIL':
            v = 'failed'
        elif k == 'RUNNING':
            v = 'running'
        elif k == 'BYPASSED':
            v = 'skipped'
        elif k == 'RETRACED':
            v = 'stale'
        elif k == 'DONE':
            v = 'passed'
            if with_validate and not s['input']:
                val = _validate(run['run_dir'], run['flow'], name)
                if val and any(c.get('status') not in ('PASS', 'WAIVED') for c in val.get('checks', [])):
                    v = 'advisory'
        else:
            up = [state(d, seen + (name,)) for d in s['deps'] if d not in seen]
            v = 'blocked' if any(u in ('failed', 'blocked', 'stale') for u in up) else 'notrun'
        out[name] = v
        return v
    for n in st:
        state(n)
    return out


# ── project overview ────────────────────────────────────────────────────────
def _columns(project):
    from v2 import state as v2state                    # read-only import
    return v2state.columns(project)


def overview(project):
    def build():
        from v2 import state as v2state
        h = project_header(project)
        hier = dash_config.hierarchy(project)
        cols = _columns(project)
        colors = dash_config.discipline_colors()
        rel_path = dash_config.project_value(project, 'release,path') or ''
        discs = []
        for c in cols:
            d = c['discipline']
            phases = []
            for ph in h['phases']:
                plan = [g['exit'] for g in v2state.exit_plan(project, ph) if g['discipline'] == d]
                recs = {b: releases.scan_block(os.path.join(rel_path, ph), b, plan) for b in hier} if rel_path and plan else {}
                ex = []
                for e in plan:
                    done = [b for b in hier if any(x['exit'] == e and not x['variant'] and x['complete']
                                                   for x in recs.get(b, []))]
                    ex.append({'exit': e, 'released': len(done), 'blocks': done})
                tot = len(plan) * len(hier)
                phases.append({'phase': ph, 'exits': ex, 'done': sum(x['released'] for x in ex), 'total': tot,
                               'pct': round(100.0 * sum(x['released'] for x in ex) / tot) if tot else None})
            discs.append({'discipline': d, 'color': colors.get(d, ''), 'flows': c['flows'], 'phases': phases})
        try:
            st = v2state.build(project, h['current_phase'], 168)
        except sqlite3.Error as e:                   # e.g. a tracker.db of an older schema
            st = {'events': [], 'gates': [], 'warning': f'publish tracker unreadable: {e}'}
        events = list(reversed(st['events']))[:60]
        runs = run_index(project)
        return {'header': h, 'disciplines': discs, 'events': events, 'gates': st['gates'],
                'warning': st.get('warning', ''),
                'running': [_lite(r) for r in runs if r['running']][:20],
                'blocks': len(hier), 'runs': len(runs), 'published': len(published_rows(project)),
                'generated': datetime.now(timezone.utc).isoformat(timespec='seconds')}
    return cached(('ov', project), 20, build)


# ── blocks ──────────────────────────────────────────────────────────────────
def _latest_per_flow(runs):
    seen = collections.OrderedDict()
    for r in runs:                       # run_index is newest first
        seen.setdefault(r['flow'], r)
    return seen


def _flow_rank(project):
    flows = dash_config.expected_flows(project)
    allf = registry.flow_types()
    return lambda f: (flows.index(f) if f in flows else 100 + (allf.index(f) if f in allf else 99), f)


def blocks(project, phase=None):
    def build():
        from v2 import state as v2state
        h = project_header(project)
        ph = phase or h['current_phase']
        hier = dash_config.hierarchy(project)
        order = [b for b, _ in releases._tree_order(hier)]
        rel_path = dash_config.project_value(project, 'release,path') or ''
        plan = [g['exit'] for g in v2state.exit_plan(project, ph)]
        runs = run_index(project)
        rank = _flow_rank(project)
        out = []
        for b in order:
            br = [r for r in runs if r['block'] == b and r['phase'] == ph]
            latest = _latest_per_flow(br)
            bar = collections.Counter()
            fl = []
            for f in sorted(latest, key=rank):
                r = latest[f]
                bs = board_states(r)
                for s in r['stages']:
                    if not s['input']:
                        bar[bs[s['stage']]] += 1
                fl.append({'flow': f, 'run': r['run'], 'failed': r['failed'], 'running': r['running'],
                           'states': [bs[s['stage']] for s in r['stages'] if not s['input']]})
            recs = releases.scan_block(os.path.join(rel_path, ph), b, plan) if rel_path else []
            done = [e for e in plan if any(x['exit'] == e and not x['variant'] and x['complete'] for x in recs)]
            out.append({'name': b, 'level': hier[b]['level'], 'parent': hier[b]['parent'],
                        'description': hier[b].get('description', ''),
                        'runs': len(br), 'active': sum(1 for r in br if r['running']),
                        'failing': sum(r['failed'] for r in latest.values()),
                        'exit': done[-1] if done else '', 'next_exit': next((e for e in plan if e not in done), ''),
                        'exits_done': len(done), 'exits_total': len(plan),
                        'bar': dict(bar), 'flows': fl,
                        'last': max((r['last_end'] for r in br if r['last_end']), default='')})
        return {'phase': ph, 'phases': h['phases'], 'blocks': out}
    return cached(('blocks', project, phase), 20, build)


# ── block page ──────────────────────────────────────────────────────────────
def _metric_float(v):
    try:
        return float(str(v).split()[0])
    except (ValueError, IndexError):
        return None


def _last_metrics(run):
    """(stage, {k: v}) of the furthest stage with reports/checklist_metrics.rpt"""
    for s in reversed([x for x in run['stages'] if not x['input']]):
        p = os.path.join(run['run_dir'], 'work', run['flow'], s['stage'], 'reports', 'checklist_metrics.rpt')
        if os.path.isfile(p) and os.path.getsize(p) < 4 << 20:
            return s['stage'], run_summary.metrics_rpt(p), p
    return '', {}, ''


def _sta_summary_path(run):
    hits = glob.glob(os.path.join(run['run_dir'], 'work', 'STA', '*', 'outputs', 'sta_summary.rpt'))
    return hits[0] if hits else ''


def _sta_head(path):
    """worst setup / hold WNS and per-scenario TNS from sta_summary.rpt"""
    out = {'scen': {}}
    try:
        txt = open(path, errors='replace').read(1 << 20)
    except OSError:
        return out
    m = re.search(r'worst setup WNS:\s*(\S+)\s+worst hold WNS:\s*(\S+)', txt)
    if m:
        out['setup_wns'], out['hold_wns'] = _metric_float(m.group(1)), _metric_float(m.group(2))
    for ln in txt.splitlines():
        p = ln.split()
        if len(p) == 5 and re.match(r'^[A-Za-z]\w+$', p[0]) and p[0] != 'scenario':
            vals = [_metric_float(x) for x in p[1:]]
            if None not in vals:
                out['scen'][p[0]] = dict(zip(('setup_wns', 'setup_tns', 'hold_wns', 'hold_tns'), vals))
    if out['scen']:
        out['setup_tns'] = min(v['setup_tns'] for v in out['scen'].values())
        out['hold_tns'] = min(v['hold_tns'] for v in out['scen'].values())
    nv = collections.defaultdict(int)
    for kind in ('Setup', 'Hold'):
        m = re.search(kind + r' by path group \(worst scenario\)\n(.*?)\n\n', txt, re.S)
        if m:
            for ln in m.group(1).splitlines()[1:]:
                p = ln.split()
                if len(p) >= 4 and p[3].isdigit():
                    nv[kind] += int(p[3])
    if nv:
        out['setup_nvp'], out['hold_nvp'] = nv.get('Setup'), nv.get('Hold')
    return out


def _pv_drc(run):
    out = None
    for p in glob.glob(os.path.join(run['run_dir'], 'work', 'PV', '*', 'outputs', 'verification_summary.rpt')):
        for ln in open(p, errors='replace'):
            pr = ln.split()
            if len(pr) == 2 and pr[0].endswith('_errors') and pr[1].lstrip('-').isdigit():
                out = (out or 0) + int(pr[1])
    return out


def _synth_area(run):
    for p in glob.glob(os.path.join(run['run_dir'], 'work', 'SYNTH', '*', 'reports', 'synthesis_stat.rpt')):
        for k, v in run_summary.q_synth(p):
            if k == 'Chip area':
                return _metric_float(v)
    return None


def kpis(project, sel):
    """KPI strip from the selected runs (latest of each flow)."""
    k = {}
    src = {}
    pnr = sel.get('PNR') or sel.get('SYNTH_PNR') or sel.get('ECO')
    sta = sel.get('STA')
    if pnr:
        stage, m, path = _last_metrics(pnr)
        if m:
            for key, name in (('setup_wns', 'Setup WNS'), ('setup_tns', 'Setup TNS'), ('setup_nvp', 'Setup NVP'),
                              ('hold_wns', 'Hold WNS'), ('hold_tns', 'Hold TNS'), ('hold_nvp', 'Hold NVP'),
                              ('area', 'Design area um2'), ('util', 'Utilization'), ('drc', 'DRC violations'),
                              ('instances', 'Instances')):
                v = _metric_float(m.get(name))
                if v is not None:
                    k[key] = v
                    src[key] = f'{pnr["flow"]} {pnr["run"]} · {stage}'
            k['_pnr_stage'] = stage
    if sta:
        p = _sta_summary_path(sta)
        if p:
            s = _sta_head(p)
            for key in ('setup_wns', 'setup_tns', 'setup_nvp', 'hold_wns', 'hold_tns', 'hold_nvp'):
                if s.get(key) is not None:
                    k[key] = s[key]
                    src[key] = f'STA {sta["run"]} · sta_summary.rpt'
    pv = sel.get('PV')
    if pv:
        d = _pv_drc(pv)
        if d is not None:
            k['drc'] = d
            src['drc'] = f'PV {pv["run"]} · verification_summary.rpt'
    if 'area' not in k and sel.get('SYNTH'):
        a = _synth_area(sel['SYNTH'])
        if a is not None:
            k['area'] = a
            src['area'] = f'SYNTH {sel["SYNTH"]["run"]} · synthesis_stat.rpt'
    # checks passing: RACE checklist_results of the selected runs, else the tracker
    ck = collections.Counter()
    for r in sel.values():
        ck.update(r['checklist'])
    origin = 'RACE checklist_results'
    if not ck:
        pubs = published_rows(project)
        dirs = {r['run_dir'] for r in sel.values()}
        for p in pubs:
            if p['run_dir'] in dirs:
                ck.update(p['checks'])
        origin = 'published checklists'
    good = ck.get('PASS', 0) + ck.get('WAIVED', 0)
    den = good + ck.get('FAIL', 0) + ck.get('PENDING', 0)
    if den:
        k['checks_pct'] = round(100.0 * good / den, 1)
        k['checks'] = dict(ck)
        src['checks_pct'] = origin
    return k, src


def _signoff_flows():
    try:
        return set(dash_config.release_signoff_flows())
    except Exception:
        return set()


def _group_of(flow, disc, signoff):
    if disc == 'PD':
        return 'Sign-off' if flow in signoff else 'Implementation'
    return {'RTL': 'Front-end · RTL', 'DV': 'Verification · DV', 'DFT': 'Test · DFT',
            'AD': 'Analog design', 'AL': 'Analog layout'}.get(disc, disc or 'Other')


GROUP_SEQ = ['Front-end · RTL', 'Verification · DV', 'Test · DFT', 'Analog design', 'Analog layout',
             'Implementation', 'Sign-off']


def block_page(project, block, phase=None, exp=None, only_flows=None):
    """only_flows: a set of flows to keep (a domain-scoped viewer), None = all."""
    hier = dash_config.hierarchy(project)
    if block not in hier:
        return None
    h = project_header(project)
    runs = [r for r in run_index(project) if r['block'] == block and (only_flows is None or r['flow'] in only_flows)]
    phases_with = sorted({r['phase'] for r in runs if r['phase']},
                         key=lambda p: h['phases'].index(p) if p in h['phases'] else 99)
    ph = phase or (h['current_phase'] if h['current_phase'] in phases_with else (phases_with[-1] if phases_with else h['current_phase']))
    pr = [r for r in runs if r['phase'] == ph]
    exps = collections.OrderedDict()
    for r in pr:
        e = exps.setdefault(r['run_name'] or r['run'], {'name': r['run_name'] or r['run'], 'flows': [], 'last': ''})
        e['flows'].append(r['flow'])
        e['last'] = max(e['last'], r['last_end'] or r['created'] or '')
    if exp:
        pr = [r for r in pr if (r['run_name'] or r['run']) == exp]
    latest = _latest_per_flow(pr)
    rank = _flow_rank(project)
    signoff = _signoff_flows()
    lanes = []
    for f in sorted(latest, key=rank):
        r = latest[f]
        bs = board_states(r, with_validate=True)
        alts = [x['run'] for x in pr if x['flow'] == f]
        lanes.append({'flow': f, 'disc': r['disc'], 'group': _group_of(f, r['disc'], signoff),
                      'run': r['run'], 'run_dir': r['run_dir'], 'run_name': r['run_name'], 'owner': r['owner'],
                      'last_end': r['last_end'], 'alternatives': len(alts),
                      'stages': [{'stage': s['stage'], 'node_type': s['node_type'], 'state': bs[s['stage']],
                                  'deps': s['deps'], 'wall': s['wall'], 'input': s['input'],
                                  'jobs': s['jobs'], 'jobs_ok': s['jobs_ok']} for s in r['stages']]})
    lanes.sort(key=lambda l: (GROUP_SEQ.index(l['group']) if l['group'] in GROUP_SEQ else 99, rank(l['flow'])))
    k, src = kpis(project, latest)
    summary = collections.Counter()
    for l in lanes:
        for s in l['stages']:
            if not s['input']:
                summary[s['state']] += 1
    nxt = ''
    for l in lanes:
        for s in l['stages']:
            if not s['input'] and s['state'] in ('notrun', 'blocked', 'failed') and not nxt:
                nxt = f'{l["flow"]} · {s["stage"]}'
    return {'project': project, 'block': block, 'meta': hier[block], 'phase': ph, 'phases': h['phases'],
            'phases_with_runs': phases_with, 'experiments': list(exps.values()), 'exp': exp or '',
            'lanes': lanes, 'kpis': k, 'kpi_src': src, 'summary': dict(summary), 'next': nxt,
            'runs': [_lite(r) for r in runs], 'colors': dash_config.discipline_colors()}


# ── stage drawer ────────────────────────────────────────────────────────────
def _size(p):
    try:
        return os.path.getsize(p)
    except OSError:
        return 0


def stage_detail(project, run_dir, stage):
    r = find_run(project, run_dir)
    if not r:
        return None
    s = next((x for x in r['stages'] if x['stage'] == stage), None)
    if not s:
        return None
    sd = os.path.join(run_dir, 'work', r['flow'], stage)
    peak_ru, bad_exit = run_summary.rusage_peak(sd) if os.path.isdir(sd) else (0.0, [])
    val = _validate(run_dir, r['flow'], stage)
    logs = log_triage.run_logs(run_dir, stage)
    logs = sorted(logs, key=lambda p: (p.endswith('_run.log'), -os.path.getmtime(p)))
    tri, tri_log = None, ''
    want = s['status'] == 'FAIL' or (val and val.get('verdict') not in (None, 'PASS'))
    for lg in logs:
        if _size(lg) > 64 << 20:
            continue
        out, has_err = log_triage.triage(lg, 4, 8, 40, False)
        if has_err:
            tri, tri_log = out, lg
            break
        if not want and tri is None:
            tri, tri_log = out, lg
            break
    reports = []
    for sub in ('reports', 'outputs'):
        for p in sorted(glob.glob(os.path.join(sd, sub, '*')))[:60]:
            if os.path.isfile(p):
                reports.append({'name': f'{sub}/{os.path.basename(p)}', 'path': p, 'size': _size(p)})
    return {'run': r['run'], 'run_dir': run_dir, 'flow': r['flow'], 'disc': r['disc'] or 'PD', 'stage': s,
            'state': board_states(r, with_validate=True).get(stage),
            'peak_mem_mb': max(peak_ru, s['mem_mb']), 'bad_exit': bad_exit, 'validate': val,
            'triage': tri, 'triage_log': tri_log, 'triage_has_error': bool(want),
            'logs': [{'name': os.path.basename(p), 'path': p, 'size': _size(p)} for p in logs][:20],
            'reports': reports}


def allowed_file(project, path):
    """a file the API may show: inside a run dir of the project or its release tree"""
    try:
        real = os.path.realpath(path)
    except (OSError, ValueError):
        return False
    if not os.path.isfile(real):
        return False
    roots = {os.path.realpath(r['run_dir']) for r in run_index(project) if r['run_dir']}
    rel = dash_config.project_value(project, 'release,path')
    if rel:
        roots.add(os.path.realpath(rel))
    return any(real == x or real.startswith(x + os.sep) for x in roots)


def file_block(project, path):
    """The block a project file belongs to (its run's block, or <release>/<phase>/<block>/…), '' if none."""
    try:
        real = os.path.realpath(path)
    except (OSError, ValueError):
        return ''
    for r in run_index(project):
        rd = os.path.realpath(r['run_dir']) if r['run_dir'] else ''
        if rd and (real == rd or real.startswith(rd + os.sep)):
            return r['block']
    rel = dash_config.project_value(project, 'release,path')
    if rel:
        rr = os.path.realpath(rel)
        if real.startswith(rr + os.sep):
            parts = os.path.relpath(real, rr).split(os.sep)
            if len(parts) >= 3:
                return parts[1]
    return ''


def read_file(path, limit=512 << 10):
    sz = _size(path)
    with open(path, 'rb') as fh:
        if sz > limit:
            fh.seek(sz - limit)
        data = fh.read(limit)
    if b'\0' in data[:4096]:
        return f'(binary file, {sz} bytes — not shown)'
    txt = data.decode('utf-8', errors='replace')
    if sz > limit:
        txt = f'… (showing the last {limit >> 10} KB of {sz >> 10} KB)\n' + txt.split('\n', 1)[-1]
    return txt


# ── timing ──────────────────────────────────────────────────────────────────
def _parse_sta_groups(path):
    """sta_summary.rpt 'Setup|Hold WNS (NVP) per scenario x path group' tables"""
    txt = open(path, errors='replace').read(2 << 20)
    res = {'setup': {}, 'hold': {}, 'groups': [], 'scenarios': [], 'worst': {'setup': {}, 'hold': {}}}
    for kind in ('Setup', 'Hold'):
        m = re.search(kind + r' WNS \(NVP\) per scenario x path group\n(.*?)(?:\n\s*\n|\Z)', txt, re.S)
        if m:
            lines = m.group(1).splitlines()
            hdr = lines[0].split()[1:]
            for g in hdr:
                if g not in res['groups']:
                    res['groups'].append(g)
            for ln in lines[1:]:
                p = ln.split()
                if len(p) != len(hdr) + 1:
                    continue
                sc = p[0]
                if sc not in res['scenarios']:
                    res['scenarios'].append(sc)
                for g, v in zip(hdr, p[1:]):
                    mm = re.match(r'^(-?[\d.]+)\((\d+)\)$', v)
                    res[kind.lower()].setdefault(sc, {})[g] = (
                        {'wns': float(mm.group(1)), 'nvp': int(mm.group(2))} if mm else None)
        m = re.search(kind + r' by path group \(worst scenario\)\n(.*?)(?:\n\s*\n|\Z)', txt, re.S)
        if m:
            for ln in m.group(1).splitlines()[1:]:
                p = ln.split()
                if len(p) >= 5 and p[1] != 'N/A':
                    res['worst'][kind.lower()][p[0]] = {'wns': _metric_float(p[1]), 'tns': _metric_float(p[2]),
                                                        'nvp': int(p[3]) if p[3].isdigit() else None,
                                                        'scenario': p[4]}
                    if p[0] not in res['groups']:
                        res['groups'].append(p[0])
    return res


def _parse_metrics_groups(path):
    """PNR checklist_metrics.rpt '# scenario:' sections"""
    res = {'setup': {}, 'hold': {}, 'groups': [], 'scenarios': [], 'worst': {'setup': {}, 'hold': {}}}
    rx = re.compile(r'^(Setup|Hold) (\S+) (WNS|TNS|NVP)\s*:\s*(\S+)')
    scen = None
    vals = collections.defaultdict(dict)
    for ln in open(path, errors='replace'):
        if ln.startswith('# scenario:'):
            scen = ln.split(':', 1)[1].strip()
            if scen not in res['scenarios']:
                res['scenarios'].append(scen)
            continue
        m = rx.match(ln)
        if scen and m:
            vals[(m.group(1).lower(), m.group(2), scen)][m.group(3)] = m.group(4)
            if m.group(2) not in res['groups']:
                res['groups'].append(m.group(2))
    for (kind, g, sc), v in vals.items():
        w, n = _metric_float(v.get('WNS')), v.get('NVP', '')
        res[kind].setdefault(sc, {})[g] = {'wns': w, 'nvp': int(n) if str(n).isdigit() else None} if w is not None else None
    for (kind, g), t in run_summary.group_worst(path).items():
        if t:
            res['worst'][kind.lower()][g] = {'wns': t[0], 'tns': _metric_float(t[1]),
                                             'nvp': int(t[2]) if str(t[2]).isdigit() else None, 'scenario': t[3]}
    return res


def timing_sources(project, block, phase):
    out = []
    for r in run_index(project):
        if r['block'] != block or (phase and r['phase'] != phase):
            continue
        if r['flow'] == 'STA':
            p = _sta_summary_path(r)
            if p:
                out.append({'kind': 'STA', 'run': r['run'], 'run_dir': r['run_dir'], 'stage': 'merge_reports',
                            'path': p, 'phase': r['phase'], 't': r['last_end']})
        elif r['flow'] in ('PNR', 'SYNTH_PNR', 'ECO'):
            for s in reversed([x for x in r['stages'] if not x['input']]):
                p = os.path.join(r['run_dir'], 'work', r['flow'], s['stage'], 'reports', 'checklist_metrics.rpt')
                if os.path.isfile(p):
                    out.append({'kind': r['flow'], 'run': r['run'], 'run_dir': r['run_dir'], 'stage': s['stage'],
                                'path': p, 'phase': r['phase'], 't': r['last_end']})
                    break
    return out


def timing(project, block, phase=None, src_path=None):
    srcs = timing_sources(project, block, phase)
    if not srcs:
        return {'sources': [], 'table': None}
    pick = next((s for s in srcs if s['path'] == src_path), None) if src_path else None
    if not pick:     # newest STA with the per-group tables, else newest PNR with scenarios
        for s in srcs:
            if s['kind'] == 'STA' and 'per scenario x path group' in open(s['path'], errors='replace').read(1 << 20):
                pick = s
                break
        pick = pick or next((s for s in srcs if s['kind'] != 'STA'), srcs[0])
    t = _parse_sta_groups(pick['path']) if pick['kind'] == 'STA' else _parse_metrics_groups(pick['path'])
    if pick['kind'] == 'STA' and not t['scenarios'] and not t['worst']['setup']:
        t['note'] = 'This sta_summary.rpt predates the per-path-group sections; pick a PNR source or a newer STA run.'
    t['groups'] = sorted(t['groups'], key=run_summary.group_key)
    head = _sta_head(pick['path']) if pick['kind'] == 'STA' else {}
    return {'sources': srcs, 'source': pick, 'table': t, 'scen_summary': head.get('scen', {})}


# ── block dashboards ────────────────────────────────────────────────────────
def block_dash(project, block, phase=None, only_flows=None):
    runs = [r for r in run_index(project) if r['block'] == block and (not phase or r['phase'] == phase)
            and (only_flows is None or r['flow'] in only_flows)]
    latest = _latest_per_flow(runs)
    # checklist pass % per published milestone (latest publish per milestone + flow)
    pubs = [p for p in published_rows(project) if p['block'] == block and (not phase or p['phase'] == phase)
            and (only_flows is None or p['flow'] in only_flows)]
    last = collections.OrderedDict()
    for p in pubs:
        last[(p['milestone'], p['flow'])] = p
    ck = []
    for (ms, fl), p in last.items():
        c = p['checks']
        good = c.get('PASS', 0) + c.get('WAIVED', 0)
        den = good + c.get('FAIL', 0) + c.get('PENDING', 0)
        ck.append({'milestone': ms, 'flow': fl, 'verdict': p['verdict'], 'pass': good, 'total': den,
                   'na': c.get('NA', 0) + c.get('SKIPPED', 0), 'phase': p['phase'],
                   'pct': round(100.0 * good / den, 1) if den else None})
    # DV coverage from the newest metrics.json of each DV flow
    dv = []
    for f, r in latest.items():
        if r['disc'] != 'DV':
            continue
        hits = sorted(glob.glob(os.path.join(r['run_dir'], 'work', f, '*', 'outputs', 'metrics.json')),
                      key=os.path.getmtime, reverse=True)
        if hits:
            try:
                d = json.load(open(hits[0]))
            except (OSError, ValueError):
                continue
            dv.append({'flow': f, 'run': r['run'], **{k: d.get(k) for k in (
                'milestone', 'tests', 'tests_passing', 'runs', 'runs_passed', 'pass_rate', 'code_coverage',
                'functional_coverage', 'plan_coverage', 'plan_features', 'plan_closed')}})
    # runtime per stage of the latest run of each flow
    rt = []
    for f, r in latest.items():
        for s in r['stages']:
            if not s['input'] and s['wall']:
                rt.append({'flow': f, 'stage': s['stage'], 'wall': s['wall'], 'mem_mb': s['mem_mb']})
    rt.sort(key=lambda x: -x['wall'])
    st = collections.Counter()
    for r in latest.values():
        for v in board_states(r).values():
            st[v] += 1
    return {'checklists': ck, 'dv': dv, 'runtime': rt[:16], 'states': dict(st)}


def block_releases(project, block):
    from v2 import state as v2state
    h = project_header(project)
    rel_path = dash_config.project_value(project, 'release,path') or ''
    out = []
    if not rel_path:
        return {'release_path': '', 'phases': []}
    for ph in h['phases']:
        plan = [g['exit'] for g in v2state.exit_plan(project, ph)]
        recs = releases.scan_block(os.path.join(rel_path, ph), block, plan)
        out.append({'phase': ph, 'plan': plan, 'releases': sorted(recs, key=lambda x: x['timestamp'], reverse=True)})
    return {'release_path': rel_path, 'phases': out}


def block_checklist(project, block):
    pubs = [p for p in published_rows(project) if p['block'] == block]
    db = tracker_path(project)
    fails = collections.defaultdict(list)
    if pubs and os.path.isfile(db):
        try:
            con = _ro(db)
            ids = [p['id'] for p in pubs]
            q = ('SELECT published_run_id pid, check_id, check_name, status, severity, metric_value, threshold, '
                 f"description FROM run_checklist WHERE status IN ('FAIL','PENDING','WAIVED') AND published_run_id IN "
                 f'({",".join("?" * len(ids))})')
            for r in con.execute(q, ids):
                fails[r['pid']].append(dict(r))
            con.close()
        except sqlite3.Error:
            pass
    rows = []
    for p in reversed(pubs):
        rows.append({**{k: p[k] for k in ('id', 'phase', 'milestone', 'flow', 'verdict', 'published_at',
                                           'published_by', 'run_dir', 'release_tag')},
                     'checks': p['checks'], 'open': fails.get(p['id'], [])[:40]})
    return {'published': rows}


# ── jobs ────────────────────────────────────────────────────────────────────
def jobs(project, filt='all', limit=400):
    runs = run_index(project)
    user = me()
    newest = {}
    for r in runs:                                    # newest first
        newest.setdefault((r['block'], r['flow'], r['phase']), r['run_dir'])
    rows = []
    for r in runs:
        superseded = newest.get((r['block'], r['flow'], r['phase'])) != r['run_dir']
        for s in r['stages']:
            if s['input'] or s['status'] == 'PENDING':
                continue
            k = {'FAIL': 'failed', 'RUNNING': 'running', 'DONE': 'done'}.get(s['status'], s['status'].lower())
            needs = (k == 'failed' and r['owner'] == user and not superseded)
            rows.append({'run': r['run'], 'run_dir': r['run_dir'], 'flow': r['flow'], 'block': r['block'],
                         'phase': r['phase'], 'owner': r['owner'], 'stage': s['stage'], 'status': s['status'],
                         'kind': k, 'needs_you': needs, 'superseded': superseded, 'start': s['start'],
                         'end': s['end'], 'wall': s['wall'], 'mem_mb': s['mem_mb'], 'error': s['error']})
    rows.sort(key=lambda x: x['end'] or x['start'] or '', reverse=True)
    counts = {'all': len(rows), 'needs_you': sum(1 for x in rows if x['needs_you']),
              'running': sum(1 for x in rows if x['kind'] == 'running'),
              'failed': sum(1 for x in rows if x['kind'] == 'failed'),
              'done': sum(1 for x in rows if x['kind'] == 'done')}
    sel = {'all': rows, 'needs_you': [x for x in rows if x['needs_you']],
           'running': [x for x in rows if x['kind'] == 'running'],
           'failed': [x for x in rows if x['kind'] == 'failed'],
           'done': [x for x in rows if x['kind'] == 'done']}.get(filt, rows)
    return {'user': user, 'counts': counts, 'filter': filt, 'jobs': sel[:limit], 'truncated': len(sel) > limit}


# ── releases / checklists (project) ─────────────────────────────────────────
def project_releases(project):
    def build():
        st = releases.release_stats(project, None)
        if not st:
            return {'phases': [], 'release_path': dash_config.project_value(project, 'release,path') or ''}
        out = []
        for ph in st['phases']:
            out.append({'phase': ph['phase'], 'exits': ph['exits'], 'pct': ph['pct'], 'tags': ph['tags'],
                        'released_blocks': ph['released_blocks'], 'total_blocks': ph['total_blocks'],
                        'by_exit': ph['by_exit'],
                        'blocks': {b: {'highest': v['highest'], 'next': v['next'], 'pct': v['pct'],
                                       'exits': {e: {'state': c['state'], 'order_ok': c['order_ok'],
                                                     'missing': c['missing'],
                                                     'flow': (c['impl'] or {}).get('flow', ''),
                                                     'verdict': (c['impl'] or {}).get('verdict', ''),
                                                     't': (c['impl'] or {}).get('timestamp', ''),
                                                     'signoff': sorted(c['signoff'])}
                                                 for e, c in v['exits'].items()}}
                                   for b, v in ph['blocks'].items()}})
        return {'release_path': st['release_path'], 'current_phase': st['current_phase'],
                'order': [b for b, _ in st['tree_order']], 'depth': dict(st['tree_order']), 'phases': out}
    return cached(('rel', project), 30, build)


def project_checklists(project):
    pubs = published_rows(project)
    last = collections.OrderedDict()
    for p in pubs:
        last[(p['phase'], p['milestone'], p['block'], p['flow'])] = p
    rows = []
    for p in reversed(list(last.values())):
        c = p['checks']
        good = c.get('PASS', 0) + c.get('WAIVED', 0)
        den = good + c.get('FAIL', 0) + c.get('PENDING', 0)
        rows.append({**{k: p[k] for k in ('id', 'phase', 'milestone', 'block', 'flow', 'verdict', 'published_at',
                                           'published_by')},
                     'checks': c, 'pct': round(100.0 * good / den, 1) if den else None})
    return {'rows': rows, 'milestones': list(dict.fromkeys(r['milestone'] for r in rows))}


# ── compute ─────────────────────────────────────────────────────────────────
def compute(project, only_blocks=None):
    runs = run_index(project)
    if only_blocks is not None:                       # v3 visibility filter (policy.visible_blocks)
        runs = [r for r in runs if r['block'] in only_blocks]
    by_flow = collections.defaultdict(lambda: {'runs': 0, 'stages': 0, 'cpu': 0.0, 'wall': 0.0, 'peak_mb': 0.0,
                                               'failed': 0})
    longest = []
    for r in runs:
        f = by_flow[r['flow']]
        f['runs'] += 1
        for s in r['stages']:
            if s['input']:
                continue
            f['stages'] += 1
            f['cpu'] += s['cpu']
            f['wall'] += s['wall'] or 0
            f['peak_mb'] = max(f['peak_mb'], s['mem_mb'])
            f['failed'] += s['status'] == 'FAIL'
            if s['wall']:
                longest.append({'run': r['run'], 'block': r['block'], 'flow': r['flow'], 'stage': s['stage'],
                                'wall': s['wall'], 'mem_mb': s['mem_mb'], 'run_dir': r['run_dir']})
    longest.sort(key=lambda x: -x['wall'])
    rank = _flow_rank(project)
    return {'by_flow': [{'flow': k, **v} for k, v in sorted(by_flow.items(), key=lambda kv: rank(kv[0]))],
            'longest': longest[:15], 'runs': len(runs), 'running': sum(1 for r in runs if r['running'])}


# ── AI: skills, activity, approvals (preview) ───────────────────────────────
def _front(path):
    try:
        txt = open(path, errors='replace').read(8192)
    except OSError:
        return {}
    m = re.match(r'^---\n(.*?)\n---', txt, re.S)
    out = {}
    if m:
        for ln in m.group(1).splitlines():
            if ':' in ln and not ln.startswith(' '):
                k, v = ln.split(':', 1)
                out[k.strip()] = v.strip().strip('"')
    return out


def usage_path():
    return os.path.expanduser('~/.claude/cbflow_mcp_usage.jsonl')


def activity(limit=300):
    p = usage_path()
    rows = []
    if os.path.isfile(p):
        sz = _size(p)
        with open(p, 'rb') as fh:
            if sz > 2 << 20:
                fh.seek(sz - (2 << 20))
            for ln in fh.read().decode('utf-8', errors='replace').splitlines():
                try:
                    rows.append(json.loads(ln))
                except ValueError:
                    continue
    agg = collections.defaultdict(lambda: {'calls': 0, 'errors': 0, 'ms': 0, 'last': ''})
    for r in rows:
        a = agg[(r.get('server', ''), r.get('tool', ''))]
        a['calls'] += 1
        a['errors'] += bool(r.get('error'))
        a['ms'] += r.get('ms') or 0
        a['last'] = max(a['last'], r.get('ts', ''))
    tools = [{'server': k[0], 'tool': k[1], **v, 'avg_ms': round(v['ms'] / v['calls']) if v['calls'] else 0}
             for k, v in agg.items()]
    tools.sort(key=lambda x: x['last'], reverse=True)
    return {'source': p, 'exists': os.path.isfile(p), 'events': list(reversed(rows))[:limit], 'tools': tools,
            'total': len(rows)}


def skills():
    root = registry.root()
    act = activity()
    calls = collections.Counter()
    last = {}
    for t in act['tools']:
        calls[t['server']] += t['calls']
        last[t['server']] = max(last.get(t['server'], ''), t['last'])
    out = {'skills': [], 'agents': []}
    for p in sorted(glob.glob(os.path.join(root, '.claude', 'skills', '*', 'SKILL.md'))):
        fm = _front(p)
        name = fm.get('name') or os.path.basename(os.path.dirname(p))
        srv = f'cbflow-{name}'
        out['skills'].append({'name': name, 'description': fm.get('description', '')[:400],
                              'calls': calls.get(srv, 0), 'last': last.get(srv, '')})
    for p in sorted(glob.glob(os.path.join(root, '.claude', 'agents', '*.md'))):
        fm = _front(p)
        name = fm.get('name') or os.path.basename(p)[:-3]
        srv = f'cbflow-{name}'
        out['agents'].append({'name': name, 'description': fm.get('description', '')[:400],
                              'model': fm.get('model', ''), 'calls': calls.get(srv, 0), 'last': last.get(srv, '')})
    return out


def approvals_dir():
    return os.path.join(registry.root(), '.mcp_cache', 'approvals')


APPROVAL_ID = re.compile(r'^[A-Za-z0-9_.-]{1,120}$')


def approvals():
    d = approvals_dir()
    items = []
    if os.path.isdir(d):
        for p in sorted(glob.glob(os.path.join(d, '*.json'))):
            b = os.path.basename(p)
            if b.endswith('.decision.json'):
                continue
            iid = b[:-5]
            if not APPROVAL_ID.match(iid) or _size(p) > 1 << 20:
                continue
            try:
                it = json.load(open(p))
            except (OSError, ValueError):
                it = {'error': 'unreadable JSON'}
            if not isinstance(it, dict):
                it = {'value': it}
            dec = None
            dp = os.path.join(d, iid + '.decision.json')
            if os.path.isfile(dp):
                try:
                    dec = json.load(open(dp))
                except (OSError, ValueError):
                    dec = {'error': 'unreadable'}
            items.append({'id': iid, 'item': it, 'decision': dec,
                          'mtime': datetime.fromtimestamp(os.path.getmtime(p), timezone.utc).isoformat(timespec='seconds')})
    items.sort(key=lambda x: (x['decision'] is not None, x['mtime']), reverse=False)
    return {'dir': d, 'exists': os.path.isdir(d), 'items': items,
            'pending': sum(1 for x in items if x['decision'] is None)}


def write_decision(iid, decision, note):
    """Write <id>.decision.json next to the queued item. Never executes anything."""
    if not APPROVAL_ID.match(iid or '') or decision not in ('approve', 'reject'):
        raise ValueError('bad approval id or decision')
    d = approvals_dir()
    src = os.path.join(d, iid + '.json')
    if not os.path.isfile(src):
        raise FileNotFoundError(iid)
    rec = {'id': iid, 'decision': decision, 'note': (note or '')[:2000], 'by': me(),
           'at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
           'via': 'SmartGrid v3 (preview) — record only; nothing was executed'}
    dst = os.path.join(d, iid + '.decision.json')
    tmp = dst + '.tmp'
    with open(tmp, 'w') as fh:
        json.dump(rec, fh, indent=2)
    os.replace(tmp, dst)
    return rec


def nav_counts(project):
    j = jobs(project, 'needs_you', 1)
    a = approvals()
    import daemon as classic_daemon                    # read-only: the port function
    cp = classic_daemon.deterministic_port(project)
    span = int(dash_config.smartgrid('port_span'))
    return {'needs_you': j['counts']['needs_you'], 'running': j['counts']['running'], 'approvals': a['pending'],
            'user': me(), 'classic_port': cp, 'v2_port': cp + span, 'v3_port': cp + 2 * span}
