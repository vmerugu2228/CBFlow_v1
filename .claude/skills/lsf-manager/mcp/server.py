#!/usr/bin/env python3
"""cbflow-lsf-manager — MCP server of the lsf-manager skill (stdio).

Coarse tools over scripts/lsfm.py (imported: collect / agg /
recommendations / monitor_rows / session_rows / cmd_apply); results stay
small, the job lists behind a handle (`detail`). Writing the project's LSF
sizing and closing a session need confirm + reason.

  stats      compute efficiency (memory GB-h, CPU, waste, failed) for a project or company-wide, by group
  jobs       measured jobs: near-OOM, failed and the biggest over-requests (all behind the handle)
  recommend  right-sizing per block x flow x stage: INCREASE first, reduce with savings, wait / keep counts
  watch      stuck RUNNING jobs (ORPHAN / STALLED / IDLE / OVERRUN) and sessions left open
  apply      (confirm) lsf(block,<b>,<stage>,memory) into the PD overlay via config-manager
  close      (confirm) run the close command of one of the user's own sessions / jobs
"""
import argparse
import collections
import contextlib
import getpass
import io
import os
import shlex
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(HERE)
ROOT = os.path.realpath(os.path.join(SK, '..', '..', '..'))
sys.path[:0] = [os.path.join(ROOT, 'global', 'utils', 'mcp'), os.path.join(SK, 'scripts')]
for _k in ('FLOW_CONFIG_VERSION', 'UTILITIES_VERSION', 'TECH_CONFIG_VERSION', 'PROJECT_CONFIG_VERSION'):
    os.environ.setdefault(_k, 'v1.0.0')     # what the cbflow launcher exports (CLAUDE.md: set by launcher)

from skill_mcp import SkillServer, ToolError, confirm_or_preview, CONFIRM_SCHEMA  # noqa: E402
import lsfm as L  # noqa: E402

srv = SkillServer('cbflow-lsf-manager')
SCOPE = {'project': {'type': 'string'}, 'all': {'type': 'boolean', 'description': 'company-wide'},
         'block': {'type': 'string'}, 'flow': {'type': 'string'}, 'since': {'type': 'string', 'description': 'YYYY-MM-DD'}}


def _q(fn, *a):
    """Call an lsfm function; its prints / die() become the result / a ToolError."""
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rv = fn(*a)
    except SystemExit as e:
        raise ToolError((err.getvalue().strip() or out.getvalue().strip() or f'exit {e.code}')[-800:])
    return rv, out.getvalue()


def _ns(a, **kw):
    if not a.get('project') and not a.get('all') and not kw.get('mine'):
        raise ToolError('give project or all=true')
    d = dict(project=a.get('project'), all=bool(a.get('all')), block=a.get('block'), flow=a.get('flow'),
             since=a.get('since'), mine=False, json=True)
    d.update(kw)
    return argparse.Namespace(**d)


def _r(v, n=2):
    return None if v is None else round(v, n)


def _agg(rows):
    s = L.agg(rows)
    return {'jobs': s['jobs'], 'wall_h': _r(s['wall_h']), 'req_gbh': _r(s['req_gbh'], 1), 'used_gbh': _r(s['used_gbh']),
            'mem_eff_pct': _r(100 * s['mem_eff'], 1) if s['mem_eff'] is not None else None,
            'cpu_eff_pct': _r(100 * s['cpu_eff'], 1) if s['cpu_eff'] is not None else None,
            'waste_gbh': _r(s['waste_gbh'], 1), 'failed_gbh': _r(s['failed_gbh'], 1)}


def _job(j):
    use = j['peak_gb'] / j['req_gb'] if j['req_gb'] else None
    return (f"{j['block']} {j['flow']} {j['stage']} {j['run']}: peak {j['peak_gb']:.2f}/{(j['req_gb'] or 0):.0f} GB"
            f" ({'-' if use is None else f'{100 * use:.0f}%'}) wall {j['wall_s']:.0f}s exit {j['exit']} [{j['source']} {j['tier']}]")


# ── stats ──────────────────────────────────────────────────────────────────
@srv.tool('stats', 'Compute efficiency of a project (or company-wide, cad_admin): memory GB-h requested vs used, '
          'CPU efficiency, waste, failed-job compute; groups by project|block|flow|stage|user, worst waste first.',
          dict(SCOPE, by={'type': 'string', 'enum': ['project', 'block', 'flow', 'stage', 'user']},
               top={'type': 'integer', 'description': 'groups shown (default 10)'}))
