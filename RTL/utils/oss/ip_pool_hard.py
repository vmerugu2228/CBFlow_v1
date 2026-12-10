#!/usr/bin/env python3
# =============================================================================
# ip_pool_hard.py — hard (analog / mixed-signal) IPs in the CBflow IP pool
#
# A hard IP is a layout macro for one technology (sky130A): recipe `kind: hard`,
# category `analog`. Import vendors only its views, normalised by kind:
#   ip_pool/analog/<family>/<version>/views/{gds,lef,mag,spice,cdl,verilog,lib,xschem,doc}/
# (scan-friendly for `library-manager add --category analog --path .../views`), plus the
# licence files. ip.yaml records each view's upstream path.
#
# Qualification per provided cell (inside the CBflow open-source tool container):
#   views  : GDS holds the cell, the SPICE netlist has `.subckt <cell>`, a Verilog model
#            defines `module <cell>`; LEF / Liberty optional (reported missing)
#   drc    : KLayout sky130A_mr.drc (the PV flow's options) on the GDS, 0 violations
#   lvs    : Magic extraction of the GDS vs the SPICE netlist with Netgen (sky130A setup),
#            "Circuits match uniquely"
#   model  : the Verilog model compiles (iverilog -g2012, else verilator --lint-only)
#   test   : optional recipe command (behavioural smoke test / spice sim)
#   abstract: a missing LEF is generated with Magic (`lef write -hide`) into
#            <version>/generated/lef/ — a derived view, recorded as such
#   liberty: MANDATORY (user, 2026-12-08) — a timing library for every corner of the policy's
#            reference standard-cell library (policy.yaml hard_ip_liberty): the provider's full
#            set (views/lib), else the pool generates the full set into <version>/generated/lib/
#            (<cell>__<corner>.lib, PDK naming): the reference library's header for that corner
#            (units, operating conditions) + the cell with its area (LEF), signal pins with
#            direction / width (Verilog model) and capacitance / limits (policy, recipe
#            qual.liberty overrides); supply pins (LEF USE POWER / GROUND, the USE_POWER_PINS
#            ifdef, or policy supply_pin_regex) stay in the LEF only. No timing arcs: paths into /
#            out of the IP are constrained in the design's SDC (clocks on generated-clock outputs,
#            IO-style delays or false paths), recorded as kind "abstract".
# `qualified` = views + drc + lvs + model + liberty pass (and the test, when the recipe has one).
# =============================================================================

import glob
import gzip
import os
import re
import shutil
import struct

VIEW_KINDS = ['gds', 'lef', 'mag', 'spice', 'cdl', 'verilog', 'lib', 'xschem', 'doc']
BINARY = ('.gds', '.gds2', '.gdsii', '.oas', '.gz', '.pdf', '.png', '.jpg', '.svg')
PDK = os.environ.get('CBFLOW_IP_QUAL_PDK', os.path.expanduser('~/eda/pdks/sky130A'))
DRC_DECK = os.path.join(PDK, 'libs.tech', 'klayout', 'drc', 'sky130A_mr.drc')
DRC_OPTIONS = {'feol': 'true', 'beol': 'true', 'offgrid': 'true', 'floating_met': 'false',
               'seal': 'false', 'sram_exclude': 'true', 'thr': '4'}
NETGEN_SETUP = os.path.join(PDK, 'libs.tech', 'netgen', 'sky130A_setup.tcl')
MAGICRC = os.path.join(PDK, 'libs.tech', 'magic', 'sky130A.magicrc')
LVS_PASS = re.compile(r'Circuits match uniquely', re.I)


# ── view parsing ─────────────────────────────────────────────────────────────
def gds_cells(path):
    """structure (cell) names of a GDSII file (STRNAME records)"""
    op = gzip.open if path.endswith('.gz') else open
    names = []
    with op(path, 'rb') as fh:
        data = fh.read()
    i = 0
    while i + 4 <= len(data):
        ln, rt = struct.unpack('>HH', data[i:i + 4])
        if ln < 4:
            break
        if rt == 0x0606:                           # STRNAME
            names.append(data[i + 4:i + ln].rstrip(b'\0').decode('ascii', 'replace'))
        i += ln
    return names


def spice_subckts(path):
    txt = open(path, errors='replace').read()
    return re.findall(r'^\s*\.subckt\s+(\S+)', txt, re.I | re.M)


def verilog_modules(path):
    txt = re.sub(r'//[^\n]*|/\*.*?\*/', ' ', open(path, errors='replace').read(), flags=re.S)
    return re.findall(r'^\s*module\s+(?:automatic\s+)?([A-Za-z_]\w*)', txt, re.M)


def lef_macros(path):
    """{macro: (w, h)} of a LEF file"""
    txt = open(path, errors='replace').read()
    out = {}
    for m in re.finditer(r'^\s*MACRO\s+(\S+)(.*?)^\s*END\s+\1', txt, re.S | re.M):
        s = re.search(r'SIZE\s+([\d.]+)\s+BY\s+([\d.]+)', m.group(2))
        out[m.group(1)] = (float(s.group(1)), float(s.group(2))) if s else None
    return out


