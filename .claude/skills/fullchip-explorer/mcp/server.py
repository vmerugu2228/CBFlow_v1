#!/usr/bin/env python3
"""cbflow-fullchip-explorer — MCP server of the fullchip-explorer skill (stdio).

Coarse tools over the skill's scripts (fce_inputs / fce_connect / fce_plan /
fce_pins / fce_feedthrough / fce_timing) and the floorplan skill's run tooling;
results stay small, the big parts behind a handle (`detail`). Tools that write run
inputs or launch a CBflow run need confirm + reason (preview otherwise).

  inputs        hierarchy top, fixed die, per-child size / utilization, timing data,
                what is missing -> <work>/fce_inputs.json (+ inputs.json for the floorplan tools)
  connectivity  block-to-block / block-to-IO buses (bits, STA criticality, weight)
  plan          N placement candidates of the children in the fixed die (rules,
                weighted wirelength, channel load, timing) + place_macro files
  pins          per-child fp(oss,pins,constraints) + top IO, re-pin diff
  feedthroughs  channel vs feedthrough per obstructed connection (proposals only)
  timing        per-bus repeated-route delay vs the budget, l_max, fix
  probe_run     (confirm) ONE top FP run, one branch per candidate, probe on — background
  apply         (confirm) the chosen candidate's override files (top + per child) + hand-off
  status        node states of the FP run; first error
  compare       probe results of the run's candidates vs the plan's prediction
  partition     FCFP commit_blocks record (TritonPart vs the declared hierarchy) -> decision;
                with choice + confirm: the fcfp(oss,partition,commit) override file
  budget        per-child setup budgets of a candidate -> <work>/budgets_<c>.tcl (FCFP timing_budget input)
  fcfp_compare  probes of the candidates (branches) of ONE FCFP run: overflow, usage, wirelength,
                WNS / TNS per path group, shaping / budget / child re-pin results -> the pick
"""
import argparse
import contextlib
import io
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(HERE)
ROOT = os.path.realpath(os.path.join(SK, '..', '..', '..'))
FP_SK = os.path.join(ROOT, '.claude', 'skills', 'floorplan', 'scripts')
sys.path[:0] = [os.path.join(ROOT, 'global', 'utils', 'mcp'), os.path.join(SK, 'scripts'), FP_SK]

from skill_mcp import SkillServer, ToolError, contained, short, confirm_or_preview, CONFIRM_SCHEMA  # noqa: E402
import fce_inputs as FIN  # noqa: E402
import fce_connect as FC  # noqa: E402
import fce_plan as FPL  # noqa: E402
import fce_pins as FPI  # noqa: E402
import fce_feedthrough as FFT  # noqa: E402
import fce_timing as FT  # noqa: E402
import fce_budget as FB  # noqa: E402
import fce_partition as FPA  # noqa: E402
import fce_fcfp as FF  # noqa: E402
import compare_fp as CF  # noqa: E402  (floorplan skill)
import log_triage  # noqa: E402

srv = SkillServer('cbflow-fullchip-explorer')
CB = os.path.join(ROOT, 'bin', 'cbflow')
PROJECT_SCHEMA = {'project': {'type': 'string'}}


def _quiet(fn, *a, **k):
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            rv = fn(*a, **k)
    except (ValueError, SystemExit, KeyError) as e:
        raise ToolError(str(e))
    return rv, [ln.strip() for ln in err.getvalue().splitlines() if ln.strip()]


def _load(work, name, hint):
    p = os.path.join(contained(work), name)
    if not os.path.isfile(p):
        raise ToolError(f'{short(p)} missing — {hint} first')
    return json.load(open(p))


def _save(work, name, doc):
    p = os.path.join(work, name)
    with open(p, 'w') as f:
        json.dump(doc, f, indent=1)
    return p


def _cand(plan, name):
    name = name or plan['recommended']
    c = next((x for x in plan['candidates'] if x['name'] == name), None)
    if not c:
        raise ToolError(f'no candidate {name} (have {", ".join(x["name"] for x in plan["candidates"])})')
    return c


def _tcl(v):
    v = str(v)
    return v if v.startswith('{') else ('{%s}' % v if re.search(r'[\s"$\[\]]', v) else f'"{v}"')


def _next_work(blockdir):
    k = 1
    while os.path.exists(os.path.join(blockdir, 'fce', str(k))):
        k += 1
    return os.path.join(blockdir, 'fce', str(k))


# ── inputs ─────────────────────────────────────────────────────────────────
@srv.tool('inputs', 'Full-chip inputs: hierarchy top, its FIXED die, each child\'s size (LEF or from its utilization), '
          'macros, timing data (views, libs, wire RC, SDC, STA) and what is MISSING. Writes <work>/fce_inputs.json.',
          dict({'phase': {'type': 'string'}, 'top': {'type': 'string', 'description': 'default: the block without a parent'},
                'uc': {'type': 'string', 'description': 'top FP uc (default <workarea>/<top>/uc_FP_openroad_<P>.tcl)'},
                'fp_run': {'type': 'string'}, 'sta': {'type': 'string', 'description': 'top STA reports dir'},
                'resize': {'type': 'array', 'items': {'type': 'string'},
                           'description': 'children the USER allowed to resize (else LEF size is fixed)'},
                'work': {'type': 'string', 'description': 'default <workarea>/<top>/fce/<next n>'}}, **PROJECT_SCHEMA),
          required=['project', 'phase'])
