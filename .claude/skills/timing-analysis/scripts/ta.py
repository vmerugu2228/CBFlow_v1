#!/usr/bin/env python3
"""timing-analysis engine — diagnose and explain timing of CBflow STA / PNR runs and releases.

    ta.py analyze <target> [--stage S] [--json]
    ta.py paths   <target> [--check setup|hold] [--group G] [--scenario S] [-n N] [--stage S] [--json]
    ta.py trend   <pnr_run | pnr_release> [--json]
    ta.py compare <target_a> <target_b> [--stage S] [--json]

A target is an STA run dir, a PNR run dir (default stage: the last present of
signoff / pro / route / cts_opt / cts / place; --stage overrides; for an STA run
--stage picks the timing node), or an STA / PNR release dir.

Library API (plain JSON-serialisable dicts; times in ns rounded to 3 decimals; None = no data):
  analyze(target, stage=None) -> dict
  paths(target, check='setup', group=None, scenario=None, n=10, stage=None) -> list
  trend(pnr_run) -> dict
  compare(a, b, stage=None) -> dict
  classify(analysis, paths_by_group=None) -> list

READ-ONLY: reads reports, never writes into run / release dirs, never launches anything.
Fixes are routed to other skills (timing-eco, rtl-timing, mmmc-manager, floorplan) or to the
SDC / CTS owners through each finding's route_to.
"""
import argparse
import json
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ta_parse as P  # noqa: E402
from ta_parse import GROUPS, POST_CTS, PNR_STAGES, r3  # noqa: E402
from ta_rules import classify, mmmc_view  # noqa: E402,F401  (classify is part of the API)

__all__ = ['analyze', 'paths', 'trend', 'compare', 'classify']
CHECKS = ('setup', 'hold')
TOL = 0.005


# ── helpers ──────────────────────────────────────────────────────────────────
def _empty_drv():
    return {'max_tran': None, 'max_cap': None, 'max_fanout': None}


def _source(ctx):
    return {'kind': ctx['kind'], 'dir': ctx['dir'], 'design': ctx.get('design'), 'phase': ctx.get('phase'),
            'release_tag': ctx.get('release_tag'), 'stage': ctx.get('stage')}


def _chk_from_groups(groups, chk):
    """scenario-level wns / tns / nvp of one check from its (exclusive) path groups."""
    gs = (groups or {}).get(chk, {})
    ws = [v['wns'] for v in gs.values() if v.get('wns') is not None]
    if not ws:
        return {'wns': None, 'tns': None, 'nvp': None}
    return {'wns': r3(min(ws)), 'tns': r3(sum(v.get('tns') or 0.0 for v in gs.values())),
            'nvp': int(sum(v.get('nvp') or 0 for v in gs.values()))}


def _r3groups(groups):
    return {chk: {g: {'wns': r3(v.get('wns')), 'tns': r3(v.get('tns')),
                      'nvp': None if v.get('nvp') is None else int(v['nvp'])}
                  for g, v in gs.items()} for chk, gs in (groups or {}).items()}


def _group_order(g):
    return (GROUPS.index(g) if g in GROUPS else len(GROUPS), g)


def _worst_groups(scenarios):
    """{check: {G: {wns,tns,nvp,scenario}}}: each group's worst scenario (wns None = nothing in design)."""
    out = {}
    for s in scenarios:
        for chk, gs in (s.get('groups') or {}).items():
            for g, v in gs.items():
                cur = out.setdefault(chk, {}).get(g)
                if v.get('wns') is not None and (cur is None or cur['wns'] is None or v['wns'] < cur['wns']):
                    out[chk][g] = dict(v, scenario=s['name'])
                elif cur is None:
                    out[chk][g] = {'wns': None, 'tns': None, 'nvp': None, 'scenario': None}
    return {chk: dict(sorted(gs.items(), key=lambda kv: _group_order(kv[0]))) for chk, gs in sorted(out.items())}


def _scen_metrics_rows(raw_scen):
    """metrics '# scenario:' sections -> scenario rows (PNR run / release, STA release)."""
    rows = []
    for name in sorted(raw_scen):
        raw = raw_scen[name]
        groups, ungrouped = P.metrics_groups(raw)
        row = {'name': name, 'groups': _r3groups(groups)}
        for chk, cap in (('setup', 'Setup'), ('hold', 'Hold')):
            if P.num(raw.get(f'{cap} WNS')) is not None:
                row[chk] = {'wns': r3(P.num(raw[f'{cap} WNS'])), 'tns': r3(P.num(raw.get(f'{cap} TNS'))),
                            'nvp': P.inum(raw.get(f'{cap} NVP'))}
            else:
                row[chk] = _chk_from_groups(groups, chk)
        row['drv'] = {'max_tran': P.inum(raw.get('Tran violations')), 'max_cap': P.inum(raw.get('Cap violations')),
                      'max_fanout': P.inum(raw.get('Fanout violations'))}
        row['_ungrouped'] = ungrouped
        row['_unannotated'] = P.inum(raw.get('Unannotated nets'))
        rows.append(row)
    return rows