def view_files(ip, kind):
    return [os.path.join(ip['_dir'], f) for f in (ip.get('views') or {}).get(kind, [])]


# ── import ───────────────────────────────────────────────────────────────────
def collect_views(src, recipe, select_files):
    """recipe views {kind: [globs]} -> {kind: [upstream rel paths]}"""
    out = {}
    for kind, pats in (recipe.get('views') or {}).items():
        if kind not in VIEW_KINDS:
            raise ValueError(f'views: unknown kind {kind} (one of {VIEW_KINDS})')
        files = select_files(src, pats, None)
        if files:
            out[kind] = files
    return out


def vendor_views(src, dest, views):
    """copy views to dest/views/<kind>/<basename> (gzipped GDS unpacked) -> {kind: [dest rel]}"""
    out = {}
    for kind, files in views.items():
        d = os.path.join(dest, 'views', kind)
        os.makedirs(d, exist_ok=True)
        for f in files:
            base = os.path.basename(f)
            if kind == 'gds' and base.endswith('.gz'):
                base = base[:-3]
                with gzip.open(os.path.join(src, f), 'rb') as i, open(os.path.join(d, base), 'wb') as o:
                    shutil.copyfileobj(i, o)
            else:
                if os.path.exists(os.path.join(d, base)):
                    raise ValueError(f'views/{kind}: two upstream files named {base}')
                shutil.copy2(os.path.join(src, f), os.path.join(d, base))
            out.setdefault(kind, []).append(f'views/{kind}/{base}')
    return out


def gds_from_mag(dest, vviews, cell, oss_run, _q, limit=None):
    """stream views/gds/<cell>.gds from the vendored Magic layout (all .mag in one dir) -> rel path;
    ValueError when an upstream GDS of that name is vendored or the stream exceeds `limit` bytes"""
    mags = [os.path.join(dest, f) for f in vviews.get('mag', [])]
    top = next((f for f in mags if os.path.basename(f) == f'{cell}.mag'), None)
    if not top:
        return None
    gd = os.path.join(dest, 'views', 'gds')
    os.makedirs(gd, exist_ok=True)
    out = os.path.join(gd, f'{cell}.gds')
    if os.path.exists(out):
        raise ValueError(f'views/gds/{cell}.gds is vendored from upstream (not overwritten)')
    sc = os.path.join(dest, f'.{cell}_gds.tcl')
    with open(sc, 'w') as fh:
        fh.write(f'addpath {os.path.dirname(top)}\nload {cell}\nselect top cell\ngds write {out}\nquit -noprompt\n')
    oss_run(f'magic -dnull -noconsole -rcfile {_q(MAGICRC)} {_q(sc)}', sc + '.log', os.path.dirname(top))
    for f in (sc, sc + '.log'):
        if os.path.exists(f):
            os.remove(f)
    if os.path.exists(out) and limit and os.path.getsize(out) > limit:
        size = os.path.getsize(out)
        os.remove(out)
        raise ValueError(f'GDS streamed for {cell} is {size} bytes, larger than {limit} (max_file_bytes_hard)')
    return f'views/gds/{cell}.gds' if os.path.exists(out) and os.path.getsize(out) else None


def check_views(dest, vviews, provides):
    """-> (problems, models) — every provided cell present in GDS / SPICE / Verilog model"""
    problems = []
    gcells = {c for f in vviews.get('gds', []) for c in gds_cells(os.path.join(dest, f))}
    subs = {c for k in ('spice', 'cdl') for f in vviews.get(k, []) for c in spice_subckts(os.path.join(dest, f))}
    mods = sorted({m for f in vviews.get('verilog', []) for m in verilog_modules(os.path.join(dest, f))})
    for p in provides:
        c = p['top']
        if not vviews.get('gds'):
            problems.append('no GDS view')
        elif c not in gcells:
            problems.append(f'cell {c} not in the GDS (cells: {sorted(gcells)[:6]})')
        if not (vviews.get('spice') or vviews.get('cdl')):
            problems.append('no SPICE / CDL netlist (LVS reference)')
        elif c not in subs:
            problems.append(f'.subckt {c} not in the SPICE / CDL netlists')
        if not vviews.get('verilog'):
            problems.append('no Verilog behavioural model')
        elif c not in mods:
            problems.append(f'module {c} not in the Verilog model')
    return sorted(set(problems)), mods


_PDK_DIODE = re.compile(r'^(D\S*)(\s+\S+\s+\S+\s+)(sky130_fd_pr__diode_\S+)(.*)$', re.I | re.M)


