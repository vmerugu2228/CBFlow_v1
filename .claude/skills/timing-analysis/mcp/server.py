#!/usr/bin/env python3
"""cbflow-timing-analysis — MCP server of the timing-analysis skill (stdio).

Read-only tools over the skill's engine (scripts/ta.py: analyze / paths /
trend / compare / classify). Results stay small (<= 6000 chars); the big
parts (paths with every stage, cells, the full findings, the raw analysis)
sit behind a handle (`detail`). Nothing here writes into a run / release dir
or launches anything, so no tool is confirm-gated: fixes are handed off to
the agent that owns them (timing-eco, rtl-timing, mmmc-manager, floorplan,
config-manager for SDC / CTS settings).

  analyze   scenario table, per-group setup / hold, clocks, DRV, findings
            (route_to + action), notes deduplicated across scenarios
  paths     the worst paths: slowest stages + dominant cause
  trend     PNR stage-by-stage deltas and regressions
  compare   a -> b: improved / regressed per scenario x group, new / fixed endpoints
  explain   one finding: evidence paths + the exact handoff (agent + call)
"""
import collections
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(HERE)
ROOT = os.path.realpath(os.path.join(SK, '..', '..', '..'))
sys.path[:0] = [os.path.join(ROOT, 'global', 'utils', 'mcp'), os.path.join(SK, 'scripts'),
                os.path.join(ROOT, '.claude', 'skills', 'mmmc-manager', 'scripts')]
sys.dont_write_bytecode = True

from skill_mcp import SkillServer, ToolError, contained, short  # noqa: E402
import ta  # noqa: E402
import ta_parse as P  # noqa: E402

srv = SkillServer('cbflow-timing-analysis')
CHECKS = ('setup', 'hold')
CAUSE = {'macro': 'macro arc (SRAM access / setup time)', 'fanout': 'high-fanout net',
         'clock': 'adverse clock skew / latency', 'wire': 'long routes (repeater chain)',
         'cell': 'logic depth / cell delay'}
TARGET = {'type': 'string', 'description': 'STA / PNR run or release dir, or <run>:<node>'}
STAGE = {'type': 'string', 'description': 'PNR stage (place cts cts_opt route pro signoff) or STA timing node'}


# ── helpers ────────────────────────────────────────────────────────────────
def _target(t):
    """Contained absolute target; keeps a trailing :<node>."""
    if not t:
        raise ToolError('target is empty')
    node = None
    m = re.match(r'^(.*[^:]):([\w.-]+)$', t)
    if m and '/' not in m.group(2) and not os.path.exists(t):
        t, node = m.group(1), m.group(2)
    p = contained(t)
    return f'{p}:{node}' if node else p


def _eng(fn, *a, **k):
    try:
        return fn(*a, **k)
    except ValueError as e:
        raise ToolError(str(e))


def _cell(c):
    return (c or '').split('__')[-1]


def _slowest(p, k=3):
    st = sorted(p.get('stages') or [], key=lambda s: -(s.get('delay') or 0))[:k]
    return [f"{s['inst']} {_cell(s['cell'])} {s.get('delay')}" + (f" fo{s['fanout']}" if s.get('fanout') else '')
            for s in st]


def _path(p, k=3):
    """One path, compact: no stage list, its slowest stages and the dominant cause."""
    return {'slack': p['slack'], 'scen': p.get('scenario'), 'group': p.get('group'),
            'from': p.get('startpoint'), 'to': p.get('endpoint'), 'lvl': p.get('levels'),
            'data': p.get('data_delay'), 'skew': p.get('clock_skew'),
            'cause': f"{p.get('dominant')}: {CAUSE.get(p.get('dominant'), '')}", 'slowest': _slowest(p, k)}


_TOK = re.compile(r'[\w.\-\[\]/<>]+|\s+|[^\w\s]')