def _group_report(ctx, chk, g, scen):
    if ctx['kind'] in ('sta_run', 'sta_release'):
        d = ctx.get('scen_dirs', {}).get(scen)
        return os.path.join(d, f'timing_{chk}_{g}.rpt') if d else None
    if ctx.get('reports'):
        return os.path.join(ctx['reports'], f"{ctx['stage']}_{chk}_{g}_{scen}.rpt")
    return None


def _full_reports(ctx, chk, scen=None):
    """[(path, scenario or None)] of the stage / scenario full setup / hold reports."""
    if ctx['kind'] in ('sta_run', 'sta_release'):
        return [(os.path.join(d, f'{chk}.rpt'), s) for s, d in ctx.get('scen_dirs', {}).items()
                if scen is None or s == scen]
    if ctx.get('reports'):
        return [(os.path.join(ctx['reports'], f"{ctx['stage']}_{chk}.rpt"), None)]
    return []


def _scenario_names(ctx, an_scen=None):
    if an_scen is not None:
        return [s['name'] for s in an_scen]
    if ctx['kind'] in ('sta_run', 'sta_release') and ctx.get('scen_dirs'):
        return list(ctx['scen_dirs'])
    return [s['name'] for s in _load_scenarios(ctx)[0]]


# ── scenario loading ─────────────────────────────────────────────────────────
def _load_scenarios(ctx):
    """(scenarios, extras{drv, endpoints, ungrouped, unannotated, logs, design_metrics}) of a context."""
    warns = ctx['warnings']
    ex = {'drv': _empty_drv(), 'endpoints': {}, 'ungrouped': {}, 'unannotated': None, 'logs': [], 'design': {}}
    rows = []
    kind = ctx['kind']
    if kind == 'sta_run':
        for scen, d in ctx['scen_dirs'].items():
            q = P.read_qor(os.path.join(d, 'qor.tcl'))
            row = {'name': scen}
            if q:
                groups, ung = P.qor_groups(q)
                for chk in CHECKS:
                    row[chk] = {'wns': r3(P.num(q.get(f'wns_{chk}'))), 'tns': r3(P.num(q.get(f'tns_{chk}'))),
                                'nvp': P.inum(q.get(f'nvp_{chk}'))}
                    if row[chk]['wns'] is None:
                        row[chk] = _chk_from_groups(groups, chk)
                row['drv'] = {'max_tran': P.inum(q.get('max_tran_violations')),
                              'max_cap': P.inum(q.get('max_cap_violations')),
                              'max_fanout': P.inum(q.get('max_fanout_violations'))}
                row['groups'] = _r3groups(groups)
                for k, v in ung.items():
                    ex['ungrouped'][k] = max(ex['ungrouped'].get(k, 0), v)
                un = P.inum(q.get('parasitic_unannotated'))
                if un is not None:
                    ex['unannotated'] = max(ex['unannotated'] or 0, un)
            else:
                warns.append(f'{scen}: no qor.tcl — WNS from setup.rpt / hold.rpt, TNS / NVP / DRV unknown')
                row['groups'] = {}
                row['drv'] = _empty_drv()
                for chk in CHECKS:
                    ps = P.parse_paths(os.path.join(d, f'{chk}.rpt'), scen, chk)
                    row[chk] = {'wns': r3(min(p['slack'] for p in ps)) if ps else None, 'tns': None, 'nvp': None}
            tab = P.path_group_table(os.path.join(d, 'timing_path_groups.rpt'))
            for (_v, chk, g), n in tab.items():
                if n is not None:
                    ex['endpoints'].setdefault(chk, {})[g] = max(ex['endpoints'].get(chk, {}).get(g, 0), n)
            for w in P.scan_log(os.path.join(os.path.dirname(d), 'run', f'{scen}.log')):
                if w not in ex['logs']:
                    ex['logs'].append(w)
            rows.append(row)
    elif kind == 'sta_release':
        if not os.path.isfile(ctx['metrics_file']):
            warns.append('release has no metrics.rpt — scenario QoR from setup.rpt / hold.rpt only')
            for scen, d in ctx['scen_dirs'].items():
                row = {'name': scen, 'groups': {}, 'drv': _empty_drv()}
                for chk in CHECKS:
                    ps = P.parse_paths(os.path.join(d, f'{chk}.rpt'), scen, chk)
                    row[chk] = {'wns': r3(min(p['slack'] for p in ps)) if ps else None, 'tns': None, 'nvp': None}
                rows.append(row)
        else:
            mt = P.parse_metrics(ctx['metrics_file'])
            rows = _scen_metrics_rows(mt.get('', {}).get('scenarios', {}))
            ex['design'] = mt.get('', {}).get('design', {})
    else:   # pnr_run / pnr_release
        if kind == 'pnr_run':
            m = P.parse_metrics(ctx['metrics_file']).get('', {'design': {}, 'scenarios': {}})
        else:
            m = ctx['metrics'][ctx['stage']]
        rows = _scen_metrics_rows(m['scenarios'])
        for r in rows:
            r['drv'] = _empty_drv()      # PNR reports DRV per design, not per scenario
        ex['design'] = m['design']
        dz = m['design']
        ex['drv'] = {'max_tran': P.inum(dz.get('timing/Max slew violations')),
                     'max_cap': P.inum(dz.get('timing/Max cap violations')),
                     'max_fanout': P.inum(dz.get('timing/Max fanout violations'))}
        if ctx.get('reports'):
            tab = P.path_group_table(os.path.join(ctx['reports'], f"{ctx['stage']}_path_groups.rpt"))
            for (_v, chk, g), n in tab.items():
                if n is not None:
                    ex['endpoints'].setdefault(chk, {})[g] = max(ex['endpoints'].get(chk, {}).get(g, 0), n)
        else:
            warns.append('release carries no per-stage reports dir — paths / clock skew unavailable')
    for r in rows:
        for k, v in (r.pop('_ungrouped', None) or {}).items():
            ex['ungrouped'][k] = max(ex['ungrouped'].get(k, 0), v)
        un = r.pop('_unannotated', None)
        if un is not None:
            ex['unannotated'] = max(ex['unannotated'] or 0, un)
    if kind in ('sta_run', 'sta_release'):
        for k in ex['drv']:
            vals = [r['drv'][k] for r in rows if r['drv'].get(k) is not None]
            ex['drv'][k] = max(vals) if vals else None
    if not rows:
        warns.append('no scenario QoR found')
    return rows, ex


