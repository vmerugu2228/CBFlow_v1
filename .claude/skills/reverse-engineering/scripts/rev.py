#!/usr/bin/env python3
"""reverse-engineering helper: recover a CBflow spec from an existing design.

    rev.py intake   --project P --block B --phase PH --top T (--filelist F | --rtl-dir D)
                    [--sdc S] [--upf U] [--docs D1 D2 …] [--lib-tag TAG] [--work DIR]
    rev.py extract  --work DIR        elaborate (yosys + slang), facts.json + facts.md
    rev.py index    --work DIR        module -> file:line ranges (read only what you need)
    rev.py skeleton --work DIR        mechanical spec.yaml + uarch / questions / recovery skeletons
                                      into inputs/<P>/<B>/<PH>/ (+ the RTL copied to rtl/)
    rev.py regtb    --work DIR        register read-back testbench on the ORIGINAL RTL (APB4)
    rev.py verify   --work DIR        the gates -> verify.json (exit 1 on any FAIL)

Mechanical extraction by tools, interpretation by the model, proof by gates
(reverse-engineering skill). Tools run in the cbflow-oss container. The work
dir (default <workarea>/<block>/reverse) holds ctx.json, the elaborated
design, facts and gate reports; the deliverables go to inputs/<P>/<B>/<PH>/.
"""
import argparse
import collections
import datetime
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))
CBOSS = os.path.join(ROOT, 'global', 'bin', 'cbflow-oss')
SPEC_TOOL = os.path.join(ROOT, 'RTL', 'utils', 'oss', 'spec_tool.py')
RTL_CHECK = os.path.join(ROOT, 'RTL', 'utils', 'oss', 'rtl_check.py')
DFF = {'$dff', '$dffe', '$adff', '$adffe', '$sdff', '$sdffe', '$sdffce', '$aldff', '$aldffe', '$dffsr', '$dffsre'}
# mirrors RTL/utils/oss/spec_tool.py (APB4_SIGNALS / BUS_SIGNALS)
APB4 = ['psel', 'penable', 'pwrite', 'pprot', 'paddr', 'pwdata', 'pstrb', 'pready', 'prdata', 'pslverr']
AXI4L = ['awvalid', 'awready', 'awaddr', 'awprot', 'wvalid', 'wready', 'wdata', 'wstrb', 'bvalid', 'bready',
         'bresp', 'arvalid', 'arready', 'araddr', 'arprot', 'rvalid', 'rready', 'rdata', 'rresp']
AXI4 = AXI4L + ['awlen', 'awsize', 'awburst', 'wlast', 'arlen', 'arsize', 'arburst', 'rlast']
AHBL = ['haddr', 'htrans', 'hwrite', 'hsize', 'hburst', 'hprot', 'hwdata', 'hrdata', 'hready', 'hresp']


def die(msg):
    print(f'rev: {msg}', file=sys.stderr)
    sys.exit(1)


def tcl(script):
    r = subprocess.run(['tclsh'], input=script, capture_output=True, text=True)
    if r.returncode:
        die(r.stderr.strip()[-500:])
    return r.stdout


def sha(path):
    return hashlib.sha256(open(path, 'rb').read()).hexdigest()[:16]


def load(work):
    p = os.path.join(work, 'ctx.json')
    if not os.path.isfile(p):
        die(f'{p} missing — run intake first')
    return json.load(open(p))


def save_json(path, obj):
    with open(path, 'w') as fh:
        json.dump(obj, fh, indent=1)


RUNNER = None          # MCP server: runs the (python-only) command lines on the host instead
EXTERNAL_GATES = None  # MCP server: {gate: (status, detail)} for the gates proven by CBflow runs


def oss(ctx, cmd, timeout=3600):
    """Run a bash command line in the tool container; (rc, output)."""
    # run rule (user, 2026-12-06): EDA tool runs are CBflow runs in the workarea, never launched
    # from a skill script (python generators / pdftotext stay here)
    if re.search(r'\b(yosys|verilator|slang|sv2v|iverilog|sby|openroad|sta|magic|netgen|klayout|opencdc)\b',
                 re.sub(r'\S*/', '', cmd)):
        die('EDA tool runs are CBflow runs only (run rule): use the RTL_SPEC / RTL_LINT / TB_SETUP runs '
            'of the workarea (reverse-engineering SKILL.md)')
    if RUNNER:
        return RUNNER(ctx, cmd, timeout)
    env = dict(os.environ)
    mounts = sorted({ROOT} | set(ctx['mounts']))
    env['CBFLOW_OSS_MOUNTS'] = ':'.join(mounts)
    if ctx.get('oss_tools'):                     # PeakRDL / slang python, UVM, built tools
        env['CBFLOW_OSS_TOOLS'] = ctx['oss_tools']
    r = subprocess.run([CBOSS, 'exec', '--', 'bash', '-c', cmd], capture_output=True, text=True, env=env,
                       timeout=timeout)
    return r.returncode, r.stdout + r.stderr


# ── intake ──────────────────────────────────────────────────────────────────
def project_cfg(project):
    g = os.path.join(ROOT, 'global', 'config', 'project', project, 'v1.0.0', f'{project}_config.tcl')
    if not os.path.isfile(g):
        die(f'project {project}: no {g}')
    files = [g] + sorted(glob.glob(os.path.join(ROOT, '*', 'config', 'project', project, 'v1.0.0', f'{project}_*_config.tcl')))
    out = tcl('foreach f {%s} { catch { source $f } }\n' % ' '.join('{%s}' % f for f in files) +
              'foreach k {technology lib_tag_root lib_config_tag workarea_path} {\n'
              '  puts "$k\\t[expr {[info exists project($k)] ? $project($k) : ""}]" }\n')
    return dict(l.split('\t', 1) for l in out.splitlines() if '\t' in l)


def lib_tag(cfg, project, tag):
    root = cfg.get('lib_tag_root', '')
    pats = [os.path.join(root, '*', tag, 'lib_config.tcl'), os.path.join(root, '*', 'projects', project, tag, 'lib_config.tcl')]
    hit = next(iter(glob.glob(pats[0]) + glob.glob(pats[1])), '')
    if not hit:
        die(f'library tag {tag} not found ({pats[0]} / {pats[1]})')
    out = tcl(f'array set project {{}}\nsource {{{hit}}}\n'
              'foreach k {lef,memory verilog,memory} { if {[info exists tech($k)]} { puts "$k\\t[join $tech($k) |]" } }\n')
    vals = dict(l.split('\t', 1) for l in out.splitlines() if '\t' in l)
    return {'dir': os.path.dirname(hit), 'mem_lef': [x for x in vals.get('lef,memory', '').split('|') if x],
            'mem_verilog': [x for x in vals.get('verilog,memory', '').split('|') if x]}


def read_filelist(path, seen=None):
    seen = seen or set()
    srcs, incs = [], []
    base = os.path.dirname(os.path.abspath(path))
    for raw in open(path):
        ln = raw.split('//')[0].split('#')[0].strip()
        if not ln:
            continue
        if ln.startswith('-f '):
            sub = os.path.join(base, ln[3:].strip())
            if sub not in seen:
                seen.add(sub)
                s2, i2 = read_filelist(sub, seen)
                srcs += s2
                incs += i2
        elif ln.startswith('+incdir+'):
            incs += [os.path.normpath(os.path.join(base, d)) for d in ln[8:].split('+') if d]
        elif not ln.startswith(('-', '+')):
            srcs.append(os.path.normpath(os.path.join(base, os.path.expandvars(ln))))
    return srcs, incs