def std_cell_libs(nets):
    """PDK SPICE libraries of the sky130_fd_sc_<lib> cells the netlists instantiate but do not define
    (+ the per-cell files of the sky130_ef_sc_<lib> decap / fill cells, shipped next to the fd library)"""
    defined, used, ef = set(), set(), set()
    for f in nets:
        t = open(f, errors='replace').read()
        defined |= set(re.findall(r'^\s*\.subckt\s+(\S+)', t, re.I | re.M))
        used |= set(re.findall(r'^\s*X\S*\s.*?\b(sky130_fd_sc_\w+?)__\w+', t, re.I | re.M))
        if f.endswith(('.v', '.vg')):                     # gate-level Verilog: cell instances
            used |= set(re.findall(r'^\s*(sky130_fd_sc_\w+?)__\w+\s', t, re.M))
            ef |= set(re.findall(r'^\s*(sky130_ef_sc_(\w+?)__\w+)\s', t, re.M))
        ef |= set(re.findall(r'^\s*X\S*\s.*?\b(sky130_ef_sc_(\w+?)__\w+)', t, re.I | re.M))
    out = []
    for lib in sorted(used):
        if any(d.startswith(lib + '__') for d in defined):
            continue
        sp = os.path.join(PDK, 'libs.ref', lib, 'spice', f'{lib}.spice')
        if os.path.exists(sp):
            out.append(sp)
    for c, lib in sorted(ef):
        sp = os.path.join(PDK, 'libs.ref', f'sky130_fd_sc_{lib}', 'spice', f'{c}.spice')
        if c not in defined and os.path.exists(sp):
            out.append(sp)
    return out


def subckt_pins(path, name):
    """pin list of `.subckt <name>` in a SPICE file (continuation lines joined), or None"""
    txt = re.sub(r'\n\+', ' ', open(path, errors='replace').read())
    m = re.search(r'^\s*\.subckt\s+' + re.escape(name) + r'\s+([^\n]*)', txt, re.I | re.M)
    return [x for x in m.group(1).split() if '=' not in x] if m else None


def normalise_reference(src, dst):
    """work copy of a reference netlist for Netgen: PDK diodes written as SPICE `D` elements
    become subcircuit calls (`X... sky130_fd_pr__diode_*`), the form Magic's extraction uses,
    so both sides compare as the same device class (pins in order, area / pj kept)"""
    txt = open(src, errors='replace').read()
    txt = _PDK_DIODE.sub(lambda m: f'X{m.group(1)}{m.group(2)}{m.group(3)}'
                                   + m.group(4).replace(' pj=', ' perim='), txt)
    with open(dst, 'w') as fh:
        fh.write(txt)
    return dst


