#!/usr/bin/env python3
"""cbflow-spec2rtl — MCP server of the spec2rtl skill (stdio).

Coarse tools around the RTL the agent writes: the deterministic parts of
s2r.py (brief, scaffold), static checks of the uarch / RTL against the spec,
and the CBflow runs that are the real checks (RTL_SPEC / RTL_LINT (+ tbsim1 /
formal1) / RTL_CDC / UPF_CHECK / SYNTH), planned, launched in the background
(confirm) and read back compactly.

  brief        spec check (host) + register block (RTL_SPEC run / ctx) -> <work>/ctx.md + summary
  uarch_check  uarch.md coverage vs the spec: sections, ports, features, hwif fields, memories
  scaffold     (confirm) top + SVA + formal harness from the spec (never overwrites)
  rtl_check    static RTL rules + top ports vs spec + rtl.sources completeness + IP seals
  runs         (confirm) the block's CBflow runs for the phase (create / retrace + run all)
  results      the launched chain + each flow's latest run: node states, verdicts, first error
"""
import argparse
import contextlib
import glob
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(HERE)
ROOT = os.path.realpath(os.path.join(SK, '..', '..', '..'))
sys.path[:0] = [os.path.join(ROOT, 'global', 'utils', 'mcp'), os.path.join(SK, 'scripts'), HERE,
                os.path.join(ROOT, 'RTL', 'utils', 'oss')]

from skill_mcp import SkillServer, ToolError, contained, short, confirm_or_preview, CONFIRM_SCHEMA  # noqa: E402
import cbruns as R  # noqa: E402
import s2r  # noqa: E402

srv = SkillServer('cbflow-spec2rtl')
SPEC_TOOL = os.path.join(ROOT, 'RTL', 'utils', 'oss', 'spec_tool.py')
SPEC = {'spec': {'type': 'string', 'description': 'block spec YAML (inputs/<proj>/<block>/<phase>/spec/<block>.spec.yaml)'}}
DEFAULT_FLOWS = ['RTL_SPEC', 'RTL_LINT', 'SYNTH']


def _quiet(fn, *a, **k):
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rv = fn(*a, **k)
    except SystemExit as e:
        raise ToolError((buf.getvalue().strip() or str(e.code))[-800:])
    return rv, buf.getvalue()


def _ctx(a):
    spec = contained(a['spec'])
    try:
        P = R.spec_paths(spec)
    except R.RunError as e:
        raise ToolError(str(e))
    P['work'] = os.path.join(P['WA'], 'spec2rtl')
    P['rtl'] = os.path.join(P['I'], 'rtl')
    # the block's runs of this phase name the library tag (else the project's)
    for u in R.ucs(P['WA'], P['phase'], ['RTL_SPEC', 'RTL_LINT', 'SYNTH']):
        tg = R.tcl_sets(os.path.join(P['WA'], u['uc'])).get('project(lib_config_tag)')
        if tg:
            P['lib_tag'] = tg
            break
    P['lc'] = R.lib_config(P['project'], P['lib_tag'])
    s, _ = _quiet(s2r.load_spec, spec)
    return P, s


def _spec_check(P):
    os.makedirs(P['work'], exist_ok=True)
    r = subprocess.run([sys.executable, SPEC_TOOL, 'check', '--spec', P['spec'], '-o',
                        os.path.join(P['work'], 'spec.json'), '--report', os.path.join(P['work'], 'spec_check.rpt')],
                       capture_output=True, text=True, timeout=300)
    rep = open(os.path.join(P['work'], 'spec_check.rpt')).read() if os.path.isfile(
        os.path.join(P['work'], 'spec_check.rpt')) else ''
    errs = re.findall(r'(?m)^\s*(?:ERROR|E)[: ].*$', rep + r.stderr)
    warns = re.findall(r'(?m)^\s*(?:WARNING|W)[: ].*$', rep)
    return r.returncode, [e.strip()[:200] for e in errs][:10] or ([] if r.returncode == 0 else [(r.stderr or r.stdout).strip()[-300:]]), \
        [w.strip()[:200] for w in warns][:10]


def _latest_run(P, flow):
    rs = [u for u in R.ucs(P['WA'], P['phase'], [flow]) if u['exists']]
    rs.sort(key=lambda u: os.path.getmtime(os.path.join(P['WA'], u['run_dir'])))
    return os.path.join(P['WA'], rs[-1]['run_dir']) if rs else ''