def order_sources(srcs):
    """packages first, then the rest in the given order"""
    def is_pkg(p):
        try:
            return bool(re.search(r'^\s*package\s+\w+', open(p, errors='replace').read(), re.M))
        except OSError:
            return False
    return [s for s in srcs if is_pkg(s)] + [s for s in srcs if not is_pkg(s)]


def oss_tools_dir():
    """lsf(oss,tools_dir) of the framework's OSS launch config"""
    f = os.path.join(ROOT, 'global', 'config', 'flow', 'v1.0.0', 'oss_launch_config.tcl')
    out = tcl(f'catch {{source {{{f}}}}}\nif {{[info exists lsf(oss,tools_dir)]}} {{ puts $lsf(oss,tools_dir) }}\n')
    d = out.strip()
    if not d or not os.path.isdir(d):
        die(f'lsf(oss,tools_dir) not set or missing ({d!r}) in {f} — the PeakRDL python tools are needed')
    return d


def cmd_intake(a):
    cfg = project_cfg(a.project)
    tag = a.lib_tag or cfg.get('lib_config_tag', '')
    lt = lib_tag(cfg, a.project, tag) if tag else {'dir': '', 'mem_lef': [], 'mem_verilog': []}
    if a.filelist:
        srcs, incs = read_filelist(a.filelist)
    elif a.rtl_dir:
        srcs = sorted(p for p in glob.glob(os.path.join(a.rtl_dir, '**', '*'), recursive=True)
                      if p.endswith(('.sv', '.v'))
                      and not re.search(r'(^|/)(tb|tests?|sim)(/|_)', os.path.relpath(p, a.rtl_dir)))
        incs = sorted({os.path.dirname(p) for p in glob.glob(os.path.join(a.rtl_dir, '**', '*.svh'), recursive=True)})
    else:
        die('give --filelist or --rtl-dir')
    missing = [s for s in srcs if not os.path.isfile(s)]
    if missing:
        die(f'sources not found: {missing[:5]}')
    if any(s.endswith(('.vhd', '.vhdl')) for s in srcs):
        die('VHDL sources: not supported by this skill (Verilog / SystemVerilog only)')
    srcs = order_sources([os.path.abspath(s) for s in srcs])
    incs = [os.path.abspath(d) for d in incs]
    spaced = [p for p in srcs + incs if ' ' in p]
    if spaced:
        die(f'paths with spaces are not supported by the tool scripts: {spaced[:3]}')
    work = os.path.abspath(a.work or os.path.join(cfg.get('workarea_path') or os.path.join(ROOT, 'workarea'), a.block, 'reverse'))
    os.makedirs(work, exist_ok=True)
    extra = [x for x in [a.sdc, a.upf] + (a.docs or []) if x]
    for x in extra:
        if not os.path.exists(x):
            die(f'{x} not found')
    mounts = {os.path.dirname(s) for s in srcs} | set(incs) | {os.path.dirname(os.path.abspath(x)) for x in extra}
    mounts |= {work, lt['dir'], os.path.join(ROOT, 'inputs')} - {''}
    mounts |= {os.path.dirname(v) for v in lt['mem_lef'] + lt['mem_verilog']}   # base tag of a project tag
    ctx = {'project': a.project, 'block': a.block, 'phase': a.phase, 'top': a.top, 'lib_tag': tag,
           'sources': srcs, 'incdirs': incs, 'sdc': os.path.abspath(a.sdc) if a.sdc else '',
           'upf': os.path.abspath(a.upf) if a.upf else '', 'docs': [os.path.abspath(d) for d in a.docs or []],
           'oss_tools': oss_tools_dir(), 'mem_lef': lt['mem_lef'], 'mem_verilog': lt['mem_verilog'], 'work': work,
           'out': os.path.abspath(a.out) if a.out else os.path.join(ROOT, 'inputs', a.project, a.block, a.phase),
           'hashes': {p: sha(p) for p in srcs + [x for x in [a.sdc, a.upf] if x]},
           'mounts': sorted(mounts), 'created': datetime.datetime.now().isoformat(timespec='seconds')}
    save_json(os.path.join(work, 'ctx.json'), ctx)
    with open(os.path.join(work, 'ctx.md'), 'w') as fh:
        fh.write(f'# reverse-engineering {a.project}/{a.block} {a.phase}\n\n- top: {a.top}\n- sources: {len(srcs)} '
                 f'(packages first)\n- SDC: {ctx["sdc"] or "-"}\n- UPF: {ctx["upf"] or "-"}\n- documents: '
                 f'{len(ctx["docs"])}\n- library tag: {tag} ({len(lt["mem_lef"])} memory macros)\n- output: '
                 f'{ctx["out"]}\n')
    print(f'intake: {len(srcs)} source(s), top {a.top}, tag {tag}; work {work}')
    return 0


# ── extract ─────────────────────────────────────────────────────────────────
def base_mod(name):
    return name.split('$')[0].lstrip('\\')


def bits_str(b):
    return b if isinstance(b, int) else None


def parse_sdc(path):
    out = {'clocks': [], 'generated': [], 'input_delay': [], 'output_delay': [], 'false_paths': 0, 'load': None}
    if not path:
        return out
    t = open(path, errors='replace').read().replace('\\\n', ' ')
    for ln in t.splitlines():
        ln = ln.strip()
        if ln.startswith('create_clock'):
            nm = re.search(r'-name\s+\{?(\S+?)\}?\s', ln + ' ')
            per = re.search(r'-period\s+([\d.]+)', ln)
            port = re.search(r'get_ports\s+\{?\s*(\w+(?:\[\d+\])?)', ln)
            out['clocks'].append({'name': nm.group(1) if nm else (port.group(1) if port else '?'),
                                  'period_ns': float(per.group(1)) if per else None,
                                  'port': port.group(1) if port else ''})
        elif ln.startswith('create_generated_clock'):
            out['generated'].append(ln[:200])
        elif ln.startswith(('set_input_delay', 'set_output_delay')):
            v = re.search(r'_delay\s+(?:-\w+\s+)*([\d.]+)', ln)
            c = re.search(r'-clock\s+\{?(\S+?)\}?\s', ln + ' ')
            out['input_delay' if ln.startswith('set_input') else 'output_delay'].append(
                {'value': float(v.group(1)) if v else None, 'clock': c.group(1) if c else ''})
        elif ln.startswith('set_false_path'):
            out['false_paths'] += 1
        elif ln.startswith('set_load'):
            v = re.search(r'set_load\s+(?:-\w+\s+)*([\d.]+)', ln)
            out['load'] = float(v.group(1)) if v else None
    return out


def parse_upf(path):
    out = {'domains': [], 'supply_nets': [], 'isolation': [], 'level_shifters': 0, 'switches': 0}
    if not path:
        return out
    t = open(path, errors='replace').read().replace('\\\n', ' ')
    sup = {}
    for ln in t.splitlines():
        ln = ln.split('#')[0].strip()
        m = re.match(r'create_power_domain\s+(\S+)(.*)', ln)
        if m:
            el = re.search(r'-elements\s+\{([^}]*)\}', m.group(2))
            out['domains'].append({'name': m.group(1), 'elements': el.group(1).split() if el else ['.'],
                                   'include_scope': '-include_scope' in m.group(2)})
        m = re.match(r'create_supply_net\s+(\S+)', ln)
        if m:
            out['supply_nets'].append(m.group(1))
        m = re.match(r'set_domain_supply_net\s+(\S+).*-primary_power_net\s+(\S+).*-primary_ground_net\s+(\S+)', ln)
        if m:
            sup[m.group(1)] = {'power': m.group(2), 'ground': m.group(3)}
        if ln.startswith('set_isolation'):
            out['isolation'].append(ln[:200])
        if ln.startswith('set_level_shifter'):
            out['level_shifters'] += 1
        if ln.startswith('create_power_switch'):
            out['switches'] += 1
    for d in out['domains']:
        d['supply'] = sup.get(d['name'], {})
    return out