# ── qualification ────────────────────────────────────────────────────────────
def qualify_cell(ip, p, work, oss_run, _q, recipes):
    """one provided cell -> result dict (views / drc / lvs / model / test / abstract)"""
    cell = p['top']
    q = p.get('qual') or {}
    res = {'top': cell}
    os.makedirs(work, exist_ok=True)
    gds = view_files(ip, 'gds')
    nets = view_files(ip, 'spice') + view_files(ip, 'cdl')
    models = view_files(ip, 'verilog')
    lefs = view_files(ip, 'lef')
    libs = view_files(ip, 'lib')

    # views
    # an LVS reference is required unless LVS is skipped with a stated reason
    missing = [k for k, have in (('gds', gds), ('spice/cdl', nets), ('verilog', models))
               if not have and not (k == 'spice/cdl' and q.get('skip_lvs'))]
    gcells = {c for f in gds for c in gds_cells(f)}
    if gds and cell not in gcells:
        missing.append(f'cell {cell} in GDS')
    res['views'] = {'result': 'fail' if missing else 'pass', 'missing': missing,
                    'optional_missing': [k for k, have in (('lef', lefs), ('lib', libs)) if not have]
                                + (['spice/cdl (skip_lvs)'] if not nets and q.get('skip_lvs') else []),
                    'have': sorted(k for k in (ip.get('views') or {}))}
    gds_main = next((f for f in gds if cell in gds_cells(f)), gds[0] if gds else None)

    # DRC: KLayout manufacturing deck
    if gds_main and not q.get('skip_drc'):
        rdb = os.path.join(work, f'{p["name"]}_drc.lyrdb')
        rd = ' '.join(f'-rd {k}={v}' for k, v in {**DRC_OPTIONS, 'input': gds_main, 'top_cell': cell,
                                                   'report': rdb}.items())
        rc, out = oss_run(f'klayout -b -r {_q(DRC_DECK)} {rd}', os.path.join(work, f'{p["name"]}_drc.log'), work)
        if os.path.exists(rdb):
            x = open(rdb, errors='replace').read()
            items = re.search(r'<items>(.*)</items>', x, re.S)
            cats = re.findall(r"<category>'?([^<']+)'?</category>", items.group(1) if items else '')
            per = {}
            for c in cats:
                per[c] = per.get(c, 0) + 1
            waived = set(q.get('drc_waive') or [])          # recipe: rule names accepted (with reason in notes)
            open_n = sum(n for c, n in per.items() if c not in waived)
            res['drc'] = {'result': 'pass' if open_n == 0 else 'fail', 'violations': len(cats),
                          'open': open_n, 'rules': dict(sorted(per.items(), key=lambda kv: -kv[1])[:12]),
                          'deck': os.path.basename(DRC_DECK)}
        else:
            res['drc'] = {'result': 'fail', 'error': 'no report database (see qual log)'}
        # second opinion: Magic's full DRC style on the same GDS (both engines must be clean,
        # or every flagged rule waived in the recipe with its reason)
        ms = os.path.join(work, f'{p["name"]}_mdrc.tcl')
        with open(ms, 'w') as fh:
            fh.write(f'gds read {gds_main}\nload {cell}\nselect top cell\ndrc euclidean on\n'
                     'drc style drc(full)\ndrc check\ndrc catchup\n'
                     'puts "MAGIC_DRC_TOTAL [drc list count total]"\n'
                     'foreach {why boxes} [drc listall why] { puts "WHY [llength $boxes] $why" }\nquit -noprompt\n')
        rc, out = oss_run(f'magic -dnull -noconsole -rcfile {_q(MAGICRC)} {_q(ms)}',
                          os.path.join(work, f'{p["name"]}_mdrc.log'), work)
        m = re.search(r'MAGIC_DRC_TOTAL\s+(\d+)', out)
        mrules = {w: int(n) for n, w in re.findall(r'^WHY\s+(\d+)\s+(.*)$', out, re.M)}
        waived = set(q.get('drc_waive') or [])
        mopen = sum(n for w, n in mrules.items() if not any(x in w for x in waived))
        # total = the per-rule boxes listed (what `open` counts); count_total = Magic's own figure
        res['drc']['magic'] = {'total': sum(mrules.values()) if m else None, 'open': mopen if m else None,
                               'count_total': int(m.group(1)) if m else None, 'rules': mrules}
        if res['drc'].get('result') == 'pass' and (not m or mopen):
            res['drc']['result'] = 'fail'
    elif q.get('skip_drc'):
        res['drc'] = {'result': 'skipped', 'reason': q.get('skip_drc')}

    # LVS: Magic extraction vs the SPICE netlist (Netgen)
    # recipe qual.lvs_refs (IP-relative paths, SPICE or gate-level Verilog) replace the spice / cdl
    # views as the reference; qual.lvs_ref_top names its top subckt when it is not the cell
    lvs_nets = [os.path.join(ip['_dir'], f) for f in q.get('lvs_refs') or []] or nets
    ref_top = q.get('lvs_ref_top') or cell
    if gds_main and lvs_nets and not q.get('skip_lvs'):
        sp_nets = [f for f in lvs_nets if not f.endswith(('.v', '.vg'))]
        vl_nets = [f for f in lvs_nets if f.endswith(('.v', '.vg'))]
        ref = next((f for f in sp_nets if ref_top in spice_subckts(f)), sp_nets[0] if sp_nets else lvs_nets[0])
        refs = [ref] + [f for f in sp_nets if f != ref]
        norm = [normalise_reference(f, os.path.join(work, f'{p["name"]}_ref{i}.spice')) for i, f in enumerate(refs)]
        ext = os.path.join(work, f'{p["name"]}_ext.spice')
        ms = os.path.join(work, f'{p["name"]}_ext.tcl')
        rpins = subckt_pins(norm[0], ref_top) or []

        def extract(annotate):
            # annotate: the GDS text labels are not ports (supply labels lost in GDS) -> make the
            # reference top's pins ports with `readspice` before extracting (as upstream scripts do)
            pre = ''
            if annotate:
                pf = os.path.join(work, f'{p["name"]}_ports.spice')
                with open(pf, 'w') as fh:
                    fh.write(f'.subckt {cell} {" ".join(rpins)}\n.ends\n')
                pre = f'readspice {pf}\nload {cell}\nselect top cell\n'
            with open(ms, 'w') as fh:
                fh.write(f'gds read {gds_main}\nload {cell}\nselect top cell\n{pre}extract do local\nextract all\n'
                         f'ext2spice lvs\next2spice -o {ext}\nquit -noprompt\n')
            oss_run(f'magic -dnull -noconsole -rcfile {_q(MAGICRC)} {_q(ms)}',
                    os.path.join(work, f'{p["name"]}_ext.log'), work)
        extract(False)
        epins = subckt_pins(ext, cell) if os.path.exists(ext) else None
        annotated = bool(rpins and epins is not None and set(rpins) - set(epins))
        if annotated:
            extract(True)
        rpt = os.path.join(work, f'{p["name"]}_lvs.rpt')
        ns = os.path.join(work, f'{p["name"]}_lvs.tcl')
        with open(ns, 'w') as fh:
            # standard cells the references instantiate without defining them: their PDK
            # SPICE library goes into circuit 2 first (as the IPs' own LVS scripts do)
            stdlibs = std_cell_libs(norm + vl_nets)
            first = stdlibs[0] if stdlibs else norm[0]
            fh.write(f'set c1 [readnet spice {ext}]\nset c2 [readnet spice {first}]\n'
                     + ''.join(f'readnet spice {f} $c2\n' for f in stdlibs[1:] + (norm if stdlibs else norm[1:]))
                     + ''.join(f'readnet verilog {f} $c2\n' for f in vl_nets)
                     + f'lvs "$c1 {cell}" "$c2 {ref_top}" {NETGEN_SETUP} {rpt}\nquit\n')
        oss_run(f'netgen -batch source {_q(ns)}', os.path.join(work, f'{p["name"]}_lvs.log'), work)
        final = ''
        if os.path.exists(rpt):
            m = re.findall(r'Final result:\s*([^\n]*)', open(rpt, errors='replace').read())
            final = m[-1].strip() if m else ''
        if not os.path.exists(ext):
            final = 'extraction failed'
        res['lvs'] = {'result': 'pass' if LVS_PASS.search(final) else 'fail', 'final': final or 'no result',
                      'reference': os.path.relpath(ref, ip['_dir']),
                      **({'reference_top': ref_top} if ref_top != cell else {}),
                      **({'verilog': [os.path.relpath(f, ip['_dir']) for f in vl_nets]} if vl_nets else {}),
                      **({'ports_annotated': 'readspice (GDS labels are not ports)'} if annotated else {})}
    elif q.get('skip_lvs'):
        res['lvs'] = {'result': 'skipped', 'reason': q.get('skip_lvs')}

    # behavioural model compiles
    if models:
        fl = ' '.join(_q(f) for f in models)
        rc, out = oss_run(f'iverilog -g2012 -s {cell} -o {_q(os.path.join(work, p["name"] + "_model.vvp"))} {fl}',
                          os.path.join(work, f'{p["name"]}_model.log'), work)
        tool = 'iverilog'
        if rc != 0:
            rc, out = oss_run(f'verilator --lint-only --timing -Wno-fatal -Wno-lint -Wno-style --top-module {cell} {fl}',
                              os.path.join(work, f'{p["name"]}_model.log'), work)
            tool = 'verilator'
        res['model'] = {'result': 'pass' if rc == 0 else 'fail', 'tool': tool}

    # optional recipe test
    t = q.get('test')
    if t and t.get('cmd'):
        rc, out = oss_run(t['cmd'].replace('{ip}', ip['_dir']).replace('{work}', work)
                          .replace('{pdk}', PDK).replace('{recipes}', recipes),
                          os.path.join(work, f'{p["name"]}_test.log'), ip['_dir'])
        ok = rc == 0 and (not t.get('pass') or re.search(t['pass'], out, re.M))
        res['test'] = {'kind': t.get('kind', 'smoke'), 'result': 'pass' if ok else 'fail'}

    # abstract (LEF): upstream, else generated with Magic
    lef_size = None
    for f in lefs:
        lef_size = lef_macros(f).get(cell) or lef_size
    if lef_size is None and gds_main:
        gen = os.path.join(ip['_dir'], 'generated', 'lef')
        os.makedirs(gen, exist_ok=True)
        ls = os.path.join(work, f'{p["name"]}_lef.tcl')
        with open(ls, 'w') as fh:
            fh.write(f'gds read {gds_main}\nload {cell}\nlef write {os.path.join(gen, cell + ".lef")} -hide\nquit -noprompt\n')
        oss_run(f'magic -dnull -noconsole -rcfile {_q(MAGICRC)} {_q(ls)}', os.path.join(work, f'{p["name"]}_lef.log'), gen)
        gl = os.path.join(gen, f'{cell}.lef')
        if os.path.exists(gl):
            lef_size = lef_macros(gl).get(cell)
            res['abstract'] = {'lef': os.path.relpath(gl, ip['_dir']), 'generated_by': 'magic lef write -hide'}
    if lef_size:
        res['macro'] = {'width_um': lef_size[0], 'height_um': lef_size[1],
                        'area_um2': round(lef_size[0] * lef_size[1], 1)}
    return res