def _regs_source(P, s):
    """(dir with rtl/*.sv of the register block, origin, stale) — <work>/regs, else the newest RTL_SPEC run's."""
    rdl, _ = s2r.regs_rdl(P['spec'], s)
    if not rdl:
        return '', 'none', False
    cands = [(os.path.join(P['work'], 'regs'), 'ctx')]
    rd = _latest_run(P, 'RTL_SPEC')
    if rd:
        cands.append((os.path.join(rd, 'work', 'RTL_SPEC', 'gen_regs1', 'outputs', 'regs'), short(rd)))
    have = [(d, o) for d, o in cands if glob.glob(os.path.join(d, 'rtl', '*_pkg.sv'))]
    if not have:
        return '', 'missing', True
    d, o = max(have, key=lambda x: os.path.getmtime(glob.glob(os.path.join(x[0], 'rtl', '*_pkg.sv'))[0]))
    stale = os.path.getmtime(rdl) > os.path.getmtime(glob.glob(os.path.join(d, 'rtl', '*_pkg.sv'))[0])
    return d, o, stale


def _hwif(work_regs):
    pkg = next(iter(glob.glob(os.path.join(work_regs, 'rtl', '*_pkg.sv'))), '')
    if not pkg:
        return {}
    st = s2r.hwif_fields(pkg)
    top = os.path.basename(pkg)[:-len('_pkg.sv')]
    return {k: [p for p, _ in s2r.flatten_hwif(st, f'{top}__{k}_t', f'hwif_{k}')] for k in ('in', 'out')}


# ── brief ──────────────────────────────────────────────────────────────────
@srv.tool('brief', 'Check the spec (host) and write <work>/ctx.md (ports, register block + hwif, memories with '
          'macro pins, IPs, features) from the RTL_SPEC run\'s register block; compact summary. '
          'regenerate=true rebuilds regs in the container (confirm).',
          dict(SPEC, regenerate={'type': 'boolean', 'description': 'run s2r ctx (PeakRDL in the container)'},
               **CONFIRM_SCHEMA), required=['spec'])