def stats(a):
    ns = _ns(a)
    if ns.all:
        _q(L.scope_projects, argparse.Namespace(all=True, project=None))     # company-wide is cad_admin only
    jobs, _ = _q(L.collect, ns)[0]
    if not jobs:
        return {'jobs': 0, 'note': 'no measured jobs (local runs record <log>.rusage; LSF runs fill lsf_details)'}
    by = a.get('by') or ('project' if ns.all else 'flow')
    if ns.all and by == 'user':
        raise ToolError('company-level output is aggregate (project / flow); user breakdowns go to the user\'s lead')
    groups = collections.defaultdict(list)
    for j in jobs:
        groups[j[by]].append(j)
    rows = sorted(((k, _agg(v)) for k, v in groups.items()), key=lambda kv: -(kv[1]['waste_gbh'] or 0))
    n = int(a.get('top') or 10)
    return {'scope': 'company' if ns.all else f'project {ns.project}', 'since': ns.since, 'total': _agg(jobs),
            'by': by, 'groups': {str(k): v for k, v in rows[:n]}, 'more_groups': max(0, len(rows) - n),
            'top3_waste': [str(k) for k, _ in rows[:3]],
            'note': 'measured jobs only; runs older than the measurement carry no data'}


# ── jobs ───────────────────────────────────────────────────────────────────
@srv.tool('jobs', 'Measured jobs (peak vs requested memory, CPU, wall, exit): near-OOM (>= 90 % of request), failed, '
          'and the biggest over-requests; every job behind the handle.',
          dict(SCOPE, stage={'type': 'string'}, run={'type': 'string', 'description': 'substring of the run name'},
               top={'type': 'integer', 'description': 'per list (default 10)'}))
def jobs(a):
    ns = _ns(a)
    if ns.all:
        _q(L.scope_projects, argparse.Namespace(all=True, project=None))
    js, _ = _q(L.collect, ns)[0]
    js = [j for j in js if (not a.get('stage') or j['stage'] == a['stage']) and (not a.get('run') or a['run'] in j['run'])]
    n = int(a.get('top') or 10)
    oom = [j for j in js if j['req_gb'] and j['peak_gb'] >= 0.9 * j['req_gb']]
    failed = [j for j in js if j['exit']]
    over = sorted(js, key=lambda j: -((j['req_gb'] or 0) - j['peak_gb']) * j['wall_s'])
    h, secs = srv.store({'jobs': js}, ['jobs'])
    return {'jobs': len(js), 'total': _agg(js) if js else None,
            'near_oom': [_job(j) for j in oom[:n]], 'failed': [_job(j) for j in failed[:n]],
            'over_requested': [_job(j) for j in over[:n]],
            'counts': {'near_oom': len(oom), 'failed': len(failed)}, 'handle': h, 'sections': secs,
            'hint': 'a memory kill: compare the stage peak with its request; log_triage --run <run> for the error'}


# ── recommend ──────────────────────────────────────────────────────────────
def _recs(a):
    ns = _ns(a)
    if not ns.project:
        raise ToolError('recommend / apply are per project')
    return _q(L.recommendations, ns)[0]


@srv.tool('recommend', 'Right-sizing per block x flow x stage from measured peaks (peak x margin over the look-back): '
          'INCREASE (OOM risk) first, reduce with GB-h saved per run, wait / keep counted.',
          {'project': {'type': 'string'}, 'block': {'type': 'string'}, 'flow': {'type': 'string'},
           'since': {'type': 'string'}}, required=['project'])
def recommend(a):
    recs, pol = _recs(a)
    if not recs:
        return {'recommendations': 0, 'note': 'no successful measured jobs in the look-back window'}

    def line(r):
        return (f"{r['block']} {r['flow']} {r['stage']}: {r['runs']} runs peak {r['peak_gb']} GB, req {r['requested_gb']} -> "
                f"{r['recommend_gb']} GB ({r['current_tier']}->{r['recommend_tier']}), save {r['saving_gbh_per_run']} GB-h/run")
    inc = [r for r in recs if r['action'].startswith('INCREASE')]
    red = sorted([r for r in recs if r['action'].startswith('reduce')], key=lambda r: -r['saving_gbh_per_run'])
    h, secs = srv.store({'recommendations': recs}, ['recommendations'])
    return {'policy': f"peak over {int(pol['lookback_days'])} days x {pol['sizing_margin']} margin, >= "
                      f"{int(pol['sizing_min_samples'])} runs (flow(lsf,*))",
            'INCREASE': [line(r) for r in inc], 'reduce': [line(r) for r in red[:15]],
            'more_reduce': max(0, len(red) - 15),
            'saving_gbh_per_run_total': round(sum(r['saving_gbh_per_run'] for r in red), 2),
            'wait': sum(1 for r in recs if r['action'].startswith('wait')),
            'keep': sum(1 for r in recs if r['action'] == 'keep'), 'handle': h, 'sections': secs,
            'next': 'apply(project, block, flow[, stages]) preview -> the user\'s approval (project owners only)'}


# ── watch ──────────────────────────────────────────────────────────────────
@srv.tool('watch', 'Stuck RUNNING jobs (ORPHAN / STALLED / IDLE / OVERRUN, with next step) and interactive sessions '
          'left open (ABANDONED? / LEFT OPEN / UNKNOWN, with close command). Default: your own.',
          {'project': {'type': 'string'}, 'all': {'type': 'boolean', 'description': 'cad_admin only'},
           'everything': {'type': 'boolean', 'description': 'also OK jobs / OPEN sessions'}})