def inputs(a):
    (doc, fpd), notes = _quiet(FIN.collect, a['project'], a['phase'], a.get('top'),
                               contained(a['uc']) if a.get('uc') else None,
                               contained(a['fp_run']) if a.get('fp_run') else None, a.get('resize') or [],
                               contained(a['sta']) if a.get('sta') else None)
    work = contained(a.get('work') or _next_work(doc['workarea']), must_exist=False)
    os.makedirs(work, exist_ok=True)
    _save(work, 'fce_inputs.json', doc)
    _save(work, 'inputs.json', fpd)                       # the floorplan skill's inputs of the top (compare / rules)
    kids = []
    for c in doc['children']:
        kids.append({'inst': c['inst'], 'master': c['master'], 'dl2': c['dl2'], 'sizing': c['sizing'],
                     'size': c.get('lef_size'), 'std_um2': c.get('std_area_um2'), 'target_util': c.get('target_util_pct'),
                     'macros_um2': c.get('macro_area_um2'), 'required_core_um2': c.get('required_core_um2'),
                     'achieved_util': c.get('achieved_util_pct'),
                     'timing': 'lib' if any((c.get('libs') or {}).values()) else 'sdc' if c.get('sdc') else 'none'})
    t = doc['timing']
    return {'work': short(work), 'top': doc['top'], 'phase': doc['phase'], 'uc': short(doc['uc']), 'lib_tag': doc['lib_tag'],
            'die': doc['die'] or 'NOT SET — ask the user (never picked)', 'core': doc['core'],
            'halo': doc['halo'], 'macro_channel': doc['macro_channel'], 'top_logic_um2': doc['top_logic_um2'],
            'children': kids,
            'timing': {'period_ns': doc['sdc'].get('period'), 'uncertainty': doc['sdc'].get('uncertainty'),
                       'views': [f"{v['view']} ({v['lib_set']}, {v['rc_corner']})" for v in t['views']],
                       'repeater': t['buffer_cell'], 'wire_layer': t['wire_layer'], 'derate_late': t['derate_late'],
                       'max_transition': t['max_transition']},
            'sta_reports': short(doc['sta_reports']) if doc['sta_reports'] else 'none (criticality = bits only)',
            'current_placement': (doc['current_placement'] or {}).get('source'),
            'missing': doc['missing'],
            **({'stop': 'missing values above: ask the user for each (no defaults)'} if doc['missing'] else {}),
            **({'warning': doc['warning']} if doc.get('warning') else {}), 'notes': notes[:5]}


# ── connectivity ───────────────────────────────────────────────────────────
@srv.tool('connectivity', 'Block-to-block / block-to-IO bus matrix from the top netlist: bits per bus, top glue traced, '
          'clocks apart, STA criticality per node pair -> bus weights. Writes <work>/connectivity.json.',
          {'work': {'type': 'string'}, 'sta': {'type': 'string', 'description': 'STA reports dir (default from inputs)'},
           'timing_weight': {'type': 'number', 'description': 'W in w = bits x (1 + W x crit) (default 4)'}},
          required=['work'])
def connectivity(a):
    work = contained(a['work'])
    inp = _load(work, 'fce_inputs.json', 'inputs')
    tw = float(a['timing_weight']) if a.get('timing_weight') is not None else 4.0
    doc, notes = _quiet(FC.connect, inp, contained(a['sta']) if a.get('sta') else None, tw)
    _save(work, 'connectivity.json', doc)
    h, secs = srv.store({'buses': doc['buses'], 'pairs': doc['sta']['pairs']}, ['buses', 'pairs'])
    rows = [f"{b['id']} {b['src']}.{b['src_port']} -> {b['dst']}.{b['dst_port']} {b['bits']}b w{b['weight']:g}"
            + (f" slack {b['slack']:g}" if b.get('slack') is not None else '') + (' via glue' if b['via_glue'] else '')
            for b in doc['buses'][:20]]
    return {'buses': len(doc['buses']), 'bits': sum(b['bits'] for b in doc['buses']), 'period_ns': doc['period_ns'],
            'matrix': {k: v for k, v in sorted(doc['matrix'].items(), key=lambda kv: -kv[1]['weight'])[:15]},
            'top_buses': rows, 'clocks': doc['clocks'],
            'sta': {'dir': short(doc['sta']['dir']) if doc['sta']['dir'] else None, 'paths': doc['sta']['paths'],
                    'pairs': doc['sta']['pairs']},
            **({'note': doc['note']} if doc.get('note') else {}), 'handle': h, 'sections': secs}