# ── Liberty: provider full set, else generated (mandatory gate) ──────────────
_CORNER_PDK = re.compile(r'(?:^|__|_)(?P<p>ss|tt|ff|sf|fs)_(?P<t>n?\d+)C_(?P<v>\d+)v(?P<vv>\d+)(?P<x>_[a-z]+)?\.lib$', re.I)
_CORNER_CB = re.compile(r'(?:^|_)(?P<p>ss|tt|ff|sf|fs)_?(?P<v>\d+)p(?P<vv>\d+)v_?(?P<t>m?\d+)c', re.I)


def lib_corner(fname):
    """corner of a Liberty file name in CBflow lib-set form (ss_1p60v_m40c), or None.
    PDK naming <lib>__ss_n40C_1v60[_ccsnoise].lib or <cell>_SS_1p60V_m40C.lib"""
    b = os.path.basename(fname)
    m = _CORNER_PDK.search(b)
    if m:
        t = m.group('t')
        t = ('m' + str(int(t[1:]))) if t.lower().startswith('n') else str(int(t))
        return f'{m.group("p").lower()}_{m.group("v")}p{m.group("vv")}v_{t}c'
    m = _CORNER_CB.search(b)
    if m:
        return f'{m.group("p").lower()}_{m.group("v")}p{m.group("vv")}v_{m.group("t").lower()}c'
    return None


