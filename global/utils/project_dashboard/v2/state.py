"""SmartGrid v2 — the project state as one JSON document for the die-plot page.

Read-only. Sources (the same the current SmartGrid reads):
  tracker.db (published_runs, run_metrics, run_checklist, waivers)
  the release tree   <project(release,path)>/<phase>/<block>/<FLOW>/<tag>
  exit plans         project(phase_exits) (PD) + project(phase_exits,<DISC>)
  RACE DBs           project(race,db_path) — stages running / finished lately

Macros of the die: one per discipline the project enables, named by the
discipline, ordered in the spec-to-GDS direction (FLOW_DIRECTION).
"""
import glob
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone

import dash_config
import releases
import state_paths
from core import registry, release_exits

# Left-to-right order of the discipline macros: the spec-to-GDS direction
# releases travel (presentation only); a discipline not listed goes last.
FLOW_DIRECTION = ['AD', 'AL', 'RTL', 'DV', 'DFT', 'PD']
RUN_STATES = ('RUNNING', 'SUBMITTED', 'QUEUED')


def _iso(ts):
    """any stored timestamp -> ISO-8601 UTC ('' when empty)"""
    if not ts:
        return ''
    try:
        d = datetime.fromisoformat(str(ts).replace('Z', '+00:00').replace(' ', 'T'))
    except ValueError:
        return str(ts)
    if d.tzinfo is None:
        d = d.astimezone()                       # naive engine times are local
    return d.astimezone(timezone.utc).isoformat(timespec='seconds')


def columns(project):
    """One macro per discipline the project enables (flow(disciplines) and
    master_projects.json), named by the discipline; its flows are the
    project's enabled flows of that discipline (the SmartGrid tiles' count)."""
    cmds = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '..', 'commands')
    if os.path.abspath(cmds) not in sys.path:
        sys.path.insert(0, os.path.abspath(cmds))
    from tcl_config_parser import get_project_disciplines, get_project_enabled_flows
    enabled = set(get_project_disciplines(project))
    discs = [d for d in registry.flow_disciplines() if d in enabled]
    discs.sort(key=lambda d: FLOW_DIRECTION.index(d) if d in FLOW_DIRECTION else len(FLOW_DIRECTION))
    out = []
    for d in discs:
        on = list(get_project_enabled_flows(project, d))
        out.append({'key': d.lower(), 'title': d, 'discipline': d, 'flows': on,
                    'all_flows': [f for f in registry.flow_types() if registry.flow_discipline(f) == d]})
    return out


def _col_of(flow, cols):
    for c in cols:
        if flow in c['all_flows']:
            return c['key']
    return ''


def exit_plan(project, phase):
    """[{exit, discipline}] of a phase: the PD plan + every discipline plan"""
    out = []
    try:
        for e in release_exits.exits_for_phase(project, phase):
            out.append({'exit': e, 'discipline': 'PD'})
    except release_exits.PhaseExitsError:
        pass
    for disc in registry.flow_disciplines():
        if disc == 'PD':
            continue
        try:
            plan = release_exits.discipline_phase_exits(project, disc)
        except release_exits.PhaseExitsError:
            plan = {}
        out += [{'exit': e, 'discipline': disc} for e in plan.get(phase, [])]
    return out


def _gate_col(g, cols):
    return next((c['key'] for c in cols if c['discipline'] == g['discipline']), cols[-1]['key'] if cols else '')


def published(db):
    if not os.path.isfile(db):
        return [], {}, {}
    con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute(
        'SELECT id, block, phase, milestone, flow, discipline, verdict, release_tag, release_dir, '
        'released_by, published_by, published_at, run_dir, attach_to FROM published_runs ORDER BY published_at')]
    ck = {}
    for r in con.execute("SELECT published_run_id pid, status, count(*) n FROM run_checklist GROUP BY 1, 2"):
        ck.setdefault(r['pid'], {})[r['status'] or '?'] = r['n']
    mets = {}
    for r in con.execute('SELECT published_run_id pid, name, value, scenario, stage FROM run_metrics '
                         "WHERE coalesce(scenario,'') = ''"):
        mets.setdefault(r['pid'], {})[r['name']] = r['value']
    waiv = {}
    try:
        for r in con.execute('SELECT block, phase, milestone, flow, count(*) n FROM waivers '
                             'WHERE revoked_at IS NULL GROUP BY 1, 2, 3, 4'):
            waiv[(r['block'], r['phase'], r['milestone'], r['flow'])] = r['n']
    except sqlite3.Error:
        pass
    con.close()
    for r in rows:
        r['checks'] = ck.get(r['id'], {})
        r['metrics'] = mets.get(r['id'], {})
        r['waivers'] = waiv.get((r['block'], r['phase'], r['milestone'], r['flow']), 0)
    return rows, ck, mets