def collapse(lines, scenarios=()):
    """Exact duplicates dropped; lines that differ in one token only (e.g. the same macro PVT-mismatch
    note once per scenario lib set) collapsed to one line listing the values (+ the scenarios they
    match). Order kept."""
    seen, uniq = set(), []
    for ln in lines or []:
        if ln not in seen:
            seen.add(ln)
            uniq.append(ln)
    toks = [_TOK.findall(ln) for ln in uniq]
    keys = collections.defaultdict(list)
    for i, t in enumerate(toks):
        for j, w in enumerate(t):
            if not w.isspace() and re.search(r'\w', w):
                keys[(len(t), j, tuple(t[:j]), tuple(t[j + 1:]))].append(i)
    best = {}
    for k, idx in keys.items():
        if len(idx) > 1:
            for i in idx:
                if i not in best or len(keys[best[i]]) < len(idx):
                    best[i] = k
    out, done = [], set()
    for i, ln in enumerate(uniq):
        if i in done:
            continue
        k = best.get(i)
        grp = [x for x in keys[k] if best.get(x) == k and x not in done] if k else [i]
        if len(grp) < 2:
            out.append(ln)
            done.add(i)
            continue
        j = k[1]
        vals = [toks[x][j] for x in grp]
        t = list(toks[i])
        t[j] = '{' + '|'.join(vals) + '}'
        line = ''.join(t)
        sc = sorted({s for v in vals for s in scenarios if set(v.split('_')) <= set(s.split('_'))})
        if sc and len(sc) == len(set(scenarios)):
            line += f' [{len(vals)} values; all {len(sc)} scenarios]'
        elif sc:
            line += f' [{len(vals)} values; scenarios: {", ".join(sc)}]'
        else:
            line += f' [{len(vals)} values]'
        out.append(line)
        done.update(grp)
    return out


def _clip(s, n=220):
    s = str(s)
    return s if len(s) <= n else s[:n - 1] + '…'


def _finding(f, scen, ev=3, notes=None):
    e = f.get('evidence') or []
    if f['id'] == 'TA-MMMC-LIBSET' and notes:      # the engine keeps 3 of the per-scenario notes: use them all
        e = [n for n in notes if 'PVT mismatch' in n] or e
    e = collapse(e, scen)
    return {'id': f['id'], 'sev': f['severity'], 'title': f['title'], 'route_to': f['route_to'],
            'evidence': [_clip(x, 300) for x in e[:ev]] + ([f'+{len(e) - ev} more'] if len(e) > ev else []),
            'action': _clip(f['action'], 260)}


def _g(v):
    if not v or v.get('wns') is None:
        return 'n/a'
    return [v['wns'], v.get('tns'), v.get('nvp'), v.get('scenario')] if v.get('scenario') else \
        [v['wns'], v.get('tns'), v.get('nvp')]


def _src(s):
    return {'kind': s['kind'], 'dir': short(s['dir']), 'design': s.get('design'), 'phase': s.get('phase'),
            'tag': s.get('release_tag'), 'stage': s.get('stage')}


def _cells(paths):
    """Cell types and instances over the stored worst paths (where the delay sits)."""
    ct, inst = {}, {}
    for p in paths:
        for s in p.get('stages') or []:
            d = s.get('delay') or 0.0
            c = ct.setdefault(_cell(s['cell']), {'cell': _cell(s['cell']), 'stages': 0, 'delay': 0.0, 'max': 0.0})
            c['stages'] += 1
            c['delay'] = round(c['delay'] + d, 3)
            c['max'] = max(c['max'], d)
            i = inst.setdefault(s['inst'], {'inst': s['inst'], 'cell': _cell(s['cell']), 'paths': 0, 'delay': d})
            i['paths'] += 1
    return (sorted(ct.values(), key=lambda c: -c['delay']),
            sorted((i for i in inst.values() if i['paths'] > 1), key=lambda i: (-i['paths'], -i['delay'])))


# ── analyze ────────────────────────────────────────────────────────────────
@srv.tool('analyze', 'Timing summary of an STA / PNR run or release: scenarios, setup / hold per path group, clocks, '
          'DRV, findings with route_to + action, deduplicated notes; handle: paths, cells, findings, analysis.',
          {'target': TARGET, 'stage': STAGE}, required=['target'])
