#!/usr/bin/env python3
"""RTL timing triage for a CBflow block (open-source flow): which RTL chains make the
critical paths, per module, before (or instead of) a placed run.

    rtt.py run     <block> --phase P [--project p] [--synth-run DIR] [--filelist F] [--sdc S]
                   [--lib-set LS] [--tag NAME]
    rtt.py report  <work dir> [--families N] [--paths N]
    rtt.py path    <work dir> --from <inst|pin> [--to <inst|pin>] [--through <pin>]
    rtt.py compare <work dir A> <work dir B>

run       synthesizes the RTL with the module hierarchy kept (yosys-slang --keep-hierarchy for
          SystemVerilog), mapped like the SYNTH flow (dfflibmap + abc on the setup corner's
          library, the track's dont-use cells), buffers it (OpenROAD repair_design, no
          placement) and times it with the block's SDC (OpenSTA): violating endpoints,
          the worst path per endpoint, the buffered flat netlist. Inputs come from a
          resolved SYNTH run of the block (newest <phase>_run_SYNTH_<block>_* unless
          --synth-run): libraries, LEFs, dont-use, SDC, RTL filelist; --filelist / --sdc
          point at RTL that has no run yet (e.g. inputs/<p>/<b>/<next phase>/<b>.f).
          Corner: the first setup scenario of mmmc(place) (or --lib-set). Work dir:
          <workarea>/<block>/timing/<tag> (default <phase>_<yyyymmdd_hhmm>).
report    families (start module -> end module: endpoints, worst slack, an example with
          RTL flop names) and the worst path of each distinct module sequence as
          delay per module, with flags: unbuffered fanout (an artefact of buffering
          without placement), ripple carry (majority-cell chains), macro output on the
          falling clock edge, slow cells (lpflow) the flow does not use.
path      one path between named cells / pins, as module segments.
compare   WNS / TNS / violating endpoints / families of two work dirs (fix rounds).

Nothing here creates CBflow runs or edits configs: the work dir holds the analysis only.
"""
import argparse
import collections
import datetime
import glob
import json
import os
import re
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))
OSS = os.path.join(ROOT, 'global', 'bin', 'cbflow-oss')


def die(msg):
    sys.exit(f'rtt: {msg}')


# ---------------------------------------------------------------------------- inputs
def project_paths(block, project):
    """(project, workarea root) of the project whose design_hierarchy has the block."""
    names = [project] if project else sorted(os.listdir(os.path.join(ROOT, 'global', 'config', 'project')))
    found = []
    for p in names:
        g = os.path.join(ROOT, 'global', 'config', 'project', p, 'v1.0.0', f'{p}_config.tcl')
        if not os.path.isfile(g):
            continue
        ov = sorted(glob.glob(os.path.join(ROOT, '*', 'config', 'project', p, 'v1.0.0', f'{p}_*_config.tcl')))
        srcs = ' '.join('{%s}' % f for f in [g] + ov)
        r = subprocess.run(['tclsh'], capture_output=True, text=True, input=(
            f'foreach f {{{srcs}}} {{ catch {{ source $f }} }}\n'
            'if {![info exists project(design_hierarchy)] || ![info exists project(workarea_path)]} exit\n'
            f'if {{![dict exists $project(design_hierarchy) {block}]}} exit\n'
            'puts $project(workarea_path)\n'))
        if r.stdout.strip():
            found.append((p, r.stdout.strip()))
    if len(found) != 1:
        die(f'block {block} is in {len(found)} projects ({[f[0] for f in found]}): pass --project')
    return found[0]