def race_activity(project, hours):
    """RACE DBs touched in the last <hours>: running stages and the latest
    stage end events -> (running, events)"""
    root = dash_config.project_value(project, 'race,db_path')
    running, events = [], []
    if not root or not os.path.isdir(root):
        return running, events
    cutoff = time.time() - hours * 3600
    for db in glob.glob(os.path.join(root, '**', '*.db'), recursive=True):
        try:
            mt = max(os.path.getmtime(p) for p in (db, db + '-wal') if os.path.exists(p))
        except OSError:
            continue
        if mt < cutoff:
            continue
        try:
            con = sqlite3.connect(f'file:{db}?mode=ro', uri=True, timeout=1)
            info = dict(con.execute('SELECT key, value FROM run_info').fetchall())
            dinfo = {}
            try:
                dinfo = {k: v for k, v in con.execute('SELECT key, value FROM design_info')}
            except sqlite3.Error:
                pass
            jobs = con.execute(
                "SELECT stage, job_name, status, start_time, end_time, exit_code FROM jobs "
                "WHERE job_type = 'stage' AND id IN (SELECT MAX(id) FROM jobs GROUP BY job_name)").fetchall()
            subrun = {r[0] for r in con.execute(
                "SELECT stage FROM jobs WHERE status IN ('RUNNING','SUBMITTED','QUEUED') "
                "AND id IN (SELECT MAX(id) FROM jobs GROUP BY job_name)")}
            fails = {r[0] for r in con.execute(
                "SELECT stage FROM jobs WHERE status = 'FAIL' AND job_type = 'subnode' "
                "AND id IN (SELECT MAX(id) FROM jobs GROUP BY job_name)")}
            con.close()
        except sqlite3.Error:
            continue
        run_dir = info.get('run_dir', '')
        base = {'run': os.path.basename(run_dir), 'run_dir': run_dir, 'flow': info.get('flow_type', ''),
                'block': dinfo.get('design_name') or dinfo.get('block_name', ''),
                'phase': dinfo.get('phase', ''), 'user': info.get('owner') or info.get('user', '')}
        for stage, name, status, st, en, ec in jobs:
            if stage in subrun or status in RUN_STATES:
                running.append({**base, 'stage': stage, 'since': _iso(st),
                                'stale': (time.time() - mt) > 3600})
            elif stage in fails:
                events.append({**base, 'kind': 'fail', 'stage': stage, 't': _iso(en or st)})
            elif status in ('DONE', 'BYPASSED', 'FORCE_VALIDATED') and en and os.path.getmtime(db) >= cutoff:
                t = _iso(en)
                if t and t >= datetime.fromtimestamp(cutoff, timezone.utc).isoformat(timespec='seconds'):
                    events.append({**base, 'kind': 'bypass' if status == 'BYPASSED' else 'done',
                                   'stage': stage, 't': t})
    return running, sorted(events, key=lambda e: e['t'])