def analyze(a):
    t = _target(a['target'])
    an = _eng(ta.analyze, t, a.get('stage'))
    scen = [s['name'] for s in an['scenarios']]
    rows = [[s['name'], s['setup']['wns'], s['setup']['tns'], s['setup']['nvp'], s['hold']['wns'],
             s['hold']['tns'], s['hold']['nvp'], s['drv'].get('max_tran'), s['drv'].get('max_cap')]
            for s in an['scenarios']]
    groups = {chk: {g: _g(v) for g, v in gs.items()} for chk, gs in an['groups'].items()}
    # worst paths of every failing check (with stages) for the handle: paths + cells
    stored = []
    for chk in CHECKS:
        w = an['worst'].get(chk, {}).get('wns')
        if w is not None and w < 0:
            stored += _eng(ta.paths, t, chk, None, None, 30, a.get('stage'))
    cells, insts = _cells([p for p in stored if p['check'] == 'setup'] or stored)
    findings = an['findings']
    cons = an['constraints']
    notes = collapse(cons.get('warnings') or [], scen)
    h, secs = srv.store({'paths': stored, 'cells': cells, 'instances': insts, 'findings': findings,
                         'notes': notes, 'analysis': an}, ['paths', 'cells', 'instances', 'findings', 'notes',
                                                           'analysis'])
    w = an['worst']
    verdict = '; '.join(
        f"{chk} {'MET' if w[chk]['wns'] is None or w[chk]['wns'] >= 0 else 'FAIL'} "
        f"{w[chk]['wns']} ({w[chk]['scenario']})" for chk in CHECKS if chk in w)
    out = {'source': _src(an['source']), 'verdict': verdict,
           'scenario_cols': ['name', 'sWNS', 'sTNS', 'sNVP', 'hWNS', 'hTNS', 'hNVP', 'tran', 'cap'],
           'scenarios': rows,
           'group_cols': '[wns, tns, nvp, worst scenario] | n/a = no paths in the design',
           'groups': groups,
           'clocks': an['clocks'], 'main_clock': an.get('main_clock'),
           'drv': an['drv'],
           'drv_worst': {k: f"{v['pin']} {v['value']} vs {v['limit']}" for k, v in (an.get('drv_worst') or {}).items()},
           'constraints': {k: v for k, v in cons.items() if k != 'warnings' and v not in (None, [], False)},
           'findings': [_finding(f, scen, notes=cons.get('warnings')) for f in findings],
           'notes': [_clip(n, 300) for n in notes]}
    if an.get('trend'):
        out['trend'] = {'stages': an['trend']['stages'], 'regressions': len(an['trend']['regressions'])}
    if an.get('mmmc', {}).get('dominant_setup'):
        out['mmmc'] = {'dominant_setup': an['mmmc']['dominant_setup'], 'dominant_hold': an['mmmc'].get('dominant_hold'),
                       'redundant': sorted(an['mmmc'].get('redundant') or {})}
    out.update(handle=h, sections=secs,
               next='paths(target, check, group) for failing groups; explain(target, finding_id) for the handoff; '
                    'trend for a PNR run; detail(handle, "cells"|"instances"|"paths") for where the delay sits')
    return out


# ── paths ──────────────────────────────────────────────────────────────────
@srv.tool('paths', 'Worst paths of a check (setup / hold), optionally one path group / scenario: slack, levels, data '
          'delay, skew, slowest stages and the dominant cause. Full stage lists behind the handle.',
          {'target': TARGET, 'check': {'type': 'string', 'enum': list(CHECKS)},
           'group': {'type': 'string', 'description': 'R2R I2R R2O I2O CG MEM_IN MEM_OUT'},
           'scenario': {'type': 'string'}, 'n': {'type': 'integer', 'description': 'paths (default 10, max 50)'},
           'stage': STAGE}, required=['target', 'check'])
def paths(a):
    t = _target(a['target'])
    n = max(1, min(int(a.get('n') or 10), 50))
    ps = _eng(ta.paths, t, a['check'], a.get('group'), a.get('scenario'), n, a.get('stage'))
    if not ps:
        return {'paths': [], 'note': 'no path reports for this check / group / scenario (or nothing in the design)'}
    cells, insts = _cells(ps)
    h, secs = srv.store({'paths': ps, 'cells': cells, 'instances': insts}, ['paths', 'cells', 'instances'])
    dom = collections.Counter(p.get('dominant') for p in ps)
    return {'check': a['check'], 'count': len(ps), 'violating': sum(1 for p in ps if p['slack'] < 0),
            'dominant': dict(dom.most_common()), 'by_group': dict(collections.Counter(p.get('group') for p in ps)),
            'paths': [_path(p) for p in ps],
            'shared_instances': [f"{i['inst']} {i['cell']} on {i['paths']} paths" for i in insts[:5]],
            'handle': h, 'sections': secs}