def brief(a):
    P, s = _ctx(a)
    if a.get('regenerate'):
        cmd = [sys.executable, os.path.join(SK, 'scripts', 's2r.py'), 'ctx', '--spec', P['spec'], '--work', P['work']] + \
            (['--lib-config', P['lc']] if P['lc'] else [])
        pv = confirm_or_preview(a, {'command': ' '.join(cmd[1:]), 'launches': 'cbflow-oss container (spec_tool check + '
                                    'PeakRDL register block)', 'writes': short(P['work']) + '/{spec.json,regs/,ctx.md}'})
        if pv:
            return pv
        env = dict(os.environ, CBFLOW_OSS_TOOLS=os.environ.get('CBFLOW_OSS_TOOLS') or os.path.expanduser('~/eda/tools/oss'),
                   CBFLOW_OSS_MOUNTS=':'.join(filter(None, [os.environ.get('CBFLOW_OSS_MOUNTS'), P['WA'],
                                                            os.path.dirname(P['lc'])])))
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800, env=env)
        if r.returncode:
            raise ToolError((r.stderr or r.stdout)[-800:])
    rc, errs, warns = _spec_check(P)
    if rc:
        return {'spec': short(P['spec']), 'spec_check': 'FAIL', 'errors': errs, 'warnings': warns,
                'next': 'fix the spec YAML / RDL, then brief again'}
    rdir, origin, stale = _regs_source(P, s)
    if rdir and os.path.realpath(rdir) != os.path.realpath(os.path.join(P['work'], 'regs')):
        shutil.rmtree(os.path.join(P['work'], 'regs'), ignore_errors=True)    # scaffold reads <work>/regs
        shutil.copytree(rdir, os.path.join(P['work'], 'regs'), ignore=shutil.ignore_patterns('html'))
    regs = sorted(glob.glob(os.path.join(P['work'], 'regs', 'rtl', '*.sv')),
                  key=lambda f: (not f.endswith('_pkg.sv'), f)) if rdir else []
    ns = argparse.Namespace(spec=P['spec'], work=P['work'], lib_config=P['lc'])
    _quiet(s2r.write_ctx, ns, s, regs)
    hw = _hwif(os.path.join(P['work'], 'regs')) if regs else {}
    itfs = {i['name']: i for i in s.get('interfaces') or []}
    by = {}
    for p in s['ports']:
        by.setdefault(p.get('interface', '-'), []).append(f"{p['dir']} {p['name']}" + (f"[{p['width']}]" if int(p['width']) > 1 else ''))
    ents, ipf, _, _, bom = s2r.ip_resolved(P['work'])
    out = {'block': s['block'], 'top': s['rtl']['top'], 'project': P['project'], 'phase': P['phase'],
           'spec_check': 'PASS', 'warnings': warns,
           'clocks': [f"{c['port']} {c.get('period_ns')}ns" for c in s.get('clocks', [])],
           'resets': [f"{r['port']} active-{r.get('active', 'high')} {'sync' if r.get('synchronous', True) else 'async'}"
                      for r in s.get('resets', [])],
           'interfaces': {k: {'protocol': (itfs.get(k) or {}).get('protocol', '-'), 'mode': (itfs.get(k) or {}).get('mode', ''),
                              'ports': v} for k, v in by.items()},
           'registers': {'source': origin, 'stale_vs_rdl': stale, 'files': [os.path.basename(f) for f in regs],
                         'hwif_in_fields': len(hw.get('in', [])), 'hwif_out_fields': len(hw.get('out', []))} if origin != 'none' else 'none',
           'memories': [f"{m['inst']}: {m['macro']} {m.get('depth')}x{m.get('width')} ports "
                        + ','.join(f"{p['name']}({p['type']})" for p in m.get('ports', [])) for m in s.get('memories') or []],
           'ips': [f"{e['inst']}: {e['ip']} -> {(e.get('_resolved') or {}).get('family')} "
                   f"{(e.get('_resolved') or {}).get('version')}" for e in ents],
           'ip_bom': [f"{b['family']} {b['version']} {b['license']} {b['status']} {b['silicon']}" for b in bom],
           'features': [f"{f['id']} {f['name']} ({f.get('milestone')}) tests {','.join(f.get('tests', []))}"
                        for f in s.get('features') or []],
           'ctx_md': short(os.path.join(P['work'], 'ctx.md')),
           'files': {k: os.path.exists(os.path.join(P['I'], 'spec', k)) for k in
                     ('uarch.md', f"{s['block']}_questions.md", f"{s['block']}.diagram.yaml")},
           'rtl': sorted(os.path.basename(f) for f in glob.glob(os.path.join(P['rtl'], '*.sv'))),
           'workarea': short(P['WA']), 'lib_config': short(P['lc'])}
    if origin == 'missing' or stale:
        out['next'] = ('register block missing or older than the RDL: runs(spec, flows=[RTL_SPEC]) regenerates it '
                       '(or brief(regenerate=true) in the container)')
    else:
        out['next'] = 'Read ctx_md for the hwif field list and macro pins; write uarch.md, then uarch_check'
    return out


# ── uarch_check ────────────────────────────────────────────────────────────
SECTIONS = {'module tree': r'module tree|hierarch', 'interface cycle contracts': r'cycle|contract|handshake',
            'datapath widths': r'datapath|data path|width', 'FSM table': r'\bfsm\b|state', 'latency': r'latenc|throughput',
            'reset values': r'reset', 'hwif table': r'hwif', 'memory port use': r'memor|sram',
            'arbitration / priority': r'arbitrat|priorit', 'assertions': r'assert|propert'}


@srv.tool('uarch_check', 'Coverage of <I>/spec/uarch.md against the spec: required sections, every port / '
          'interface, feature id, hwif field and memory instance mentioned; open questions.',
          SPEC, required=['spec'])