# ── plan ───────────────────────────────────────────────────────────────────
@srv.tool('plan', 'Placement candidates of the children in the FIXED die (macro rules, rail pitch, edge bands): weighted '
          'wirelength, channel load, timing, rules; writes plan.json + macro_placement_<c>.tcl. Ranked, best first.',
          {'work': {'type': 'string'}, 'n': {'type': 'integer', 'description': 'candidates kept (default 4)'},
           'grid': {'type': 'integer', 'description': 'routing grid cells on the longer side (default 120)'},
           'channel_usage': {'type': 'number', 'description': 'track share a channel may use (default 0.5)'},
           'aspects': {'type': 'string', 'description': 'H/W for children sized from utilization (default "0.5,1,2")'},
           'ft_ratio': {'type': 'number', 'description': 'detour/direct above which a feedthrough is weighed (0.5)'},
           'layer': {'type': 'string', 'description': 'wire RC layer (default tech wire_rc_signal_layer)'}},
          required=['work'])
def plan(a):
    work = contained(a['work'])
    inp = _load(work, 'fce_inputs.json', 'inputs')
    conn = _load(work, 'connectivity.json', 'connectivity')
    if not inp.get('die'):
        raise ToolError('the top has no fp(oss,fp,die_area): ask the user for the fixed die (never pick one)')
    aspects = [float(x) for x in (a.get('aspects') or '0.5,1,2').split(',')]
    doc, notes = _quiet(FPL.plan, inp, conn, int(a.get('n') or 4), int(a.get('grid') or 120),
                        float(a.get('channel_usage') or 0.5), aspects,
                        float(a['ft_ratio']) if a.get('ft_ratio') is not None else 0.5, a.get('layer'))
    _save(work, 'plan.json', doc)
    files = {}
    for c in doc['candidates']:
        f = os.path.join(work, f'macro_placement_{c["name"]}.tcl')
        open(f, 'w').write(f'# fullchip-explorer candidate {c["name"]} ({c["family"]} {c["variant"]})\n'
                           + '\n'.join(FPL.placement_lines(c)) + '\n')
        files[c['name']] = short(f)
    rows = []
    for c in doc['candidates']:
        rows.append({'name': c['name'], 'family': f"{c['family']}/{c['variant']}", 'order': c['order'],
                     'placement': {k: f"{v['x']:g},{v['y']:g} {v['orient']}" for k, v in c['placement'].items()},
                     'wwl': c['wwl'], 'timing_fails': c['timing']['fails'], 'worst_slack': c['timing']['worst_slack'],
                     'overflow_cells': c['overflow_cells'], 'detours': len(c['detours']),
                     'rules': [f"{r['level']}: {r['rule'][:110]}" for r in c['rules']][:4],
                     'macro_channel': c['macro_channel'], 'free_logic_um2': c['free_logic_um2']})
    h, secs = srv.store({'candidates': doc['candidates']}, ['candidates'])
    return {'screened': doc['screened'], 'routed': doc['routed'], 'rank': doc['rank'], 'wire_layer': doc['wire_layer'],
            'candidates': rows, 'recommended': doc['recommended'], 'placement_files': files, 'handle': h,
            'sections': secs, 'next': 'pins(work, candidate), feedthroughs(), timing(); then return the table + '
                                      'probe_run preview for approval'}


# ── pins ───────────────────────────────────────────────────────────────────
@srv.tool('pins', 'Pin assignment of one candidate: per child fp(oss,pins,constraints) (sides facing partners, buses '
          'ordered so they do not cross) + top IO; re-pin diff vs the child LEFs. Writes pins_<block>_<c>.tcl.',
          {'work': {'type': 'string'}, 'candidate': {'type': 'string', 'description': 'default the recommended'}},
          required=['work'])
def pins(a):
    work = contained(a['work'])
    inp, conn, pl = (_load(work, n, h) for n, h in (('fce_inputs.json', 'inputs'), ('connectivity.json', 'connectivity'),
                                                     ('plan.json', 'plan')))
    c = _cand(pl, a.get('candidate'))
    doc, notes = _quiet(FPI.assign, inp, conn, c)
    files = FPI.write(doc, work, c['name'])
    _save(work, f'pins_{c["name"]}.json', doc)
    out = {'candidate': c['name'], 'files': {k: short(v) for k, v in files.items()}, 'blocks': {}}
    for inst, e in doc['blocks'].items():
        out['blocks'][inst] = {'groups': [f"{g['port']} {g['bits']}b {g['region']}" for g in e['groups']][:14],
                               'needs_repin': e['needs_repin'], 'repin': e['repin'][:8], 'warnings': e['warnings']}
    if doc['top']:
        out['top_io'] = {'groups': [f"{g['port']} {g['bits']}b {g['region']}" for g in doc['top']['groups']][:16],
                         'unconstrained': doc['top']['unconstrained'], 'warnings': doc['top']['warnings']}
    out['note'] = ('the children keep their present LEF pins until each one is re-floorplanned with these constraints '
                   '(floorplan skill per child); the top probe uses the present LEFs')
    return out