# ── trend ──────────────────────────────────────────────────────────────────
@srv.tool('trend', 'PNR stage-by-stage timing (place -> signoff): worst setup / hold, NVP, DRV, skew, per-group setup '
          'WNS; deltas between stages and the regressions.',
          {'pnr_run': {'type': 'string', 'description': 'PNR run or PNR release dir'}}, required=['pnr_run'])
def trend(a):
    tr = _eng(ta.trend, _target(a['pnr_run']))
    gs = sorted({g for s in tr['stages'] for g, v in s['groups'].get('setup', {}).items() if v.get('wns') is not None},
                key=ta._group_order)
    rows = [[s['stage'], s['setup']['wns'], s['setup'].get('tns'), s['setup']['nvp'], s['hold']['wns'],
             s['hold']['nvp'], s['drv']['max_tran'], s['drv']['max_cap'], s['skew']] +
            [s['groups'].get('setup', {}).get(g, {}).get('wns') for g in gs] for s in tr['stages']]

    def sg(v):
        return '-' if v is None else f'{v:+g}'
    deltas = [f"{d['from']}->{d['to']}: sWNS {sg(d['setup_wns'])} sNVP {sg(d['setup_nvp'])} hWNS {sg(d['hold_wns'])} "
              f"hNVP {sg(d['hold_nvp'])} tran {sg(d['drv']['max_tran'])}" for d in tr['deltas']]
    viol = [r for r in tr['regressions'] if r['wns_to'] is not None and r['wns_to'] < 0]
    regs = [f"{'VIOLATING ' if r in viol else ''}{r['from']}->{r['to']} {r['check']} {r['group']}: WNS {r['wns_from']} "
            f"-> {r['wns_to']} ({sg(r['delta'])}), NVP {r['nvp_from']} -> {r['nvp_to']}"
            for r in viol + [r for r in tr['regressions'] if r not in viol]]
    h, secs = srv.store(tr, ['stages', 'deltas', 'regressions'])
    return {'source': _src(tr['source']),
            'cols': ['stage', 'sWNS', 'sTNS', 'sNVP', 'hWNS', 'hNVP', 'tran', 'cap', 'skew'] + [f'{g} sWNS' for g in gs],
            'stages': rows, 'deltas': deltas, 'regressions': regs or 'none',
            'note': 'a regression = a group WNS worse by > 0.05 ns or its NVP up between consecutive stages',
            'handle': h, 'sections': secs}


# ── compare ────────────────────────────────────────────────────────────────
@srv.tool('compare', 'Before (a) -> after (b): worst setup / hold, per path group, improved / regressed per scenario x '
          'group, new / fixed violating endpoints.',
          {'a': TARGET, 'b': TARGET, 'stage': STAGE}, required=['a', 'b'])
def compare(a):
    c = _eng(ta.compare, _target(a['a']), _target(a['b']), a.get('stage'))
    groups = {chk: {g: f"{v['before']} -> {v['after']} (NVP {v['nvp_before']} -> {v['nvp_after']}) {v['status']}"
                    for g, v in gs.items() if not (v['before'] is None and v['after'] is None)}
              for chk, gs in c['groups'].items()}
    def rank(r):
        if r['status'] == 'n/a':
            w = r['after']['wns'] if r['after']['wns'] is not None else r['before']['wns']
            return 1 if w is not None and w < 0 else 3
        return {'regressed': 0, 'improved': 2}[r['status']]
    moved = sorted((r for r in c['scenarios'] if r['status'] != 'unchanged'),
                   key=lambda r: (rank(r), r['delta_wns'] if r['delta_wns'] is not None else 0))
    rows = [f"{r['status']}: {r['scenario']} {r['check']} {r['group']} {r['before']['wns']} -> {r['after']['wns']} "
            f"(NVP {r['before']['nvp']} -> {r['after']['nvp']})" for r in moved]
    ends = {chk: {'new': len(e['new']), 'fixed': len(e['fixed']), 'still': e['still'],
                  'new_worst': [f"{x['endpoint']} {x['slack']} {x['group']}" for x in e['new'][:5]],
                  'fixed_worst': [f"{x['endpoint']} {x['slack']} {x['group']}" for x in e['fixed'][:5]]}
            for chk, e in c['endpoints'].items()}
    full = dict(c, new_setup=c['endpoints']['setup']['new'], fixed_setup=c['endpoints']['setup']['fixed'],
                new_hold=c['endpoints']['hold']['new'], fixed_hold=c['endpoints']['hold']['fixed'])
    h, secs = srv.store(full, ['scenarios', 'new_setup', 'fixed_setup', 'new_hold', 'fixed_hold'])
    res = {'a': _src(c['a']), 'b': _src(c['b']),
            'worst': {k: f"{v['before']} -> {v['after']} ({v['status']})" for k, v in c['worst'].items()},
            'groups': groups, 'summary': c['summary'],
            'only_in_a': c['only_in_a'], 'only_in_b': c['only_in_b'],
            'changed': rows[:30] + ([f'+{len(rows) - 30} more (detail scenarios)'] if len(rows) > 30 else []),
            'endpoints': ends, 'handle': h, 'sections': secs,
            'notes': c['notes'] + ['n/a = the group has data on one side only (path-group definitions differ, or '
                                   'nothing in the design): not comparable — listed after the regressions when it '
                                   'violates']}
    only = {chk: [f"{g} only in {'b' if v['before'] is None else 'a'}" for g, v in gs.items()
                  if (v['before'] is None) != (v['after'] is None)] for chk, gs in c['groups'].items()}
    if any(only.values()):
        res['groups_one_side'] = only
    return res