def resolved_synth(run_dir):
    """Libraries / LEFs / dont-use / inputs from a SYNTH run's resolved synthesis1 config."""
    cfg = os.path.join(run_dir, 'work', 'SYNTH', 'synthesis1', 'run', 'config.tcl')
    if not os.path.isfile(cfg):
        die(f'{run_dir} has no resolved work/SYNTH/synthesis1/run/config.tcl')
    tcl = f'''source {{{cfg}}}
set trk $tech(track)
proc out {{k v}} {{ puts "@@$k\\t[string map [list \\n {{ }}] $v]" }}
out track $trk
out lef_tech $tech(lef_tech)
foreach k [array names tech "$trk,lib,*,timing"] {{ out "lib:[lindex [split $k ,] 2]" $tech($k) }}
foreach k [array names tech "lib,*,timing,memory"] {{ out "memlib:[lindex [split $k ,] 1]" $tech($k) }}
foreach k {{memory,lib_set_map lef,memory}} {{ if {{[info exists tech($k)]}} {{ out $k $tech($k) }} }}
foreach k [list "$trk,lef" "$trk,dont_use" "$trk,dont_use_pnr"] {{ if {{[info exists tech($k)]}} {{ out [lindex [split $k ,] 1] $tech($k) }} }}
foreach k {{input,rtl_filelist input,sdc_func_file input,rtl_format}} {{ if {{[info exists synth($k)]}} {{ out $k $synth($k) }} }}
out design $flow(design_name)
'''
    r = subprocess.run(['bash', '-c', f'set -a; source "{run_dir}/.run.cbflow.env"; set +a; cd "{run_dir}"; tclsh'],
                       input=tcl, capture_output=True, text=True)
    out = {}
    for ln in r.stdout.splitlines():
        if ln.startswith('@@'):
            k, _, v = ln[2:].partition('\t')
            out[k] = v
    if 'track' not in out:
        die(f'could not evaluate {cfg}: {r.stderr.strip()[-400:]}')
    return out


def setup_lib_set(project, libsets):
    """Lib set of the first setup scenario of mmmc(place) (e.g. func_ss_1p60v_rc_max_100c ->
    ss_1p60v_100c)."""
    f = os.path.join(ROOT, 'global', 'config', 'project', project, 'v1.0.0', 'mmmc_node_scenarios.tcl')
    if os.path.isfile(f):
        r = subprocess.run(['tclsh'], capture_output=True, text=True, input=(
            f'source {{{f}}}\nif {{[info exists mmmc(place)] && [dict exists $mmmc(place) setup]}} '
            '{ puts [lindex [dict get $mmmc(place) setup] 0] }\n'))
        sc = r.stdout.strip()
        m = re.search(r'_((?:ss|tt|ff|sf|fs)_\d+p\d+v)_.*_(m?\d+c)$', sc)
        if m and f'{m.group(1)}_{m.group(2)}' in libsets:
            return f'{m.group(1)}_{m.group(2)}', sc
    ss = sorted(l for l in libsets if l.startswith('ss'))
    if not ss:
        die('no setup scenario in mmmc(place) and no ss lib set: pass --lib-set')
    return ss[0], ''


def filelist_sources(fl):
    srcs = []
    for ln in open(fl):
        ln = ln.strip()
        if ln and not ln.startswith(('#', '//')):
            srcs.append(ln)
    return srcs


def mounts(paths):
    """Minimal set of directories covering every path (cbflow-oss mounts)."""
    dirs = sorted({os.path.dirname(os.path.abspath(p)) for p in paths if p})
    out = []
    for d in dirs:
        if not any(d == o or d.startswith(o + os.sep) for o in out):
            out.append(d)
    return out


def oss(tool, script, log, mnt):
    env = dict(os.environ, CBFLOW_OSS_MOUNTS=':'.join(mnt))
    r = subprocess.run([OSS, tool, script, log], env=env, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=os.path.dirname(script))
    return r.returncode