# ── feedthroughs ───────────────────────────────────────────────────────────
@srv.tool('feedthroughs', 'Connections whose straight route crosses a third block: channel route vs feedthrough (port '
          'pair, where, repeaters), chosen by added length and timing. Proposals only — nothing is changed.',
          {'work': {'type': 'string'}, 'candidate': {'type': 'string'},
           'ft_ratio': {'type': 'number', 'description': 'default the plan\'s'}, 'layer': {'type': 'string'}},
          required=['work'])
def feedthroughs(a):
    work = contained(a['work'])
    inp, conn, pl = (_load(work, n, h) for n, h in (('fce_inputs.json', 'inputs'), ('connectivity.json', 'connectivity'),
                                                     ('plan.json', 'plan')))
    c = _cand(pl, a.get('candidate'))
    props, _ = _quiet(FFT.propose, inp, conn, c, float(a['ft_ratio']) if a.get('ft_ratio') is not None
                      else pl['ft_ratio'], a.get('layer'))
    _save(work, f'feedthroughs_{c["name"]}.json', {'candidate': c['name'], 'proposals': props})
    ft = [p for p in props if p['choice'] == 'feedthrough']
    return {'candidate': c['name'], 'obstructed': len(props), 'feedthroughs': len(ft), 'proposals': props[:8],
            **({'approval': 'each feedthrough changes a child\'s ports (design-local RTL / netlist): return them to the '
                            'user for approval; never edit ip_pool/ or released data'} if ft else
               {'note': 'no feedthrough needed' if not props else 'channel routes suffice'})}


# ── timing ─────────────────────────────────────────────────────────────────
@srv.tool('timing', 'Inter-block route timing of one candidate: per bus route length, repeated-wire delay (tech layer RC, '
          'lib repeater), budget from block timing models / SDC, slack, l_max and the fix when it fails.',
          {'work': {'type': 'string'}, 'candidate': {'type': 'string'}, 'layer': {'type': 'string'},
           'wire_um': {'type': 'number', 'description': 'instead: time one repeated wire of this length'}},
          required=['work'])
def timing(a):
    work = contained(a['work'])
    inp = _load(work, 'fce_inputs.json', 'inputs')
    vs, _ = _quiet(FT.views, inp, a.get('layer'))
    if a.get('wire_um') is not None:
        return {v.name: dict(v.route(float(a['wire_um'])), layer=v.layer, l_opt_um=round(v.l_opt, 1),
                             repeater=v.buf_cell) for v in vs}
    conn, pl = _load(work, 'connectivity.json', 'connectivity'), _load(work, 'plan.json', 'plan')
    c = _cand(pl, a.get('candidate'))
    lengths = {r['bus']: (r['length_um'] if r['length_um'] is not None else r['direct_um']) for r in c['routes']}
    res, _ = _quiet(FT.evaluate, inp, conn, lengths, vs)
    byid = {b['id']: b for b in conn['buses']}
    rows = []
    for bid, x in sorted(res.items(), key=lambda kv: (kv[1].get('slack') is None, kv[1].get('slack') or 0)):
        b = byid[bid]
        rows.append({'bus': f"{bid} {b['src']}.{b['src_port']}->{b['dst']}.{b['dst_port']} {b['bits']}b",
                     'len_um': x['length_um'], 'delay': x['delay'], 'rep': x['n'], 'slack': x.get('slack'),
                     'l_max_um': x.get('l_max_um'), 'verdict': x['verdict'], **({'fix': x['fix']} if x.get('fix') else {})})
    _save(work, f'timing_{c["name"]}.json', res)
    h, secs = srv.store({'buses': rows}, ['buses'])
    return {'candidate': c['name'], 'period_ns': inp['sdc'].get('period'), 'layer': vs[0].layer,
            'repeater': vs[0].buf_cell, 'l_opt_um': {v.name: round(v.l_opt) for v in vs},
            'fails': sum(1 for r in rows if r['verdict'] == 'FAIL'), 'buses': rows[:18], 'handle': h, 'sections': secs,
            'model': 'clocks ideal; launch / capture from the children\'s timing models (or SDC budgets); estimate only'}


# ── probe_run ──────────────────────────────────────────────────────────────
@srv.tool('probe_run', 'ONE top FP run probing candidates: uc copy + probe stage, override file per candidate (place_macro '
          'file, top IO pins, macro_channel), branches, export / release bypassed, run all. Without confirm: preview.',
          dict({'work': {'type': 'string'}, 'candidates': {'type': 'array', 'items': {'type': 'string'},
                                                            'description': 'plan candidate names; first = trunk'},
                'run_name': {'type': 'string', 'description': 'default <p>_fce_cands'},
                'shared': {'type': 'object', 'description': 'fp(oss,…) keys for the uc shared by all candidates'}},
               **CONFIRM_SCHEMA), required=['work', 'candidates'])