def doc_text(ctx, path, dst):
    ext = os.path.splitext(path)[1].lower()
    if ext in ('.md', '.txt', '.rst', '.csv', '.yaml', '.yml', '.rdl', '.json'):
        shutil.copy(path, dst)
        return 'copied'
    if ext == '.docx':
        import zipfile
        x = zipfile.ZipFile(path).read('word/document.xml').decode('utf-8', 'replace')
        x = re.sub(r'</w:p>', '\n', x)
        open(dst, 'w').write(re.sub(r'<[^>]+>', '', x))
        return 'docx text'
    if ext == '.pdf':
        rc, out = oss(ctx, f'pdftotext -layout {json.dumps(path)} {json.dumps(dst)}')
        return 'pdf text' if rc == 0 and os.path.isfile(dst) else f'pdf: not extracted ({out.strip()[-120:]})'
    if ext in ('.xlsx', '.xls'):
        return 'spreadsheet: register map candidate — spec_tool.py xls2rdl (see reference.md)'
    return 'not extracted (unknown type)'


def fsm_candidates(srcs):
    """enum typedefs + the registers declared with them (yosys fsm_detect skips
    state registers that drive outputs; the model documents the transitions)"""
    out = []
    for p in srcs:
        t = open(p, errors='replace').read()
        enums = {}
        for m in re.finditer(r'typedef\s+enum\b[^{]*\{([^}]*)\}\s*(\w+)\s*;', t):
            lits = [re.sub(r'\s*=.*', '', x).strip() for x in m.group(1).split(',') if x.strip()]
            enums[m.group(2)] = lits
        for tname, lits in enums.items():
            for m in re.finditer(rf'\b{tname}\s+(\w+)(?:\s*,\s*(\w+))?\s*;', t):
                line = t[:m.start()].count('\n') + 1
                out.append({'file': p, 'line': line, 'type': tname, 'registers': [x for x in m.groups() if x],
                            'states': lits})
        for m in re.finditer(r'\b(?:reg|logic)\s*(\[[^\]]+\])?\s*(\w*state\w*)\s*[,;]', t, re.I):
            line = t[:m.start()].count('\n') + 1
            if not any(m.group(2) in c['registers'] and c['file'] == p for c in out):
                out.append({'file': p, 'line': line, 'type': 'vector', 'registers': [m.group(2)], 'states': []})
    return out


def iface_candidates(ports):
    names = {p['name']: p for p in ports}
    low = {n.lower(): n for n in names}
    cands = []
    for proto, sigs in (('apb4', APB4), ('axi4', AXI4), ('axi4_lite', AXI4L), ('ahb_lite', AHBL)):
        key = sigs[0]
        for ln, n in low.items():
            if ln.endswith(key):
                pre = n[:len(n) - len(key)]
                if all(f'{pre}{s}'.lower() in low for s in sigs):
                    mode = 'slave' if names[low[f'{pre}{sigs[0]}'.lower()]]['dir'] == 'in' else 'master'
                    cands.append({'protocol': proto, 'prefix': pre, 'mode': mode})
    # an AXI4 port set is also an AXI4-Lite set: keep the richer one
    full = {c['prefix'] for c in cands if c['protocol'] == 'axi4'}
    cands = [c for c in cands if not (c['protocol'] == 'axi4_lite' and c['prefix'] in full)]
    for n in names:
        m = re.match(r'(.*?)(_val|_valid)$', n)
        if not m:
            continue
        st = m.group(1)
        rdy = next((x for x in (f'{st}_rdy', f'{st}_ready') if x in names), None)
        dat = next((x for x in (f'{st}_msg', f'{st}_data', f'{st}_payload', f'{st}_dat') if x in names), None)
        if rdy and dat:
            cands.append({'protocol': 'valid_ready', 'name': st, 'mode': 'slave' if names[n]['dir'] == 'in' else 'master',
                          'signals': {'valid': n, 'ready': rdy, 'data': dat}})
    return cands