def uarch_check(a):
    P, s = _ctx(a)
    up = os.path.join(P['I'], 'spec', 'uarch.md')
    if not os.path.isfile(up):
        raise ToolError(f'{short(up)} does not exist yet — write it (sections: {", ".join(SECTIONS)})')
    t = open(up, errors='replace').read()
    heads = '\n'.join(l for l in t.splitlines() if l.lstrip().startswith('#') or l.lstrip().startswith('|'))
    low = t.lower()
    miss_sec = [k for k, rx in SECTIONS.items() if not re.search(rx, heads.lower()) and not re.search(rx, low)]
    word = lambda w: re.search(rf'(?<![\w.]){re.escape(w)}(?![\w])', t)
    itf_named = {i['name'] for i in s.get('interfaces') or [] if word(i['name'])}
    grp = lambda n: n.split('_')[0] if '_' in n and len(n.split('_')[0]) >= 3 else None   # uart_tx -> uart
    miss_ports = [p['name'] for p in s['ports'] if not word(p['name']) and p.get('interface') not in itf_named
                  and not (grp(p['name']) and word(grp(p['name'])))]
    miss_feat = [f['id'] for f in s.get('features') or [] if not word(f['id'])]
    miss_mem = [m['inst'] for m in s.get('memories') or [] if not word(m['inst'])
                and not re.search(re.escape(re.sub(r'_?\d+$', '', m['inst'])) + r'(_?[\[*<]|_\d)', t)]
    hw = _hwif(os.path.join(P['work'], 'regs'))
    leaves = sorted({'.'.join(x.split('.')[1:-1]) for k in ('in', 'out') for x in hw.get(k, [])})
    miss_hw = [f for f in leaves if f and f not in t and f.split('.')[-1] not in t]
    qp = os.path.join(P['I'], 'spec', f"{s['block']}_questions.md")
    open_q = len(re.findall(r'(?m)^\|\s*[A-Z]?\d+\s*\|[^|\n]*\|\s*\|?\s*$', open(qp).read())) if os.path.isfile(qp) else None
    ok = not (miss_sec or miss_ports or miss_feat or miss_mem or miss_hw)
    return {'uarch': short(up), 'lines': t.count('\n'), 'verdict': 'COVERED' if ok else 'GAPS',
            'missing_sections': miss_sec, 'ports_not_covered': miss_ports, 'features_not_covered': miss_feat,
            'hwif_fields_not_covered': miss_hw, 'hwif_note': '' if hw else 'no register block in <work>/regs (brief first)',
            'memories_not_covered': miss_mem, 'open_questions': open_q,
            'next': 'the user approves uarch.md before scaffold / RTL' if ok else 'cover the gaps in uarch.md'}


# ── scaffold ───────────────────────────────────────────────────────────────
@srv.tool('scaffold', 'Write the top (exact spec ports, register block, memory macros, pool IPs), <top>_sva.sv '
          'and the formal harness + .sby from the spec. Never overwrites a file.',
          dict(SPEC, **CONFIRM_SCHEMA), required=['spec'])
def scaffold(a):
    P, s = _ctx(a)
    top = s['rtl']['top']
    targets = [os.path.join(P['rtl'], f'{top}.sv'), os.path.join(P['rtl'], f'{top}_sva.sv'),
               os.path.join(P['work'], f'{top}_ftop.sv'), os.path.join(P['work'], f'{top}.sby')]
    rdl, _ = s2r.regs_rdl(P['spec'], s)
    if rdl and not glob.glob(os.path.join(P['work'], 'regs', 'rtl', '*.sv')):
        raise ToolError('register block not in <work>/regs — brief(spec) first')
    pv = confirm_or_preview(a, {'write': [short(t) for t in targets if not os.path.exists(t)],
                                'keep (exists)': [short(t) for t in targets if os.path.exists(t)],
                                'ports': len(s['ports']), 'memories': len(s.get('memories') or []),
                                'lib_config': short(P['lc'])})
    if pv:
        return pv
    _, out = _quiet(s2r.cmd_scaffold, argparse.Namespace(spec=P['spec'], work=P['work'], rtl=P['rtl'], lib_config=P['lc']))
    return {'result': [short(x) for x in re.findall(r'wrote (\S+)', out)] or out.strip()[-400:],
            'next': 'implement the logic in the top / sub-modules; rtl_check, then runs'}


# ── rtl_check ──────────────────────────────────────────────────────────────
RULES = [('no_default_nettype_none', None),
         ('initial_block', r'^\s*initial\b'), ('delay', r'(?<![\w$])#\s*\d'), ('display', r'\$display|\$write'),
         ('real_type', r'\breal\b'), ('blocking_in_always_ff', None), ('nonblocking_in_always_comb', None),
         ('always_star_or_latch', r'\balways\s*@\s*\(\s*\*\s*\)|\balways_latch\b')]


def _strip(t):
    t = re.sub(r'/\*.*?\*/', lambda m: '\n' * m.group(0).count('\n'), t, flags=re.S)
    return re.sub(r'//[^\n]*', '', t)