def liberty_policy(pol):
    lp = (pol or {}).get('hard_ip_liberty')
    if not lp:
        raise ValueError('policy.yaml has no hard_ip_liberty section (required corner set + generation values)')
    for k in ('reference_lib', 'supply_pin_regex', 'generated'):
        if k not in lp:
            raise ValueError(f'policy.yaml hard_ip_liberty.{k} is not set')
    for k in ('input_cap_pf', 'max_capacitance_pf', 'max_transition_ns'):
        if k not in lp['generated']:
            raise ValueError(f'policy.yaml hard_ip_liberty.generated.{k} is not set')
    return lp


def required_corners(lp):
    """{corner: reference .lib} — every corner of the policy's reference standard-cell library
    (the PDK libs.ref/<lib>/lib/*.lib; noise variants of a corner are skipped)"""
    d = os.path.join(PDK, 'libs.ref', lp['reference_lib'], 'lib')
    out = {}
    for f in sorted(glob.glob(os.path.join(d, '*.lib'))):
        m = _CORNER_PDK.search(os.path.basename(f))
        c = lib_corner(f)
        if c and not (m and m.group('x')):
            out[c] = f
    if not out:
        raise ValueError(f'no reference Liberty files in {d} (policy hard_ip_liberty.reference_lib)')
    return out


def _ref_header(path):
    """the reference library's text up to its first cell group, with the library name"""
    txt, chunk = '', 1 << 16
    with open(path, errors='replace') as fh:
        while True:
            s = fh.read(chunk)
            txt += s
            m = re.search(r'^\s*cell\s*\(', txt, re.M)
            if m:
                return txt[:m.start()]
            if not s:
                raise ValueError(f'{path}: no cell group (not a Liberty file?)')


def verilog_ports(path, module):
    """[(name, dir, msb, lsb, in_power_ifdef)] of `module` in a Verilog model (ANSI or not)"""
    txt = re.sub(r'//[^\n]*|/\*.*?\*/', ' ', open(path, errors='replace').read(), flags=re.S)
    m = re.search(r'\bmodule\s+' + re.escape(module) + r'\b\s*(#\s*\((?:[^()]|\([^()]*\))*\)\s*)?\(', txt)
    if not m:
        return None
    i, depth = m.end(), 1
    while i < len(txt) and depth:
        depth += {'(': 1, ')': -1}.get(txt[i], 0)
        i += 1
    head = txt[m.end():i - 1]
    body = txt[i:txt.find('endmodule', i)]
    head = re.sub(r'`ifdef\s+USE_POWER_PINS', ',__PWR_BEGIN__,', head)
    head = re.sub(r'`(?:ifdef|ifndef|elsif)\s+\w+|`else|`endif', lambda x: ',__PWR_END__,' if x.group(0) == '`endif' else ',', head)
    # real / wreal: analog pins of behavioural models (scalar signal pins in the abstract model)
    rx = re.compile(r'^(input|output|inout)\s+(?:wire\s+|reg\s+|logic\s+|signed\s+|var\s+|real\s+|wreal\s+)*'
                    r'(?:\[\s*(\d+)\s*:\s*(\d+)\s*\]\s*)?(\w+)$')
    ports, pwr, cur = [], False, None
    names = []
    for item in (x.strip() for x in head.split(',')):
        if item == '__PWR_BEGIN__':
            pwr = True
            continue
        if item == '__PWR_END__':
            pwr = False
            continue
        if not item:
            continue
        r = rx.match(re.sub(r'\s+', ' ', item))
        if r:
            cur = (r.group(1), r.group(2), r.group(3))
            ports.append((r.group(4), cur[0], cur[1], cur[2], pwr))
        elif re.fullmatch(r'\w+', item):
            if cur:                                 # `input a, b`
                ports.append((item, cur[0], cur[1], cur[2], pwr))
            else:                                   # non-ANSI: directions in the body
                names.append((item, pwr))
        else:
            raise ValueError(f'{path}: module {module}: port "{item[:60]}" is not a plain (vector) port')
    for nm, pw in names:
        d = re.search(r'\b(input|output|inout)\s+(?:wire\s+|reg\s+|logic\s+)*(?:\[\s*(\d+)\s*:\s*(\d+)\s*\]\s*)?'
                      r'(?:\w+\s*,\s*)*' + re.escape(nm) + r'\b', body)
        if not d:
            raise ValueError(f'{path}: module {module}: no direction for port {nm}')
        ports.append((nm, d.group(1), d.group(2), d.group(3), pw))
    return ports