def cmd_extract(a):
    ctx = load(a.work)
    w = ctx['work']
    inc = ' '.join(f'-I {d}' for d in ctx['incdirs'])
    libs = '\n'.join(f'read_verilog -lib {v}' for v in ctx['mem_verilog'])
    srcs = ' '.join(ctx['sources'])
    ys = f'''{libs}
plugin -i slang
read_slang --top {ctx['top']} --keep-hierarchy {inc} {srcs}
hierarchy -top {ctx['top']}
proc
write_json {w}/design.json
opt_clean
opt_dff
opt_clean
memory_collect
tee -q -o {w}/stat.txt stat
write_json {w}/design_opt.json
'''
    open(os.path.join(w, 'extract.ys'), 'w').write(ys)
    rc, out = oss(ctx, f'yosys -q -l {w}/extract.log -s {w}/extract.ys')
    if rc:
        die(f'elaboration failed — {w}/extract.log\n{out.strip()[-800:]}')
    d = json.load(open(os.path.join(w, 'design_opt.json')))
    mods = d['modules']
    top = ctx['top']
    if top not in mods:
        die(f'top {top} not in the elaborated design ({list(mods)[:8]})')
    macros = {os.path.splitext(os.path.basename(x))[0] for x in ctx['mem_lef']}
    clocks, resets = collections.Counter(), {}
    tree, memories, inferred = [], [], []

    def netname_map(m):
        nm = {}
        for n, info in sorted(m.get('netnames', {}).items(), key=lambda kv: kv[1].get('hide_name', 0)):
            for i, b in enumerate(info['bits']):
                if isinstance(b, int) and b not in nm:
                    nm[b] = n if len(info['bits']) == 1 else f'{n}[{i}]'
        return nm

    def walk(mname, path, bmap):
        m = mods[mname]
        local = netname_map(m)
        name = lambda b: bmap.get(b) or (f'{path}.{local.get(b, b)}' if path else local.get(b, str(b)))
        flops = 0
        for cn, c in m.get('cells', {}).items():
            ty, con, par = c['type'], c.get('connections', {}), c.get('parameters', {})
            if ty in DFF:
                flops += int(par.get('WIDTH', '1'), 2)
                if con.get('CLK'):
                    pol = int(par.get('CLK_POLARITY', '1'), 2)
                    clocks[(name(con['CLK'][0]), 'pos' if pol else 'neg')] += int(par.get('WIDTH', '1'), 2)
                for pin, kind, ppar in (('ARST', 'async', 'ARST_POLARITY'), ('SRST', 'sync', 'SRST_POLARITY')):
                    if con.get(pin):
                        rn = name(con[pin][0])
                        r = resets.setdefault((rn, kind), {'active': 'high' if int(par.get(ppar, '1'), 2) else 'low',
                                                           'flops': 0})
                        r['flops'] += int(par.get('WIDTH', '1'), 2)
            elif ty == '$mem_v2':
                inferred.append({'path': f'{path}.{cn}' if path else cn, 'width': int(par['WIDTH'], 2),
                                 'depth': int(par['SIZE'], 2), 'rd_ports': int(par['RD_PORTS'], 2),
                                 'wr_ports': int(par['WR_PORTS'], 2)})
            elif base_mod(ty) in macros:
                memories.append({'inst': (f'{path}.{cn}' if path else cn).lstrip('\\'), 'macro': base_mod(ty),
                                 'clocks': {pn: name(b[0]) for pn, b in con.items()
                                            if re.match(r'clk\d*$', pn, re.I) and b and isinstance(b[0], int)}})
            elif ty in mods and not mods[ty].get('attributes', {}).get('blackbox'):
                cmap = {}
                child = mods[ty]
                for pn, pinfo in child.get('ports', {}).items():
                    pb = con.get(pn, [])
                    for cb, parb in zip(pinfo['bits'], pb):
                        if isinstance(parb, int):
                            cmap[cb] = name(parb)
                walk(ty, f'{path}.{cn}' if path else cn.lstrip('\\'), cmap)
        tree.append({'path': path or top, 'module': base_mod(mname), 'flops': flops,
                     'cells': len(m.get('cells', {}))})

    tmod = mods[top]
    tmap = {}
    for pn, pinfo in tmod['ports'].items():
        for i, b in enumerate(pinfo['bits']):
            tmap[b] = pn if len(pinfo['bits']) == 1 else f'{pn}[{i}]'
    walk(top, '', tmap)
    ports = [{'name': pn, 'dir': {'input': 'in', 'output': 'out', 'inout': 'inout'}[pi['direction']],
              'width': len(pi['bits'])} for pn, pi in tmod['ports'].items()]
    top_ports = {p['name'] for p in ports}
    clk_list = [{'net': n, 'edge': e, 'flops': c, 'top_port': n in top_ports} for (n, e), c in clocks.most_common()]
    # '$' nets are reset terms yosys merged with logic (reset | clear) — not reset nets
    rst_list = [{'net': n, 'kind': k, **v, 'top_port': n in top_ports} for (n, k), v in resets.items() if '$' not in n]
    derived = sum(v['flops'] for (n, k), v in resets.items() if '$' in n)
    docs = {}
    os.makedirs(os.path.join(w, 'docs'), exist_ok=True)
    for dp in ctx['docs']:
        docs[dp] = doc_text(ctx, dp, os.path.join(w, 'docs', os.path.basename(dp) + '.txt'))
    facts = {'top': top, 'ports': ports, 'tree': sorted(tree, key=lambda x: x['path']), 'clocks': clk_list,
             'resets': rst_list, 'derived_reset_flops': derived, 'memories': memories, 'inferred_memories': inferred,
             'fsm_candidates': fsm_candidates(ctx['sources']), 'interfaces': iface_candidates(ports),
             'sdc': parse_sdc(ctx['sdc']), 'upf': parse_upf(ctx['upf']), 'docs': docs,
             'stat': os.path.join(w, 'stat.txt')}
    save_json(os.path.join(w, 'facts.json'), facts)
    L = [f'# facts — {ctx["block"]} (top {top})', '',
         f'ports: {len(ports)} ({sum(p["width"] for p in ports)} bits)  modules: {len(tree)}  flops: '
         f'{sum(t["flops"] for t in tree)}', '', '## clocks (flop clock nets)']
    L += [f'- {c["net"]} {c["edge"]}edge, {c["flops"]} flops{"" if c["top_port"] else "  (internal — generated / gated?)"}' for c in clk_list]
    L += ['', '## resets']
    L += [f'- {r["net"]} {r["kind"]} active-{r["active"]}, {r["flops"]} flops{"" if r["top_port"] else "  (internal)"}' for r in rst_list]
    if derived:
        L.append(f'- {derived} flops with a sync reset merged from logic (reset | clear) — read the RTL')
    L += ['', '## memories'] + [f'- {m["inst"]}: {m["macro"]}' for m in memories]
    L += [f'- inferred {m["path"]}: {m["depth"]}x{m["width"]} ({m["rd_ports"]}R/{m["wr_ports"]}W)' for m in inferred]
    L += ['', '## interface candidates'] + [f'- {c["protocol"]} {c.get("prefix") or c.get("name")} ({c["mode"]})' for c in facts['interfaces']]
    L += ['', '## FSM candidates'] + [f'- {os.path.basename(f["file"])}:{f["line"]} {f["registers"]} {f["type"]} '
                                      f'{len(f["states"])} states' for f in facts['fsm_candidates']]
    L += ['', '## module tree'] + [f'- {t["path"]} ({t["module"]}) flops {t["flops"]}' for t in facts['tree']]
    s = facts['sdc']
    L += ['', f'## SDC: {len(s["clocks"])} clock(s), {len(s["generated"])} generated, {len(s["input_delay"])} input / '
              f'{len(s["output_delay"])} output delays, {s["false_paths"]} false paths']
    L += [f'- {c["name"]} {c["period_ns"]} ns on {c["port"]}' for c in s['clocks']]
    u = facts['upf']
    L += ['', f'## UPF: {len(u["domains"])} domain(s), {len(u["isolation"])} isolation, {u["level_shifters"]} level '
              f'shifters, {u["switches"]} switches'] + [f'- {d["name"]} {d["elements"]} {d["supply"]}' for d in u['domains']]
    L += ['', '## documents'] + [f'- {os.path.basename(k)}: {v}' for k, v in docs.items()]
    open(os.path.join(w, 'facts.md'), 'w').write('\n'.join(L) + '\n')
    print('\n'.join(L[:14]))
    print(f'... facts: {w}/facts.md / facts.json')
    return 0


# ── index ───────────────────────────────────────────────────────────────────
def cmd_index(a):
    ctx = load(a.work)
    rows = []
    for p in ctx['sources']:
        t = open(p, errors='replace').read().split('\n')
        cur = None
        for i, ln in enumerate(t, 1):
            m = re.match(r'\s*(module|package|interface)\s+(\w+)', ln)
            if m and cur is None:
                cur = (m.group(1), m.group(2), i)
            if cur and re.match(rf'\s*end{cur[0]}\b', ln):
                rows.append({'kind': cur[0], 'name': cur[1], 'file': p, 'start': cur[2], 'end': i, 'lines': i - cur[2] + 1})
                cur = None
    save_json(os.path.join(ctx['work'], 'index.json'), rows)
    for r in rows:
        print(f'{r["kind"]:9s} {r["name"]:28s} {os.path.relpath(r["file"], ROOT)}:{r["start"]}-{r["end"]} ({r["lines"]} lines)')
    return 0


# ── skeleton ────────────────────────────────────────────────────────────────
def macro_geometry(macro):
    m = re.search(r'(\d+)x(\d+)', macro)
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)   # (width, depth) — sky130 sram naming


def macro_ports(ctx, macro):
    """port groups of a memory macro from its Verilog model: name -> rw / r / w"""
    src = next((v for v in ctx['mem_verilog'] if os.path.basename(v).startswith(macro)), '')
    if not src:
        return []
    t = open(src, errors='replace').read()
    ins = set(re.findall(r'\binput\b[^;]*?\b(\w+)\s*[;,)]', t)) | set(re.findall(r'\binput\s+(?:wire\s+)?(?:\[[^\]]*\]\s*)?(\w+)', t))
    groups = sorted({m.group(1) for n in ins for m in [re.match(r'clk(\d+)$', n)] if m})
    out = []
    for g in groups:
        has_we = any(re.match(rf'(we|web|wen)\w*{g}$', n) for n in ins)
        has_din = any(re.match(rf'(din|wdata|d)\w*{g}$', n) for n in ins)
        out.append({'name': f'p{g}', 'type': 'rw' if has_we and has_din else ('w' if has_din else 'r'),
                    'pin': f'clk{g}'})
    return out


def yq(v):
    return json.dumps(v)