def probe_run(a):
    work = contained(a['work'])
    inp, conn, pl = (_load(work, n, h) for n, h in (('fce_inputs.json', 'inputs'), ('connectivity.json', 'connectivity'),
                                                     ('plan.json', 'plan')))
    base = inp['uc']
    if not base or not os.path.isfile(base):
        raise ToolError('the top has no FP user config to copy')
    if not inp.get('die'):
        raise ToolError(f'{short(base)} has no fp(oss,fp,die_area): ask the user for the fixed die first')
    names = list(a['candidates'] or [])
    if not names or len(set(names)) != len(names):
        raise ToolError('candidates: unique plan candidate names')
    cands = [_cand(pl, n) for n in names]
    blockdir, phase, top = os.path.dirname(base), inp['phase'], inp['top']
    vals = []
    for c in cands:
        pf = os.path.join(work, f'macro_placement_{c["name"]}.tcl')
        if not os.path.isfile(pf):
            raise ToolError(f'{short(pf)} missing — plan() again')
        pdoc, _ = _quiet(FPI.assign, inp, conn, c)
        v = {'fp(oss,macro,placement)': pf, 'fp(oss,fp,macro_channel)': c['macro_channel']}
        if pdoc['top']:
            v['fp(oss,pins,constraints)'] = pdoc['top']['value']
        vals.append(v)
    keys = set(vals[0])
    if any(set(v) != keys for v in vals):
        raise ToolError('every candidate must set the same keys (a candidate without top IO routes?)')
    shared = dict(a.get('shared') or {})
    for k in shared:
        if not k.startswith('fp(oss,') or k in keys or k == 'fp(oss,fp,die_area)':
            raise ToolError(f'shared key {k}: fp(oss,…) keys only, not a per-candidate key, never the die')
    rn = a.get('run_name') or f'{phase.lower()}_fce_cands'
    if not re.fullmatch(r'[A-Za-z0-9_]+', rn):
        raise ToolError('run_name: letters / digits / _')
    ucname = f'uc_FP_{phase}_{rn}.tcl'
    rd = f'{phase}_run_FP_{top}_{rn}'
    branches = [f'fce_{c["name"]}' for c in cands]
    drop = ['flow(run_name)', 'fp(oss,probe,enable)', 'fp(dependencies,probe1)'] + list(shared) + sorted(keys)
    kept = [ln for ln in open(base).read().splitlines()
            if not any(re.match(rf'\s*set\s+{re.escape(k)}\s', ln) for k in drop)]
    extra = [f'set flow(run_name)               "{rn}"'] + [f'set {k:<32} {_tcl(v)}' for k, v in shared.items()] + \
            ['lappend fp(stages)               probe1', 'set fp(dependencies,probe1)      {powerplan1}',
             'set fp(oss,probe,enable)         true']
    uc_txt = '\n'.join(kept + ['', '# fullchip-explorer: candidate probe run (per-candidate keys in setup/override_config*.tcl)']
                       + extra) + '\n'
    ovr = {}
    for i, (c, v) in enumerate(zip(cands, vals)):
        f = 'override_config.tcl' if i == 0 else f'override_config.{branches[i]}.tcl'
        ovr[f] = f'# fullchip-explorer candidate {c["name"]}\n' + ''.join(f'set {k:<32} {_tcl(x)}\n' for k, x in v.items())
    byp = ','.join(f'export_data{k},release_data{k}' for k in range(1, len(cands) + 1))
    cmds = [f'cd {short(blockdir)} && cbflow workspace create --config {ucname}', f'cd {rd}']
    cmds += [f'cbflow run create-branch --branch {b} --from floorplan1' for b in branches[1:]]
    cmds += [f'copy {", ".join(ovr)} into {rd}/setup/', f'cbflow run bypass --stages {byp}', 'cbflow run all']
    exists = os.path.isdir(os.path.join(blockdir, rd))
    pv = confirm_or_preview(a, {
        'user_config': {ucname: {'copy_of': short(base), 'drop': drop, 'append': extra}},
        'override_files': {f: {k: (str(x) if len(str(x)) <= 160 else f'{str(x)[:100]} … ({len(str(x))} chars)')
                               for k, x in v.items()} for f, v in zip(ovr, vals)},
        'in': short(blockdir), 'run': rd, 'commands': cmds,
        'note': 'exploration: export / release bypassed (no FP_EXIT); the die stays fixed; the probe sees the children\'s '
                'PRESENT LEF pins (their re-pin needs each child\'s own FP run)',
        **({'warning': f'{rd} exists: pass another run_name'} if exists else {})})
    if pv:
        return pv
    if exists:
        raise ToolError(f'{rd} exists — another run_name')
    open(os.path.join(blockdir, ucname), 'w').write(uc_txt)
    for f, txt in ovr.items():
        open(os.path.join(work, f'{rn}.{f}'), 'w').write(txt)
    sh, log = os.path.join(work, f'probe_{rn}.sh'), os.path.join(work, f'probe_{rn}.log')
    body = ['#!/bin/bash', 'set -o pipefail', f'cd "{blockdir}"',
            f'"{CB}" workspace create --config {ucname} || {{ echo "FAILED create"; exit 1; }}',
            f'cd "{rd}" || exit 1', f'echo "RUN_DIR {rd}"']
    body += [f'"{CB}" run create-branch --branch {b} --from floorplan1 || {{ echo "FAILED branch {b}"; exit 1; }}'
             for b in branches[1:]]
    body += [f'cp "{os.path.join(work, f"{rn}.{f}")}" "setup/{f}"' for f in ovr]
    body += [f'"{CB}" run bypass --stages {byp} || {{ echo "FAILED bypass"; exit 1; }}',
             f'"{CB}" run all || {{ echo "FAILED {rd}"; exit 1; }}', f'echo "DONE {rd}"', 'echo CHAIN_DONE']
    open(sh, 'w').write('\n'.join(body) + '\n')
    os.chmod(sh, 0o755)
    p = subprocess.Popen(['bash', sh], stdout=open(log, 'w'), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         start_new_session=True)
    st = os.path.join(work, 'fce_state.json')
    s = json.load(open(st)) if os.path.isfile(st) else {}
    s[rd] = {'pid': p.pid, 'log': log, 'candidates': names, 'branches': branches, 'reason': a['reason']}
    json.dump(s, open(st, 'w'), indent=1)
    return {'status': 'started', 'pid': p.pid, 'run': short(os.path.join(blockdir, rd)), 'log': short(log),
            'next': 'status(run) until done, then compare(run, work)'}