def _proc_blocks(lines, kw):
    """(start, end) line spans of `kw` blocks (begin/end matched)."""
    spans, i = [], 0
    while i < len(lines):
        if re.search(rf'\b{kw}\b', lines[i]):
            depth, j, seen = 0, i, False
            while j < len(lines):
                depth += len(re.findall(r'\bbegin\b', lines[j])) - len(re.findall(r'\bend\b', lines[j]))
                seen = seen or 'begin' in lines[j]
                if (seen and depth <= 0) or (not seen and ';' in lines[j]):
                    break
                j += 1
            spans.append((i, j))
            i = j + 1
        else:
            i += 1
    return spans


def _width(ty):
    m = re.search(r'\[\s*(\d+)\s*:\s*(\d+)\s*\]', ty or '')
    return abs(int(m.group(1)) - int(m.group(2))) + 1 if m else (1 if not re.search(r'\[', ty or '') else None)


@srv.tool('rtl_check', 'Static check of the block RTL: RTL rules (default_nettype, no initial / # / $display / real, '
          'always_ff non-blocking, always_comb blocking), top ports vs spec, rtl.sources complete, pool IP seals.',
          dict(SPEC, max_per_rule={'type': 'integer', 'description': 'locations listed per rule (default 4)'}),
          required=['spec'])
def rtl_check(a):
    P, s = _ctx(a)
    n = int(a.get('max_per_rule') or 4)
    spec_dir = os.path.dirname(P['spec'])
    srcs = [os.path.normpath(os.path.join(spec_dir, f)) for f in s['rtl'].get('sources', [])]
    on_disk = sorted(glob.glob(os.path.join(P['rtl'], '*.sv')) + glob.glob(os.path.join(P['rtl'], 'gen', '*.sv')))
    top = s['rtl']['top']
    own = [f for f in on_disk if not f.endswith('_sva.sv') and '/gen/' not in f]
    find = {k: [] for k, _ in RULES}
    for f in own:
        raw = open(f, errors='replace').read()
        t = _strip(raw)
        L = t.split('\n')
        rel = os.path.relpath(f, P['I'])
        if not re.search(r'`default_nettype\s+none', raw):
            find['no_default_nettype_none'].append(rel)
        for k, rx in RULES:
            if rx:
                find[k] += [f'{rel}:{i + 1}' for i, l in enumerate(L) if re.search(rx, l)]
        for st, en in _proc_blocks(L, 'always_ff'):
            find['blocking_in_always_ff'] += [f'{rel}:{i + 1}' for i in range(st, en + 1)
                                              if re.search(r'(?<![<>=!])=(?!=)', re.sub(r'\bfor\s*\(.*?\)', '', L[i]))
                                              and not re.search(r'<=|\bif\b.*\(|\bcase\b', L[i])]
        for st, en in _proc_blocks(L, 'always_comb'):
            find['nonblocking_in_always_comb'] += [f'{rel}:{i + 1}' for i in range(st, en + 1)
                                                   if re.search(r'<=', L[i]) and not re.search(r'\bif\b|\?|\(', L[i].split('<=')[0])]
    rules = {k: {'count': len(v), 'at': v[:n]} for k, v in find.items() if v}
    # top ports vs spec
    params, ports = s2r.module_header([f for f in on_disk if os.path.isfile(f)], top)
    pm = []
    if not ports:
        pm.append(f'top module {top} not found in {short(P["rtl"])}')
    else:
        have = {nm: (d, _width(ty)) for d, ty, nm in ports}
        for p in s['ports']:
            d = {'in': 'input', 'out': 'output', 'inout': 'inout'}[p['dir']]
            h = have.pop(p['name'], None)
            if not h:
                pm.append(f'missing {p["name"]}')
            elif h[0] != d or (h[1] is not None and h[1] != int(p['width'])):
                pm.append(f'{p["name"]}: rtl {h[0]} [{h[1]}] vs spec {d} [{p["width"]}]')
        pm += [f'extra {k}' for k in have]
    # rtl.sources completeness (generated register block of the block itself is added by RTL_SPEC)
    unlisted = [os.path.relpath(f, P['I']) for f in on_disk if f not in srcs and not f.endswith('_sva.sv')]
    missing = [os.path.relpath(f, P['I']) for f in srcs if not os.path.isfile(f)]
    # pool IP seals
    seals = {}
    ents, _, _, _, bom = s2r.ip_resolved(P['work'])
    if bom:
        try:
            import ip_pool
            for b in bom:
                d = ip_pool.find_family(b['family'], b['version'])
                pr = ip_pool.verify(d['_dir'])
                seals[f"{b['family']}@{b['version']}"] = 'intact' if not pr else pr[:3]
        except Exception as e:      # advisory
            seals['error'] = str(e)[:200]
    bad = bool(rules or pm or unlisted or missing or any(v != 'intact' for v in seals.values()))
    return {'top': top, 'files_checked': len(own), 'verdict': 'ISSUES' if bad else 'CLEAN',
            'rules': rules, 'port_mismatches': pm[:20], 'sources_unlisted': unlisted, 'sources_missing': missing,
            'ip_seals': seals, 'note': 'static screen only — lint / synth / sim / formal are the CBflow runs (runs tool); '
                                       'IP findings are third-party, never fixed in the IP'}