def cmd_skeleton(a):
    ctx = load(a.work)
    f = json.load(open(os.path.join(ctx['work'], 'facts.json')))
    out = ctx['out']
    spec_dir, rtl_dir = os.path.join(out, 'spec'), os.path.join(out, 'rtl')
    if os.path.exists(os.path.join(spec_dir, f'{ctx["block"]}.spec.yaml')) and not a.force:
        die(f'{spec_dir}/{ctx["block"]}.spec.yaml exists — --force to overwrite (its backup is kept)')
    os.makedirs(spec_dir, exist_ok=True)
    os.makedirs(rtl_dir, exist_ok=True)
    names = [os.path.basename(s) for s in ctx['sources']]
    dup = [n for n, c in collections.Counter(names).items() if c > 1]
    if dup:
        die(f'source file names collide when copied flat into rtl/: {dup}')
    for s in ctx['sources']:
        shutil.copy2(s, rtl_dir)
    with open(os.path.join(out, f'{ctx["block"]}.f'), 'w') as fh:
        fh.write('\n'.join(f'rtl/{n}' for n in names) + '\n')
    sdc_clk = {c['port']: c for c in f['sdc']['clocks']}
    Q = []                                      # (table, item) questions
    L = ['# CBflow block spec — recovered by the reverse-engineering skill from the existing RTL',
         f'# ({ctx["created"]}; facts: {os.path.relpath(ctx["work"], ROOT)}/facts.md). Mechanical fields are exact;',
         '# fields marked TBD need the design owner (see <block>_questions.md).',
         'spec_version: 1', f'block: {ctx["block"]}', 'version: "1.0"', 'vendor: TBD', 'library: TBD',
         f'description: {yq("TBD — recovered from " + ctx["top"] + " RTL")}', '', 'ports:']
    Q += [('A', 'vendor / library / description / version of the block')]
    port_if = {}
    for c in f['interfaces']:
        nm = c.get('name') or (c['prefix'].rstrip('_') or c['protocol'])
        c['iname'] = nm
        sigs = list(c['signals'].values()) if c['protocol'] == 'valid_ready' else \
            [p['name'] for p in f['ports'] if p['name'].lower().startswith(c['prefix'].lower())]
        for s in sigs:
            port_if.setdefault(s, nm)
    for p in f['ports']:
        L.append(f'  - {{name: {p["name"]}, dir: {p["dir"]}, width: {p["width"]}'
                 + (f', interface: {port_if[p["name"]]}' if p['name'] in port_if else '') + '}')
    L += ['', 'clocks:']
    for c in [c for c in f['clocks'] if c['top_port']]:
        s = sdc_clk.get(c['net'])
        per = s['period_ns'] if s and s['period_ns'] else None
        if per is None:
            Q.append(('B', f'clock {c["net"]}: no SDC period — proposed 10.0 ns'))
        L.append(f'  - {{name: {s["name"] if s else c["net"]}, port: {c["net"]}, period_ns: {per or 10.0}}}')
    for c in [c for c in f['clocks'] if not c['top_port']]:
        Q.append(('A', f'internal clock net {c["net"]} ({c["flops"]} flops): generated / divided / gated clock? '
                       'needs a create_generated_clock and a uarch note'))
    L += ['', 'resets:']
    by_port = collections.defaultdict(list)
    for r in [r for r in f['resets'] if r['top_port']]:
        by_port[r['net']].append(r)
    for pn, rs in by_port.items():
        r = max(rs, key=lambda x: x['flops'])        # declared by its majority use
        L.append(f'  - {{name: {pn}, port: {pn}, active: {r["active"]}, synchronous: '
                 f'{"true" if r["kind"] == "sync" else "false"}}}')
        if len(rs) > 1:
            Q.append(('A', f'reset {pn} is used ' + ' and '.join(f'{x["kind"]} ({x["flops"]} flops)' for x in rs) +
                           ' — which clock domains, and is the mixed use intended (CDC / RDC)?'))
    internal = [r for r in f['resets'] if not r['top_port']]
    if internal:
        Q.append(('A', f'{len(internal)} internal reset nets (' + ', '.join(r['net'] for r in internal[:12]) +
                       (' …' if len(internal) > 12 else '') + '): reset tree — synchronisers / soft resets / '
                       'per-block resets? describe in uarch §4'))
    L += ['', 'interfaces:']
    for c in f['interfaces']:
        if c['protocol'] == 'valid_ready':
            L.append(f'  - {{name: {c["iname"]}, protocol: valid_ready, mode: {c["mode"]}, signals: '
                     f'{{valid: {c["signals"]["valid"]}, ready: {c["signals"]["ready"]}, data: {c["signals"]["data"]}}}}}')
        else:
            L.append(f'  - {{name: {c["iname"]}, protocol: {c["protocol"]}, mode: {c["mode"]}, prefix: {yq(c["prefix"])}}}'
                     + ('   # registers: <block>_regs.rdl once written (R2)' if c['protocol'] == 'apb4' else ''))
    if not f['interfaces']:
        L[-1] = 'interfaces: []'
    up = f['upf']
    if up['domains']:
        L += ['', 'power:', '  domains:']
        for d in up['domains']:
            sp = d.get('supply') or {}
            L.append(f'    - {{name: {d["name"]}, elements: {yq(d["elements"])}, supply: {{power: {sp.get("power", "TBD")}, '
                     f'ground: {sp.get("ground", "TBD")}}}}}')
    if f['memories']:
        L += ['', 'memories:']
        for m in f['memories']:
            wdt, dep = macro_geometry(m['macro'])
            pts = macro_ports(ctx, m['macro'])
            for p in pts:                       # the block clock driving the macro pin
                p['clock'] = m.get('clocks', {}).get(p['pin'], 'TBD')
            L.append(f'  - inst: {m["inst"]}\n    macro: {m["macro"]}\n    depth: {dep or "TBD"}\n    width: {wdt or "TBD"}')
            L.append('    ports: [' + ', '.join(f'{{name: {p["name"]}, type: {p["type"]}, clock: {p["clock"]}}}' for p in pts) + ']')
            L.append('    mbist: {enable: false}   # TBD: planned for memory test?')
        for mac in sorted({m['macro'] for m in f['memories']}):
            insts = [m['inst'] for m in f['memories'] if m['macro'] == mac]
            Q.append(('A', f'{len(insts)} x {mac} ({", ".join(insts[:6])}{" …" if len(insts) > 6 else ""}): '
                           'MBIST algorithm / groups; port use per cycle (uarch §8)'))
    L += ['', 'rtl:', f'  top: {ctx["top"]}', '  sources: [' + ', '.join(f'../rtl/{n}' for n in names) + ']']
    s = f['sdc']
    if s['clocks'] and len(s['clocks']) == 1 and s['input_delay'] and s['output_delay'] and s['clocks'][0]['period_ns']:
        per = s['clocks'][0]['period_ns']
        L += ['', 'io_timing:', f'  input_delay_pct: {round(100 * max(d["value"] or 0 for d in s["input_delay"]) / per)}',
              f'  output_delay_pct: {round(100 * max(d["value"] or 0 for d in s["output_delay"]) / per)}',
              f'  output_load_pf: {s["load"] or 0.0}']
    elif len(s['clocks']) > 1:
        Q.append(('A', f'{len(s["clocks"])} SDC clocks: CBflow generates IO delays for single-clock blocks only — '
                       'keep the original IO delays as a block SDC overlay'))
    if s['generated'] or s['false_paths']:
        Q.append(('A', f'SDC exceptions to carry over by hand: {len(s["generated"])} generated clocks, '
                       f'{s["false_paths"]} false paths (spec SDC models clocks / IO / async-reset paths only)'))
    if len([c for c in f['clocks'] if c['top_port']]) > 1:
        Q.append(('A', 'more than one clock: DV uvmgen supports one clock + one reset — DV environment needs '
                       'per-domain agents (note for TB_SETUP)'))
    L += ['', 'features: []   # R2: one entry per behaviour the RTL implements (id, name, milestone M1-M4, tests)']
    spec_path = os.path.join(spec_dir, f'{ctx["block"]}.spec.yaml')
    if os.path.exists(spec_path):
        shutil.copy2(spec_path, spec_path + '.' + datetime.datetime.now().strftime('%Y%m%d-%H%M%S') + '.bak')
    open(spec_path, 'w').write('\n'.join(L) + '\n')
    # uarch / questions / recovery skeletons (never overwrite the model's work)
    def put(name, text):
        p = os.path.join(spec_dir, name)
        if not os.path.exists(p):
            open(p, 'w').write(text)
    put('uarch.md', f'# {ctx["block"]} — micro-architecture (recovered)\n\n'
        'Every structural statement cites file:line of the original RTL.\n\n'
        '## 1 Deviations from documents\n\n## 2 Parameters\n\n## 3 Module tree\n'
        + ''.join(f'- (facts) `{t["path"]}` ({t["module"]}, {t["flops"]} flops)\n' for t in f['tree']) +
        '\n## 4 Clocks and resets\n' + ''.join(f'- (facts) {c["net"]} ({c["flops"]} flops)\n' for c in f['clocks']) +
        ''.join(f'- (facts) reset {r["net"]} {r["kind"]} active-{r["active"]}\n' for r in f['resets']) +
        '\n## 5 Interfaces and cycle contracts\n\n## 6 Datapath / pipeline\n\n## 7 FSMs (state, transitions, outputs)\n'
        + ''.join(f'- (facts) {os.path.basename(x["file"])}:{x["line"]} {x["registers"]} {x["states"]}\n' for x in f['fsm_candidates']) +
        '\n## 8 Memory system (port use per cycle)\n\n## 9 Registers / CSRs\n\n## 10 Interrupts\n\n## 11 Reset values\n\n'
        '## 12 Assertions\n\n## 13 Verification plan\n')
    put(f'{ctx["block"]}_questions.md', f'# {ctx["block"]} — questions for the design owner\n\n'
        '## A — needs the owner (RTL ambiguous, or documents and RTL disagree)\n| # | item | evidence | answer |\n|---|---|---|---|\n'
        + ''.join(f'| A{i} | {q} | facts.md | |\n' for i, (t, q) in enumerate([x for x in Q if x[0] == 'A'], 1)) +
        '\n## B — proposed defaults (accepted unless the owner objects)\n| # | item | default | owner |\n|---|---|---|---|\n'
        + ''.join(f'| B{i} | {q} | | |\n' for i, (t, q) in enumerate([x for x in Q if x[0] == 'B'], 1)))
    with open(os.path.join(spec_dir, 'recovery.md'), 'w') as fh:
        fh.write(f'# {ctx["block"]} — recovery provenance\n\n- recovered {ctx["created"]} from top `{ctx["top"]}`\n'
                 f'- library tag {ctx["lib_tag"]}\n- facts: `{os.path.relpath(ctx["work"], ROOT)}/facts.json`\n\n'
                 '| source | sha256[:16] |\n|---|---|\n' + ''.join(f'| {p} | {h} |\n' for p, h in ctx['hashes'].items()) +
                 '\nMechanical (tools): ports, clocks / resets, memories, module tree, SDC / UPF values.\n'
                 'Inferred (model, cites file:line): interfaces contracts, registers, FSM behaviour, features, uarch.\n'
                 'Gate results: verify.json in the work dir.\n')
    print(f'skeleton: {spec_path}\n  rtl: {len(names)} file(s) -> {rtl_dir}; {ctx["block"]}.f\n  questions: '
          f'{len([q for q in Q if q[0] == "A"])} for the owner, {len([q for q in Q if q[0] == "B"])} proposed defaults')
    return 0


