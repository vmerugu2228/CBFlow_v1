#!/usr/bin/env python3
"""Full-chip planning inputs of a CBflow chip top (open-source flow), read-only.

    fce_inputs.py --project <p> --phase <P> [--top <block>] [--uc <top uc_FP_*.tcl>] [--fp-run <FP run>]
                  [--resize <b1,b2>] [--sta <STA reports dir>] [-o fce_inputs.json] [--fp-inputs inputs.json]

The top = the project(design_hierarchy) block with no parent (or --top). Reuses the
floorplan skill's fp_inputs.collect for the top (uc, SYNTH release, library tag,
child LEFs, tech from a resolved FP run) and for each child (its own SYNTH
release std-cell area, target utilization, hard macros). Adds:
  die       the top's FIXED die fp(oss,fp,die_area) (uc); missing -> ask the user
  children  per child: LEF size (hardened) or the size its utilization needs:
            required core = std area / (fp(oss,fp,core_utilization) / 100)
                            + sum (w + 2 halo) (h + 2 halo) of its hard macros
            achieved utilization of a LEF-sized child; DL2 (rail pitch, R0)
  timing    setup views (mmmc_scenario_sets(setup) -> analysis_views lib_set_ref /
            rc_corner), the stdcell lib per view (tech(<trk>,lib,<set>,timing)), the
            repeater cell (tech(<trk>,buffer_cell)), wire RC (tech(<stack>,layer_rc,<rc>),
            layer tech(<stack>,wire_rc_signal_layer)), mmmc_config(timing_derate_late,
            max_transition), each child's timing model (library tag
            tech(block,<b>,lib,<set>)) or SDC budget (tech(block,<b>,sdc)), the top SDC
  sta       the newest STA release of the top (reports/sta) for criticality
Every missing value is listed under `missing` with the variable and the file to
set it in — nothing is defaulted.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
FP_SCRIPTS = os.path.join(ROOT, '.claude', 'skills', 'floorplan', 'scripts')
sys.path[:0] = [HERE, FP_SCRIPTS]
import fp_inputs as FI  # noqa: E402  (floorplan skill: uc / SYNTH / tag / tech collection)
import fce_lib  # noqa: E402
import fce_connect  # noqa: E402


def hierarchy(project):
    """{block: {'level','parent','children'}} of a project (global project config)."""
    g = os.path.join(ROOT, 'global', 'config', 'project', project, 'v1.0.0', f'{project}_config.tcl')
    if not os.path.isfile(g):
        raise ValueError(f'fce_inputs: no project config {g}')
    r = subprocess.run(['tclsh'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
                       input=f'catch {{source {{{g}}}}}\nif {{[info exists project(design_hierarchy)]}} '
                             '{puts $project(design_hierarchy)}\n')
    if not r.stdout.strip():
        raise ValueError(f'fce_inputs: project(design_hierarchy) not set in {g}')
    out = {}
    for b, e in FI.tcl_dict(r.stdout).items():
        d = FI.tcl_dict(e)
        out[b] = {'level': d.get('level', ''), 'parent': d.get('parent', ''),
                  'children': FI.tcl_list(d.get('children', ''))}
    return out


def top_of(hier):
    tops = [b for b, e in hier.items() if not e['parent']]
    if len(tops) != 1:
        raise ValueError(f'fce_inputs: {len(tops)} blocks without a parent in project(design_hierarchy) '
                         f'({tops}): pass --top')
    return tops[0]


def lef_pin_dirs(path, macro):
    """{port_base: direction} of a LEF macro's signal pins."""
    out = {}
    if not path or not os.path.isfile(path):
        return out
    t = fce_lib.read(path)
    m = re.search(r'^MACRO\s+%s\b(.*?)^END\s+%s\b' % (re.escape(macro), re.escape(macro)), t, re.S | re.M)
    for name, body in re.findall(r'^\s*PIN\s+(\S+)(.*?)^\s*END\s+\1', m.group(1) if m else '', re.S | re.M):
        if re.search(r'USE\s+(POWER|GROUND)', body):
            continue
        d = re.search(r'DIRECTION\s+(\w+)', body)
        out[re.sub(r'\[\d+\]$', '', name)] = d.group(1).lower() if d else 'inout'
    return out


