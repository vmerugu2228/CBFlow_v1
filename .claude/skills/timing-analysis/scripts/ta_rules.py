"""Findings of the timing-analysis skill: classify(analysis, paths_by_group) -> [finding].

Each finding: {id, severity: blocker|major|minor|info, title, evidence, cause,
route_to: timing-eco|rtl-timing|mmmc-manager|floorplan|sdc|cts|none, action}.
Pure function of the analysis dict (and the optional sample paths per group);
reads nothing from disk except through mmmc_qor.analyze (in memory).
"""
import collections
import re

from ta_parse import GROUPS, IO_GROUPS, POST_CTS, r3

SEV_ORDER = {'blocker': 0, 'major': 1, 'minor': 2, 'info': 3}
SYSTEMIC_NVP = 100            # "hundreds of endpoints"
SYSTEMIC_PERIOD_FRAC = 0.20   # WNS beyond 20 % of the period
SKEW_PERIOD_FRAC = 0.10       # skew beyond 10 % of the period
DRV_MAJOR = 100               # DRV counts above this: PNR repair_design, not an ECO
REGRESS_NS = 0.05
FAST_RE = re.compile(r'(^|_)(ff|fast|fs|sf|ff\d*)(_|$)|_ff_|fast', re.I)
SLOW_RE = re.compile(r'(^|_)(ss|slow)(_|$)|_ss_|slow', re.I)
STAGE_ROUTE = {'place': 'floorplan', 'cts': 'cts', 'cts_opt': 'cts', 'route': 'timing-eco',
               'pro': 'timing-eco', 'signoff': 'timing-eco'}


def _f(fid, sev, title, evidence, cause, route, action):
    return {'id': fid, 'severity': sev, 'title': title, 'evidence': evidence, 'cause': cause,
            'route_to': route, 'action': action}


def _fmt(v):
    return '-' if v is None else f'{v:.3f}'


def _period(an):
    """Period of the clock the worst setup path is captured by, else the fastest SDC clock."""
    clocks = an.get('clocks') or {}
    pers = {c: v.get('period') for c, v in clocks.items() if v.get('period')}
    if not pers:
        return None, None
    main = an.get('main_clock')
    if main in pers:
        return main, pers[main]
    c = min(pers, key=pers.get)
    return c, pers[c]


def _norm_paths(paths_by_group):
    """{check: {group: [paths]}} from either {check: {G: [...]}} or {G: [...]} (paths carry 'check')."""
    out = collections.defaultdict(lambda: collections.defaultdict(list))
    if not paths_by_group:
        return out
    if set(paths_by_group) <= {'setup', 'hold'}:
        for chk, gs in paths_by_group.items():
            for g, ps in (gs or {}).items():
                out[chk][g].extend(ps or [])
    else:
        for g, ps in paths_by_group.items():
            for p in ps or []:
                out[p.get('check') or 'setup'][g].append(p)
    return out


def _dominant_of(ps):
    c = collections.Counter(p.get('dominant') for p in ps if p.get('dominant'))
    return c.most_common(1)[0][0] if c else None


def _gwns(an, chk, g):
    v = (an.get('groups') or {}).get(chk, {}).get(g)
    return None if not v else v.get('wns')


def _path_line(p):
    return (f"{p.get('startpoint')} -> {p.get('endpoint')} slack {_fmt(p.get('slack'))} "
            f"({p.get('scenario')}, data {_fmt(p.get('data_delay'))} ns, {p.get('levels')} levels, "
            f"{p.get('dominant')}-dominated)")