# ── runs ───────────────────────────────────────────────────────────────────
def _variant(P, base, suffix, sets, append):
    src = open(os.path.join(P['WA'], base)).read().rstrip('\n').split('\n')
    keys = set(sets)
    body = [l for l in src if not any(re.match(rf'\s*set\s+{re.escape(k)}\s', l) for k in keys)]
    body += [f'set {k:<30} "{v}"' for k, v in sets.items()]
    body += [f'# spec2rtl MCP {time.strftime("%Y-%m-%d")}'] + append
    name = re.sub(r'\.tcl$', f'_{suffix}.tcl', base)
    return name, '\n'.join(body) + '\n'


@srv.tool('runs', 'Plan the block\'s CBflow runs for its phase (RTL_SPEC first, then the rest in parallel; '
          'retrace + run all when the run exists), optionally an RTL_LINT variant with tbsim1 / formal1; '
          'confirm launches them in the background.',
          dict(SPEC, flows={'type': 'array', 'items': {'type': 'string'}, 'description': 'default RTL_SPEC RTL_LINT SYNTH'},
               ucs={'type': 'array', 'items': {'type': 'string'}, 'description': 'explicit user configs (overrides flows)'},
               tb={'type': 'string', 'description': 'testbench (SV file / cocotb dir) -> RTL_LINT variant with tbsim1'},
               formal={'type': 'boolean', 'description': 'add formal1 (<work>/<top>.sby) to the RTL_LINT variant'},
               **CONFIRM_SCHEMA), required=['spec'])
