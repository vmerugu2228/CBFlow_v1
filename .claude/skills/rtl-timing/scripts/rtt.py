#!/usr/bin/env python3
"""RTL timing triage for a CBflow block (open-source flow): which RTL chains make the
critical paths, per module, before (or instead of) a placed run.

    rtt.py runs    <block> --phase P --tag T [--project p] [--synth-uc UC | --synth-run DIR]
                   [--filelist F] [--sdc S] [--lib-tag TAG] [--scenario S] [--max-fanout N]
    rtt.py collect <STA run dir> [--scenario S] [--out DIR] [--report]
    rtt.py report  <work dir> [--families N] [--paths N]
    rtt.py path    <work dir> [--from <inst|pin>] [--to <inst|pin>] [--through <pin>]
    rtt.py compare <work dir A> <work dir B>

runs      writes the two user configs of one analysis round into the block workarea (nothing
          else): uc_SYNTH_yosys_<P>_rtt_<T>.tcl (the block's SYNTH config with
          synth(oss,synth,flatten) false = module hierarchy kept, run rtt_<T>, release
          <P>_SYNTH_rtt_<T>, optional new filelist / SDC) and uc_STA_<P>_rtt_<T>.tcl (STA of
          that release, sta(oss,allow_no_spef) + sta(oss,sta,ideal_buffering): OpenROAD
          repair_design with no placement, one setup scenario). Prints the cbflow commands the
          skill then runs (workspace create, run all; STA: bypass extraction1).
collect   builds a work dir (meta.json + summary.rpt / worst.rpt / buffered.v links) from a
          scenario of such an STA run (default the worst; <run>/rtt/<scenario>).
report    families (start module -> end module: endpoints, worst slack, an example with
          RTL flop names) and the worst path of each distinct module sequence as
          delay per module, with flags: unbuffered fanout (an artefact of buffering
          without placement), ripple carry (majority-cell chains), macro output on the
          falling clock edge, slow cells (lpflow) the flow does not use.
path      worst-per-endpoint paths of worst.rpt matching names (glob), as module segments.
compare   WNS / TNS / violating endpoints / families of two work dirs (fix rounds).
run       disabled (it launched yosys / OpenROAD itself; run rule: CBflow runs only).

No command here launches a tool or creates a run; runs only writes user configs.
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


class RttError(ValueError):
    """A user-facing failure (the CLI prints it and exits 1)."""


def die(msg):
    raise RttError(f'rtt: {msg}')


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
    # run rule (user, 2026-12-06): every tool run is a CBflow run (workspace create + run all);
    # skill scripts never launch yosys / OpenROAD themselves. See SKILL.md section 2.
    die('rtt run is disabled: analyse with CBflow runs (SYNTH flatten false + STA allow_no_spef) '
        'in the block workarea — SKILL.md section 2')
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



# ---------------------------------------------------------------------------- runs / collect
def tcl_eval(files, keys):
    """Values of array keys (e.g. 'flow(run_name)') after sourcing the files in a fresh tclsh."""
    srcs = '\n'.join('source {%s}' % f for f in files)
    tpl = 'if {[info exists K]} { puts "@@K\\t[string map [list \\n { }] $K]" }'
    body = '\n'.join(tpl.replace('K', k) for k in keys)
    r = subprocess.run(['tclsh'], input=srcs + '\n' + body + '\n', capture_output=True, text=True)
    if r.returncode:
        die(f'could not evaluate {files}: {r.stderr.strip()[-300:]}')
    out = {}
    for ln in r.stdout.splitlines():
        if ln.startswith('@@'):
            k, _, v = ln[2:].partition('\t')
            out[k] = v
    return out


def drop_sets(text, keys):
    """User-config text without the lines that set any of the keys (re-set at the end)."""
    pat = re.compile(r'^\s*set\s+(%s)\s' % '|'.join(re.escape(k) for k in keys))
    return ''.join(ln for ln in text.splitlines(True) if not pat.match(ln))


def tcl_val(v):
    return '{%s}' % v if re.search(r'[\s"$\[\]]', v) else f'"{v}"'


def round_configs(a):
    """The two user configs of one analysis round (nothing written): {project, workarea, scenario,
    lib_tag, syn_tag, base, files [(path, text)], synth_run, sta_run}. `a` carries the `runs`
    options (block, phase, tag, project, synth_uc, synth_run, filelist, sdc, lib_tag, scenario,
    max_fanout)."""
    if not re.fullmatch(r'[A-Za-z0-9_]+', a.tag):
        die(f'--tag {a.tag!r}: letters, digits and _ only (it is part of the run name)')
    project, wa_root = project_paths(a.block, a.project)
    wa = os.path.join(wa_root, a.block)
    if a.synth_run:
        base = os.path.join(a.synth_run, 'setup', 'user_config.tcl')
    elif a.synth_uc:
        base = a.synth_uc
    else:
        base = next((p for p in (os.path.join(wa, f'uc_SYNTH_yosys_{a.phase}.tcl'),
                                 os.path.join(wa, f'uc_SYNTH_{a.phase}.tcl')) if os.path.isfile(p)), '')
    if not base or not os.path.isfile(base):
        die(f'no base SYNTH user config ({base or f"uc_SYNTH_yosys_{a.phase}.tcl in {wa}"}): pass --synth-uc / --synth-run')
    v = tcl_eval([base], ['project(name)', 'flow(design_name)', 'project(phase)', 'project(release,phase)',
                          'project(lib_config_tag)', 'synth(tool,name)', 'flow(type)',
                          'synth(input,rtl_filelist)', 'synth(input,sdc_func_file)'])
    if v.get('flow(type)') != 'SYNTH' or v.get('synth(tool,name)') != 'yosys':
        die(f'{base} is not an open-source SYNTH config (flow(type) {v.get("flow(type)")}, synth(tool,name) {v.get("synth(tool,name)")})')
    if v.get('project(name)') != project:
        die(f'{base} is project {v.get("project(name)")}, the block is in {project}')
    for what, p in (('--filelist', a.filelist), ('--sdc', a.sdc)):
        if p and not os.path.isfile(p):
            die(f'{what} {p} not found')
    run_name = f'rtt_{a.tag}'
    syn_tag = f'{a.phase}_SYNTH_rtt_{a.tag}'
    lib_tag = a.lib_tag or v.get('project(lib_config_tag)', '')
    scen = a.scenario
    if not scen:
        f = os.path.join(ROOT, 'global', 'config', 'project', project, 'v1.0.0', 'mmmc_node_scenarios.tcl')
        scen = tcl_eval([f], ['mmmc(place)']).get('mmmc(place)', '')
        m = re.search(r'setup\s*\{\s*(\S+)', scen)
        scen = m.group(1) if m else ''
        if not scen:
            die('no setup scenario in mmmc(place) (mmmc_node_scenarios.tcl): pass --scenario')
    over = {'flow(run_name)': run_name, 'project(phase)': a.phase, 'project(release,phase)': a.phase,
            'project(release,tag)': syn_tag, 'synth(oss,synth,flatten)': 'false'}
    if lib_tag:
        over['project(lib_config_tag)'] = lib_tag
    if a.filelist:
        over['synth(input,rtl_filelist)'] = os.path.abspath(a.filelist)
    if a.sdc:
        over['synth(input,sdc_func_file)'] = os.path.abspath(a.sdc)
    hdr = (f'# rtl-timing analysis round {a.tag} ({a.phase}): SYNTH with the module hierarchy kept\n'
           f'# written by rtt.py runs from {base}\n')
    syn = hdr + drop_sets(open(base).read(), over) + '\n# rtt overrides\n' + \
        ''.join(f'set {k:30} {tcl_val(x)}\n' for k, x in over.items())
    sta = {'project(name)': project, 'flow(design_name)': v['flow(design_name)'], 'flow(type)': 'STA',
           'flow(run_name)': run_name, 'flow(run_type)': 'hier', 'flow(test_mode)': 'false',
           'flow(use_lsf)': 'false', 'flow(use_xterm)': 'true',
           'project(phase)': a.phase, 'project(release,phase)': a.phase}
    if lib_tag:
        sta['project(lib_config_tag)'] = lib_tag
    sta.update({'sta(tool,name)': 'opensta', 'sta(input,release_tag)': syn_tag,
                'sta(oss,allow_no_spef)': 'true', 'sta(oss,sta,ideal_buffering)': 'true',
                'sta(oss,tool,timing)': 'openroad', 'sta(oss,report_power)': 'false',
                'sta(mmmc,setup_scenarios)': scen, 'sta(mmmc,hold_scenarios)': ''})
    if a.max_fanout:
        sta['sta(oss,ideal_buffering,max_fanout)'] = str(a.max_fanout)
    sta_txt = (f'# rtl-timing analysis round {a.tag} ({a.phase}): the SYNTH rtt netlist (no layout: no DEF /\n'
               f'# SPEF), buffered without placement (OpenROAD repair_design), timed at {scen}.\n'
               f'# extraction1 has nothing to extract: bypass it before run all. Written by rtt.py runs.\n') + \
        ''.join(f'set {k:38} {tcl_val(x) if x else '{}'}\n' for k, x in sta.items())
    files = [(os.path.join(wa, name), txt) for name, txt in
             ((f'uc_SYNTH_yosys_{a.phase}_rtt_{a.tag}.tcl', syn), (f'uc_STA_{a.phase}_rtt_{a.tag}.tcl', sta_txt))]
    srun = os.path.join(wa, f'{a.phase}_run_SYNTH_{v["flow(design_name)"]}_{run_name}')
    trun = os.path.join(wa, f'{a.phase}_run_STA_{v["flow(design_name)"]}_{run_name}')
    return {'project': project, 'workarea': wa, 'scenario': scen, 'lib_tag': lib_tag, 'syn_tag': syn_tag,
            'base': base, 'files': files, 'synth_run': srun, 'sta_run': trun}


def round_commands(r):
    """The cbflow commands of a round (as `runs` prints them)."""
    wa, srun, trun = r['workarea'], r['synth_run'], r['sta_run']
    ucs = [p for p, _ in r['files']]
    return [f'cd {wa} && {ROOT}/bin/cbflow workspace create --config {os.path.basename(ucs[0])}',
            f'cd {srun} && {ROOT}/bin/cbflow run all',
            f'cd {wa} && {ROOT}/bin/cbflow workspace create --config {os.path.basename(ucs[1])}',
            f'cd {trun} && {ROOT}/bin/cbflow run bypass --stages extraction1 && {ROOT}/bin/cbflow run all',
            f'{os.path.relpath(__file__, ROOT)} collect {trun}']


def cmd_runs(a):
    """Write the two user configs of one analysis round (SYNTH hierarchy kept + STA ideal
    buffering) into the block workarea. Creates no run: the skill runs
    `bin/cbflow workspace create --config <uc>` + `bin/cbflow run all` for each."""
    r = round_configs(a)
    ucs = []
    for p, txt in r['files']:
        if os.path.exists(p) and not a.force:
            die(f'{p} exists (another round with this tag?) — pick a new --tag or pass --force')
        open(p, 'w').write(txt)
        ucs.append(p)
    srun, trun = r['synth_run'], r['sta_run']
    print(f'rtt: wrote {ucs[0]}\nrtt: wrote {ucs[1]}')
    print(f'rtt: scenario {r["scenario"]}  lib tag {r["lib_tag"]}  SYNTH release {r["syn_tag"]}')
    print('rtt: next (CBflow runs, from the workarea; xterms on):')
    for c in round_commands(r):
        print(f'  {c}')
    if os.path.isdir(srun) or os.path.isdir(trun):
        print('rtt: note: a run with this name exists — use `bin/cbflow run retrace --from <first stage>` there')


def read_qor(f):
    q = {}
    for ln in open(f, errors='replace'):
        m = re.match(r'set qor\((\w+)\)\s+"?([^"\s]+)"?', ln)
        if m:
            q[m.group(1)] = m.group(2)
    return q


def collect(sta_run, scenario=None, out=None):
    """Build an rtt work dir (meta.json + links to summary.rpt / worst.rpt / buffered.v) from one
    scenario of an STA run timed with sta(oss,sta,ideal_buffering) true; returns (work, meta)."""
    run = os.path.abspath(sta_run)
    uc = os.path.join(run, 'setup', 'user_config.tcl')
    if not os.path.isfile(uc):
        die(f'{run} is not a CBflow run (no setup/user_config.tcl)')
    v = tcl_eval([uc], ['project(name)', 'flow(type)', 'flow(design_name)', 'project(phase)', 'flow(run_name)',
                        'sta(input,release_tag)', 'sta(oss,sta,ideal_buffering)'])
    if v.get('flow(type)') != 'STA':
        die(f'{run} is a {v.get("flow(type)")} run, not STA')
    if v.get('sta(oss,sta,ideal_buffering)') not in ('true', '1'):
        die(f'{run} was not timed with sta(oss,sta,ideal_buffering) true (rtt.py runs writes such a config)')
    scen_dirs = {os.path.basename(os.path.dirname(os.path.dirname(p))): os.path.dirname(os.path.dirname(p))
                 for p in glob.glob(os.path.join(run, 'work', 'STA', 'timing*', '*', 'reports', 'summary.rpt'))}
    if not scen_dirs:
        die(f'no scenario of {run} has reports/summary.rpt — did timing run? (log_triage.py --run {run})')
    if scenario:
        if scenario not in scen_dirs:
            die(f'scenario {scenario} not timed in {run} (have: {", ".join(sorted(scen_dirs))})')
        scen = scenario
    else:   # the worst setup scenario
        def wns(s):
            q = os.path.join(scen_dirs[s], 'reports', 'qor.tcl')
            try:
                return float(read_qor(q).get('wns_setup', 'inf'))
            except (OSError, ValueError):
                return float('inf')
        scen = min(scen_dirs, key=wns)
    sd = scen_dirs[scen]
    rep = os.path.join(sd, 'reports')
    for f in ('summary.rpt', 'worst.rpt', 'buffered.v', 'qor.tcl'):
        if not os.path.isfile(os.path.join(rep, f)):
            die(f'{rep}/{f} missing')
    ctx = {}
    cf = os.path.join(sd, 'run', f'{scen}.tcl')
    if os.path.isfile(cf):
        for ln in open(cf):
            m = re.match(r'set ::(\w+)\s+"(.*)"', ln)
            if m:
                ctx[m.group(1)] = m.group(2)
    q = read_qor(os.path.join(rep, 'qor.tcl'))
    work = os.path.abspath(out) if out else os.path.join(run, 'rtt', scen)
    os.makedirs(work, exist_ok=True)
    for f in ('summary.rpt', 'worst.rpt', 'buffered.v'):
        dst = os.path.join(work, f)
        if os.path.lexists(dst):
            os.remove(dst)
        os.symlink(os.path.join(rep, f), dst)
    # the SYNTH run that released the netlist: filelist + area
    wa = os.path.dirname(run)
    tag = v.get('sta(input,release_tag)', '')
    synth_run, filelist, area = '', '', None
    for r in sorted(glob.glob(os.path.join(wa, '*_run_SYNTH_*')), key=os.path.getmtime, reverse=True):
        ruc = os.path.join(r, 'setup', 'user_config.tcl')
        if not os.path.isfile(ruc):
            continue
        sv = tcl_eval([ruc], ['project(release,tag)', 'synth(input,rtl_filelist)'])
        if sv.get('project(release,tag)') == tag:
            synth_run, filelist = r, sv.get('synth(input,rtl_filelist)', '')
            for st in glob.glob(os.path.join(r, 'work', 'SYNTH', 'synthesis1', 'reports', '*.rpt')):
                m = re.findall(r'Chip area for (?:top )?module .*?:\s*([\d.]+)', open(st, errors='replace').read())
                if m:
                    area = float(m[-1])
                    break
            break
    def num(k):
        try:
            return float(q[k])
        except (KeyError, ValueError):
            return None
    meta = {'block': os.path.basename(wa), 'project': v.get('project(name)'), 'phase': v.get('project(phase)'),
            'sta_run': run, 'synth_run': synth_run, 'release_tag': tag, 'scenario': scen,
            'lib_set': ctx.get('LIB_SET', ''), 'sdc': ctx.get('SDC_FILE', ''), 'filelist': filelist,
            'design': v.get('flow(design_name)'), 'wns': num('wns_setup'), 'tns': num('tns_setup'), 'area': area,
            'collected': datetime.datetime.now().isoformat(timespec='seconds')}
    json.dump(meta, open(os.path.join(work, 'meta.json'), 'w'), indent=1)
    return work, meta


def cmd_collect(a):
    work, meta = collect(a.sta_run, a.scenario, a.out)
    print(f'rtt: work dir {work}  (scenario {meta["scenario"]}, WNS {meta["wns"]}, TNS {meta["tns"]})')
    if a.report:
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


def report_data(work, nfam=15, npath=8):
    """Families and the worst path of each distinct module sequence, as data:
    {meta, violating, families [{start, end, n, worst, ex}], paths [{start, end, slack, segs, flags}]}."""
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
    families = [dict(f, start=sm, end=em) for (sm, em), f in sorted(fam.items(), key=lambda x: x[1]['worst'])[:nfam]]
    paths = []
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
        paths.append({'start': rtl(q, p['start']), 'end': rtl(q, p['end']), 'slack': p['slack'], 'segs': seg,
                      'flags': flags(p)})
    return {'meta': meta, 'violating': n, 'families': families, 'paths': paths}


def report(work, nfam=15, npath=8):
    r = report_data(work, nfam, npath)
    meta, n = r['meta'], r['violating']
    lines = []
    if meta:
        lines.append(f'{meta.get("block")} {meta.get("phase")}  corner {meta.get("lib_set")}  '
                     f'WNS {meta.get("wns", 0):.2f} ns  TNS {meta.get("tns", 0):.1f} ns  violating endpoints {n}  '
                     f'area {meta.get("area")}')
        lines.append(f'RTL: {meta.get("filelist")}')
    lines.append('\n== families (start module -> end module): endpoints, worst slack, example')
    for f in r['families']:
        lines.append(f'{f["n"]:6d} {f["worst"]:8.2f}  {f["start"]:24} -> {f["end"]:24}  {f["ex"]}')
    lines.append('\n== worst path of each distinct module sequence (arrival, delay in module, cells)')
    for p in r['paths']:
        lines.append(f'\n### {p["start"]} -> {p["end"]}   slack {p["slack"]:.2f}')
        for s in p['segs']:
            lines.append(f'  {s["t"]:7.2f}  +{s["d"]:6.2f}  {s["n"]:3d} cells  {s["mod"]}')
        for fl in p['flags']:
            lines.append(f'  ! {fl}')
    txt = '\n'.join(lines)
    open(os.path.join(work, 'report.txt'), 'w').write(txt + '\n')
    print(txt)


def cmd_report(a):
    report(a.work, a.families, a.paths)


def path_data(work, frm=None, to=None, through=None, nmax=5):
    """Paths of worst.rpt (worst path per endpoint, from the CBflow STA run) whose start / end /
    a pin on the way match the given names (glob patterns on instance or pin names), at most
    nmax: [{start, end, slack, segs, flags, rows}]. Launches no tool (run rule): a path that is
    not some endpoint's worst path needs an STA run."""
    import fnmatch
    if not (frm or to or through):
        die('give --from / --to / --through')

    def hit(pat, name):
        inst = name.rsplit('/', 1)[0] if '/' in name else name
        return fnmatch.fnmatchcase(name, pat) or fnmatch.fnmatchcase(inst, pat)
    q = qnames(os.path.join(work, 'buffered.v'))
    out = []
    for pth in parse_paths(os.path.join(work, 'worst.rpt')):
        if frm and not hit(frm, pth['start']):
            continue
        if to and not hit(to, pth['end']):
            continue
        if through and not any(hit(through, r[3]) for r in pth['rows']):
            continue
        if len(out) >= nmax:
            break
        out.append({'start': rtl(q, pth['start']), 'end': rtl(q, pth['end']), 'slack': pth['slack'],
                    'segs': segments(pth['rows']), 'flags': flags(pth), 'rows': pth['rows']})
    if not out:
        die('no matching path in worst.rpt (it holds the worst path of each endpoint only)')
    return out