def classify(analysis, paths_by_group=None):
    """Findings for an analysis (see module doc), most severe first."""
    an = analysis or {}
    if paths_by_group is None:
        paths_by_group = an.get('group_paths')
    pbg = _norm_paths(paths_by_group)
    out = []
    scen = an.get('scenarios') or []
    worst = an.get('worst') or {}
    ws = (worst.get('setup') or {}).get('wns')
    wh = (worst.get('hold') or {}).get('wns')
    stage = (an.get('source') or {}).get('stage')
    kind = (an.get('source') or {}).get('kind') or ''
    clk, period = _period(an)
    cons_ideal = bool((an.get('constraints') or {}).get('ideal_clocks'))
    nvp_s = max([s['setup']['nvp'] for s in scen if s.get('setup', {}).get('nvp') is not None] or [0])
    ends = an.get('group_endpoints', {}).get('setup', {})
    tot_ends = sum(v for v in ends.values() if v) or None

    # 1. systemic vs local setup ---------------------------------------------------------------
    systemic = False
    if ws is not None and ws < 0:
        frac = (-ws / period) if period else None
        systemic = nvp_s >= SYSTEMIC_NVP or (frac is not None and frac > SYSTEMIC_PERIOD_FRAC)
        if systemic:
            fails = [g for g in GROUPS if (_gwns(an, 'setup', g) or 0) < 0]
            ev = [f"worst setup WNS {_fmt(ws)} ns ({(worst['setup'] or {}).get('scenario')})"
                  + (f" = {100 * frac:.0f} % of the {period:g} ns {clk} period" if frac is not None else ''),
                  f"{nvp_s} violating endpoints" + (f" of {tot_ends} timed" if tot_ends else ''),
                  'failing groups: ' + ', '.join(f"{g} {_fmt(_gwns(an, 'setup', g))}" for g in fails)]
            doms = collections.Counter(p.get('dominant') for g in fails for p in pbg['setup'].get(g, []))
            if doms:
                ev.append('worst paths: ' + ', '.join(f'{k} x{v}' for k, v in doms.most_common()))
                for g in fails[:2]:
                    if pbg['setup'].get(g):
                        ev.append(f'{g}: ' + _path_line(pbg['setup'][g][0]))
            out.append(_f('TA-SETUP-SYSTEMIC', 'blocker', 'Systemic setup failure — beyond what an ECO can close',
                          ev, 'logic depth / structure of the RTL (or an over-tight clock) — the violation is '
                          'spread over many endpoints or is a large fraction of the period',
                          'rtl-timing', 'find the RTL chains (start module -> end module families) and fix '
                          'them in the RTL (pipeline, restructure, retime) or revisit the clock target; '
                          'PNR / ECO repair will not close this'))
    # 2. per-group setup ------------------------------------------------------------------------
    r2r = _gwns(an, 'setup', 'R2R')
    for g in GROUPS:
        gv = (an.get('groups') or {}).get('setup', {}).get(g)
        if not gv or gv.get('wns') is None or gv['wns'] >= 0:
            continue
        ps = pbg['setup'].get(g, [])
        dom = _dominant_of(ps)
        ev = [f"{g} setup WNS {_fmt(gv['wns'])} TNS {_fmt(gv.get('tns'))} NVP {gv.get('nvp')} ({gv.get('scenario')})"]
        if ps:
            ev.append(_path_line(ps[0]))
        if dom == 'clock' and not systemic:
            out.append(_f(f'TA-SETUP-{g}-CLOCK', 'major', f'{g} setup limited by clock skew / latency', ev,
                          'adverse clock skew (late launch / early capture) eats the budget', 'cts',
                          'balance the launch / capture clock latencies (CTS skew groups, useful skew) '
                          'before touching the data path'))
            continue
        if g == 'CG':
            if r2r is None or r2r >= 0:
                out.append(_f('TA-SETUP-CG', 'major', 'Clock-gating enable paths fail while R2R is clean',
                              ev + [f'R2R setup WNS {_fmt(r2r)}'],
                              'ICG cells sit at the clock root (early clock at the ICG, long enable route) '
                              'or one ICG drives a large, distant fanout', 'cts',
                              'place ICGs near the gated flops / clone ICGs, budget the ICG clock latency in '
                              'CTS; a non-systemic remainder goes to timing-eco'))
            elif not systemic:
                out.append(_f('TA-SETUP-CG', 'major', 'Clock-gating enable paths fail (with R2R)', ev,
                              'the enable logic shares the failing register-to-register logic',
                              'timing-eco', 'fix with R2R; then re-check whether CG still fails alone'))
            continue
        if g in ('MEM_IN', 'MEM_OUT'):
            if dom == 'macro':
                out.append(_f(f'TA-SETUP-{g}-MACRO', 'major', f'{g} dominated by the macro arc', ev,
                              'SRAM access / setup time takes most of the cycle (e.g. a falling-edge macro '
                              'clock halves the budget)', 'rtl-timing',
                              'register the macro output / input in the RTL (or a full-cycle macro clock); '
                              'the cell path is already short'))
            elif dom == 'wire':
                out.append(_f(f'TA-SETUP-{g}-ROUTE', 'major', f'{g} dominated by long routes to the macro', ev,
                              'the macro pins are far from the logic they talk to (repeater chains)', 'floorplan',
                              'move the macro / its pins toward the logic (pins facing the core), or move the '
                              'IO / register end next to the macro'))
            elif not systemic:
                out.append(_f(f'TA-SETUP-{g}', 'major', f'{g} setup violation', ev,
                              'logic between the macro and its registers / ports', 'timing-eco',
                              'resize / buffer the path with a timing ECO'))
            continue
        if g in IO_GROUPS:
            out.append(_f(f'TA-SETUP-{g}-IO', 'major', f'{g} (IO) setup violation — check the IO budget', ev,
                          'set_input_delay / set_output_delay leave too little of the period for the internal '
                          'path (or the clock insertion delay is not budgeted)', 'sdc',
                          'review the IO delays against the interface spec and the clock latency; then fix the '
                          'internal logic with timing-eco if the budget is right'))
            continue
        if g == 'R2R' and not systemic:
            sev = 'major'
            out.append(_f('TA-SETUP-R2R-LOCAL', sev, 'Local R2R setup violations — ECO territory', ev +
                          ([f'{nvp_s} violating endpoints'] if nvp_s else []),
                          'a few long register-to-register paths' + (f' ({dom}-dominated)' if dom else ''),
                          'timing-eco', 'resize / buffer / restructure the listed paths with a timing ECO '
                          'and re-sign-off STA'))
    # 3. hold -------------------------------------------------------------------------------------
    if wh is not None and wh < 0:
        bad = [s for s in scen if (s.get('hold', {}).get('wns') is not None and s['hold']['wns'] < 0)]
        names = [s['name'] for s in bad]
        fast_only = names and all(FAST_RE.search(n) and not SLOW_RE.search(n) for n in names)
        hg = [f"{g} {_fmt(v['wns'])} (NVP {v.get('nvp')})" for g, v in (an.get('groups') or {}).get('hold', {}).items()
              if v.get('wns') is not None and v['wns'] < 0]
        ev = [f"worst hold WNS {_fmt(wh)} ns ({worst['hold'].get('scenario')})",
              'failing scenarios: ' + ', '.join(f"{s['name']} {_fmt(s['hold']['wns'])}" for s in bad)]
        if hg:
            ev.append('groups: ' + ', '.join(hg))
        if stage == 'place' or (cons_ideal and stage not in POST_CTS):
            out.append(_f('TA-HOLD-PRECTS', 'info', 'Hold violations before CTS (ideal clocks)', ev,
                          'hold is not meaningful before the clock tree is built', 'none',
                          're-check after cts_opt'))
        elif fast_only:
            out.append(_f('TA-HOLD-FAST', 'major',
                          'Hold violations only at fast corners', ev,
                          'short paths at fast PVT (min delay) — normal hold fixing territory', 'timing-eco',
                          'insert hold buffers / delay cells on the listed endpoints in a timing ECO, '
                          'checking the setup margin of the slow corners'))
        else:
            dom = _dominant_of([p for ps in pbg['hold'].values() for p in ps])
            route = 'cts' if dom == 'clock' else 'timing-eco'
            out.append(_f('TA-HOLD', 'major', 'Hold violations at slow / typical corners too', ev,
                          'hold failing beyond the fast corners points at clock skew (late capture clock) '
                          'rather than short data paths', route,
                          'check the capture clock latency on the failing endpoints; balance in CTS, else '
                          'hold-fix in an ECO'))
    # 4. clock skew -------------------------------------------------------------------------------
    for c, v in (an.get('clocks') or {}).items():
        sk, per = v.get('skew'), v.get('period')
        if sk is not None and per and abs(sk) > SKEW_PERIOD_FRAC * per:
            out.append(_f(f'TA-SKEW-{c}', 'major', f'Large clock skew on {c}',
                          [f'skew {_fmt(sk)} ns = {100 * abs(sk) / per:.0f} % of the {per:g} ns period',
                           f"max latency {_fmt(v.get('latency_max'))} ns"],
                          'unbalanced clock tree (macro clock pins, ICGs, long branches)', 'cts',
                          'rebalance the tree (skew groups / macro clock-pin insertion delay) and re-run CTS'))
    # 5. constraints ------------------------------------------------------------------------------
    cons = an.get('constraints') or {}
    if cons.get('unconstrained_endpoints'):
        out.append(_f('TA-SDC-UNCONSTRAINED', 'major', 'Unconstrained endpoints',
                      [f"{cons['unconstrained_endpoints']} endpoints have no timing check"],
                      'missing clocks / IO delays, or false paths too broad', 'sdc',
                      'add the missing create_clock / set_input_delay / set_output_delay; narrow exceptions'))
    probs = [c for c in cons.get('check_timing') or [] if c.get('problem')]
    if probs:
        out.append(_f('TA-SDC-CHECK-TIMING', 'major', 'check_timing problems',
                      [f"{c['check']} : {c['count']}" for c in probs],
                      'constraint / clocking problems reported by check_timing', 'sdc',
                      'fix the constraints for the listed checks (clocks, exceptions, async / gating checks)'))
    if cons.get('ideal_post_cts'):
        out.append(_f('TA-SDC-IDEAL-CLOCK', 'major', 'Paths timed with ideal clocks after CTS',
                      [cons['ideal_post_cts']],
                      'set_propagated_clock is not applied where these reports are generated, so skew / '
                      'insertion delay are missing from the path slacks', 'sdc',
                      'apply set_propagated_clock [all_clocks] after CTS in the reporting step; re-time'))
    pvt = [w for w in cons.get('warnings') or [] if 'PVT mismatch' in w]
    if pvt:
        out.append(_f('TA-MMMC-LIBSET', 'minor', 'Macros timed at a different PVT than the scenario', pvt[:3],
                      'the library tag has no macro libs for the scenario corner (tech(memory,lib_set_map))',
                      'mmmc-manager', 'add the macro corner libs to the tag / fix the lib-set map; until then '
                      'macro arcs are optimistic or pessimistic'))
    un = cons.get('unannotated_nets')
    if un:
        post = (kind in ('sta_run', 'sta_release') and not cons_ideal) or stage in ('route', 'pro', 'signoff')
        out.append(_f('TA-PARASITICS', ('major' if un > 100 else 'minor') if post else 'info',
                      'Nets without parasitic annotation', [f'{un} unannotated nets'],
                      'SPEF missing / incomplete (or a pre-layout netlist timed with wire-load only)', 'none',
                      'check the SPEF of each RC corner covers the netlist; slacks of these nets are optimistic'))
    # 6. DRV ----------------------------------------------------------------------------------------
    drv = an.get('drv') or {}
    tran, cap = drv.get('max_tran') or 0, drv.get('max_cap') or 0
    if tran or cap:
        ev = [f"max_tran {drv.get('max_tran')}, max_cap {drv.get('max_cap')}, max_fanout {drv.get('max_fanout')}"]
        for k, w in (an.get('drv_worst') or {}).items():
            ev.append(f"worst {k}: {w['pin']} {w['value']} vs limit {w['limit']}")
        big = max(tran, cap) > DRV_MAJOR
        macro_pins = any('/' in w['pin'] and not w['pin'].split('/')[0].startswith('_')
                         for w in (an.get('drv_worst') or {}).values())
        out.append(_f('TA-DRV', 'major' if big else 'minor', 'Max transition / capacitance violations', ev,
                      'weak drivers / long nets' + ('; worst pins are macro inputs with tight library limits'
                                                    if macro_pins else ''),
                      'timing-eco', ('re-run PNR repair_design (too many for an ECO)' if big else
                                     'resize / buffer the drivers in a timing ECO')))
    # 7. MMMC dominance ------------------------------------------------------------------------------
    mm = an.get('mmmc') or {}
    if mm.get('dominant_setup') and len(scen) >= 3:
        red = mm.get('redundant') or {}
        ev = [f"{mm['dominant_setup']} is the worst setup scenario for WNS and TNS"]
        if mm.get('dominant_hold'):
            ev.append(f"{mm['dominant_hold']} is the worst hold scenario")
        if red:
            ev.append('redundant (limit nothing): ' + ', '.join(
                f"{s} (setup +{_fmt(m.get('setup'))}, hold +{_fmt(m.get('hold'))})" for s, m in red.items()))
        if red or mm.get('dominates_all'):
            out.append(_f('TA-MMMC-DOMINANT', 'info', 'Scenario dominance / redundant scenarios', ev,
                          'a few corners limit everything', 'mmmc-manager',
                          'review the scenario sets (drop redundant views from PNR optimisation; keep '
                          'signoff complete)'))
    # 8. trend regressions ---------------------------------------------------------------------------
    for r in (an.get('trend') or {}).get('regressions') or []:
        st = r['to']
        nvp_up = (r.get('nvp_to') or 0) > (r.get('nvp_from') or 0)
        if not nvp_up and (r.get('wns_to') is None or r['wns_to'] >= 0):
            continue                     # met slack shrinking: no finding (the trend still lists it)
        big = r.get('wns_to') is not None and r['wns_to'] < 0 and r.get('delta') is not None and r['delta'] < -0.5
        out.append(_f(f"TA-TREND-{r['to']}-{r['check']}-{r['group']}", 'major' if big else 'minor',
                      f"{r['check']} {r['group']} regressed at {st}",
                      [f"{r['from']} -> {st}: WNS {_fmt(r.get('wns_from'))} -> {_fmt(r.get('wns_to'))}, "
                       f"NVP {r.get('nvp_from')} -> {r.get('nvp_to')}"],
                      f'the {st} stage degraded this group', STAGE_ROUTE.get(st, 'timing-eco'),
                      f'inspect the {st} stage (its settings / repair steps) for this group'))
    # 9. clean ------------------------------------------------------------------------------------
    if not any(f['severity'] in ('blocker', 'major') for f in out) and (ws is None or ws >= 0) and \
            (wh is None or wh >= 0):
        out.append(_f('TA-CLEAN', 'info', 'Setup and hold met in every scenario',
                      [f'worst setup {_fmt(ws)}, worst hold {_fmt(wh)}'], 'n/a', 'none',
                      'no timing action; proceed to the exit checklist'))
    out.sort(key=lambda f: SEV_ORDER[f['severity']])
    return out