def lef_pin_uses(path, macro):
    """{pin: USE (POWER / GROUND / SIGNAL / ANALOG / CLOCK) or ''} of a LEF macro"""
    txt = open(path, errors='replace').read()
    m = re.search(r'^\s*MACRO\s+' + re.escape(macro) + r'\b(.*?)^\s*END\s+' + re.escape(macro) + r'\b', txt, re.S | re.M)
    if not m:
        return None
    out = {}
    for pm in re.finditer(r'^\s*PIN\s+(\S+)(.*?)^\s*END\s+\1(?=\s)', m.group(1), re.S | re.M):
        u = re.search(r'\bUSE\s+(\w+)', pm.group(2))
        out[pm.group(1)] = u.group(1).upper() if u else ''
    return out


def _lef_files(ip):
    return view_files(ip, 'lef') + sorted(glob.glob(os.path.join(ip['_dir'], 'generated', 'lef', '*.lef')))


def _lib_has_cell(path, cell):
    with open(path, errors='replace') as fh:
        return re.search(r'^\s*cell\s*\(\s*"?' + re.escape(cell) + r'"?\s*\)', fh.read(), re.M) is not None


def check_liberty(path, cell, signal_pins):
    """-> problems of a generated / provided Liberty file for `cell` (no tool: structure only)"""
    t = open(path, errors='replace').read()
    probs = []
    if t.count('{') != t.count('}'):
        probs.append('unbalanced braces')
    if not re.search(r'^\s*cell\s*\(\s*"?' + re.escape(cell) + r'"?\s*\)', t, re.M):
        probs.append(f'no cell {cell}')
    have = set(re.findall(r'^\s*(?:pin|bus)\s*\(\s*"?([^"\s)]+)"?\s*\)', t, re.M))
    miss = [p for p in signal_pins if p not in have]
    if miss:
        probs.append(f'pins missing: {miss[:8]}')
    return probs