# ── explain ────────────────────────────────────────────────────────────────
def _project(ctx):
    uc = P.read_tcl_sets(os.path.join(ctx['dir'], 'setup', 'user_config.tcl'))
    return uc.get('project(name)') or '<project>'


def _sta_run_for(ctx):
    """(sta dir, note) timing-eco should start from."""
    if ctx['kind'] in ('sta_run', 'sta_release'):
        return ctx['dir'], None
    if ctx['kind'] == 'pnr_run':
        blk = os.path.dirname(ctx['dir'])
        cands = []
        for d in os.listdir(blk):
            p = os.path.join(blk, d)
            if '_run_STA_' in d and os.path.isdir(os.path.join(p, 'work', 'STA')):
                tag = P.read_tcl_sets(os.path.join(p, 'setup', 'user_config.tcl')).get('sta(input,release_tag)')
                cands.append((tag == ctx.get('release_tag') and tag is not None, os.path.getmtime(p), p, tag))
        if cands:
            match, _, p, tag = max(cands)
            return p, (None if match else f'newest STA run of the block (reads {tag}); confirm it timed this '
                       'PNR run\'s release')
    return None, ('no STA run of this release: sign off STA on it first (user\'s command: '
                  'cbflow workspace create --config uc_STA_*.tcl; cbflow run all)')


def _handoff(f, ctx, an):
    r = f['route_to']
    tgt = short(ctx['dir']) + (f":{ctx['node']}" if ctx.get('node') and ctx['kind'] == 'pnr_run' else '')
    proj = _project(ctx)
    if r == 'timing-eco':
        sta, note = _sta_run_for(ctx)
        h = {'agent': 'timing-eco', 'call': f'analyze(sta_run="{short(sta)}")' if sta else None,
             'then': 'propose(work, n=1) for the ECO groups; it returns for approval before run_eco'}
        if note:
            h['note'] = note
        if 'repair_design' in f['action']:
            h['first'] = ('too many DRVs for an ECO: re-run the PNR repair (user\'s command: `cbflow run retrace '
                          '--from cts_opt1` of the PNR run, with its settings checked via config-manager); '
                          'timing-eco only for the remainder')
        return h
    if r == 'rtl-timing':
        sta, note = _sta_run_for(ctx)
        h = {'agent': 'rtl-timing', 'call': f'triage(run="{tgt}")',
             'then': (f'analyze(source="{short(sta)}")' if sta else 'analyze(source=<STA run>)') +
             ' for the start -> end module families; RTL edits / runs need approval'}
        if note and not sta:
            h['note'] = note
        return h
    if r == 'mmmc-manager':
        return {'agent': 'mmmc-manager', 'call': f'analyze(targets=["{short(ctx["dir"])}"])',
                'then': ('its lib-set map / library-tag gap for the macro corners (library-manager adds the libs)'
                         if 'LIBSET' in f['id'] else 'its recommended PNR / signoff scenario sets') +
                        '; it returns for approval before any change'}
    if r == 'floorplan':
        return {'agent': 'floorplan',
                'call': f'inputs(block="{ctx.get("design")}", phase="{ctx.get("phase")}", project="{proj}")',
                'then': 'estimate / pins for the macro and pin placement; probes need approval'}
    if r == 'cts':
        return {'agent': 'config-manager',
                'call': f'locate(project="{proj}", key="pnr(oss,cts,*)"' +
                        (f', run="{short(ctx["dir"])}")' if ctx['kind'] == 'pnr_run' else ')'),
                'then': 'the CTS settings that apply; a per-run override + `cbflow run retrace --from cts1` of the '
                        'PNR run is the user\'s command (no CTS agent)'}
    if r == 'sdc':
        flow = 'sta' if ctx['kind'].startswith('sta') else 'pnr'
        key = 'sta(input,sdc,func)' if flow == 'sta' else 'pnr(input,sdc_func_file)'
        return {'agent': 'config-manager',
                'call': f'locate(project="{proj}", key="{key}", run="{short(ctx["dir"])}")'
                if ctx['kind'].endswith('_run') else f'locate(project="{proj}", key="{key}")',
                'sdc': short(ctx['sdc']) if ctx.get('sdc') else None,
                'then': 'the SDC owner fixes the constraints in the block spec / SDC (RTL_SPEC regenerates it); '
                        'no agent edits an SDC'}
    return {'agent': None, 'call': None, 'then': f['action']}