def mmmc_view(an):
    """Scenario dominance via mmmc-manager's analyzer (in memory)."""
    try:
        from mmmc_qor import analyze as mm_analyze
    except Exception:            # noqa: BLE001 — optional
        return {}
    rows = {}
    for s in an.get('scenarios') or []:
        r = {}
        for chk in ('setup', 'hold'):
            for k in ('wns', 'tns', 'nvp'):
                v = s.get(chk, {}).get(k)
                if v is not None:
                    r[f'{chk}_{k}'] = v
            for g, gv in (s.get('groups') or {}).get(chk, {}).items():
                if gv.get('wns') is not None:
                    r[f'{chk}_{g}_wns'] = gv['wns']
        rows[s['name']] = r
    if len(rows) < 2:
        return {}
    tab = mm_analyze({'rows': rows}, 0.005, None)['analysis']
    dom = tab['dominant']
    ds = dom.get('setup_wns', {}).get('scenarios', [])
    dt = dom.get('setup_tns', {}).get('scenarios', ds)
    dh = dom.get('hold_wns', {}).get('scenarios', [])
    out = {'dominant_setup': ds[0] if len(ds) == 1 and (not dt or dt == ds) else None,
           'dominant_hold': dh[0] if len(dh) == 1 else None,
           'redundant': {s: {k: r3(v) for k, v in m.items()} for s, m in tab['redundant'].items()},
           'limiting': tab['limiting']}
    lim = [s for s, l in tab['limiting'].items() if l]
    out['dominates_all'] = len(lim) == 1
    return out