def liberty_gate(ip, p, pol, write=True):
    """the mandatory Liberty gate of one provided cell -> result dict.
    provider full set (views/lib holds the cell for every required corner) = pass, source provider;
    otherwise the full set is generated into <version>/generated/lib/ (write=False: planned only)"""
    lp = liberty_policy(pol)
    cell = p['top']
    lq = (p.get('qual') or {}).get('liberty') or {}
    corners = required_corners(lp)
    prov = {}
    for f in view_files(ip, 'lib'):
        c = lib_corner(f)
        if c and _lib_has_cell(f, cell):
            prov.setdefault(c, f)
    res = {'required_corners': len(corners), 'reference_lib': lp['reference_lib']}
    missing = sorted(set(corners) - set(prov))
    if not missing:
        return {**res, 'result': 'pass', 'source': 'provider', 'corners': len(corners),
                'files': [os.path.relpath(prov[c], ip['_dir']) for c in sorted(corners)]}

    # generate: pins from the Verilog model, supplies from LEF / ifdef / policy names
    model = next((f for f in view_files(ip, 'verilog') if cell in verilog_modules(f)), None)
    if not model:
        return {**res, 'result': 'fail', 'source': 'generated', 'error': f'no Verilog model of {cell} (pin directions)'}
    ports = verilog_ports(model, cell)
    lef = next((f for f in _lef_files(ip) if cell in lef_macros(f)), None)
    if not lef:
        return {**res, 'result': 'fail', 'source': 'generated', 'error': f'no LEF macro {cell} (area / supply pins)'}
    uses = lef_pin_uses(lef, cell) or {}
    w, h = lef_macros(lef)[cell] or (0.0, 0.0)
    sup_rx = re.compile(lp['supply_pin_regex'])
    supplies, sig = [], []
    for nm, d, msb, lsb, pw in ports:
        u = uses.get(nm, uses.get(f'{nm}[{lsb}]', '') if msb is not None else '')
        if u in ('POWER', 'GROUND') or pw or (d == 'inout' and sup_rx.match(nm) and msb is None):
            supplies.append(nm)
        else:
            sig.append((nm, d, msb, lsb))
    lef_sig = [x for x, u in uses.items() if u not in ('POWER', 'GROUND')]
    vbits = {f'{n}[{i}]' if m is not None else n for n, _, m, l in sig
             for i in (range(min(int(m), int(l)), max(int(m), int(l)) + 1) if m is not None else [0])}
    stray = [x for x in lef_sig if x not in vbits and x not in supplies]
    if stray:
        return {**res, 'result': 'fail', 'source': 'generated',
                'error': f'LEF signal pins not in the Verilog model: {stray[:8]}'}
    g = lp['generated']
    caps = lq.get('pin_cap_pf') or {}
    out_dir = os.path.join(ip['_dir'], 'generated', 'lib')
    files, probs = [], []
    if write:
        os.makedirs(out_dir, exist_ok=True)
        for f in glob.glob(os.path.join(out_dir, f'{cell}__*.lib')):
            os.remove(f)
    for c, ref in sorted(corners.items()):
        m = _CORNER_PDK.search(os.path.basename(ref))
        tag = f'{m.group("p").lower()}_{m.group("t")}C_{m.group("v")}v{m.group("vv")}'
        path = os.path.join(out_dir, f'{cell}__{tag}.lib')
        files.append(os.path.relpath(path, ip['_dir']))
        if not write:
            continue
        hdr = _ref_header(ref)
        hdr = re.sub(r'^(\s*library\s*\(\s*)"?[^")]+"?(\s*\))', lambda x: f'{x.group(1)}"{cell}__{tag}"{x.group(2)}', hdr,
                     count=1, flags=re.M)
        cu = re.search(r'capacitive_load_unit\s*\(\s*([\d.]+)\s*,\s*"?(\w+)"?\s*\)', hdr)
        scale = (1.0 / float(cu.group(1))) * (1000.0 if cu and cu.group(2).lower() == 'ff' else 1.0) if cu else 1.0
        tu = re.search(r'time_unit\s*:\s*"?([\d.]+)(\w+)"?', hdr)
        tscale = {'ns': 1.0, 'ps': 1000.0}.get(tu.group(2).lower(), 1.0) / float(tu.group(1)) if tu else 1.0
        cap = lambda pf: f'{pf * scale:.6f}'                    # noqa: E731
        tr = f'{float(lq.get("max_transition_ns", g["max_transition_ns"])) * tscale:.6f}'
        mc = cap(float(lq.get('max_capacitance_pf', g['max_capacitance_pf'])))
        L = [hdr.rstrip(), '',
             f'    /* {cell}: generated by the CBflow IP pool (ip_pool_hard.liberty_gate) — abstract model:',
             '       pin directions / capacitances / limits, no timing arcs. Supply pins are in the LEF. */']
        for wdt, frm, to in sorted({(abs(int(mm) - int(ll)) + 1, int(mm), int(ll)) for _, _, mm, ll in sig if mm is not None}):
            L += [f'    type ("bus_{wdt}_{frm}_{to}") {{', '        base_type : "array";', '        data_type : "bit";',
                  f'        bit_width : {wdt};', f'        bit_from : {frm};', f'        bit_to : {to};',
                  f'        downto : "{"true" if frm >= to else "false"}";', '    }']
        L += [f'    cell ("{cell}") {{', f'        area : {w * h:.4f};', '        dont_touch : "true";',
              '        dont_use : "true";', '        is_macro_cell : "true";']
        for nm, d, mm, ll in sig:
            kind = 'bus' if mm is not None else 'pin'
            body = [f'            direction : "{d}";']
            if mm is not None:
                body.insert(0, f'            bus_type : "bus_{abs(int(mm) - int(ll)) + 1}_{int(mm)}_{int(ll)}";')
            if d in ('input', 'inout'):
                body.append(f'            capacitance : {cap(float(caps.get(nm, g["input_cap_pf"])))};')
            if d in ('output', 'inout'):
                body.append(f'            max_capacitance : {mc};')
            body.append(f'            max_transition : {tr};')
            L += [f'        {kind} ("{nm}") {{'] + body + ['        }']
        L += ['    }', '}', '']
        with open(path, 'w') as fh:
            fh.write('\n'.join(L))
        probs += [f'{os.path.basename(path)}: {x}' for x in check_liberty(path, cell, [n for n, *_ in sig])]
    r = {**res, 'result': 'fail' if probs else 'pass', 'source': 'generated', 'kind': 'abstract (no timing arcs)',
         'corners': len(corners), 'dir': os.path.relpath(out_dir, ip['_dir']), 'files': files,
         'signal_pins': len(sig), 'supply_pins': supplies,
         'values': {'input_cap_pf': g['input_cap_pf'], 'max_capacitance_pf': g['max_capacitance_pf'],
                    'max_transition_ns': g['max_transition_ns'], **({'recipe': lq} if lq else {})},
         'provider_corners': sorted(prov)}
    if probs:
        r['problems'] = probs[:12]
    if not write:
        r['result'] = 'planned'
    return r


def cell_ok(r, has_test):
    gates = ['views', 'drc', 'lvs', 'model', 'liberty'] + (['test'] if has_test else [])
    return all((r.get(g) or {}).get('result') in ('pass', 'skipped') for g in gates) \
        and all((r.get(g) or {}).get('result') == 'pass' for g in ('views', 'model'))


def summary_line(r):
    out = []
    for g in ('views', 'drc', 'lvs', 'model', 'test'):
        x = r.get(g)
        if not x:
            continue
        extra = (f' missing {x["missing"]}' if g == 'views' and x.get('missing') else
                 f' klayout {x.get("open", "?")} open / {x.get("violations", "?")}, magic '
                 f'{(x.get("magic") or {}).get("open", "?")} open' if g == 'drc' and 'violations' in x else
                 f' {x.get("final", "")}' if g == 'lvs' else f' {x.get("tool", "")}' if g == 'model' else '')
        out.append(f'  {g:6} {x["result"]}{extra}')
    if r.get('macro'):
        out.append(f'  macro  {r["macro"]["width_um"]} x {r["macro"]["height_um"]} um'
                   + (' (LEF generated)' if r.get('abstract') else ''))
    return '\n'.join(out)