# ---------------------------------------------------------------------------- run
def cmd_run(a):
    project, wa_root = project_paths(a.block, a.project)
    wa = os.path.join(wa_root, a.block)
    run = a.synth_run
    if not run:
        runs = sorted(glob.glob(os.path.join(wa, f'{a.phase}_run_SYNTH_{a.block}_*')), key=os.path.getmtime, reverse=True)
        run = next((r for r in runs if os.path.isfile(os.path.join(r, 'work', 'SYNTH', 'synthesis1', 'run', 'config.tcl'))), '')
        if not run:
            die(f'no SYNTH run of {a.block} for phase {a.phase} under {wa} (pass --synth-run <a SYNTH run of the block>)')
    cfg = resolved_synth(run)
    libsets = {k[4:]: v.split() for k, v in cfg.items() if k.startswith('lib:')}
    ls, scen = (a.lib_set, '') if a.lib_set else setup_lib_set(project, libsets)
    if ls not in libsets:
        die(f'lib set {ls} not in the library tag ({", ".join(sorted(libsets))})')
    memmap = dict(zip(*[iter(cfg.get('memory,lib_set_map', '').split())] * 2))
    memlibs = cfg.get(f'memlib:{memmap[ls]}', '').split() if ls in memmap else []
    lefs = []
    for l in [cfg['lef_tech']] + cfg.get('lef', '').split() + cfg.get('lef,memory', '').split():
        if l not in lefs:
            lefs.append(l)
    dont_use = cfg.get('dont_use', '').split()
    dont_use_pnr = sorted(set(dont_use + cfg.get('dont_use_pnr', '').split()))
    fl = a.filelist or cfg.get('input,rtl_filelist', '')
    sdc = a.sdc or cfg.get('input,sdc_func_file', '')
    fmt = cfg.get('input,rtl_format', 'sverilog')
    design = cfg.get('design', a.block)
    for what, p in (('RTL filelist', fl), ('SDC', sdc)):
        if not p or not os.path.isfile(p):
            die(f'{what} {p or "(unset)"} not found (from {run}; override with --filelist / --sdc)')
    srcs = filelist_sources(fl)
    tag = a.tag or f'{a.phase}_{datetime.datetime.now():%Y%m%d_%H%M}'
    work = os.path.join(wa, 'timing', tag)
    os.makedirs(work, exist_ok=True)
    du = ' '.join(f'-dont_use {c}' for c in dont_use)
    if fmt == 'sverilog':
        read = 'yosys plugin -i slang\nyosys read_slang --keep-hierarchy --top {d} {s}'.format(d=design, s=' '.join(srcs))
    else:
        read = '\n'.join(f'yosys read_verilog -defer {s}' for s in srcs)
    synth = f'''# rtl-timing analysis synthesis: {design}, hierarchy kept, mapped on {ls}
{chr(10).join(f"yosys read_liberty -lib {l}" for l in libsets[ls] + memlibs)}
{read}
yosys hierarchy -check -top {design}
{chr(10).join(f"yosys setattr -set keep 1 t:{os.path.splitext(os.path.basename(m))[0]}" for m in cfg.get("lef,memory", "").split())}
yosys synth -top {design}
yosys dfflibmap {" ".join(f"-liberty {l}" for l in libsets[ls])} {du}
yosys abc {" ".join(f"-liberty {l}" for l in libsets[ls])} {du}
yosys setundef -zero
yosys opt_clean -purge
yosys tee -o {work}/stat.rpt stat {" ".join(f"-liberty {l}" for l in libsets[ls])}
yosys write_verilog -noattr -noexpr {work}/hier.v
'''
    open(os.path.join(work, 'synth.tcl'), 'w').write(synth)
    sta = f'''# rtl-timing analysis timing: buffered (no placement), flat link (keeps hierarchical names)
set W {work}
{chr(10).join(f"read_lef {l}" for l in lefs)}
{chr(10).join(f"read_liberty {l}" for l in libsets[ls] + memlibs)}
read_verilog $W/hier.v
link_design {design}
read_sdc {sdc}
set_dont_use {{{" ".join(dont_use_pnr)}}}
set_max_fanout 16 [current_design]
repair_design -max_wire_length 0
puts "RTT_WNS [sta::worst_slack -max]"
puts "RTT_TNS [sta::total_negative_slack -max]"
report_checks -path_delay max -group_path_count 100000 -endpoint_path_count 1 -format summary -slack_max 0 > $W/summary.rpt
report_checks -path_delay max -group_path_count 1000 -endpoint_path_count 1 -unique_paths_to_endpoint -fields {{fanout}} -digits 2 > $W/worst.rpt
write_verilog $W/buffered.v
'''
    open(os.path.join(work, 'sta.tcl'), 'w').write(sta)
    mnt = mounts([work + '/x', fl, sdc, cfg['lef_tech']] + srcs + lefs + libsets[ls] + memlibs)
    meta = {'block': a.block, 'project': project, 'phase': a.phase, 'synth_run': run, 'lib_set': ls,
            'scenario': scen, 'filelist': fl, 'sdc': sdc, 'design': design,
            'started': datetime.datetime.now().isoformat(timespec='seconds')}
    print(f'rtt: {a.block} {a.phase}  corner {ls}{" (" + scen + ")" if scen else ""}  work {work}')
    print(f'rtt: synthesis (hierarchy kept) ...', flush=True)
    rc = oss('yosys', os.path.join(work, 'synth.tcl'), os.path.join(work, 'synth.log'), mnt)
    if rc or not os.path.isfile(os.path.join(work, 'hier.v')):
        errs = [l for l in open(os.path.join(work, 'synth.log'), errors='replace') if 'ERROR' in l][:5]
        die('synthesis failed — ' + (''.join(errs).strip() or f'see {work}/synth.log'))
    print('rtt: buffering + timing ...', flush=True)
    rc = oss('openroad', os.path.join(work, 'sta.tcl'), os.path.join(work, 'sta.log'), mnt)
    log = open(os.path.join(work, 'sta.log'), errors='replace').read()
    m1, m2 = re.search(r'RTT_WNS (\S+)', log), re.search(r'RTT_TNS (\S+)', log)
    if rc or not m1:
        die(f'timing failed — see {work}/sta.log')
    area = re.findall(r'Chip area for (?:top )?module .*?:\s*([\d.]+)', open(os.path.join(work, 'stat.rpt')).read())
    meta.update(wns=float(m1.group(1)), tns=float(m2.group(1)), area=float(area[-1]) if area else None)
    json.dump(meta, open(os.path.join(work, 'meta.json'), 'w'), indent=1)
    print(f'rtt: WNS {meta["wns"]:.2f} ns  TNS {meta["tns"]:.1f} ns  area {meta["area"]}')
    report(work, a.families, a.paths)