def lef_pin_rects(path, macro):
    """{pin: (cx, cy)} centres of a LEF macro's signal pins (current pin positions)."""
    out = {}
    if not path or not os.path.isfile(path):
        return out
    t = fce_lib.read(path)
    m = re.search(r'^MACRO\s+%s\b(.*?)^END\s+%s\b' % (re.escape(macro), re.escape(macro)), t, re.S | re.M)
    for name, body in re.findall(r'^\s*PIN\s+(\S+)(.*?)^\s*END\s+\1', m.group(1) if m else '', re.S | re.M):
        if re.search(r'USE\s+(POWER|GROUND)', body):
            continue
        r = re.search(r'RECT\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)', body)
        if r:
            x0, y0, x1, y1 = (float(v) for v in r.groups())
            out[name] = ((x0 + x1) / 2, (y0 + y1) / 2)
    return out


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _die(s):
    nums = [float(x) for x in re.findall(r'-?[\d.]+', s or '')]
    return nums if len(nums) == 4 else None


def _fpkey(d, key, missing, where):
    """fp(oss,…) value: the block's uc, else the FP node-config default; missing -> listed."""
    v = d['uc_fp'].get(f'fp({key})')
    src = 'uc'
    if v is None:
        v = d['fp_defaults'].get(key)
        src = 'FP_openroad_config.tcl'
    if v is None:
        missing.append({'what': f'fp({key})', 'where': where})
    return v, src


def child_info(c, project, phase, resize, missing):
    """Planning facts of one child block (c = a macro entry of the top's fp_inputs doc)."""
    info = {'master': c['master'], 'insts': c['instances'], 'inst': c['instances'][0] if c['instances'] else '',
            'dl2': bool(c.get('dl2')), 'lef': c.get('lef'), 'lef_size': c.get('size'),
            'lef_pin_sides': c.get('pin_sides'), 'lef_pins': c.get('pins'), 'resize_allowed': c['master'] in resize}
    try:
        cd = FI.collect(argparse.Namespace(block=c['master'], phase=phase, project=project, uc=None, fp_run=None))
    except (ValueError, OSError, StopIteration) as e:
        cd = None
        info['collect_error'] = str(e)[:300]
    if cd:
        info['uc'] = cd['uc']
        info['std_area_um2'] = cd['synth'].get('std_area_um2')
        util, _src = cd['uc_fp'].get('fp(oss,fp,core_utilization)'), 'uc'
        info['target_util_pct'] = _num(util)
        info['uc_die'] = _die(cd['uc_fp'].get('fp(oss,fp,die_area)'))
        halo = _num(cd['uc_fp'].get('fp(oss,macro,halo)') or cd['fp_defaults'].get('oss,macro,halo'))
        margin = _num(cd['uc_fp'].get('fp(oss,fp,core_margin)') or cd['fp_defaults'].get('oss,fp,core_margin'))
        info['core_margin'] = margin
        macros = [{'master': m['master'], 'n': max(len(m['instances']), 1), 'size': m.get('size')} for m in cd['macros']]
        info['macros'] = macros
        nolef = [m['master'] for m in macros if not m['size']]
        if nolef:
            missing.append({'what': f'LEF of {", ".join(nolef)} (inside {c["master"]})', 'where': f'library tag {cd["lib_tag"]}'})
        mac = sum((m['size'][0] + 2 * halo) * (m['size'][1] + 2 * halo) * m['n'] for m in macros if m['size']) \
            if halo is not None else None
        info['macro_area_um2'] = round(mac, 1) if mac is not None else None
        if info['target_util_pct'] is None and not info['lef_size']:
            missing.append({'what': 'fp(oss,fp,core_utilization)', 'where': cd['uc'] or f'uc_FP_openroad_{phase}.tcl of {c["master"]}',
                            'why': f'{c["master"]} has no LEF: its size comes from its utilization — ask the user'})
        if info['std_area_um2'] is not None and info['target_util_pct'] and mac is not None:
            info['required_core_um2'] = round(info['std_area_um2'] / (info['target_util_pct'] / 100.0) + mac, 1)
        if info['lef_size'] and margin is not None and info['std_area_um2'] is not None and mac is not None:
            w, h = info['lef_size']
            core = (w - 2 * margin) * (h - 2 * margin)
            info['lef_core_um2'] = round(core, 1)
            info['achieved_util_pct'] = round(100 * info['std_area_um2'] / (core - mac), 2) if core > mac else None
    elif not info['lef_size']:
        missing.append({'what': f'{c["master"]}: neither a LEF in the tag nor its own inputs', 'where': info['collect_error']})
    info['port_dirs'] = lef_pin_dirs(c.get('lef'), c['master'])
    pins = lef_pin_rects(c.get('lef'), c['master'])
    info['port_names'] = sorted(pins)
    if info['lef_size']:                                    # current pin side per port (LEF), for the re-pin diff
        sides = {}
        w, h = info['lef_size']
        for n, (x, y) in pins.items():
            d = {'left': x, 'right': w - x, 'bottom': y, 'top': h - y}
            sides.setdefault(re.sub(r'\[\d+\]$', '', n), []).append(min(d, key=d.get))
        info['lef_port_sides'] = {k: max(set(v), key=v.count) for k, v in sides.items()}
    if info['resize_allowed'] or not info['lef_size']:
        info['sizing'] = 'resize (user allowed)' if info['resize_allowed'] else \
            ('fixed (uc die_area)' if info.get('uc_die') else 'planned (from utilization)')
    else:
        info['sizing'] = 'fixed (LEF)'
    return info