def cmd_path(a):
    for p in path_data(a.work, a.frm, a.to, a.through, a.max):
        print(f'### {p["start"]} -> {p["end"]}   slack {p["slack"]:.2f}')
        for s in p['segs']:
            print(f'  {s["t"]:7.2f}  +{s["d"]:6.2f}  {s["n"]:3d} cells  {s["mod"]}')
        for fl in p['flags']:
            print(f'  ! {fl}')
        print('\n  cells:')
        for fo, d, tt, pin, cell in p['rows']:
            print(f'  {fo or "":>5} {d:6.2f} {tt:7.2f}  {pin}  {cell}')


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


def compare_data(wa, wb):
    """Two rounds side by side: {meta_a, meta_b, n_a, n_b, families [(key, a|None, b|None)]} (worst first)."""
    ma, mb = (json.load(open(os.path.join(w, 'meta.json'))) for w in (wa, wb))
    fa, fb = families_of(wa), families_of(wb)
    keys = sorted(set(fa) | set(fb), key=lambda k: min(fa.get(k, [0, 0])[1], fb.get(k, [0, 0])[1]))
    return {'meta_a': ma, 'meta_b': mb, 'n_a': sum(v[0] for v in fa.values()), 'n_b': sum(v[0] for v in fb.values()),
            'families': [(k, fa.get(k), fb.get(k)) for k in keys]}