# ---------------------------------------------------------------------------- report
ROW = re.compile(r'^\s+(?:(\d+)\s+)?(-?[\d.]+)\s+(-?[\d.]+) [\^v] (\S+) \((\S+)\)')


def qnames(netlist):
    """flat buffered netlist: instance -> Q net (RTL name of a flop)."""
    q = {}
    if not os.path.isfile(netlist):
        return q
    t = open(netlist, errors='replace').read()
    for m in re.finditer(r'\n\s*(sky130_\S+|\S+)\s+(\\?\S+)\s*\((.*?)\);', t, re.S):
        o = re.search(r'\.Q_?N?\(([^)]*)\)', m.group(3))
        if o:
            q[m.group(2).lstrip('\\')] = o.group(1).strip().lstrip('\\').replace(' ', '')
    return q


def module_of(inst):
    return '/'.join(inst.split('/')[:-1]) or '(top)'


def rtl(q, pin):
    """RTL name (Q net) of a flop given as an instance or one of its pins."""
    if pin in q:
        return q[pin]
    inst = pin.rsplit('/', 1)[0] if '/' in pin else pin
    return q.get(inst, pin)


def parse_paths(rpt):
    out = []
    for blk in open(rpt, errors='replace').read().split('Startpoint: ')[1:]:
        sp = blk.split()[0]
        ep = re.search(r'Endpoint: (\S+)', blk).group(1)
        sl = re.search(r'(-?[\d.]+)\s+slack', blk)
        rows = []
        for ln in blk.splitlines():
            m = ROW.match(ln)
            if m:
                rows.append((int(m.group(1)) if m.group(1) else 0, float(m.group(2)), float(m.group(3)),
                             m.group(4), m.group(5)))
        fall = 'falling edge' in blk.split('\n', 1)[0] or bool(re.search(r'clock \S+ \(fall edge\)', blk.split('data arrival')[0]))
        out.append({'start': sp, 'end': ep, 'slack': float(sl.group(1)) if sl else 0.0, 'rows': rows, 'fall': fall})
    return out


def segments(rows):
    seg = []
    for fo, d, t, pin, cell in rows:
        inst = pin.rsplit('/', 1)[0]
        mod = module_of(inst)
        if seg and seg[-1]['mod'] == mod:
            s = seg[-1]
            s['n'] += 1; s['d'] += d; s['t'] = t
        else:
            seg.append({'mod': mod, 'n': 1, 'd': d, 't': t})
    return seg