def current_placement(val, blockdir):
    """{inst: [x, y, orient]} of the top's present fp(oss,macro,placement): a place_macro file, or the
    legacy inline {inst x y orient ...} list (reported so the user can move it to a file)."""
    if not val or val == 'row':
        return None
    p = val if os.path.isabs(val) else os.path.join(blockdir, val)
    out = {}
    if os.path.isfile(p):
        for m in re.finditer(r'place_macro\s+-macro_name\s+(\S+)\s+-location\s+\{\s*(-?[\d.]+)\s+(-?[\d.]+)\s*\}'
                             r'\s+-orientation\s+(\S+)', fce_lib.read(p)):
            out[m.group(1)] = [float(m.group(2)), float(m.group(3)), m.group(4)]
        return {'source': p, 'insts': out} if out else None
    toks = FI.tcl_list(val)
    if len(toks) % 4 == 0 and toks:
        for i in range(0, len(toks), 4):
            try:
                out[toks[i]] = [float(toks[i + 1]), float(toks[i + 2]), toks[i + 3]]
            except ValueError:
                return None
        return {'source': 'inline coordinates in fp(oss,macro,placement) (should be a place_macro file)', 'insts': out}
    return None


def newest_sta(rel_root, phase, top):
    dirs = [d for d in glob.glob(os.path.join(rel_root, phase, top, 'STA', '*', 'reports', 'sta'))
            if glob.glob(os.path.join(d, '*', 'setup.rpt'))]
    return max(dirs, key=os.path.getmtime) if dirs else None