# ── analyze ──────────────────────────────────────────────────────────────────
def _sample_paths(ctx, groups, per_group=3):
    """{check: {G: [paths]}} — the worst paths of every group with data, from its worst scenario."""
    out = {}
    for chk, gs in groups.items():
        for g, v in gs.items():
            if v.get('wns') is None or not v.get('scenario'):
                continue
            rpt = _group_report(ctx, chk, g, v['scenario'])
            ps = P.parse_paths(rpt, v['scenario'], chk, per_group) if rpt and os.path.isfile(rpt) else []
            if not ps and v['wns'] < 0:   # no per-group report: the full report, filtered
                for path, sc in _full_reports(ctx, chk, v['scenario']):
                    ps += [p for p in P.parse_paths(path, sc, chk)
                           if p.get('group') == g and (sc or p.get('scenario')) == v['scenario']]
                ps = sorted(ps, key=lambda p: p['slack'])[:per_group]
            if ps:
                out.setdefault(chk, {})[g] = ps
    return out


def _clocks(ctx, samples, design_metrics):
    warns = ctx['warnings']
    sdc = P.sdc_clocks(ctx.get('sdc'))
    if not sdc:
        warns.append(f"no SDC clocks ({ctx.get('sdc') or 'no SDC path in the inputs'}) — periods unknown")
    clocks = {c: {'period': r3(v.get('period')), 'skew': None, 'latency_max': None,
                  'uncertainty': r3(v.get('uncertainty'))} for c, v in sdc.items()}
    skew_rpt = P.clock_skew_rpt(os.path.join(ctx['reports'], 'clock_skew.rpt')) if ctx.get('reports') else {}
    ins = P.num(design_metrics.get('clock/Clock insertion delay ps'))
    for c, v in skew_rpt.items():
        e = clocks.setdefault(c, {'period': None, 'skew': None, 'latency_max': None, 'uncertainty': None})
        src, tgt = v.get('source_latency'), v.get('target_latency')
        if src is not None and tgt is not None:
            e['skew'] = r3(src + tgt)              # target is printed negative
            e['latency_max'] = r3(max(src, -tgt, (ins or 0) / 1000.0))
        if e['uncertainty'] is None and v.get('clock_uncertainty') is not None:
            e['uncertainty'] = r3(v['clock_uncertainty'])
    # from the sampled paths: register-to-register latencies per capture clock
    ideal = None
    for chk, gs in samples.items():
        for g, ps in gs.items():
            for p in ps:
                c = p.get('capture_clock') or p.get('launch_clock')
                if not c:
                    continue
                ideal = (ideal or False) or p.get('ideal_clock', False)
                e = clocks.setdefault(c, {'period': None, 'skew': None, 'latency_max': None, 'uncertainty': None})
                if c in skew_rpt:
                    continue
                lats = [x for x in (p.get('launch_latency'), p.get('capture_latency')) if x is not None]
                if lats:
                    e['latency_max'] = r3(max([e['latency_max'] or 0.0] + lats))
                if g in ('R2R', 'CG', 'MEM_IN', 'MEM_OUT') and p.get('clock_skew') is not None and \
                        p.get('launch_latency') is not None and not p['endpoint'].startswith('_out'):
                    if g == 'MEM_OUT' and '[' in p['endpoint']:
                        continue          # macro -> output port: capture latency is not a clock pin
                    e['skew'] = r3(max(e['skew'] or 0.0, abs(p['clock_skew'])))
    for c, e in clocks.items():   # no SDC: the period from the clock edges of a setup path
        if e['period'] is None:
            per = sorted({p['edge_period'] for ps in samples.get('setup', {}).values() for p in ps
                          if p.get('capture_clock') == c and p.get('edge_period')})
            if per:
                e['period'] = per[0]
                warns.append(f'{c}: period {per[0]} ns inferred from the path clock edges (no SDC)')
    if not skew_rpt and samples and not any(clocks[c]['skew'] is not None for c in clocks):
        warns.append('clock skew unknown (no clock_skew.rpt and no register-to-register sample path)')
    return clocks, bool(ideal)