def _evidence_paths(f, t, an, stage):
    fid = f['id']
    m = re.match(r'TA-TREND-(\w+?)-(setup|hold)-(\w+)$', fid)
    if m:
        return _eng(ta.paths, t if ':' not in os.path.basename(t) else t.rsplit(':', 1)[0], m.group(2), m.group(3),
                    None, 5, m.group(1))
    m = re.match(r'TA-SETUP-(R2R|I2R|R2O|I2O|CG|MEM_IN|MEM_OUT)', fid)
    if m:
        return _eng(ta.paths, t, 'setup', m.group(1), None, 5, stage)
    if fid.startswith('TA-SETUP-SYSTEMIC') or fid.startswith('TA-SKEW'):
        return _eng(ta.paths, t, 'setup', None, None, 5, stage)
    if fid.startswith('TA-HOLD'):
        return _eng(ta.paths, t, 'hold', None, None, 5, stage)
    return []


@srv.tool('explain', 'One finding of analyze: its full evidence, the evidence paths (slowest stages, cause) and the exact '
          'handoff — which agent to call and with what arguments.',
          {'target': TARGET, 'finding_id': {'type': 'string', 'description': 'e.g. TA-SETUP-R2R-LOCAL (prefix ok)'},
           'stage': STAGE}, required=['target', 'finding_id'])
def explain(a):
    t = _target(a['target'])
    ctx = _eng(P.locate, t, a.get('stage'))
    an = _eng(ta.analyze, t, a.get('stage'))
    fid = a['finding_id'].strip().upper()
    hits = [f for f in an['findings'] if f['id'].upper() == fid] or \
           [f for f in an['findings'] if f['id'].upper().startswith(fid)]
    if not hits:
        raise ToolError(f"no finding {a['finding_id']}; findings: {[f['id'] for f in an['findings']]}")
    f = hits[0]
    scen = [s['name'] for s in an['scenarios']]
    ps = _evidence_paths(f, t, an, a.get('stage'))
    out = {'source': _src(an['source']), 'finding': dict(_finding(f, scen, ev=8, notes=an['constraints'].get('warnings')), cause=f['cause']),
           'evidence_paths': [_path(p, 4) for p in ps[:5]]}
    if f['id'] == 'TA-DRV':
        out['drv_worst'] = {k: f"{v['pin']} {v['value']} vs {v['limit']}" for k, v in (an.get('drv_worst') or {}).items()}
    if f['id'].startswith('TA-SKEW'):
        out['clocks'] = an['clocks']
    out['handoff'] = _handoff(f, ctx, an)
    if len(hits) > 1:
        out['also_matching'] = [x['id'] for x in hits[1:]]
    out['note'] = 'read-only: nothing was run or changed; the handoff agent returns for approval before acting'
    return out


if __name__ == '__main__':
    srv.serve()