def collect(project, phase, top=None, uc=None, fp_run=None, resize=(), sta=None):
    missing = []
    hier = hierarchy(project)
    top = top or top_of(hier)
    if top not in hier:
        raise ValueError(f'fce_inputs: {top} not in project(design_hierarchy) of {project}')
    _p, wa_root, rel_root = FI.project_paths(top, project)
    if not fp_run:                         # the top's own FP run of the phase first (its library tag / tech)
        own = [r for r in glob.glob(os.path.join(wa_root, top, f'{phase}_run_FP_*'))
               if os.path.isfile(os.path.join(r, 'work', 'FP', 'floorplan1', 'run', 'config.tcl'))]
        fp_run = max(own, key=os.path.getmtime) if own else None
    d = FI.collect(argparse.Namespace(block=top, phase=phase, project=project, uc=uc, fp_run=fp_run))
    run = d['tech']['resolved_from']
    cfg = FI.resolved(run, 'floorplan1', arrays=('tech', 'project', 'fp', 'mmmc_scenario_sets', 'analysis_views',
                                                 'mmmc_config'))
    g = cfg.get
    where_uc = d['uc'] or f'<workarea>/{top}/uc_FP_openroad_{phase}.tcl'
    die = _die(d['uc_fp'].get('fp(oss,fp,die_area)'))
    if not die:
        missing.append({'what': 'fp(oss,fp,die_area)', 'where': where_uc,
                        'why': 'the top die is fixed by default and never picked by the skill — ask the user'})
    margin, _ = _fpkey(d, 'oss,fp,core_margin', missing, where_uc)
    halo, halo_src = _fpkey(d, 'oss,macro,halo', missing, where_uc)
    chan, _ = _fpkey(d, 'oss,fp,macro_channel', missing, where_uc)
    hl, _ = _fpkey(d, 'oss,pins,hor_layer', missing, where_uc)
    vl, _ = _fpkey(d, 'oss,pins,ver_layer', missing, where_uc)
    top_util = _num(d['uc_fp'].get('fp(oss,fp,core_utilization)'))
    if top_util is None:
        missing.append({'what': 'fp(oss,fp,core_utilization)', 'where': where_uc,
                        'why': 'the top-level glue logic needs its target utilization — ask the user'})
    t = d['tech']
    site, row = t['site_width'], t['row_height']
    core = None
    if die and margin is not None:
        m = float(margin)
        mx = -(-m // site) * site if site else m          # the flow snaps the margin to the site / row grid
        my = -(-m // row) * row if row else m
        core = [die[0] + mx, die[1] + my, die[2] - mx, die[3] - my]
    # children (hard blocks of the top)
    kids = [c for c in d['macros'] if c['kind'] == 'block']
    children = []
    for c in kids:
        ci = child_info(c, project, phase, set(resize), missing)
        children.append(ci)
    # timing data
    stack, trk = g('project(metal_stack)', ''), g('tech(track)', '')
    views = g('mmmc_scenario_sets(setup)', '').split()
    if not views:
        missing.append({'what': 'mmmc_scenario_sets(setup)', 'where': f'global/config/project/{project}/v1.0.0/mmmc_config.tcl'})
    vlist = []
    for v in views:
        av = FI.tcl_dict(g(f'analysis_views({v})', ''))
        ls, rc = av.get('lib_set_ref'), av.get('rc_corner')
        lib = g(f'tech({trk},lib,{ls},timing)')
        lrc = FI.tcl_dict(g(f'tech({stack},layer_rc,{rc})', ''))
        ent = {'view': v, 'lib_set': ls, 'rc_corner': rc, 'stdcell_lib': lib,
               'layer_rc': {k: [float(x) for x in FI.tcl_list(val)] for k, val in lrc.items()}}
        if not lib:
            missing.append({'what': f'tech({trk},lib,{ls},timing)', 'where': 'library tag lib_config.tcl'})
        if not lrc:
            missing.append({'what': f'tech({stack},layer_rc,{rc})', 'where': 'tech_config.tcl'})
        vlist.append(ent)
    buf = g(f'tech({trk},buffer_cell)')
    if not buf:
        missing.append({'what': f'tech({trk},buffer_cell)', 'where': 'tech_config.tcl'})
    wlayer = g(f'tech({stack},wire_rc_signal_layer)')
    if not wlayer:
        missing.append({'what': f'tech({stack},wire_rc_signal_layer)', 'where': 'tech_config.tcl'})
    derate, maxtr = _num(g('mmmc_config(timing_derate_late)')), _num(g('mmmc_config(max_transition)'))
    for k, v in (('mmmc_config(timing_derate_late)', derate), ('mmmc_config(max_transition)', maxtr)):
        if v is None:
            missing.append({'what': k, 'where': f'global/config/project/{project}/v1.0.0/mmmc_config.tcl'})
    # child timing views from the top's library tag
    bc = d.get('blocks_config') or ''
    tagdir = os.path.dirname(bc) if bc else ''
    blk = {k: v.replace('$_lib_tag_dir', tagdir).replace('${_lib_tag_dir}', tagdir) for k, v in FI.tcl_sets(bc).items()}
    for ci in children:
        ci['libs'] = {e['lib_set']: blk.get(f'tech(block,{ci["master"]},lib,{e["lib_set"]})') for e in vlist}
        ci['sdc'] = blk.get(f'tech(block,{ci["master"]},sdc)')
        if not any(ci['libs'].values()) and not ci['sdc']:
            missing.append({'what': f'timing model or SDC of {ci["master"]}', 'where': f'library tag {d["lib_tag"]}',
                            'why': 'its connections stay untimed'})
    # top SDC + ports
    sdc_path = os.path.join(d['synth_release'], 'sdc', f'{top}.sdc')
    nl = fce_connect.read_netlist(d['netlist'], top)
    ins = [p for p, i in nl['ports'].items() if i['dir'] == 'input']
    outs = [p for p, i in nl['ports'].items() if i['dir'] != 'input']
    sd = {'clocks': {}, 'uncertainty': None, 'input_delay': {}, 'output_delay': {}, 'false_from': []}
    if os.path.isfile(sdc_path):
        sd = fce_lib.sdc(sdc_path, ins, outs)
    else:
        missing.append({'what': f'top SDC {sdc_path}', 'where': 'the SYNTH release', 'why': 'no clock period'})
    pers = [c['period'] for c in sd['clocks'].values() if c.get('period')]
    sd['period'] = min(pers) if pers else None
    if len(pers) > 1:
        sd['note'] = 'several clocks: the smallest period is used for every inter-block route'
    stadir = sta or newest_sta(rel_root, phase, top)
    cur = current_placement(d['uc_fp'].get('fp(oss,macro,placement)'), os.path.join(wa_root, top))
    top_std = d['synth'].get('std_area_um2')
    doc = {'project': project, 'phase': phase, 'top': top, 'uc': d['uc'], 'workarea': os.path.join(wa_root, top),
           'release_root': rel_root, 'lib_tag': d['lib_tag'], 'hier': hier, 'netlist': d['netlist'],
           'synth_release': d['synth_release'], 'die': die, 'core': core, 'core_margin': _num(margin),
           'halo': _num(halo), 'halo_src': halo_src, 'macro_channel': _num(chan),
           'top_util_pct': top_util, 'top_std_area_um2': top_std,
           'top_logic_um2': round(top_std / (top_util / 100.0), 1) if top_std is not None and top_util else None,
           'tech': {'site': site, 'row': row, 'grid': t['manufacturing_grid'], 'rail_pitch': t['rail_pitch'],
                    'stack': stack, 'track': trk, 'routing_layers': t['routing_layers'],
                    'pin_layers': {'h': hl, 'v': vl}},
           'children': children,
           'timing': {'views': vlist, 'buffer_cell': buf, 'wire_layer': wlayer, 'derate_late': derate,
                      'max_transition': maxtr},
           'stdcell_lib': vlist[0]['stdcell_lib'] if vlist else None,
           'sdc': sd, 'sdc_path': sdc_path, 'sta_reports': stadir,
           'current_placement': cur, 'missing': missing, 'resolved_from': run}
    if d['lib_tag'] != g('project(lib_config_tag)'):
        doc['warning'] = (f'resolved FP run {run} uses library tag {g("project(lib_config_tag)")}, the uc {d["lib_tag"]}: '
                          'stdcell libs come from the run')
    return doc, d


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--project', required=True)
    ap.add_argument('--phase', required=True)
    ap.add_argument('--top', help='default: the design_hierarchy block without a parent')
    ap.add_argument('--uc', help='the top\'s FP user config (default <workarea>/<top>/uc_FP_openroad_<P>.tcl)')
    ap.add_argument('--fp-run', help='FP run whose resolved config gives the tech values')
    ap.add_argument('--resize', default='', help='children the user allowed to resize (comma list)')
    ap.add_argument('--sta', help='STA reports dir of the top (default: newest STA release)')
    ap.add_argument('-o', '--output')
    ap.add_argument('--fp-inputs', help='also write the floorplan-skill inputs document of the top here')
    a = ap.parse_args()
    try:
        doc, fpd = collect(a.project, a.phase, a.top, a.uc, a.fp_run,
                           [x for x in a.resize.split(',') if x], a.sta)
    except (ValueError, OSError) as e:
        sys.exit(str(e))
    s = json.dumps(doc, indent=1)
    if a.output:
        open(a.output, 'w').write(s + '\n')
    else:
        print(s)
    if a.fp_inputs:
        open(a.fp_inputs, 'w').write(json.dumps(fpd, indent=1) + '\n')
    for m in doc['missing']:
        print(f'fce_inputs: MISSING {m["what"]} ({m["where"]})', file=sys.stderr)


if __name__ == '__main__':
    main()