# ── apply ──────────────────────────────────────────────────────────────────
@srv.tool('apply', 'Write the chosen candidate\'s override files into <work>/apply_<c>/: the top (placement file, IO pins, '
          'macro_channel) and one per child (its pin constraints) + the floorplan hand-off. Without confirm: preview.',
          dict({'work': {'type': 'string'}, 'candidate': {'type': 'string'}}, **CONFIRM_SCHEMA), required=['work'])
def apply(a):
    work = contained(a['work'])
    inp, conn, pl = (_load(work, n, h) for n, h in (('fce_inputs.json', 'inputs'), ('connectivity.json', 'connectivity'),
                                                     ('plan.json', 'plan')))
    c = _cand(pl, a.get('candidate'))
    if c['family'] == 'current':
        raise ToolError('the current placement is the baseline: apply a planned candidate')
    pdoc, _ = _quiet(FPI.assign, inp, conn, c)
    out_dir = os.path.join(work, f'apply_{c["name"]}')
    pf = os.path.join(work, f'macro_placement_{c["name"]}.tcl')
    files = {}
    top_txt = (f'# fullchip-explorer candidate {c["name"]} — top {inp["top"]} (copy into the FP run\'s setup/ or move the '
               'keys into its uc: the user\'s call)\n'
               f'set fp(oss,macro,placement)       {_tcl(pf)}\n'
               f'set fp(oss,fp,macro_channel)      {c["macro_channel"]}\n'
               + (f'set fp(oss,pins,constraints)     {pdoc["top"]["value"]}\n' if pdoc['top'] else ''))
    files[f'{inp["top"]}.override_config.tcl'] = top_txt
    kids = {k['inst']: k for k in inp['children']}
    handoff = []
    for inst, e in pdoc['blocks'].items():
        ch = kids[inst]
        txt = (f'# fullchip-explorer candidate {c["name"]} — pins of {ch["master"]} (instance {inst} of {inp["top"]})\n'
               f'set fp(oss,pins,constraints)     {e["value"]}\n')
        pl_c = c['placement'][inst]
        if ch['sizing'] in ('planned (from utilization)', 'resize (user allowed)'):
            txt += (f'# size from its utilization ({ch["sizing"]}) — only with the user\'s permission to size this block\n'
                    f'set fp(oss,fp,die_area)          {{0 0 {pl_c["w"]:g} {pl_c["h"]:g}}}\n')
        files[f'{ch["master"]}.override_config.tcl'] = txt
        handoff.append({'agent': 'floorplan', 'block': ch['master'], 'phase': inp['phase'],
                        'pins_file': short(os.path.join(out_dir, f'{ch["master"]}.override_config.tcl')),
                        'die': 'fixed (LEF)' if ch['sizing'] == 'fixed (LEF)' else f'{pl_c["w"]:g} x {pl_c["h"]:g}',
                        'why': 'needs re-pin: ' + '; '.join(e['repin'][:4]) if e['needs_repin'] else 'pins already match'})
    pv = confirm_or_preview(a, {'dir': short(out_dir), 'files': {k: v.count('\n') for k, v in files.items()},
                                'top_keys': ['fp(oss,macro,placement)', 'fp(oss,fp,macro_channel)', 'fp(oss,pins,constraints)'],
                                'handoff': handoff,
                                'note': 'files only in the work dir; no uc / config / design is edited; '
                                        'project(design_hierarchy) unchanged'})
    if pv:
        return pv
    os.makedirs(out_dir, exist_ok=True)
    for f, txt in files.items():
        open(os.path.join(out_dir, f), 'w').write(txt)
    _save(out_dir, 'handoff.json', handoff)
    return {'status': 'written', 'dir': short(out_dir), 'files': sorted(files), 'handoff': handoff,
            'next': 'per child that needs a re-pin: the floorplan agent with its pins file; then the top FP with the top '
                    'override (the user moves the keys into uc_FP_openroad_<P>.tcl)'}