def cmd_compare(a):
    c = compare_data(a.a, a.b)
    ma, mb, na, nb = c['meta_a'], c['meta_b'], c['n_a'], c['n_b']
    print(f'{"":28} {"A":>12} {"B":>12}')
    print(f'{"WNS (ns)":28} {ma["wns"]:12.2f} {mb["wns"]:12.2f}')
    print(f'{"TNS (ns)":28} {ma["tns"]:12.1f} {mb["tns"]:12.1f}')
    print(f'{"violating endpoints":28} {na:12d} {nb:12d}')
    print(f'{"area (um2)":28} {ma.get("area") or 0:12.0f} {mb.get("area") or 0:12.0f}')
    print('\nfamilies (endpoints / worst):')
    for k, va, vb in c['families']:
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
    r = sp.add_parser('runs', help='write the SYNTH + STA user configs of one analysis round')
    r.add_argument('block')
    r.add_argument('--phase', required=True)
    r.add_argument('--tag', required=True, help='round name: runs rtt_<tag>, SYNTH release <P>_SYNTH_rtt_<tag>')
    r.add_argument('--project')
    r.add_argument('--synth-uc', help='base SYNTH user config (default <workarea>/<block>/uc_SYNTH_yosys_<P>.tcl)')
    r.add_argument('--synth-run', help='base: this SYNTH run\'s setup/user_config.tcl')
    r.add_argument('--filelist', help='RTL filelist to analyse (default: the base config\'s)')
    r.add_argument('--sdc', help='SDC (default: the base config\'s)')
    r.add_argument('--lib-tag', help='project(lib_config_tag) (default: the base config\'s)')
    r.add_argument('--scenario', help='timing scenario (default: first setup scenario of mmmc(place))')
    r.add_argument('--max-fanout', type=int, help='sta(oss,ideal_buffering,max_fanout) (default: node config)')
    r.add_argument('--force', action='store_true', help='overwrite existing user configs of this tag')
    r.set_defaults(fn=cmd_runs)
    r = sp.add_parser('collect', help='rtt work dir from an ideal-buffering STA run')
    r.add_argument('sta_run')
    r.add_argument('--scenario', help='default: the worst setup scenario')
    r.add_argument('--out', help='work dir (default <sta run>/rtt/<scenario>)')
    r.add_argument('--report', action='store_true', help='print the report too')
    r.add_argument('--families', type=int, default=15)
    r.add_argument('--paths', type=int, default=8)
    r.set_defaults(fn=cmd_collect)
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
    p.add_argument('--max', type=int, default=5, help='paths to print')
    p.set_defaults(fn=cmd_path)
    p = sp.add_parser('compare')
    p.add_argument('a')
    p.add_argument('b')
    p.set_defaults(fn=cmd_compare)
    a = ap.parse_args()
    try:
        a.fn(a)
    except RttError as e:
        sys.exit(str(e))


if __name__ == '__main__':
    main()