def _constraints(ctx, ex, samples, ideal):
    warns = ctx['warnings']
    cons = {'unconstrained_endpoints': None, 'check_timing': [], 'warnings': warns}
    ct = P.kv_report(os.path.join(ctx['reports'], 'check_timing.rpt')) if ctx.get('reports') else {}
    for k, v in ct.items():
        n = P.inum(v)
        if 'unconstrained' in k.lower():
            cons['unconstrained_endpoints'] = n
            continue
        if n:
            problem = any(w in k.lower() for w in ('violation', 'unclocked', 'no clock', 'loop', 'unconstrained'))
            cons['check_timing'].append({'check': k, 'count': n, 'problem': problem})
    for chk, n in sorted(ex['ungrouped'].items()):
        if n:
            cons['check_timing'].append({'check': f'Ungrouped endpoints ({chk})', 'count': n, 'problem': True})
    if not ct:
        warns.append('no check_timing report' + (' (STA runs do not write one)' if ctx['kind'].startswith('sta') else ''))
    if cons['unconstrained_endpoints'] is None:
        warns.append('unconstrained endpoints not reported by this flow')
    if ex['unannotated'] is not None:
        cons['unannotated_nets'] = ex['unannotated']
    stage = ctx.get('stage')
    cons['ideal_clocks'] = bool(ideal)
    if ideal:
        post = (ctx['kind'].startswith('pnr') and stage in POST_CTS) or \
               (ctx['kind'].startswith('sta') and ex['unannotated'] == 0)
        if post:
            cons['ideal_post_cts'] = (f"{ctx['kind']} {stage or ''}: path reports show 'clock network delay "
                                      "(ideal)' — clock skew / insertion delay not in the slacks").replace('  ', ' ')
        else:
            warns.append('paths are timed with ideal clocks (pre-CTS / pre-layout timing)')
    for w in ex['logs']:
        if w not in warns:
            warns.append(w)
    return cons