# ── status ─────────────────────────────────────────────────────────────────
def _run_status(run_dir):
    if not os.path.isdir(run_dir):
        return {}
    r = subprocess.run([CB, 'run', 'status'], cwd=run_dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       universal_newlines=True, timeout=300)
    return {m.group(2): m.group(1).strip() for m in re.finditer(
        r'\[(DONE|FAIL|RUN |RUN|RDY |RDY|BYP |BYP|INV |INV|PEND|WAIT)\s*\]\s+(\S+)', r.stdout + r.stderr)}


@srv.tool('status', 'Node states of the top FP (candidates) run; first error of a failed node; probe nodes.',
          {'run': {'type': 'string'}}, required=['run'])
def status(a):
    run = contained(a['run'])
    sts = _run_status(run)
    out = {'run': short(run), 'states': {s: sum(1 for x in sts.values() if x == s) for s in sorted(set(sts.values()))},
           'probes': {k: v for k, v in sts.items() if k.startswith('probe')}}
    bad = [k for k, v in sts.items() if v == 'FAIL']
    if bad:
        out['failed'] = bad
        for lg in log_triage.run_logs(run, bad[0]):
            lines, has_err = log_triage.triage(lg, 4, 8, 30, False)
            if has_err:
                out['first_error'] = '\n'.join(lines)[-2500:]
                break
    if not sts:
        out['note'] = 'no status yet (run not created, or the chain failed: see probe_*.log in the work dir)'
    return out


# ── compare ────────────────────────────────────────────────────────────────
@srv.tool('compare', 'Probe results of the top FP run\'s candidates (die, usage, overflow, wirelength, floorplan rules) '
          'next to the plan\'s prediction (wwl, timing) -> the pick: 0 overflow + rules PASS, then timing, then wwl.',
          {'run': {'type': 'string'}, 'work': {'type': 'string'}}, required=['run', 'work'])
def compare(a):
    run, work = contained(a['run']), contained(a['work'])
    pl = _load(work, 'plan.json', 'plan')
    inp = os.path.join(work, 'inputs.json')
    doc, _ = _quiet(CF.compare, [run], inp if os.path.isfile(inp) else None, None, False)
    pred = {f'fce_{c["name"]}': c for c in pl['candidates']}
    st = json.load(open(os.path.join(work, 'fce_state.json'))) if os.path.isfile(os.path.join(work, 'fce_state.json')) else {}
    first = next((v['branches'][0] for k, v in st.items() if os.path.basename(run) == k), None)
    rows = []
    for x in doc['runs']:
        lab = x['branch']
        lab = (first or lab) if lab == 'trunk' else lab
        p, c = x['probe'] or {}, pred.get(lab) or {}
        rows.append({'candidate': lab, 'overflow': p.get('total_overflow'), 'usage_pct': p.get('total_usage_pct'),
                     'wl_m': round(p['wirelength_um'] / 1e6, 2) if p.get('wirelength_um') else None,
                     'rules': x.get('rules'), 'violations': (x.get('rule_violations') or [])[:2],
                     'predicted': {'wwl': c.get('wwl'), 'timing_fails': (c.get('timing') or {}).get('fails')}})
    ok = [r for r in rows if r['overflow'] == 0 and r['rules'] in (None, 'PASS')]
    pick = min(ok, key=lambda r: ((r['predicted']['timing_fails'] or 0), r['predicted']['wwl'] or 0)) if ok else None
    h, secs = srv.store(doc, ['runs'])
    return {'candidates': rows, 'recommended': pick['candidate'] if pick else doc.get('recommended'),
            'why': 'least predicted timing failures / wirelength among 0-overflow, rules-PASS probes' if pick else doc.get('why'),
            'handle': h, 'sections': secs,
            'next': 'look at the probe placement (SmartGrid Floorplan tab) before proposing; then apply(work, candidate)'}


# ── partition ──────────────────────────────────────────────────────────────
@srv.tool('partition', 'Partition decision from an FCFP run\'s commit_blocks record (flattened top, TritonPart vs the '
          'declared hierarchy: cut nets, area, required core vs LEF) -> <work>/partition.json + .md; choice + confirm: '
          'the fcfp(oss,partition,commit) override file.',
          dict({'run': {'type': 'string', 'description': 'FCFP run dir (or its partition.json)'},
                'work': {'type': 'string'}, 'cut_gain': {'type': 'number', 'description': 'default 0.2'},
                'choice': {'type': 'string', 'enum': ['declared', 'tritonpart']}}, **CONFIRM_SCHEMA),
          required=['run', 'work'])