def build(project, phase=None, hours=48):
    hier = dash_config.hierarchy(project)
    order = [b for b, _ in releases._tree_order(hier)]
    info = dash_config.project_info(project)
    phases = info.get('phases') or []
    current = info.get('current_phase') or (phases[-1] if phases else '')
    phase = phase or current
    cols = columns(project)
    tapeout = release_exits.tapeout_milestones()
    rows, _, _ = published(state_paths.tracker_db(project))

    # cells: (column, block) -> the latest publish of every flow of the column
    # in the phase; state = the worst of them, metrics merged (oldest first)
    rank = {'fail': 2, 'part': 1, 'done': 0}
    cells = {}
    for r in rows:                                   # published_at order
        if r['phase'] != phase:
            continue
        c = _col_of(r['flow'], cols)
        if not c:
            continue
        v = (r['verdict'] or '').upper()
        st = 'done' if v == 'PASS' else ('fail' if v in ('BLOCKED', 'FAIL') else 'part')
        cell = cells.setdefault(f'{c}|{r["block"]}', {'flows': {}})
        cell['flows'][r['flow']] = {'state': st, 'flow': r['flow'], 'milestone': r['milestone'], 'verdict': v,
                                    'pid': r['id'], 't': _iso(r['published_at']), 'checks': r['checks'],
                                    'waivers': r['waivers'], 'metrics': r['metrics']}
    for cell in cells.values():
        fl = sorted(cell['flows'].values(), key=lambda x: x['t'])
        last = fl[-1]
        cell.update({k: last[k] for k in ('flow', 'milestone', 'verdict', 'pid', 't')})
        cell['state'] = max((x['state'] for x in fl), key=lambda s: rank[s])
        cell['waivers'] = sum(x['waivers'] for x in fl)
        cell['checks'] = {}
        cell['metrics'] = {}
        for x in fl:
            for k, n in x['checks'].items():
                cell['checks'][k] = cell['checks'].get(k, 0) + n
            cell['metrics'].update(x['metrics'])
        cell['flows'] = [{k: x[k] for k in ('flow', 'milestone', 'verdict', 'pid', 't', 'state')} for x in fl]

    # gates: exits of the phase, released state from the release tree
    rel_path = dash_config.project_value(project, 'release,path') or ''
    plan = exit_plan(project, phase)
    exits = [g['exit'] for g in plan]
    recs = {b: releases.scan_block(os.path.join(rel_path, phase), b, exits) for b in hier} if rel_path else {}
    # blocks with a release on disk but nothing published to the tracker:
    # the cell comes from the release area (the release's own verdict)
    for b, rs in recs.items():
        for x in rs:
            if not x['exit'] or x['variant'] or not x['complete']:
                continue
            c = _col_of(x['flow'], cols)
            if not c:
                continue
            key = f'{c}|{b}'
            cell = cells.get(key)
            if cell and any(f['flow'] == x['flow'] for f in cell['flows']):
                continue                              # the published row says more
            st = 'fail' if x['verdict'] in ('FAIL', 'BLOCKED') else 'done'
            ent = {'flow': x['flow'], 'milestone': x['exit'], 'verdict': x['verdict'] or 'RELEASED',
                   'pid': None, 't': _iso(x['timestamp']), 'state': st, 'release': x['path']}
            if not cell:
                cells[key] = {'flows': [ent], 'state': st, 'flow': x['flow'], 'milestone': x['exit'],
                              'verdict': ent['verdict'], 'pid': None, 't': ent['t'], 'checks': {},
                              'waivers': 0, 'metrics': {}, 'source': 'release area'}
            else:
                cell['flows'].append(ent)
                if rank[st] > rank[cell['state']]:
                    cell['state'] = st
    gates = []
    for g in plan:
        e = g['exit']
        rel = [b for b in hier if any(x['exit'] == e and not x['variant'] and x['complete']
                                      for x in recs.get(b, []))]
        pubs = [r for r in rows if r['phase'] == phase and r['milestone'] == e]
        blocked = sorted({r['block'] for r in pubs if (r['verdict'] or '').upper() in ('BLOCKED', 'FAIL')})
        waived = sum(r['waivers'] for r in pubs)
        state = 'ok' if hier and len(rel) == len(hier) else ('wait' if blocked or rel else 'none')
        gates.append({'exit': e, 'discipline': g['discipline'], 'col': _gate_col(g, cols),
                      'released': rel, 'blocked': blocked, 'waivers': waived, 'state': state,
                      'tapeout': e in tapeout})

    running, activity = race_activity(project, hours)
    for x in running + activity:
        x['col'] = _col_of(x['flow'], cols)

    top = {d: dash_config.top_metrics(d) for d in registry.flow_disciplines()}
    key_metrics = set().union(*top.values()) | {'Status'}
    events = [{'kind': 'publish', 't': _iso(r['published_at']), 'phase': r['phase'], 'block': r['block'],
               'flow': r['flow'], 'col': _col_of(r['flow'], cols), 'milestone': r['milestone'],
               'verdict': (r['verdict'] or '').upper(), 'by': r['published_by'], 'pid': r['id'],
               'release_tag': r['release_tag'] or '', 'checks': r['checks'], 'waivers': r['waivers'],
               'metrics': {k: v for k, v in r['metrics'].items() if k in key_metrics}}
              for r in rows]
    events += activity
    events.sort(key=lambda e: e['t'])

    return {
        'project': project, 'generated': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'header': {**{k: info.get(k) for k in ('tapeout_date', 'technology', 'metal_stack', 'lib_config_tag',
                                                'cbflow_release', 'developed_by')},
                   'phases': phases, 'current_phase': current, 'phase': phase,
                   **dash_config.header(project)},
        'columns': cols, 'colors': dash_config.discipline_colors(),
        'blocks': [{'name': b, 'level': hier[b]['level'], 'parent': hier[b]['parent'],
                    'description': hier[b].get('description', '')} for b in order],
        'cells': cells, 'gates': gates, 'events': events, 'running': running,
        'top_metrics': top, 'hours': hours,
    }

