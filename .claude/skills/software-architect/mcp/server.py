#!/usr/bin/env python3
"""cbflow-software-architect — MCP server of the software-architect skill (stdio).

Coarse tools over scripts/sa.py: how to host the CBflow application itself
(on-prem servers or AWS) — how many instances, which role, which size.
Results stay small (<= 6000 chars); the full inventory / measurement / plan
sit behind a handle (`detail`). Nothing here provisions anything or runs a
cloud CLI; the only write is `report` (a markdown file the user names),
gated on confirm + reason.

  inventory  services / ports / bind / TLS / auth, MCP, SMTP, X11, container,
             LSF tiers, storage (du), DB placement, deps, risks (file:line)
  measure    *.rusage per flow x stage: peak RSS / wall / CPU% p50 / p90 / max
  size       the deterministic sizing model -> instance plan + reasoning + risks
  report     writes the markdown architecture doc (confirm-gated)
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(HERE)
ROOT = os.path.realpath(os.path.join(SK, '..', '..', '..'))
sys.path[:0] = [os.path.join(ROOT, 'global', 'utils', 'mcp'), os.path.join(SK, 'scripts')]
sys.dont_write_bytecode = True

from skill_mcp import CONFIRM_SCHEMA, SkillServer, ToolError, confirm_or_preview, contained, short  # noqa: E402
import sa  # noqa: E402

srv = SkillServer('cbflow-software-architect')

SIZE_PROPS = {
    'users': {'type': 'integer', 'description': 'named CBflow users'},
    'projects': {'type': 'integer', 'description': 'active projects'},
    'concurrent_runs': {'type': 'integer', 'description': 'CBflow runs executing at the same time (peak)'},
    'gui_users': {'type': 'integer', 'description': 'users with xterm / GUI sessions at the same time'},
    'target': {'type': 'string', 'enum': ['onprem', 'aws']},
    'ha': {'type': 'boolean'},
    'region': {'type': 'string'},
    'lsf': {'type': 'string', 'enum': ['yes', 'no']},
    'storage_growth_gb_per_month': {'type': 'number'},
    'email': {'type': 'string', 'enum': ['yes', 'no'], 'description': 'cbflow run email used (SMTP relay)'},
    'commercial_eda': {'type': 'string', 'enum': ['yes', 'no'], 'description': 'Synopsys / Cadence (FlexLM)'},
    'scan': {'type': 'boolean', 'description': 'measure this host (rusage, du, docker); default true'},
}
SIZE_REQ = ['users', 'projects', 'concurrent_runs']


def _inputs(a):
    for k in SIZE_REQ:
        v = a.get(k)
        if not isinstance(v, int) or v < 0:
            raise ToolError(f'{k} must be a non-negative integer (ask the user)')
    if a.get('gui_users') is not None and (not isinstance(a['gui_users'], int) or a['gui_users'] < 0):
        raise ToolError('gui_users must be a non-negative integer')
    return {k: a.get(k) for k in ('users', 'projects', 'concurrent_runs', 'gui_users', 'target', 'ha', 'lsf',
                                  'region', 'storage_growth_gb_per_month', 'email', 'commercial_eda')}


def _plan(a):
    return sa.build(_inputs(a), scan=a.get('scan', True) is not False)


def _risk(r):
    return f"[{r['sev']}] {r['id']}: {r['risk'][:220]}" + (f" ({', '.join(r['evidence'][:2])})" if r.get('evidence')
                                                            else '')


# ── inventory ──────────────────────────────────────────────────────────────
@srv.tool('inventory', 'What hosting CBflow needs, detected from the repo / host with file:line evidence: services, '
          'ports, bind / TLS / auth, MCP, SMTP, X11, container, LSF tiers, storage (du), DB placement, deps, risks.',
          {'du': {'type': 'boolean', 'description': 'measure directory sizes (default true, ~10 s)'}})
def inventory(a):
    inv = sa.inventory(do_du=a.get('du', True) is not False)
    h, secs = srv.store(inv, ['facts', 'risks', 'storage', 'services', 'port_bands', 'project_sizes', 'deps'])
    return {'facts': [f"[{f['id']}] {f['fact'][:300]} ({', '.join(f['evidence'][:3])})" for f in inv['facts']],
            'storage': [f"{s['kind']} {s['gb'] if s['gb'] is not None else '-'} GB {short(s['path'])}"
                        for s in inv['storage'] if s['exists']],
            'project_sizes': [f"{p['project']} {p['gb']} GB" for p in inv['project_sizes']],
            'risks': [_risk(r) for r in inv['risks']],
            'handle': h, 'sections': secs,
            'next': 'measure for the job peaks; then ask the user for any missing size input and call size'}


# ── measure ────────────────────────────────────────────────────────────────
@srv.tool('measure', 'Job peaks from *.rusage of the project workareas per flow x stage: peak RSS GB, wall h, CPU% '
          '(p50 / p90 / max) and the LSF tier request vs the measured peak.',
          {'roots': {'type': 'array', 'items': {'type': 'string'},
                     'description': 'workarea dirs (default: every project(workarea_path))'}})
def measure(a):
    roots = [contained(r) for r in a['roots']] if a.get('roots') else None
    m = sa.measure(roots)
    h, secs = srv.store(m, ['stages', 'top_peaks', 'tiers'])
    big = [s for s in m['stages'] if s['rss_gb'][2] >= 1.0]
    return {'files': m['files'], 'top_peaks': m['top_peaks'], 'lsf_over_request': m['lsf_over_request'],
            'cols': 'flow/stage n | RSS GB p50/p90/max | wall h p50/p90/max | CPU% p50/p90/max | LSF tier',
            'stages_ge_1gb': [f"{s['flow']}/{s['stage']} n{s['n']} | {s['rss_gb']} | {s['wall_h']} | {s['cpu_pct']} | "
                              f"{s['lsf_tier']} {s['lsf_req_gb']} GB" for s in sorted(big, key=lambda s: -s['rss_gb'][2])],
            'handle': h, 'sections': secs}


# ── size ───────────────────────────────────────────────────────────────────
def _compact_plan(plan):
    return {'inputs': plan['inputs'],
            'assumed': [f"{x['input']}={x['value']} — ask: {x['ask']}" for x in plan['assumed']],
            'single_box': {k: plan['single_box'][k] for k in ('feasible', 'why_not', 'instance', 'vcpu', 'ram_gb')},
            'cols': ['role', 'count', 'vcpu', 'ram_gb', 'disk_gb', 'instance', 'ports'],
            'plan': [[p['role'] + (' (optional)' if p['optional'] else ''), p['count'], p['vcpu'], p['ram_gb'],
                      p['disk_gb'], p['instance'], p['ports']] for p in plan['plan']],
            'totals': plan['totals'], 'notes': plan['notes'],
            'reasoning': {p['role']: p['why'] for p in plan['plan']},
            'risks': [_risk(r) for r in plan['risks']],
            'prices': plan['prices'], 'sources': plan['sources']}


@srv.tool('size', 'Deterministic instance plan for hosting CBflow (on-prem or AWS): role, count, vCPU / RAM / disk, '
          'instance type or server class, ports, reasoning with the source of every number, risks.',
          SIZE_PROPS, required=SIZE_REQ)
def size(a):
    plan, _, _ = _plan(a)
    h, secs = srv.store(plan, ['plan', 'risks', 'assumed', 'notes', 'job_demand'])
    out = _compact_plan(plan)
    out.update(handle=h, sections=secs,
               next='ask the user every "assumed" input before presenting the plan; report(out=...) writes the doc')
    return out


# ── report ─────────────────────────────────────────────────────────────────
@srv.tool('report', 'Write the markdown architecture doc (topology, per-role table, ports / security groups, storage, '
          'DB placement, risks) to a path the user names. Writes a file: preview unless confirm + reason.',
          dict(SIZE_PROPS, out={'type': 'string', 'description': 'the .md path the user named'},
               overwrite={'type': 'boolean'}, **CONFIRM_SCHEMA),
          required=SIZE_REQ + ['out'])
def report(a):
    out = contained(a['out'], must_exist=False)
    if not out.endswith('.md'):
        raise ToolError('out must be a .md file')
    if os.path.exists(out) and not a.get('overwrite'):
        raise ToolError(f'{short(out)} exists (pass overwrite=true when the user agreed)')
    plan, inv, meas = _plan(a)
    text = sa.render_report(plan, inv, meas)
    preview = {'write': short(out), 'chars': len(text), 'instances': plan['totals']['instances'],
               'plan': [f"{p['count']} x {p['role']} ({p['instance']})" for p in plan['plan']],
               'head': text.split('\n')[:6]}
    pv = confirm_or_preview(a, preview)
    if pv is not None:
        return pv
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w') as f:
        f.write(text)
    return {'status': 'written', 'path': short(out), 'chars': len(text), 'reason': a.get('reason'),
            'note': 'nothing was provisioned; the doc is the user\'s to act on'}


if __name__ == '__main__':
    srv.serve()