def watch(a):
    ns = argparse.Namespace(project=a.get('project'), all=bool(a.get('all')), mine=not (a.get('project') or a.get('all')),
                            json=True)
    (mrows, pol), _ = _q(L.monitor_rows, ns)
    (srows, _p), _ = _q(L.session_rows, ns)
    keep_m = mrows if a.get('everything') else [r for r in mrows if r['state'] != 'OK']
    keep_s = srows if a.get('everything') else [r for r in srows if r['state'] != 'OPEN']
    keep_m.sort(key=lambda r: (not any(s in r['state'] for s in ('ORPHAN', 'STALLED')), r['project']))
    return {'scope': 'company' if ns.all else ns.project or 'mine', 'running': len(mrows), 'sessions': len(srows),
            'jobs': [{k: r[k] for k in ('state', 'project', 'run', 'node', 'user', 'age_h', 'log_idle_min', 'cpu_pct', 'hint')}
                     for r in keep_m[:15]],
            'open_sessions': [{k: r.get(k) for k in ('state', 'kind', 'user', 'tool', 'run', 'age_h', 'cpu_pct', 'close')}
                              for r in keep_s[:15]],
            'thresholds': pol,
            'rule': 'never stop anything unasked: close(command) only on the user\'s yes and only for their own; '
                    'others\' go to their owner or lead'}


# ── apply ──────────────────────────────────────────────────────────────────
@srv.tool('apply', 'Write the recommended lsf(block,<b>,<stage>,memory) for one block x flow into the project\'s PD '
          'overlay via config-manager (owner gate, backup, check, revert). Without confirm: the plan.',
          dict({'project': {'type': 'string'}, 'block': {'type': 'string'}, 'flow': {'type': 'string'},
                'stages': {'type': 'array', 'items': {'type': 'string'}}, 'since': {'type': 'string'}},
               **CONFIRM_SCHEMA), required=['project', 'block', 'flow'])
def apply(a):
    recs, _ = _recs(a)
    st = a.get('stages') or []
    sel = [r for r in recs if r['block'] == a['block'] and r['flow'] == a['flow'] and (not st or r['stage'] in st)
           and r['action'].startswith(('reduce', 'INCREASE'))]
    if not sel:
        return {'nothing_to_apply': 'no reduce / increase recommendation for that block / flow / stage'}
    # never apply a reduce to a stage whose last run failed
    js, _ = _q(L.collect, _ns(a))[0]
    last = {}
    for j in sorted(js, key=lambda j: j['date']):
        if j['block'] == a['block'] and j['flow'] == a['flow']:
            last[j['stage']] = j
    blocked = [r['stage'] for r in sel if r['action'].startswith('reduce') and last.get(r['stage'], {}).get('exit')]
    if blocked:
        raise ToolError(f'last run of {blocked} failed — no reduce there (rerun first); apply the other stages explicitly')
    plan = [f"lsf(block,{a['block']},{r['stage']},memory) = \"{r['recommend_gb']}GB\"   ({r['action']})" for r in sel]
    pv = confirm_or_preview(a, {'file': f"PD/config/project/{a['project']}/v1.0.0/{a['project']}_pd_config.tcl",
                                'set': plan, 'via': 'config-manager cfgm.py set --add --apply (owner gate, backup, '
                                'syntax + cascade check, revert, change log)',
                                'after': 'recommend again after the next runs; INCREASE then = cut too far'})
    if pv:
        return pv
    ns = argparse.Namespace(project=a['project'], all=False, block=a['block'], flow=a['flow'], since=a.get('since'),
                            stage=[r['stage'] for r in sel], reason=a['reason'], apply=True)
    rc, out = _q(L.cmd_apply, ns)
    return {'rc': rc, 'output': out.strip().splitlines()[-12:]}


# ── close ──────────────────────────────────────────────────────────────────
@srv.tool('close', 'Run the close command (docker stop / kill / bkill) of one of YOUR OWN open interactive '
          'sessions, exactly as watch listed it. Without confirm: the preview.',
          dict({'command': {'type': 'string', 'description': 'the `close` command from watch'}}, **CONFIRM_SCHEMA),
          required=['command'])
def close(a):
    ns = argparse.Namespace(project=None, all=False, mine=True, json=True)
    (srows, _), _ = _q(L.session_rows, ns)
    me = getpass.getuser()
    try:
        me = L.me()[0] or me
    except Exception:
        pass
    row = next((r for r in srows if r.get('close') == a['command']), None)
    if not row:
        raise ToolError('not a close command of an open session in your scope (run watch again)')
    if row.get('user') and row['user'] != me:
        raise ToolError(f"session of {row['user']} — only its owner (or their lead) closes it")
    pv = confirm_or_preview(a, {'session': {k: row.get(k) for k in ('state', 'kind', 'tool', 'run', 'age_h', 'cpu_pct')},
                                'command': a['command']})
    if pv:
        return pv
    r = subprocess.run(shlex.split(a['command']), capture_output=True, text=True, timeout=120)
    return {'rc': r.returncode, 'output': (r.stdout + r.stderr).strip()[-600:]}


if __name__ == '__main__':
    srv.serve()