def _analyze_ctx(ctx, with_trend=True):
    scenarios, ex = _load_scenarios(ctx)
    groups = _worst_groups(scenarios)
    worst = {}
    for chk in CHECKS:
        best = {'wns': None, 'scenario': None}
        for s in scenarios:
            w = s.get(chk, {}).get('wns')
            if w is not None and (best['wns'] is None or w < best['wns']):
                best = {'wns': w, 'scenario': s['name']}
        worst[chk] = best
    samples = _sample_paths(ctx, groups) if scenarios else {}
    clocks, ideal = _clocks(ctx, samples, ex['design'])
    cons = _constraints(ctx, ex, samples, ideal)
    an = {'source': _source(ctx),
          'scenarios': [{'name': s['name'], 'setup': s['setup'], 'hold': s['hold'], 'drv': s['drv'],
                         'groups': s.get('groups', {})} for s in scenarios],
          'groups': groups, 'worst': worst, 'clocks': clocks, 'constraints': cons,
          'drv': ex['drv'], 'group_endpoints': ex['endpoints']}
    head = None
    for p in samples.get('setup', {}).values():
        if p and (head is None or p[0]['slack'] < head['slack']):
            head = p[0]
    an['main_clock'] = head.get('capture_clock') if head else None
    if ctx.get('reports'):
        reports_drv = os.path.join(ctx['reports'], f"{ctx['stage']}_drv.rpt")
    else:   # the scenario with the most max-transition violations (else the worst setup one)
        sd = ctx.get('scen_dirs', {})
        pick = max(scenarios, key=lambda s: s['drv'].get('max_tran') or -1)['name'] if scenarios else None
        if pick is None or (scenarios and all(s['drv'].get('max_tran') is None for s in scenarios)):
            pick = worst['setup']['scenario']
        reports_drv = os.path.join(sd[pick], 'drv.rpt') if pick in sd else None
    an['drv_worst'] = P.drv_head(reports_drv)
    an['group_paths'] = {chk: {g: [{k: v for k, v in p.items() if k != 'stages'} for p in ps]
                               for g, ps in gs.items() if groups[chk][g]['wns'] is not None and groups[chk][g]['wns'] < 0}
                         for chk, gs in samples.items()}
    an['mmmc'] = mmmc_view(an)
    if with_trend and ctx['kind'] in ('pnr_run', 'pnr_release'):
        try:
            tr = trend(ctx['dir'])
            upto = PNR_STAGES.index(ctx['stage']) if ctx['stage'] in PNR_STAGES else len(PNR_STAGES)
            an['trend'] = {'stages': [s['stage'] for s in tr['stages']],
                           'regressions': [r for r in tr['regressions'] if PNR_STAGES.index(r['to']) <= upto]}
        except ValueError as e:
            ctx['warnings'].append(f'trend: {e}')
    an['findings'] = classify(an, samples)
    return an


def analyze(target, stage=None):
    """Timing analysis of an STA / PNR run or release (see the module doc for the shape)."""
    return _analyze_ctx(P.locate(target, stage))


# ── paths ────────────────────────────────────────────────────────────────────
def paths(target, check='setup', group=None, scenario=None, n=10, stage=None):
    """The n worst paths (n <= 0: all reported) of a check, optionally of one group / scenario."""
    if check not in CHECKS:
        raise ValueError(f"timing-analysis: check must be setup or hold, not {check}")
    ctx = P.locate(target, stage)
    return _paths_ctx(ctx, check, group, scenario, n)


def _paths_ctx(ctx, check, group=None, scenario=None, n=10):
    scens = [scenario] if scenario else _scenario_names(ctx)
    groups = [group] if group else list(GROUPS)
    out, seen = [], set()
    for sc in scens:
        for g in groups:
            rpt = _group_report(ctx, check, g, sc)
            if rpt and os.path.isfile(rpt):
                for p in P.parse_paths(rpt, sc, check):
                    k = (p['scenario'], p['startpoint'], p['endpoint'])
                    if k not in seen:
                        seen.add(k)
                        out.append(p)
    if not out:     # no per-group reports (older runs): the full reports
        for path, sc in _full_reports(ctx, check):
            for p in P.parse_paths(path, sc, check):
                if (group and p.get('group') != group) or (scenario and p.get('scenario') != scenario):
                    continue
                k = (p['scenario'], p['startpoint'], p['endpoint'])
                if k not in seen:
                    seen.add(k)
                    out.append(p)
    out.sort(key=lambda p: p['slack'])
    return out[:n] if n and n > 0 else out