def flags(p):
    f = []
    rows = p['rows']
    big = [(fo, d, cell) for fo, d, t, pin, cell in rows if fo >= 32 and d > 1.5]
    if big:
        f.append(f'unbuffered fanout ({len(big)} net(s), up to {max(b[0] for b in big)} loads, '
                 f'{sum(b[1] for b in big):.1f} ns): placement buffers it')
    run, best = 0, 0
    for *_, cell in rows:
        run = run + 1 if 'maj3' in cell else 0
        best = max(best, run)
    nmaj = sum(1 for *_, cell in rows if 'maj3' in cell)
    if nmaj >= 6:
        f.append(f'ripple carry ({nmaj} majority cells on the path): adder / comparator mapped as a carry chain')
    if p['fall']:
        f.append('starts on the falling clock edge (macro output): half a cycle left for the logic after it')
    if any('lpflow' in cell for *_, cell in rows):
        f.append('lpflow cells on the path (the flow does not use them: check the dont-use list)')
    return f


def report(work, nfam=15, npath=8):
    meta = json.load(open(os.path.join(work, 'meta.json'))) if os.path.isfile(os.path.join(work, 'meta.json')) else {}
    q = qnames(os.path.join(work, 'buffered.v'))
    fam = collections.OrderedDict()
    n = 0
    for ln in open(os.path.join(work, 'summary.rpt'), errors='replace'):
        m = re.match(r'^(\S+) \(\S+\)\s+(\S+) \(\S+\)\s+(-[\d.]+)', ln)
        if not m:
            continue
        n += 1
        s, e, sl = m.group(1), m.group(2), float(m.group(3))
        k = (module_of(s.rsplit('/', 1)[0]), module_of(e.rsplit('/', 1)[0]))
        f = fam.setdefault(k, {'n': 0, 'worst': 0.0, 'ex': ''})
        f['n'] += 1
        if sl < f['worst']:
            f['worst'], f['ex'] = sl, f'{rtl(q, s)} -> {rtl(q, e)}'
    lines = []
    if meta:
        lines.append(f'{meta.get("block")} {meta.get("phase")}  corner {meta.get("lib_set")}  '
                     f'WNS {meta.get("wns", 0):.2f} ns  TNS {meta.get("tns", 0):.1f} ns  violating endpoints {n}  '
                     f'area {meta.get("area")}')
        lines.append(f'RTL: {meta.get("filelist")}')
    lines.append('\n== families (start module -> end module): endpoints, worst slack, example')
    for (sm, em), f in sorted(fam.items(), key=lambda x: x[1]['worst'])[:nfam]:
        lines.append(f'{f["n"]:6d} {f["worst"]:8.2f}  {sm:24} -> {em:24}  {f["ex"]}')
    lines.append('\n== worst path of each distinct module sequence (arrival, delay in module, cells)')
    seen, shown = set(), 0
    for p in parse_paths(os.path.join(work, 'worst.rpt')):
        if p['slack'] >= 0 or shown >= npath:
            break
        seg = segments(p['rows'])
        sig = tuple(s['mod'] for s in seg)
        if sig in seen:
            continue
        seen.add(sig)
        shown += 1
        lines.append(f'\n### {rtl(q, p["start"])} -> {rtl(q, p["end"])}   slack {p["slack"]:.2f}')
        for s in seg:
            lines.append(f'  {s["t"]:7.2f}  +{s["d"]:6.2f}  {s["n"]:3d} cells  {s["mod"]}')
        for fl in flags(p):
            lines.append(f'  ! {fl}')
    txt = '\n'.join(lines)
    open(os.path.join(work, 'report.txt'), 'w').write(txt + '\n')
    print(txt)


def cmd_report(a):
    report(a.work, a.families, a.paths)


def cmd_path(a):
    meta = json.load(open(os.path.join(a.work, 'meta.json')))
    sel = []
    for opt, v in (('-from', a.frm), ('-to', a.to), ('-through', a.through)):
        if v:
            kind = 'get_pins' if (a.pins or opt == '-through') else 'get_cells'
            sel.append(f'{opt} [{kind} {{{v}}}]')
    if not sel:
        die('give --from / --to / --through')
    sta = open(os.path.join(a.work, 'sta.tcl')).read()
    head = sta.split('set_dont_use')[0].replace(f'read_verilog $W/hier.v', 'read_verilog $W/buffered.v')
    script = head + f'report_checks -path_delay max {" ".join(sel)} -fields {{fanout}} -digits 2 > $W/path.rpt\n'
    p = os.path.join(a.work, 'path.tcl')
    open(p, 'w').write(script)
    mnt = mounts([a.work + '/x', meta['sdc']] + re.findall(r'read_(?:lef|liberty) (\S+)', head))
    if oss('sta', p, os.path.join(a.work, 'path.log'), mnt):
        die(f'see {a.work}/path.log')
    q = qnames(os.path.join(a.work, 'buffered.v'))
    for pth in parse_paths(os.path.join(a.work, 'path.rpt')):
        print(f'### {rtl(q, pth["start"])} -> {rtl(q, pth["end"])}   slack {pth["slack"]:.2f}')
        for s in segments(pth['rows']):
            print(f'  {s["t"]:7.2f}  +{s["d"]:6.2f}  {s["n"]:3d} cells  {s["mod"]}')
        for fl in flags(pth):
            print(f'  ! {fl}')
        print('\n  cells:')
        for fo, d, t, pin, cell in pth['rows']:
            print(f'  {fo or "":>5} {d:6.2f} {t:7.2f}  {pin}  {cell}')


