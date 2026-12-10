#!/usr/bin/env python3
"""cbflow-floorplan — MCP server of the floorplan skill (stdio).

Coarse tools over the skill's scripts (fp_inputs / fp_partition / fp_estimate /
fp_pins / fp_check / compare_fp) and the CBflow CLI; results stay small, the big
parts behind a handle (`detail`). Tools that launch or change a run need confirm + reason.

  inputs     block + phase -> std-cell area, hard macros (size, pin sides, DL2),
             IO bits, the FIXED die and its fit, tech, partitioning advice;
             writes <work>/inputs.json
  estimate   resize (only when the user allowed it): sized candidates + their
             macro placement files; fixed: the fit of macros + logic in the die
  pins       port groups on a die edge -> <work>/pins_<name>.tcl (the
             fp(oss,pins,constraints) value)
  probe_run  (confirm) ONE FP run, one branch per candidate (override files),
             probe stage on, export / release bypassed, run all — background
  refine     (confirm) change one candidate's override keys, retrace its branch, run all
  status     the FP run's node states; first error of a failed node
  compare    every candidate of the run(s): die, probe usage / overflow,
             floorplan rules -> the recommendation (fixed die unless resize)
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
sys.path[:0] = [os.path.join(ROOT, 'global', 'utils', 'mcp'), os.path.join(SK, 'scripts')]

from skill_mcp import SkillServer, ToolError, contained, short, confirm_or_preview, CONFIRM_SCHEMA  # noqa: E402
import fp_inputs as FI  # noqa: E402
import fp_partition as FPP  # noqa: E402
import fp_estimate as FE  # noqa: E402
import fp_pins as FPN  # noqa: E402
import compare_fp as CF  # noqa: E402
import log_triage  # noqa: E402

srv = SkillServer('cbflow-floorplan')
CB = os.path.join(ROOT, 'bin', 'cbflow')
# per-candidate keys (reference.md "Candidate run template"); die_area only when resizing is allowed
CAND_KEYS = {'placement': 'fp(oss,macro,placement)', 'pins': 'fp(oss,pins,constraints)',
             'macro_channel': 'fp(oss,fp,macro_channel)', 'blockage_sides': 'fp(oss,macro,blockage_sides)',
             'open_channels': 'fp(oss,macro,open_channels)', 'probe_density': 'fp(oss,probe,density)',
             'halo': 'fp(oss,macro,halo)', 'die_area': 'fp(oss,fp,die_area)'}


def _quiet(fn, *a, **k):
    """Call a script function; its stderr notes come back as a list, ValueError / SystemExit as ToolError."""
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            rv = fn(*a, **k)
    except (ValueError, SystemExit) as e:
        raise ToolError(str(e))
    return rv, [ln.strip() for ln in err.getvalue().splitlines() if ln.strip()]


def _inputs(work):
    p = os.path.join(contained(work), 'inputs.json')
    if not os.path.isfile(p):
        raise ToolError(f'{short(p)} missing — inputs first')
    return json.load(open(p))


def _tcl(v):
    v = str(v)
    return v if v.startswith('{') else ('{%s}' % v if re.search(r'[\s"$\[\]]', v) else f'"{v}"')


def _die(s):
    nums = [float(x) for x in re.findall(r'-?[\d.]+', s or '')]
    return nums if len(nums) == 4 else None


def _fit(d, die):
    """Macros (+ halo) and std cells in a fixed die: core / macro / free area and the utilization."""
    fpd = d['fp_defaults']
    margin = float(fpd.get('oss,fp,core_margin', 10))
    halo = float(d['uc_fp'].get('fp(oss,macro,halo)', fpd.get('oss,macro,halo', 10)))
    core = (die[2] - die[0] - 2 * margin) * (die[3] - die[1] - 2 * margin)
    mac = sum((m['size'][0] + 2 * halo) * (m['size'][1] + 2 * halo) * max(len(m['instances']), 1)
              for m in d['macros'] if m.get('size'))
    std = d['synth'].get('std_area_um2', 0.0)
    free = core - mac
    util = 100 * std / free if free > 0 else None
    return {'die_um': die, 'core_um2': round(core), 'macros_with_halo_um2': round(mac), 'logic_free_um2': round(free),
            'std_util_pct': round(util, 1) if util else None,
            'verdict': ('macros do not fit the core' if free <= 0 else
                        f'over-full ({util:.0f} %): tell the user (numbers), do not resize' if util > 70 else
                        f'tight ({util:.0f} %)' if util > 55 else f'fits ({util:.0f} %)')}


def _run_status(run_dir):
    """{node: STATUS} from `cbflow run status` (the table is logged on stderr)."""
    if not os.path.isdir(run_dir):
        return {}
    r = subprocess.run([CB, 'run', 'status'], cwd=run_dir, capture_output=True, text=True, timeout=300)
    return {m.group(2): m.group(1).strip() for m in re.finditer(
        r'\[(DONE|FAIL|RUN |RUN|RDY |RDY|BYP |BYP|INV |INV|PEND|WAIT)\s*\]\s+(\S+)', r.stdout + r.stderr)}


def _next_work(blockdir):
    k = 1
    while os.path.exists(os.path.join(blockdir, 'fp', str(k))):
        k += 1
    return os.path.join(blockdir, 'fp', str(k))


# ── inputs ─────────────────────────────────────────────────────────────────
@srv.tool('inputs', 'Floorplan inputs of a block: std-cell area, hard macros (size, pin sides, DL2), IO bits, the fixed '
          'die and its fit, tech, partitioning advice. Writes <work>/inputs.json.',
          {'block': {'type': 'string'}, 'phase': {'type': 'string'}, 'project': {'type': 'string'},
           'uc': {'type': 'string', 'description': 'FP user config (default <workarea>/<block>/uc_FP_openroad_<P>.tcl)'},
           'fp_run': {'type': 'string', 'description': 'FP run whose resolved config gives the tech values'},
           'work': {'type': 'string', 'description': 'work dir (default <workarea>/<block>/fp/<next n>)'},
           'rtl': {'type': 'string', 'description': 'RTL filelist for the partitioning advice (optional)'}},
          required=['block', 'phase'])
def inputs(a):
    ns = argparse.Namespace(block=a['block'], phase=a['phase'], project=a.get('project'),
                            uc=contained(a['uc']) if a.get('uc') else None,
                            fp_run=contained(a['fp_run']) if a.get('fp_run') else None)
    d, notes = _quiet(FI.collect, ns)
    blockdir = os.path.dirname(d['uc']) if d.get('uc') else ''
    work = contained(a.get('work') or _next_work(blockdir), must_exist=False)
    os.makedirs(work, exist_ok=True)
    json.dump(d, open(os.path.join(work, 'inputs.json'), 'w'), indent=1)
    s = d['synth']
    macros = [{'master': m['master'], 'kind': m['kind'], 'n': len(m['instances']), 'size': m.get('size'),
               'pins': m.get('pins'), 'pin_sides': m.get('pin_sides'), **({'dl2': True} if m.get('dl2') else {}),
               **({'lef': 'MISSING'} if not m.get('size') else {})} for m in d['macros']]
    die = _die(d['uc_fp'].get('fp(oss,fp,die_area)'))
    t = d['tech']
    part, _ = _quiet(FPP.partition, d, contained(a['rtl']) if a.get('rtl') else None)
    adv = [{'master': k['master'], 'share_pct': k['share_pct'], 'advice': k['advice']} for k in part['children'] if k['advice']]
    missing = [m['master'] for m in d['macros'] if not m.get('size')]
    return {'work': short(work), 'block': d['block'], 'phase': d['phase'], 'uc': short(d['uc']), 'lib_tag': d['lib_tag'],
            'hier': d['hier'], 'synth_release': short(d['synth_release']),
            'synth': {k: s.get(k) for k in ('std_area_um2', 'cells', 'ports', 'port_bits', 'register_arrays')},
            'macros': macros,
            'fixed_die': _fit(d, die) if die else 'NOT SET — ask the user for the die (or for permission to size)',
            'uc_fp': {k: (v if len(v) < 120 else v[:117] + '...') for k, v in d['uc_fp'].items()},
            'tech': {'site': t['site_width'], 'row': t['row_height'], 'rail_pitch': t['rail_pitch'],
                     'layers': ' '.join(f"{l['layer']}{l['dir']}{l['pitch_um']}" for l in t['routing_layers']),
                     'pdn': t.get('pdn_enable')},
            'fp_defaults': {k: d['fp_defaults'].get(k) for k in ('oss,fp,core_margin', 'oss,macro,halo', 'oss,fp,macro_channel')},
            'partition': {'advice': adv, 'rtl_hardening_candidates': len(part['rtl_hardening_candidates'])},
            **({'blocker': f'no LEF for {", ".join(missing)} in {d["lib_tag"]}: release the child and add it to the '
                           'tag (library-manager add) first'} if missing else {}),
            'notes': notes[:6]}


# ── estimate ───────────────────────────────────────────────────────────────
@srv.tool('estimate', 'Fixed die (default): the fit of macros + logic in it. resize=true (only when the user allowed '
          'resizing): sized candidates (util x aspect x arrangement) with their macro placement files.',
          {'work': {'type': 'string'}, 'resize': {'type': 'boolean'},
           'die': {'type': 'string', 'description': 'fixed die "x0 y0 x1 y1" when the uc has none (the user\'s)'},
           'util': {'type': 'string', 'description': 'resize: utilization targets, e.g. "30,45,60"'},
           'aspect': {'type': 'string', 'description': 'resize: H/W targets, e.g. "0.5,1,2"'},
           'target': {'type': 'number', 'description': 'resize: routing % the band is sized for (default 50)'},
           'min_band_rows': {'type': 'integer'}, 'top': {'type': 'integer', 'description': 'candidates shown (default 8)'}},
          required=['work'])
def estimate(a):
    work = contained(a['work'])
    d = _inputs(work)
    if not a.get('resize'):
        die = _die(a.get('die') or d['uc_fp'].get('fp(oss,fp,die_area)'))
        if not die:
            raise ToolError('no fixed die: ask the user for it (or for permission to size: resize=true)')
        f = _fit(d, die)
        return {'mode': 'fixed die', **f,
                'next': 'shortlist arrangements inside this die (macro columns / orientation / edges, pin sides, '
                        'channel widths, blockage choices) as placement files; pins(); probe_run()'}
    ns = argparse.Namespace(util=a.get('util') or '30,45,60', aspect=a.get('aspect') or '0.5,1,2', k=1.5,
                            min_band_rows=int(a.get('min_band_rows') or 20), target=float(a.get('target') or 50.0))
    doc, _ = _quiet(FE.estimate, d, ns, work)
    json.dump(doc, open(os.path.join(work, 'estimate.json'), 'w'), indent=1)
    rows = [{'n': n, 'arr': c['arrangement'], 'util': c['util_target'], 'aspect': c['aspect'],
             'die': f"{c['die_area'][2]:g}x{c['die_area'][3]:g}", 'band_um': c['logic_band_um'],
             'hv_pct': f"{c['routing']['util_h_pct']}/{c['routing']['util_v_pct']}", 'verdict': c['verdict'],
             **({'notes': f"{len(c['notes'])}: {c['notes'][0][:80]}"} if c['notes'] else {})}
            for n, c in enumerate(doc['candidates'])]
    h, secs = srv.store({'candidates': doc['candidates']}, ['candidates'])
    return {'mode': 'resize (user allowed)', 'estimate': short(os.path.join(work, 'estimate.json')),
            'placement_files': short(os.path.join(work, 'macro_placement_<n>.tcl')),
            'candidates': rows[:int(a.get('top') or 8)], 'total': len(rows), 'handle': h, 'sections': secs,
            'note': 'the model sizes and ranks; the probe decides — shortlist the recommended, one smaller, and the '
                    'hand-made floorplan if one exists'}


# ── pins ───────────────────────────────────────────────────────────────────
@srv.tool('pins', 'Port groups on a die edge (facing the parent core or opposite the macros) -> <work>/pins_<name>.tcl '
          'holding the fp(oss,pins,constraints) value for probe_run.',
          {'work': {'type': 'string'}, 'name': {'type': 'string', 'description': 'candidate name'},
           'die': {'type': 'string', 'description': '"x0 y0 x1 y1" um'},
           'arrangement': {'type': 'string', 'description': 'bottom_row | left_column | none'},
           'side': {'type': 'string', 'description': 'left | right | top | bottom (default from parent / arrangement)'},
           'parent_def': {'type': 'string', 'description': 'the parent\'s FP DEF (pins face its core centre)'}},
          required=['work', 'name', 'die'])
def pins(a):
    work = contained(a['work'])
    d = _inputs(work)
    if not re.fullmatch(r'[A-Za-z0-9_]+', a['name']):
        raise ToolError('name: letters, digits, _ only')
    doc, notes = _quiet(FPN.pins, d, a['die'], a.get('side'), contained(a['parent_def']) if a.get('parent_def') else None,
                        a.get('arrangement') or '')
    pf = os.path.join(work, f'pins_{a["name"]}.tcl')
    open(pf, 'w').write(doc['uc']['fp(oss,pins,constraints)'] + '\n')
    g = doc['groups']
    return {'pins_file': short(pf), 'side': doc['side'], 'why': doc['why'], 'edge_um': doc['edge_um'],
            'pins_um': doc['pins_um'], 'groups': len(g), 'bits': sum(x['bits'] for x in g),
            'regions': [f"{x['group']} {x['bits']}b {x['region']}" for x in g[:25]],
            'warnings': [n for n in notes if 'WARNING' in n]}


# ── probe_run ──────────────────────────────────────────────────────────────
PM_RE = re.compile(r'place_macro\s+-macro_name\s+\S+\s+-location\s+\{\s*-?[\d.]+\s+-?[\d.]+\s*\}\s+'
                   r'-orientation\s+(R0|R180|MX|MY)(\s+-exact)?\s*$')


def _cand_values(c, resize, work, fpwork=None, pending=None):
    """fp(oss,…) values of one candidate; placement_lines become <fpwork>/macro_placement_<name>.tcl
    (queued in pending, written only on confirm)."""
    vals = {}
    if c.get('placement_lines'):
        if c.get('placement'):
            raise ToolError(f'candidate {c.get("name")}: placement or placement_lines, not both')
        bad = [ln for ln in c['placement_lines'] if not PM_RE.match(ln.strip())]
        if bad:
            raise ToolError(f'not a place_macro line (R0 / R180 / MX / MY only): {bad[0][:120]}')
        pf = os.path.join(fpwork, f'macro_placement_{c["name"]}.tcl')
        pending[pf] = f'# floorplan candidate {c["name"]} (floorplan MCP)\n' + '\n'.join(
            ln.strip() for ln in c['placement_lines']) + '\n'
        vals[CAND_KEYS['placement']] = pf
    for k, v in c.items():
        if k in ('name', 'pins_file', 'placement_lines'):
            continue
        if k not in CAND_KEYS:
            raise ToolError(f'candidate {c.get("name")}: unknown key {k} (allowed: {", ".join(CAND_KEYS)}, pins_file)')
        if k == 'die_area' and not resize:
            raise ToolError('die_area per candidate only when the user allowed resizing (area rule): resize=true')
        vals[CAND_KEYS[k]] = v
    if c.get('pins_file'):
        vals[CAND_KEYS['pins']] = open(contained(c['pins_file'])).read().strip()
    pl = vals.get(CAND_KEYS['placement'])
    if pl and pl not in ('row',) and not (pending and pl in pending):
        if re.search(r'-location|\{\s*-?\d', pl):
            raise ToolError('fp(oss,macro,placement) is a place_macro FILE path, never coordinates (user 2026-12-07)')
        contained(pl if os.path.isabs(pl) else os.path.join(work, pl))
    return vals


@srv.tool('probe_run', 'Probe candidates in ONE FP run: uc_FP_<P>_cands.tcl (shared keys + probe stage), one branch per '
          'extra candidate (override files), export / release bypassed, run all — background. Without confirm: the preview.',
          dict({'work': {'type': 'string'}, 'run_name': {'type': 'string', 'description': 'default <p>_fp_cands'},
                'candidates': {'type': 'array', 'items': {'type': 'object'},
                               'description': '[{name, placement (place_macro file) | placement_lines [place_macro …], '
                                              'pins_file | pins, macro_channel, '
                                              'blockage_sides, open_channels, probe_density, halo[, die_area: resize only]}] '
                                              '— first = trunk; every candidate sets the same keys'},
                'shared': {'type': 'object', 'description': 'keys for the uc shared by all, e.g. {"fp(oss,macro,blockage_sides)": "edge"}'},
                'resize': {'type': 'boolean', 'description': 'true only when the user allowed resizing'}},
               **CONFIRM_SCHEMA), required=['work', 'candidates'])
def probe_run(a):
    work = contained(a['work'])
    d = _inputs(work)
    base = d['uc']
    blockdir = os.path.dirname(base)
    phase = d['phase']
    cands = a['candidates']
    if not cands:
        raise ToolError('no candidates')
    names = [c.get('name', '') for c in cands]
    if len(set(names)) != len(names) or not all(re.fullmatch(r'[A-Za-z0-9_]+', n) for n in names):
        raise ToolError('candidate names: unique, letters / digits / _')
    resize = bool(a.get('resize'))
    pending = {}
    vals = [_cand_values(c, resize, blockdir, work, pending) for c in cands]
    keys = set(vals[0])
    for n, v in zip(names, vals):
        if set(v) != keys:
            raise ToolError(f'candidate {n} sets {sorted(v)}, the trunk {sorted(keys)}: every candidate file sets the '
                            'same keys (no branch inherits the trunk\'s values)')
    shared = dict(a.get('shared') or {})
    for k in shared:
        if not k.startswith(('fp(oss,', 'project(pdn')) or k in keys:
            raise ToolError(f'shared key {k}: fp(oss,…) keys only, and not one the candidates set')
        if k == CAND_KEYS['die_area'] and not resize:
            raise ToolError('die_area: the die is fixed (the uc\'s) unless the user allowed resizing')
    if not resize and not _die(FI.tcl_sets(base).get('fp(oss,fp,die_area)')) and not _die(d['uc_fp'].get('fp(oss,fp,die_area)')):
        raise ToolError(f'{short(base)} has no fp(oss,fp,die_area): ask the user for the fixed die first')
    rn = a.get('run_name') or f'{phase.lower()}_fp_cands'
    ucname = f'uc_FP_{phase}_cands.tcl' if not a.get('run_name') else f'uc_FP_{phase}_{rn}.tcl'
    design = d['block']
    rd = f'{phase}_run_FP_{design}_{rn}'
    drop = ['flow(run_name)', 'fp(oss,probe,enable)', 'fp(dependencies,probe1)'] + list(shared) + sorted(keys)
    kept = [ln for ln in open(base).read().splitlines()
            if not any(re.match(rf'\s*set\s+{re.escape(k)}\s', ln) for k in drop)]
    extra = [f'set flow(run_name)               "{rn}"'] + [f'set {k:<32} {_tcl(v)}' for k, v in shared.items()] + \
            ['lappend fp(stages)               probe1', 'set fp(dependencies,probe1)      {powerplan1}',
             'set fp(oss,probe,enable)         true']
    uc_txt = '\n'.join(kept + ['', '# floorplan skill: candidate probe run (per-candidate keys in setup/override_config*.tcl)']
                       + extra) + '\n'
    ovr = {}
    for i, (n, v) in enumerate(zip(names, vals)):
        f = 'override_config.tcl' if i == 0 else f'override_config.{n}.tcl'
        ovr[f] = f'# floorplan candidate {n}\n' + ''.join(f'set {k:<32} {_tcl(x)}\n' for k, x in v.items())
    nb = len(cands)
    byp = ','.join(f'export_data{k},release_data{k}' for k in range(1, nb + 1))
    cmds = [f'cd <workarea> && cbflow workspace create --config {ucname}', f'cd {rd}']
    cmds += [f'cbflow run create-branch --branch {n} --from floorplan1' for n in names[1:]]
    cmds += [f'copy {", ".join(ovr)} into {rd}/setup/', f'cbflow run bypass --stages {byp}', 'cbflow run all']
    exists = os.path.isdir(os.path.join(blockdir, rd))
    pv = confirm_or_preview(a, {
        'user_config': {ucname: {'copy_of': short(base), 'drop': drop, 'append': extra}},
        'override_files': {f: {k: (str(x) if len(str(x)) <= 160 else f'{str(x)[:100]} … ({len(str(x))} chars)')
                               for k, x in v.items()} for f, v in zip(ovr, vals)},
        'in': short(blockdir), 'run': rd, 'commands': cmds,
        **({'placement_files': {short(f): f'{t.count(chr(10)) - 1} place_macro lines' for f, t in pending.items()}}
           if pending else {}),
        'note': 'exploration: export / release bypassed (no FP_EXIT); the die stays fixed' + (' (resize allowed)' if resize else ''),
        **({'warning': f'{rd} exists: change run_name, or refine() its candidates'} if exists else {})})
    if pv:
        return pv
    if exists:
        raise ToolError(f'{rd} exists — another run_name, or refine()')
    for f, t in pending.items():
        open(f, 'w').write(t)
    open(os.path.join(blockdir, ucname), 'w').write(uc_txt)
    for f, txt in ovr.items():
        open(os.path.join(work, f'{rn}.{f}'), 'w').write(txt)
    sh, log = os.path.join(work, f'probe_{rn}.sh'), os.path.join(work, f'probe_{rn}.log')
    body = ['#!/bin/bash', 'set -o pipefail', f'cd "{blockdir}"',
            f'"{CB}" workspace create --config {ucname} || {{ echo "FAILED create"; exit 1; }}',
            f'cd "{rd}" || exit 1', f'echo "RUN_DIR {rd}"']
    body += [f'"{CB}" run create-branch --branch {n} --from floorplan1 || {{ echo "FAILED branch {n}"; exit 1; }}'
             for n in names[1:]]
    body += [f'cp "{os.path.join(work, f"{rn}.{f}")}" "setup/{f}"' for f in ovr]
    body += [f'"{CB}" run bypass --stages {byp} || {{ echo "FAILED bypass"; exit 1; }}',
             f'"{CB}" run all || {{ echo "FAILED {rd}"; exit 1; }}', f'echo "DONE {rd}"', 'echo CHAIN_DONE']
    open(sh, 'w').write('\n'.join(body) + '\n')
    os.chmod(sh, 0o755)
    p = subprocess.Popen(['bash', sh], stdout=open(log, 'w'), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         start_new_session=True)
    st = os.path.join(work, 'fp_state.json')
    s = json.load(open(st)) if os.path.isfile(st) else {}
    s[rd] = {'pid': p.pid, 'log': log, 'candidates': names, 'reason': a['reason'], 'resize': resize}
    json.dump(s, open(st, 'w'), indent=1)
    return {'status': 'started', 'pid': p.pid, 'run': short(os.path.join(blockdir, rd)), 'log': short(log),
            'next': 'status(run) until done, then compare(runs=[run], work)'}


# ── refine ─────────────────────────────────────────────────────────────────
@srv.tool('refine', 'Change one candidate\'s floorplan keys in its override file, retrace its branch (floorplan<N> and '
          'downstream; bypasses kept) and run all — background. Without confirm: the preview.',
          dict({'run': {'type': 'string', 'description': 'the candidates FP run'},
                'candidate': {'type': 'string', 'description': 'branch name, or "trunk"'},
                'set': {'type': 'object', 'description': 'short keys (placement, pins, macro_channel, blockage_sides, '
                                                        'open_channels, probe_density, halo[, die_area: resize only]) -> value'},
                'pins_file': {'type': 'string'},
                'placement_lines': {'type': 'array', 'items': {'type': 'string'}, 'description': 'new place_macro lines'},
                'resize': {'type': 'boolean'}},
               **CONFIRM_SCHEMA), required=['run', 'candidate'])
def refine(a):
    run = contained(a['run'])
    cands = {lab: fpn for lab, _pn, _pp, fpn in CF.candidates(run)}
    lab = a['candidate']
    if lab not in cands:
        raise ToolError(f'no candidate {lab} in this run (have: {", ".join(cands)})')
    f = os.path.join(run, 'setup', 'override_config.tcl' if lab == 'trunk' else f'override_config.{lab}.tcl')
    c = dict(a.get('set') or {}, name=lab)
    if a.get('pins_file'):
        c['pins_file'] = a['pins_file']
    pending = {}
    if a.get('placement_lines'):
        c['placement_lines'] = a['placement_lines']
        rnd = 1
        while os.path.exists(os.path.join(run, 'setup', f'macro_placement_{lab}_r{rnd}.tcl')):
            rnd += 1
        c['name'] = f'{lab}_r{rnd}'
    new = _cand_values(c, bool(a.get('resize')), os.path.dirname(run), os.path.join(run, 'setup'), pending)
    if not new:
        raise ToolError('nothing to set')
    cur = FI.tcl_sets(f)
    uc = FI.tcl_sets(os.path.join(run, 'setup', 'user_config.tcl'))
    others = [os.path.join(run, 'setup', 'override_config.tcl' if l == 'trunk' else f'override_config.{l}.tcl')
              for l in cands if l != lab]
    missing_elsewhere = [k for k in new if k not in cur and any(k not in FI.tcl_sets(o) for o in others)]
    lines = [ln for ln in (open(f).read().splitlines() if os.path.isfile(f) else [])
             if not any(re.match(rf'\s*set\s+{re.escape(k)}\s', ln) for k in new)]
    txt = '\n'.join(lines + [f'set {k:<32} {_tcl(v)}' for k, v in new.items()]) + '\n'
    fpn = cands[lab]
    pv = confirm_or_preview(a, {'file': short(f), 'set': {k: (str(v)[:200]) for k, v in new.items()},
                                'was': {k: cur.get(k, uc.get(k, '(unset)') + ' (user_config)' if k in uc else '(unset)')[:200]
                                        for k in new},
                                'commands': [f'cbflow run retrace --from {fpn}', 'cbflow run all'],
                                **({'warning': f'{missing_elsewhere} not set in the other candidates\' files: they '
                                               'would inherit the trunk value — set it there too'} if missing_elsewhere else {})})
    if pv:
        return pv
    for pf, t in pending.items():
        open(pf, 'w').write(t)
    open(f, 'w').write(txt)
    log = os.path.join(run, f'refine_{lab}.log')
    p = subprocess.Popen(['bash', '-c', f'"{CB}" run retrace --from {fpn} && "{CB}" run all && echo CHAIN_DONE || echo FAILED'],
                         cwd=run, stdout=open(log, 'w'), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         start_new_session=True)
    return {'status': 'started', 'pid': p.pid, 'log': short(log), 'next': 'status(run), then compare'}


# ── status ─────────────────────────────────────────────────────────────────
@srv.tool('status', 'Node states of an FP (candidates) run; first error of a failed node; the probe nodes done.',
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
        out['note'] = 'no status yet (run not created, or the chain failed before: see the probe_*.log in the work dir)'
    return out


# ── compare ────────────────────────────────────────────────────────────────
@srv.tool('compare', 'Every candidate of the FP run(s): die, probe usage / overflow / wirelength, floorplan rules '
          '(fp_check) -> the recommendation: fixed die = 0 overflow + rules PASS, least usage (resize: smallest die).',
          {'runs': {'type': 'array', 'items': {'type': 'string'}}, 'work': {'type': 'string', 'description': 'for inputs.json (rules)'},
           'die': {'type': 'string', 'description': 'fixed die "x1,y1" (default the trunk\'s)'},
           'resize': {'type': 'boolean', 'description': 'only when the user allowed resizing'}},
          required=['runs'])
def compare(a):
    runs = [contained(r) for r in a['runs']]
    inp = os.path.join(contained(a['work']), 'inputs.json') if a.get('work') else None
    if inp and not os.path.isfile(inp):
        raise ToolError(f'{short(inp)} missing — inputs first')
    doc, _ = _quiet(CF.compare, runs, inp, a.get('die'), bool(a.get('resize')))
    if a.get('work'):
        json.dump(doc, open(os.path.join(contained(a['work']), 'compare.json'), 'w'), indent=1)
    rows = []
    for x in doc['runs']:
        p = x['probe'] or {}
        o = {'candidate': x['run'], 'nodes': f"{x['floorplan_node']}/{x['powerplan_node']}/{x['probe_node']}",
             'die': x['die'][2:] if x['die'] else None, 'area_um2': x['die_area_um2'],
             'usage_pct': p.get('total_usage_pct'), 'overflow': p.get('total_overflow'),
             'gpl_overflow': p.get('placement_overflow'), 'wl_m': round(p['wirelength_um'] / 1e6, 2) if p.get('wirelength_um') else None}
        if not p:
            o['probe'] = 'no probe.rpt (not run / disabled)'
        if 'rules' in x:
            v = [r for r in x['rule_violations'] if not r.startswith('...')]
            o['rules'] = x['rules']
            if v:
                o['violations'] = len(v) if not x['rule_violations'][-1].startswith('...') else f'{len(v)}+'
                o['first'] = [r[:140] for r in v[:3]]
        if not a.get('resize') and not x.get('fixed_die_ok'):
            o['die_mismatch'] = 'DIE≠ (never recommended: the die is fixed)'
        if p.get('layers'):
            o['hot_layers'] = {k: v for k, v in sorted(p['layers'].items(), key=lambda kv: -kv[1])[:2]}
        rows.append(o)
    h, secs = srv.store(doc, ['runs'])
    return {'fixed_die': doc['fixed_die'], 'candidates': rows, 'recommended': doc['recommended'], 'why': doc['why'],
            'handle': h, 'sections': secs,
            'next': 'look at it (probe placement / SmartGrid Floorplan tab with blockages) before proposing; overflow '
                    '> 0 -> refine inside the die (macros, channels, pins, density), at most 3 rounds'}


if __name__ == '__main__':
    srv.serve()