# ── register read-back testbench ────────────────────────────────────────────
RDL_DUMP = r'''
import json, sys
from systemrdl import RDLCompiler
from systemrdl.node import RegNode, FieldNode
c = RDLCompiler(); c.compile_file(sys.argv[1]); root = c.elaborate()
regs = []
for n in root.descendants(unroll=True):
    if isinstance(n, RegNode):
        fl = []
        for f in n.fields():
            fl.append({'name': f.inst_name, 'lsb': f.lsb, 'msb': f.msb, 'sw': str(f.get_property('sw')).split('.')[-1],
                       'reset': f.get_property('reset') if isinstance(f.get_property('reset'), int) else None,
                       'onwrite': str(f.get_property('onwrite')) if f.get_property('onwrite') else '',
                       'singlepulse': bool(f.get_property('singlepulse')), 'hw': str(f.get_property('hw')).split('.')[-1]})
        regs.append({'name': n.get_path(), 'addr': n.absolute_address, 'width': n.get_property('regwidth'), 'fields': fl})
json.dump(regs, open(sys.argv[2], 'w'), indent=1)
'''


def spec_yaml(ctx):
    return os.path.join(ctx['out'], 'spec', f'{ctx["block"]}.spec.yaml')


def run_spec_check(ctx):
    w = ctx['work']
    rc, out = oss(ctx, f'PYTHONPATH=$CBFLOW_OSS_PYTHON python3 {SPEC_TOOL} check --spec {spec_yaml(ctx)} '
                       f'-o {w}/spec.json --report {w}/spec_check.rpt')
    return rc, (open(f'{w}/spec_check.rpt').read() if os.path.isfile(f'{w}/spec_check.rpt') else out)


def cmd_regtb(a):
    ctx = load(a.work)
    w = ctx['work']
    r = write_regtb(ctx)
    if r is None:
        return 0
    tb, regs = r
    srcs = ' '.join(ctx['mem_verilog'] + ctx['sources'])
    inc = ' '.join(f'-I{d}' for d in ctx['incdirs'])
    rc, out = oss(ctx, f'cd {w} && rm -rf regtb_obj && verilator --binary --timing -Wno-fatal -Wno-lint -Wno-style '
                       f'--top-module rev_regtb -Mdir regtb_obj {inc} {srcs} {tb} > regtb_build.log 2>&1 && '
                       f'./regtb_obj/Vrev_regtb > regtb_sim.log 2>&1; echo rc=$?')
    log = open(f'{w}/regtb_sim.log').read() if os.path.isfile(f'{w}/regtb_sim.log') else ''
    m = re.search(r'REGTB checks=(\d+) errors=(\d+)', log)
    res = {'registers': len(regs), 'checks': int(m.group(1)) if m else 0, 'errors': int(m.group(2)) if m else -1,
           'fails': [l for l in log.splitlines() if l.startswith('REGFAIL')][:20],
           'build_log': f'{w}/regtb_build.log', 'sim_log': f'{w}/regtb_sim.log'}
    save_json(f'{w}/regtb.json', res)
    print(f'regtb: {res["registers"]} register(s), {res["checks"]} check(s), {res["errors"]} error(s)'
          + ('' if m else f' — testbench did not run, see {w}/regtb_build.log'))
    return 0 if m and res['errors'] == 0 else 1