def families_of(work):
    fam = {}
    for ln in open(os.path.join(work, 'summary.rpt'), errors='replace'):
        m = re.match(r'^(\S+) \(\S+\)\s+(\S+) \(\S+\)\s+(-[\d.]+)', ln)
        if m:
            k = (module_of(m.group(1).rsplit('/', 1)[0]), module_of(m.group(2).rsplit('/', 1)[0]))
            f = fam.setdefault(k, [0, 0.0])
            f[0] += 1
            f[1] = min(f[1], float(m.group(3)))
    return fam


def cmd_compare(a):
    ma, mb = (json.load(open(os.path.join(w, 'meta.json'))) for w in (a.a, a.b))
    fa, fb = families_of(a.a), families_of(a.b)
    na, nb = sum(v[0] for v in fa.values()), sum(v[0] for v in fb.values())
    print(f'{"":28} {"A":>12} {"B":>12}')
    print(f'{"WNS (ns)":28} {ma["wns"]:12.2f} {mb["wns"]:12.2f}')
    print(f'{"TNS (ns)":28} {ma["tns"]:12.1f} {mb["tns"]:12.1f}')
    print(f'{"violating endpoints":28} {na:12d} {nb:12d}')
    print(f'{"area (um2)":28} {ma.get("area") or 0:12.0f} {mb.get("area") or 0:12.0f}')
    print('\nfamilies (endpoints / worst):')
    for k in sorted(set(fa) | set(fb), key=lambda k: min(fa.get(k, [0, 0])[1], fb.get(k, [0, 0])[1])):
        va, vb = fa.get(k), fb.get(k)
        sa = f'{va[0]:5d} {va[1]:7.2f}' if va else f'{"—":>13}'
        sb = f'{vb[0]:5d} {vb[1]:7.2f}' if vb else f'{"gone":>13}'
        print(f'  {k[0]:22} -> {k[1]:22} {sa}   {sb}')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    r = sp.add_parser('run')
    r.add_argument('block')
    r.add_argument('--phase', required=True)
    r.add_argument('--project')
    r.add_argument('--synth-run')
    r.add_argument('--filelist', help='RTL filelist to analyse (default: the SYNTH run\'s synth(input,rtl_filelist))')
    r.add_argument('--sdc', help='SDC (default: the SYNTH run\'s synth(input,sdc_func_file))')
    r.add_argument('--lib-set', help='timing corner (default: first setup scenario of mmmc(place))')
    r.add_argument('--tag')
    r.add_argument('--families', type=int, default=15)
    r.add_argument('--paths', type=int, default=8)
    r.set_defaults(fn=cmd_run)
    p = sp.add_parser('report')
    p.add_argument('work')
    p.add_argument('--families', type=int, default=15)
    p.add_argument('--paths', type=int, default=8)
    p.set_defaults(fn=cmd_report)
    p = sp.add_parser('path')
    p.add_argument('work')
    p.add_argument('--from', dest='frm')
    p.add_argument('--to')
    p.add_argument('--through')
    p.add_argument('--pins', action='store_true', help='--from / --to name pins (default: cells)')
    p.set_defaults(fn=cmd_path)
    p = sp.add_parser('compare')
    p.add_argument('a')
    p.add_argument('b')
    p.set_defaults(fn=cmd_compare)
    a = ap.parse_args()
    a.fn(a)


if __name__ == '__main__':
    main()