def partition(a):
    run, work = contained(a['run']), contained(a['work'])
    try:
        p = FPA.find(run)
        rec = json.load(open(p))
        rec['_path'] = short(p)
        doc = FPA.decide(rec, float(a.get('cut_gain', 0.2)))
    except (ValueError, OSError, KeyError) as e:
        raise ToolError(str(e))
    _save(work, 'partition.json', doc)
    open(os.path.join(work, 'partition.md'), 'w').write(FPA.to_md(doc))
    out = {'recommend': doc['recommend'], 'why': doc['why'], 'cut_nets': {k: doc[k]['cut_nets'] for k in ('declared', 'tritonpart')},
           'parts': {k: [{x: q[x] for x in ('part', 'child', 'cells', 'std_um2', 'req_core_um2', 'lef_um2', 'fill')}
                         for q in doc[k]['parts']] for k in ('declared', 'tritonpart')},
           'similarity': doc['similarity'], 'hierarchy': doc['hierarchy'], 'files': [short(os.path.join(work, 'partition.md'))]}
    if not a.get('choice'):
        return out
    if a['choice'] == 'tritonpart':
        raise ToolError('tritonpart needs the children re-hardened along the new cut (project(design_hierarchy)): '
                        'return the proposal to the user — no override is written for it')
    f = os.path.join(work, 'partition_choice.override_config.tcl')
    txt = ('# fullchip-explorer partition decision (%s): %s\nset fcfp(oss,partition,commit) "%s"\n'
           % (short(p), '; '.join(doc['why'])[:300], a['choice']))
    pv = confirm_or_preview(a, {'file': short(f), 'content': txt,
                                'note': 'copy into the FCFP run setup/ (or its uc): the user\'s call; design_hierarchy unchanged'})
    if pv:
        return pv
    open(f, 'w').write(txt)
    return dict(out, written=short(f))


# ── budget ─────────────────────────────────────────────────────────────────
@srv.tool('budget', 'Per-child setup budgets of one candidate from its bus timing (timing_<c>.json): input / output delay '
          'per child port vs the child clock, child->child slack split by source_share -> <work>/budgets_<c>.tcl, '
          'read by the FCFP timing_budget stage (fcfp(oss,budget,file)).',
          {'work': {'type': 'string'}, 'candidate': {'type': 'string'},
           'source_share': {'type': 'number', 'description': 'share of a child->child slack kept by the source (0.5)'}},
          required=['work'])
def budget(a):
    work = contained(a['work'])
    inp, conn, pl = (_load(work, n, h) for n, h in (('fce_inputs.json', 'inputs'), ('connectivity.json', 'connectivity'),
                                                     ('plan.json', 'plan')))
    c = _cand(pl, a.get('candidate'))
    tm = _load(work, f'timing_{c["name"]}.json', 'timing(work, candidate)')
    try:
        w = FB.wires(inp, conn, pl, c['name'], tm)
        doc = FB.budgets(inp, conn, tm, float(a.get('source_share', 0.5)), c['name'], w)
    except (ValueError, KeyError) as e:
        raise ToolError(str(e))
    f = os.path.join(work, f'budgets_{c["name"]}.tcl')
    open(f, 'w').write(FB.to_tcl(doc))
    rows = [{'inst': i, 'port': p, **{k: r[k] for k in ('dir', 'bits', 'delay', 'slack', 'partner')}}
            for i, e in sorted(doc['children'].items()) for p, r in sorted(e['ports'].items())]
    h, secs = srv.store({'ports': rows}, ['ports'])
    return {'candidate': c['name'], 'file': short(f), 'period': doc['period'], 'share': doc['share'],
            'clocks': {i: e['clock'] for i, e in doc['children'].items()},
            'untimed': {i: e['untimed'] for i, e in doc['children'].items() if e['untimed']},
            'ports': rows[:20], 'handle': h, 'sections': secs,
            'next': 'fcfp(oss,budget,file) of the FCFP run / branch of this candidate'}


# ── fcfp_compare ───────────────────────────────────────────────────────────
@srv.tool('fcfp_compare', 'Candidates of ONE FCFP run (trunk + branches, each with its probe): probe overflow / usage / '
          'wirelength / setup WNS-TNS per path group, shaping violations, budget ports failing, child re-pins -> the pick '
          '(0 overflow + 0 shaping violations, then WNS, TNS, budget fails, wirelength).',
          {'run': {'type': 'string'}, 'work': {'type': 'string', 'description': 'for the plan prediction (optional)'}},
          required=['run'])
def fcfp_compare(a):
    run = contained(a['run'])
    pl = _load(contained(a['work']), 'plan.json', 'plan') if a.get('work') else None
    try:
        doc = FF.compare(run, pl)
    except (ValueError, OSError) as e:
        raise ToolError(str(e))
    h, secs = srv.store(doc, ['candidates'])
    return {'candidates': doc['candidates'], 'recommended': doc['recommended'], 'why': doc['why'],
            'handle': h, 'sections': secs}


if __name__ == '__main__':
    srv.serve()