# ── trend ────────────────────────────────────────────────────────────────────
def trend(pnr_run):
    """Per PNR stage (place -> signoff): worst setup / hold per group, DRV, skew; deltas; regressions."""
    ctx = P.locate(pnr_run)
    if ctx['kind'] not in ('pnr_run', 'pnr_release'):
        raise ValueError(f'timing-analysis: trend needs a PNR run or release, not a {ctx["kind"]}')
    stages = []
    for st in PNR_STAGES:
        if st not in ctx['nodes']:
            continue
        if ctx['kind'] == 'pnr_run':
            node = ctx['nodes'][st]
            m = P.parse_metrics(os.path.join(ctx['dir'], 'work', 'PNR', node, 'reports', 'checklist_metrics.rpt'))
            m = m.get('', {'design': {}, 'scenarios': {}})
        else:
            node, m = None, ctx['metrics'][st]
        rows = _scen_metrics_rows(m['scenarios'])
        dz = m['design']
        e = {'stage': st, 'node': node, 'groups': _worst_groups(rows),
             'drv': {'max_tran': P.inum(dz.get('timing/Max slew violations')),
                     'max_cap': P.inum(dz.get('timing/Max cap violations')),
                     'max_fanout': P.inum(dz.get('timing/Max fanout violations'))},
             'skew': r3(P.num(dz.get('clock/Clock skew ps')) / 1000.0) if P.num(dz.get('clock/Clock skew ps')) is not None else None}
        for chk, cap in (('setup', 'Setup'), ('hold', 'Hold')):
            if P.num(dz.get(f'timing/{cap} WNS')) is not None:
                e[chk] = {'wns': r3(P.num(dz[f'timing/{cap} WNS'])), 'tns': r3(P.num(dz.get(f'timing/{cap} TNS'))),
                          'nvp': P.inum(dz.get(f'timing/{cap} NVP'))}
            else:
                ws = [r[chk] for r in rows if r[chk]['wns'] is not None]
                e[chk] = min(ws, key=lambda x: x['wns']) if ws else {'wns': None, 'tns': None, 'nvp': None}
        stages.append(e)
    deltas, regs = [], []

    def d(a, b):
        return None if a is None or b is None else r3(b - a)
    for a, b in zip(stages, stages[1:]):
        dl = {'from': a['stage'], 'to': b['stage'],
              'setup_wns': d(a['setup']['wns'], b['setup']['wns']), 'hold_wns': d(a['hold']['wns'], b['hold']['wns']),
              'setup_nvp': d(a['setup']['nvp'], b['setup']['nvp']), 'hold_nvp': d(a['hold']['nvp'], b['hold']['nvp']),
              'drv': {k: (None if a['drv'][k] is None or b['drv'][k] is None else b['drv'][k] - a['drv'][k])
                      for k in a['drv']},
              'groups': {}}
        for chk in CHECKS:
            for g, vb in b['groups'].get(chk, {}).items():
                va = a['groups'].get(chk, {}).get(g)
                if not va or va['wns'] is None or vb['wns'] is None:
                    continue
                dw = d(va['wns'], vb['wns'])
                dn = None if va['nvp'] is None or vb['nvp'] is None else vb['nvp'] - va['nvp']
                dl['groups'].setdefault(chk, {})[g] = {'wns': dw, 'nvp': dn}
                if (dw is not None and dw < -REGRESS) or (dn is not None and dn > 0):
                    regs.append({'from': a['stage'], 'to': b['stage'], 'check': chk, 'group': g,
                                 'wns_from': va['wns'], 'wns_to': vb['wns'], 'delta': dw,
                                 'nvp_from': va['nvp'], 'nvp_to': vb['nvp']})
        deltas.append(dl)
    if not stages:
        raise ValueError('timing-analysis: no PNR stage with metrics')
    return {'source': _source(ctx), 'stages': stages, 'deltas': deltas, 'regressions': regs}


REGRESS = 0.05


# ── compare ──────────────────────────────────────────────────────────────────
def _status(before, after, nb=None, na=None):
    if before is None and after is None:
        return 'unchanged'
    if before is None or after is None:
        return 'n/a'          # the group / scenario has data on one side only: not comparable
    dlt = after - before
    if dlt > TOL:
        return 'improved'
    if dlt < -TOL:
        return 'regressed'
    if nb is not None and na is not None and na != nb:
        return 'improved' if na < nb else 'regressed'
    return 'unchanged'


def _viol_endpoints(ctx, chk):
    out = {}
    for p in _paths_ctx(ctx, chk, n=0):
        if p['slack'] < 0 and (p['endpoint'] not in out or p['slack'] < out[p['endpoint']]['slack']):
            out[p['endpoint']] = {'endpoint': p['endpoint'], 'slack': p['slack'], 'scenario': p['scenario'],
                                  'group': p['group']}
    return out