def write_regtb(ctx):
    """<work>/rev_regtb.sv from the spec + RDL -> (tb, regs), None without an APB4 register interface"""
    w = ctx['work']
    rc, rep = run_spec_check(ctx)
    if rc:
        die(f'spec check fails — fix it first:\n{rep[-600:]}')
    spec = json.load(open(f'{w}/spec.json'))
    rif = [i for i in spec.get('interfaces', []) if i.get('protocol') == 'apb4' and i.get('registers')]
    if not rif:
        print('regtb: no APB4 register interface with registers in the spec — nothing to read back')
        return None
    rif = rif[0]
    rdl = spec.get('_registers_rdl') or rif['registers']
    open(f'{w}/rdl_dump.py', 'w').write(RDL_DUMP)
    rc, out = oss(ctx, f'PYTHONPATH=$CBFLOW_OSS_PYTHON python3 {w}/rdl_dump.py {rdl} {w}/regs.json')
    if rc:
        die(f'RDL elaboration failed: {out[-500:]}')
    regs = json.load(open(f'{w}/regs.json'))
    pre = rif['prefix']
    base = int(str(rif.get('base_address', 0)), 0)
    ports = {p['name']: p for p in spec['ports']}
    clk = spec['clocks'][0]['port']
    rst = spec['resets'][0] if spec.get('resets') else None
    aw = ports[f'{pre}paddr']['width']
    dw = ports[f'{pre}pwdata']['width']
    L = ['`timescale 1ns/1ps', 'module rev_regtb;']
    for p in spec['ports']:
        L.append(f'  logic [{p["width"] - 1}:0] {p["name"]};' if p['width'] > 1 else f'  logic {p["name"]};')
    L.append(f'  {spec["rtl"]["top"]} dut (' + ', '.join(f'.{p["name"]}({p["name"]})' for p in spec['ports']) + ');')
    L.append('  integer errs = 0, checks = 0;')
    L.append(f'  initial {clk} = 0; always #5 {clk} = ~{clk};')
    for c in spec['clocks'][1:]:
        L.append(f'  initial {c["port"]} = 0; always #{max(1, round(c["period_ns"] / 2))} {c["port"]} = ~{c["port"]};')
    L.append(f'  task automatic apb_wr(input [{aw - 1}:0] a, input [{dw - 1}:0] d); begin')
    L.append(f'    @(posedge {clk}); {pre}psel <= 1; {pre}penable <= 0; {pre}pwrite <= 1; {pre}paddr <= a; {pre}pwdata <= d; {pre}pstrb <= \'1;')
    L.append(f'    @(posedge {clk}); {pre}penable <= 1; do @(posedge {clk}); while (!{pre}pready);')
    L.append(f'    {pre}psel <= 0; {pre}penable <= 0; {pre}pwrite <= 0; end endtask')
    L.append(f'  task automatic apb_rd(input [{aw - 1}:0] a, output [{dw - 1}:0] d); begin')
    L.append(f'    @(posedge {clk}); {pre}psel <= 1; {pre}penable <= 0; {pre}pwrite <= 0; {pre}paddr <= a;')
    L.append(f'    @(posedge {clk}); {pre}penable <= 1; do @(posedge {clk}); while (!{pre}pready); d = {pre}prdata;')
    L.append(f'    {pre}psel <= 0; {pre}penable <= 0; end endtask')
    L.append(f'  logic [{dw - 1}:0] rd;')
    L.append('  initial begin')
    others = [p for p in spec['ports'] if p['dir'] == 'in' and p['name'] not in {c['port'] for c in spec['clocks']}
              and (not rst or p['name'] != rst['port'])]
    for p in others:
        L.append(f'    {p["name"]} = 0;')
    if rst:
        on, off = ('1', '0') if rst['active'] == 'high' else ('0', '1')
        L.append(f'    {rst["port"]} = {on}; repeat (8) @(posedge {clk}); {rst["port"]} = {off}; repeat (4) @(posedge {clk});')
    checked = 0
    for r in regs:
        a_ = base + r['addr']
        rmask = 0
        rval = 0
        for fl in r['fields']:
            if fl['sw'] in ('r', 'rw', 'rw1', 'r_w') and fl['reset'] is not None and fl['hw'] in ('r', 'na', 'w', 'rw'):
                m = ((1 << (fl['msb'] - fl['lsb'] + 1)) - 1) << fl['lsb']
                if fl['hw'] in ('na', 'r'):          # value not driven by the design -> reset is observable
                    rmask |= m
                    rval |= (fl['reset'] << fl['lsb']) & m
        if rmask:
            checked += 1
            L.append(f'    apb_rd({aw}\'h{a_:x}, rd); checks++; if ((rd & {dw}\'h{rmask:x}) !== {dw}\'h{rval:x}) begin errs++; '
                     f'$display("REGFAIL reset {r["name"]} @0x{a_:x}: read %h expected {rval:x} (mask {rmask:x})", rd); end '
                     f'else $display("REGPASS reset {r["name"]} @0x{a_:x}");')
        wmask = 0
        for fl in r['fields']:
            if fl['sw'] == 'rw' and fl['hw'] in ('r', 'na') and not fl['onwrite'] and not fl['singlepulse']:
                wmask |= ((1 << (fl['msb'] - fl['lsb'] + 1)) - 1) << fl['lsb']
        if wmask:
            pat = 0xA5A5A5A5A5A5A5A5 & ((1 << dw) - 1) & wmask
            L.append(f'    apb_wr({aw}\'h{a_:x}, {dw}\'h{pat:x}); apb_rd({aw}\'h{a_:x}, rd); checks++; '
                     f'if ((rd & {dw}\'h{wmask:x}) !== {dw}\'h{pat:x}) begin errs++; '
                     f'$display("REGFAIL rw {r["name"]} @0x{a_:x}: read %h wrote {pat:x} (mask {wmask:x})", rd); end '
                     f'else $display("REGPASS rw {r["name"]} @0x{a_:x}");')
    L.append('    $display("REGTB checks=%0d errors=%0d", checks, errs); $finish; end')
    L.append('  initial begin #5000000; $display("REGTB timeout"); $finish; end')
    L.append('endmodule')
    tb = f'{w}/rev_regtb.sv'
    open(tb, 'w').write('\n'.join(L) + '\n')
    return tb, regs