def runs(a):
    P, s = _ctx(a)
    top = s['rtl']['top']
    have = R.ucs(P['WA'], P['phase'])
    if a.get('ucs'):
        pick = [u for u in have if u['uc'] in a['ucs']]
        miss = [x for x in a['ucs'] if x not in {u['uc'] for u in pick}]
        if miss:
            raise ToolError(f'no such {P["phase"]} user configs: {miss}; have {[u["uc"] for u in have]}')
    else:
        pick = []
        for fl in a.get('flows') or DEFAULT_FLOWS:
            cand = [u for u in have if u['flow'] == fl]
            exact = [u for u in cand if re.fullmatch(rf'uc_{fl}(_[a-z]+)?_{P["phase"]}\.tcl', u['uc'])]
            if not (exact or cand):
                raise ToolError(f'no {fl} user config for {P["phase"]} in {short(P["WA"])} '
                                f'(have {[u["uc"] for u in have]}) — create one from a sibling uc or project-kickoff')
            pick.append((exact or cand)[0])
    new = {}
    if a.get('tb') or a.get('formal'):
        base = next((u['uc'] for u in pick if u['flow'] == 'RTL_LINT'), None) or \
            next((u['uc'] for u in have if u['flow'] == 'RTL_LINT'), None)
        if not base:
            raise ToolError('no RTL_LINT user config to derive the tbsim / formal variant from')
        b = R.tcl_sets(os.path.join(P['WA'], base))
        app = ['lappend rtl_lint(stages)       ' + ' '.join(x for x, on in (('tbsim1', a.get('tb')), ('formal1', a.get('formal'))) if on)]
        sva = next((p for p in (os.path.join(P['rtl'], f'{top}_sva.sv'), os.path.join(P['work'], f'{top}_sva.sv'))
                    if os.path.isfile(p)), '')
        if a.get('tb'):
            tb = contained(a['tb'])
            app += [f'set rtl_lint(oss,tbsim,tb)     "{tb}"'] + ([f'set rtl_lint(oss,tbsim,files)  "{sva}"'] if sva else [])
        if a.get('formal'):
            sby = os.path.join(P['work'], f'{top}.sby')
            if not os.path.isfile(sby):
                raise ToolError(f'{short(sby)} missing — scaffold first')
            app += [f'set rtl_lint(oss,formal,sby)   "{sby}"',
                    f'set rtl_lint(oss,formal,files) {{{sva} {os.path.join(P["work"], top + "_ftop.sv")}}}'.replace('{ ', '{')]
        name, text = _variant(P, base, 's2r', {'flow(run_name)': b.get('flow(run_name)', 'lint') + '_s2r',
                                               'project(release,tag)': 'LINT_S2R'}, app)
        new[name] = text
        pick = [u for u in pick if u['flow'] != 'RTL_LINT'] + [{'uc': name, 'flow': 'RTL_LINT'}]
    groups = [[{'uc': u['uc']} for u in pick if u['flow'] == 'RTL_SPEC'],
              [{'uc': u['uc']} for u in pick if u['flow'] != 'RTL_SPEC']]
    groups = [g for g in groups if g]
    for g in groups:                       # a new variant is planned from its text
        for x in g:
            if x['uc'] in new:
                x['content'] = new[x['uc']]
    try:
        planned = R.plan(P['WA'], groups)
    except R.RunError as e:
        raise ToolError(str(e))
    pv = confirm_or_preview(a, {'workarea': short(P['WA']), 'new_user_configs': new, 'runs': planned,
                                'dashboard': 'RTL dashboard (SYNTH: PD dashboard)'})
    if pv:
        return pv
    for nm, txt in new.items():
        p = os.path.join(P['WA'], nm)
        if os.path.exists(p):
            shutil.copy2(p, p + time.strftime('.bak.%Y%m%d-%H%M%S'))
        open(p, 'w').write(txt)
    st = R.launch(P['WA'], P['work'], time.strftime('%Y%m%d_%H%M%S'), planned, a['reason'])
    return {'status': 'started', 'label': st['label'], 'pid': st['pid'], 'log': short(st['log']),
            'runs': [p['run_dir'] for p in planned], 'next': 'results(spec) until the chain is DONE / FAILED'}


# ── results ────────────────────────────────────────────────────────────────
@srv.tool('results', 'Progress of the launched chain and, per flow, the latest run of the phase: node states, '
          'report verdicts (Status lines, violation counts) and the first error of a failed node.',
          dict(SPEC, flows={'type': 'array', 'items': {'type': 'string'}},
               label={'type': 'string', 'description': 'a chain label from runs (default: newest)'}),
          required=['spec'])
def results(a):
    P, s = _ctx(a)
    ch = R.chain_state(P['work'], a.get('label'))
    flows = a.get('flows') or ([] if not ch else None)
    out = {'chain': ch and {k: ch[k] for k in ('label', 'started', 'verdict', 'runs', 'log_tail')}}
    rds = []
    if ch:
        rds = [os.path.join(P['WA'], r['run_dir']) for r in ch['runs'] if os.path.isdir(os.path.join(P['WA'], r['run_dir']))]
    for fl in (flows or []):
        rd = _latest_run(P, fl)
        if rd and rd not in rds:
            rds.append(rd)
    if not rds:
        rds = [rd for rd in (_latest_run(P, fl) for fl in DEFAULT_FLOWS) if rd]
    res = {}
    full = {}
    for rd in rds:
        nr = R.node_results(rd)
        full[os.path.basename(rd)] = nr
        res[os.path.basename(rd)] = {
            'states': ' '.join(f"{x['node']}:{x['state']}" for x in nr),
            'verdicts': [v for x in nr for v in x.get('reports', [])][:6],
            'violations': {x['node']: x['violations'] for x in nr if x.get('violations')},
            'failed': [{'node': x['node'], 'first_error': x.get('first_error', [])[:10]} for x in nr if x['state'] == 'FAIL']}
    h, secs = srv.store({'runs': full}, ['runs'])
    out.update({'runs': res, 'handle': h, 'sections': secs,
                'next': 'fix the first error at its cause; IP findings are third-party (never edit the IP)'})
    return out


if __name__ == '__main__':
    srv.serve()