def compare(a, b, stage=None):
    """Before (a) -> after (b): per scenario x group, worst, groups, new / fixed violating endpoints."""
    ca, cb = P.locate(a, stage), P.locate(b, stage)
    A, B = _analyze_ctx(ca, with_trend=False), _analyze_ctx(cb, with_trend=False)
    out = {'a': A['source'], 'b': B['source'], 'worst': {}, 'groups': {}, 'scenarios': [],
           'only_in_a': [], 'only_in_b': [], 'endpoints': {}, 'summary': {}, 'notes': []}
    for chk in CHECKS:
        wa, wb = A['worst'][chk]['wns'], B['worst'][chk]['wns']
        out['worst'][chk] = {'before': wa, 'after': wb, 'delta': None if wa is None or wb is None else r3(wb - wa),
                             'status': _status(wa, wb)}
        for g in sorted(set(A['groups'].get(chk, {})) | set(B['groups'].get(chk, {})), key=_group_order):
            ga, gb = A['groups'].get(chk, {}).get(g) or {}, B['groups'].get(chk, {}).get(g) or {}
            out['groups'].setdefault(chk, {})[g] = {
                'before': ga.get('wns'), 'after': gb.get('wns'),
                'delta': None if ga.get('wns') is None or gb.get('wns') is None else r3(gb['wns'] - ga['wns']),
                'nvp_before': ga.get('nvp'), 'nvp_after': gb.get('nvp'),
                'status': _status(ga.get('wns'), gb.get('wns'), ga.get('nvp'), gb.get('nvp'))}
    sa = {s['name']: s for s in A['scenarios']}
    sb = {s['name']: s for s in B['scenarios']}
    out['only_in_a'] = sorted(set(sa) - set(sb))
    out['only_in_b'] = sorted(set(sb) - set(sa))
    cnt = {'improved': 0, 'regressed': 0, 'unchanged': 0, 'n/a': 0}
    for name in sorted(set(sa) & set(sb)):
        for chk in CHECKS:
            gsa = sa[name].get('groups', {}).get(chk, {})
            gsb = sb[name].get('groups', {}).get(chk, {})
            keys = sorted(set(gsa) | set(gsb), key=_group_order) or ['ALL']
            for g in keys:
                va = gsa.get(g) if g != 'ALL' else sa[name][chk]
                vb = gsb.get(g) if g != 'ALL' else sb[name][chk]
                va, vb = va or {'wns': None, 'tns': None, 'nvp': None}, vb or {'wns': None, 'tns': None, 'nvp': None}
                stt = _status(va['wns'], vb['wns'], va.get('nvp'), vb.get('nvp'))
                cnt[stt] += 1
                out['scenarios'].append({'scenario': name, 'check': chk, 'group': g,
                                         'before': {k: va.get(k) for k in ('wns', 'tns', 'nvp')},
                                         'after': {k: vb.get(k) for k in ('wns', 'tns', 'nvp')},
                                         'delta_wns': None if va['wns'] is None or vb['wns'] is None
                                         else r3(vb['wns'] - va['wns']), 'status': stt})
    out['summary'] = cnt
    for chk in CHECKS:
        ea, eb = _viol_endpoints(ca, chk), _viol_endpoints(cb, chk)
        out['endpoints'][chk] = {'new': sorted((eb[e] for e in set(eb) - set(ea)), key=lambda x: x['slack']),
                                 'fixed': sorted((ea[e] for e in set(ea) - set(eb)), key=lambda x: x['slack']),
                                 'still': len(set(ea) & set(eb))}
    out['notes'].append('violating endpoints come from the path reports (worst paths per group / scenario), '
                        'not an exhaustive endpoint list; NVP deltas are exhaustive')
    return out


# ── CLI ──────────────────────────────────────────────────────────────────────
def _f(v, w=8):
    return '-'.rjust(w) if v is None else f'{v:{w}.3f}'


def _i(v, w=6):
    return '-'.rjust(w) if v is None else str(v).rjust(w)


def print_analysis(an):
    s = an['source']
    print(f"== {s['kind']} {s.get('design') or '-'} {s.get('phase') or ''} tag={s.get('release_tag') or '-'} "
          f"stage={s.get('stage') or '-'}\n   {s['dir']}")
    print(f"{'scenario':34} {'sWNS':>8} {'sTNS':>10} {'sNVP':>6} {'hWNS':>8} {'hTNS':>8} {'hNVP':>6} {'tran':>6} {'cap':>5}")
    for r in an['scenarios']:
        print(f"{r['name']:34} {_f(r['setup']['wns'])} {_f(r['setup']['tns'], 10)} {_i(r['setup']['nvp'])} "
              f"{_f(r['hold']['wns'])} {_f(r['hold']['tns'])} {_i(r['hold']['nvp'])} "
              f"{_i(r['drv']['max_tran'])} {_i(r['drv']['max_cap'], 5)}")
    for chk in CHECKS:
        gs = an['groups'].get(chk, {})
        if gs:
            cells = []
            for g, v in gs.items():
                w = 'n/a' if v['wns'] is None else f"{v['wns']:.3f}"
                cells.append(f'{g} {w}' + (f"({v['nvp']})" if v.get('nvp') else ''))
            print(f'  {chk:5} groups: ' + '  '.join(cells))
    d = an.get('drv') or {}
    print(f"  DRV: tran {d.get('max_tran')}  cap {d.get('max_cap')}  fanout {d.get('max_fanout')}")
    for c, v in an['clocks'].items():
        print(f"  clock {c}: period {v['period']}  skew {v['skew']}  latency_max {v['latency_max']}  "
              f"uncertainty {v['uncertainty']}")
    c = an['constraints']
    if c['check_timing']:
        print('  check_timing: ' + ', '.join(f"{x['check']}={x['count']}" for x in c['check_timing']))
    for w in c['warnings'][:8]:
        print(f'  note: {w}')
    print('findings:')
    for f in an['findings']:
        print(f"  [{f['severity']:7}] {f['title']}  -> {f['route_to']}")
        for e in f['evidence'][:3]:
            print(f'            {e}')
        print(f"            action: {f['action']}")