# ── verify ──────────────────────────────────────────────────────────────────
def cmd_verify(a):
    ctx = load(a.work)
    w = ctx['work']
    f = json.load(open(f'{w}/facts.json'))
    G = []

    def gate(name, ok, detail, status=None):
        G.append({'gate': name, 'status': status or ('PASS' if ok else 'FAIL'), 'detail': detail})

    rc, rep = run_spec_check(ctx)
    errs = re.findall(r'(?m)^\s*ERROR[: ].*$', rep) or ([] if rc == 0 else [rep.strip()[-300:]])
    gate('schema', rc == 0, 'spec_tool check: ' + ('0 errors' if rc == 0 else '; '.join(errs[:3])))
    if rc:
        save_json(f'{w}/verify.json', {'gates': G, 'verdict': 'FAIL'})
        print(f'FAIL schema — {errs[:3]}')
        return 1
    spec = json.load(open(f'{w}/spec.json'))
    macros = [os.path.splitext(os.path.basename(x))[0] for x in ctx['mem_lef']]
    rc, out = oss(ctx, f'PYTHONPATH=$CBFLOW_OSS_PYTHON python3 {SPEC_TOOL} ports --spec {w}/spec.json --json {w}/design.json '
                       f'--memory-macros {" ".join(macros)} --report {w}/ports.rpt')
    rpt = open(f'{w}/ports.rpt').read() if os.path.isfile(f'{w}/ports.rpt') else out
    mm = re.search(r'Mismatches\s*:\s*(\d+)', rpt)
    n = int(mm.group(1)) if mm else -1
    gate('ports_memories', n == 0, f'{n} mismatch(es) vs the original RTL ({w}/ports.rpt)')
    sp_ports = {c['port'] for c in spec.get('clocks', [])}
    miss = [c['net'] for c in f['clocks'] if c['top_port'] and c['net'] not in sp_ports]
    gate('clocks', not miss, 'every flop clock port declared' if not miss else f'undeclared clock ports: {miss}')
    sp_rst = {r['port'] for r in spec.get('resets', [])}
    missr = sorted({r['net'] for r in f['resets'] if r['top_port'] and r['net'] not in sp_rst})
    # a declared reset must match one of its RTL uses (a port used both sync and
    # async is declared by its majority use and raised in the questions)
    polar = []
    for x in spec.get('resets', []):
        uses = [r for r in f['resets'] if r['net'] == x['port']]
        if uses and not any(x['active'] == r['active'] and bool(x.get('synchronous', True)) == (r['kind'] == 'sync')
                            for r in uses):
            polar.append(x['port'])
    gate('resets', not missr and not polar, 'resets declared with the RTL polarity / kind' if not (missr or polar)
         else f'undeclared {missr}, polarity / kind differs {polar}')
    s = f['sdc']
    if s['clocks']:
        diffs = []
        for c in spec.get('clocks', []):
            o = next((x for x in s['clocks'] if x['port'] == c['port']), None)
            if o and o['period_ns'] and abs(o['period_ns'] - c['period_ns']) > 1e-6:
                diffs.append(f'{c["port"]} {c["period_ns"]} vs {o["period_ns"]}')
        gate('sdc_clocks', not diffs, 'clock periods equal the original SDC' if not diffs else '; '.join(diffs))
    else:
        gate('sdc_clocks', True, 'no original SDC given', 'SKIP')
    if ctx['upf'] and spec.get('power'):
        rc, out = oss(ctx, f'PYTHONPATH=$CBFLOW_OSS_PYTHON python3 {SPEC_TOOL} upf --spec {w}/spec.json -o {w}/gen.upf && '
                           f'PYTHONPATH=$CBFLOW_OSS_PYTHON python3 {RTL_CHECK} upf-check --upf {w}/gen.upf --design '
                           f'{w}/design.json --top {ctx["top"]} --spec {w}/spec.json -o {w}/upf_check.csv --report {w}/upf_check.rpt')
        gate('upf', rc == 0, f'generated UPF checked against the design ({w}/upf_check.rpt)')
    else:
        gate('upf', True, 'no UPF / power section', 'SKIP')
    rif = [i for i in spec.get('interfaces', []) if i.get('protocol') == 'apb4' and i.get('registers')]
    if rif and EXTERNAL_GATES is not None:      # proven by CBflow runs (MCP server)
        for g in ('register_readback', 'regs_regen'):
            gate(g, None, EXTERNAL_GATES[g][1], EXTERNAL_GATES[g][0])
    elif rif:
        rr = cmd_regtb(argparse.Namespace(work=a.work))
        res = json.load(open(f'{w}/regtb.json'))
        gate('register_readback', rr == 0, f'{res["checks"]} check(s) on the original RTL, {res["errors"]} error(s)'
             + (f': {res["fails"][:3]}' if res['fails'] else ''))
    else:
        gate('register_readback', True, 'no APB4 register interface in the spec', 'SKIP')
    # the register block regenerated from the recovered RDL must fit the core
    # RTL's hwif use (every hwif_in / hwif_out field it reads or drives)
    if rif and EXTERNAL_GATES is None:
        rdl = rif[0]['registers']
        shutil.rmtree(f'{w}/regen', ignore_errors=True)
        rc, out = oss(ctx, f'PYTHONPATH=$CBFLOW_OSS_PYTHON python3 {SPEC_TOOL} regs --rdl {rdl} --out {w}/regen')
        gen = sorted(glob.glob(f'{w}/regen/rtl/*.sv'))
        if rc or not gen:
            gate('regs_regen', False, f'register block generation from the RDL failed: {out.strip()[-200:]}')
        else:
            names = {os.path.basename(g) for g in gen}
            core = [s for s in ctx['sources'] if os.path.basename(s) not in names]
            pk = [g for g in gen if g.endswith('_pkg.sv')]
            srcs = ' '.join(pk + [g for g in gen if g not in pk] + core)
            libs = '; '.join(f'read_verilog -lib {v}' for v in ctx['mem_verilog'])
            rc, out = oss(ctx, f'yosys -q -l {w}/regen.log -p "{libs}{"; " if libs else ""}plugin -i slang; '
                               f'read_slang --top {ctx["top"]} --keep-hierarchy {srcs}; hierarchy -top {ctx["top"]}"')
            errs = [l for l in out.splitlines() if 'error' in l.lower()][:3]
            # RTL_SPEC adds the generated block itself: the spec's rtl.sources
            # must not define its modules / packages again
            defs = lambda p: set(re.findall(r'^\s*(?:module|package)\s+(\w+)', open(p, errors='replace').read(), re.M))
            gnames = set().union(*(defs(g) for g in gen))
            dup = [s for s in spec.get('rtl', {}).get('sources', []) if os.path.isfile(s) and defs(s) & gnames]
            if rc:
                gate('regs_regen', False, f'core RTL does not fit the regenerated register block: {errs} ({w}/regen.log)')
            elif dup:
                gate('regs_regen', False, 'rtl.sources defines the generated register block again (RTL_SPEC adds it): '
                     + ', '.join(os.path.basename(d) for d in dup) + ' — drop them from rtl.sources')
            else:
                gate('regs_regen', True, f'core RTL elaborates with the block regenerated from the RDL ({len(gen)} file(s))')
    qp = os.path.join(ctx['out'], 'spec', f'{ctx["block"]}_questions.md')
    open_a = len(re.findall(r'(?m)^\| A\d+ \|[^|]*\|[^|]*\|\s*\|', open(qp).read())) if os.path.isfile(qp) else -1
    gate('questions', os.path.isfile(qp), f'{open_a} owner question(s) open (table A)', 'INFO' if os.path.isfile(qp) else None)
    up = os.path.join(ctx['out'], 'spec', 'uarch.md')
    # the model's text only: skeleton lines are marked (facts)
    ut = '\n'.join(l for l in open(up).read().splitlines() if '(facts)' not in l) if os.path.isfile(up) else ''
    mods = sorted({t['module'] for t in f['tree']})
    described = [m for m in mods if re.search(rf'\b{re.escape(m)}\b', ut)]
    cites = len(re.findall(r'\.s?v:\d+', ut))
    gate('uarch_coverage', len(described) == len(mods) and cites > 0,
         f'{len(described)}/{len(mods)} modules described, {cites} file:line citations')
    feats = spec.get('features', []) or []
    gate('features', bool(feats), f'{len(feats)} feature(s) for the vPlan')
    bad = [g for g in G if g['status'] == 'FAIL']
    verdict = 'FAIL' if bad else 'PASS'
    save_json(f'{w}/verify.json', {'gates': G, 'verdict': verdict, 'checked_at': datetime.datetime.now().isoformat(timespec='seconds')})
    for g in G:
        print(f'  {g["status"]:5s} {g["gate"]:18s} {g["detail"]}')
    print(f'verify: {verdict} ({len(bad)} failing gate(s)) — {w}/verify.json')
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('intake')
    for k in ('project', 'block', 'phase', 'top'):
        p.add_argument(f'--{k}', required=True)
    p.add_argument('--filelist')
    p.add_argument('--rtl-dir')
    p.add_argument('--sdc')
    p.add_argument('--upf')
    p.add_argument('--docs', nargs='*')
    p.add_argument('--lib-tag')
    p.add_argument('--work')
    p.add_argument('--out', help='output dir instead of inputs/<P>/<B>/<PH> (blind tests)')
    for name in ('extract', 'index', 'regtb', 'verify'):
        sub.add_parser(name).add_argument('--work', required=True)
    p = sub.add_parser('skeleton')
    p.add_argument('--work', required=True)
    p.add_argument('--force', action='store_true')
    a = ap.parse_args()
    return {'intake': cmd_intake, 'extract': cmd_extract, 'index': cmd_index, 'skeleton': cmd_skeleton,
            'regtb': cmd_regtb, 'verify': cmd_verify}[a.cmd](a)


if __name__ == '__main__':
    sys.exit(main())