def print_paths(ps):
    print(f"{'slack':>8} {'scenario':30} {'group':8} {'lvl':>4} {'data':>7} {'skew':>7} {'dom':6} startpoint -> endpoint")
    for p in ps:
        print(f"{_f(p['slack'])} {str(p['scenario']):30} {str(p['group']):8} {p['levels']:4d} {_f(p['data_delay'], 7)} "
              f"{_f(p['clock_skew'], 7)} {p['dominant']:6} {p['startpoint']} -> {p['endpoint']}")


def print_trend(tr):
    print(f"== trend {tr['source']['design'] or '-'}  {tr['source']['dir']}")
    gs = sorted({g for s in tr['stages'] for g in s['groups'].get('setup', {})}, key=_group_order)
    print(f"{'stage':8} {'sWNS':>8} {'sNVP':>6} {'hWNS':>8} {'hNVP':>6} {'tran':>6} {'cap':>5} {'skew':>6}  " +
          ' '.join(f'{g:>8}' for g in gs))
    for s in tr['stages']:
        print(f"{s['stage']:8} {_f(s['setup']['wns'])} {_i(s['setup']['nvp'])} {_f(s['hold']['wns'])} "
              f"{_i(s['hold']['nvp'])} {_i(s['drv']['max_tran'])} {_i(s['drv']['max_cap'], 5)} {_f(s['skew'], 6)}  " +
              ' '.join(_f(s['groups'].get('setup', {}).get(g, {}).get('wns')) for g in gs))
    for r in tr['regressions']:
        print(f"  REGRESSION {r['from']}->{r['to']} {r['check']} {r['group']}: {_f(r['wns_from'], 0)} -> "
              f"{_f(r['wns_to'], 0)}  NVP {r['nvp_from']} -> {r['nvp_to']}")


def print_compare(c):
    print(f"== compare\n   a: {c['a']['dir']} ({c['a']['stage']})\n   b: {c['b']['dir']} ({c['b']['stage']})")
    for chk in CHECKS:
        w = c['worst'][chk]
        print(f"  worst {chk}: {_f(w['before'], 0)} -> {_f(w['after'], 0)}  {w['status']}")
        for g, v in c['groups'].get(chk, {}).items():
            if v['before'] is None and v['after'] is None:
                continue
            print(f"    {g:8} {_f(v['before'])} -> {_f(v['after'])}  NVP {v['nvp_before']} -> {v['nvp_after']}  {v['status']}")
        e = c['endpoints'][chk]
        print(f"    endpoints: {len(e['new'])} new, {len(e['fixed'])} fixed, {e['still']} still violating")
    print(f"  per scenario x group: {c['summary']}")
    if c['only_in_a'] or c['only_in_b']:
        print(f"  only in a: {c['only_in_a']}  only in b: {c['only_in_b']}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    a = sub.add_parser('analyze')
    a.add_argument('target')
    a.add_argument('--stage')
    p = sub.add_parser('paths')
    p.add_argument('target')
    p.add_argument('--check', default='setup', choices=CHECKS)
    p.add_argument('--group')
    p.add_argument('--scenario')
    p.add_argument('-n', type=int, default=10)
    p.add_argument('--stage')
    t = sub.add_parser('trend')
    t.add_argument('target')
    c = sub.add_parser('compare')
    c.add_argument('a')
    c.add_argument('b')
    c.add_argument('--stage')
    for x in (a, p, t, c):
        x.add_argument('--json', action='store_true', help='print JSON instead of the summary')
    o = ap.parse_args(argv)
    try:
        if o.cmd == 'analyze':
            res, pr = analyze(o.target, o.stage), print_analysis
        elif o.cmd == 'paths':
            res, pr = paths(o.target, o.check, o.group, o.scenario, o.n, o.stage), print_paths
        elif o.cmd == 'trend':
            res, pr = trend(o.target), print_trend
        else:
            res, pr = compare(o.a, o.b, o.stage), print_compare
    except ValueError as e:
        sys.exit(str(e))
    if o.json:
        print(json.dumps(res, indent=1))
    else:
        pr(res)


if __name__ == '__main__':
    main()
