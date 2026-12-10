#!/usr/bin/env python3
"""cbflow-reverse-engineering — MCP server of the reverse-engineering skill (stdio).

Tools extract, the agent interprets (writes the spec / RDL / uarch.md /
features / questions with Read / Write / Edit), gates prove. rev.py does the
mechanical work; EDA steps are CBflow runs (confirm) whose results the
gates read back. Results stay small; big parts behind a handle (`detail`).

  intake    sources / SDC / UPF / docs / library tag -> <W>/ctx.json + module index
  facts     extraction summary (ports, clocks, resets, memories, bus + FSM candidates,
            SDC / UPF, module tree) + module -> file:line for the modules asked
  skeleton  (confirm) mechanical spec YAML + RTL copy + uarch / questions / recovery into inputs/
  verify    the gates on the ORIGINAL RTL (host python); register read-back and register
            regeneration from the CBflow runs
  regtb     (confirm) read-back testbench + the RTL_LINT tbsim1 run on the original RTL
  runs      (confirm) hand-off CBflow runs of the phase (RTL_SPEC, RTL_LINT, RTL_CDC, UPF_CHECK)
  results   the launched chain + each run's node states, verdicts, first error
"""
import argparse
import contextlib
import glob
import io
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(HERE)
ROOT = os.path.realpath(os.path.join(SK, '..', '..', '..'))
sys.path[:0] = [os.path.join(ROOT, 'global', 'utils', 'mcp'), os.path.join(SK, 'scripts'),
                os.path.join(ROOT, '.claude', 'skills', 'spec2rtl', 'mcp')]

from skill_mcp import SkillServer, ToolError, contained, short, confirm_or_preview, CONFIRM_SCHEMA  # noqa: E402
import cbruns as R  # noqa: E402
import rev  # noqa: E402

srv = SkillServer('cbflow-reverse-engineering')
WORK = {'work': {'type': 'string', 'description': 'reverse work dir (<workarea>/<block>/reverse)'}}
HANDOFF = ['RTL_SPEC', 'RTL_LINT', 'RTL_CDC', 'UPF_CHECK']


def _quiet(fn, *a, **k):
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rv = fn(*a, **k)
    except SystemExit as e:
        raise ToolError((buf.getvalue().strip() or str(e.code))[-900:])
    return rv, buf.getvalue()


def _host(ctx, cmd, timeout):
    """rev.py's python-only command lines (spec_tool / rtl_check / generators) on the host."""
    env = dict(os.environ, CBFLOW_OSS_PYTHON='')
    env.pop('PYTHONPATH', None)
    r = subprocess.run(['bash', '-c', cmd], capture_output=True, text=True, env=env, timeout=timeout)
    return r.returncode, r.stdout + r.stderr


def _load(a):
    w = contained(a['work'])
    if not os.path.isfile(os.path.join(w, 'ctx.json')):
        raise ToolError(f'{short(w)}/ctx.json missing — intake first')
    ctx = json.load(open(os.path.join(w, 'ctx.json')))
    ctx['WA'] = os.path.join(R.project_cfg(ctx['project']).get('workarea_path') or os.path.join(ROOT, 'workarea'),
                             ctx['block'])
    return w, ctx


def _index(w):
    p = os.path.join(w, 'index.json')
    return json.load(open(p)) if os.path.isfile(p) else []


# ── intake ─────────────────────────────────────────────────────────────────
@srv.tool('intake', 'Intake an existing design: sources (filelist or RTL dir; packages first), SDC, UPF, documents, '
          'library-tag memory macros -> <W>/ctx.json, plus the module -> file:line index. Writes only the work dir.',
          {'project': {'type': 'string'}, 'block': {'type': 'string'}, 'phase': {'type': 'string'},
           'top': {'type': 'string'}, 'filelist': {'type': 'string'}, 'rtl_dir': {'type': 'string'},
           'sdc': {'type': 'string'}, 'upf': {'type': 'string'}, 'docs': {'type': 'array', 'items': {'type': 'string'}},
           'lib_tag': {'type': 'string'}, 'work': {'type': 'string', 'description': 'default <workarea>/<block>/reverse'}},
          required=['project', 'block', 'phase', 'top'])
def intake(a):
    paths = {k: contained(a[k]) for k in ('filelist', 'rtl_dir', 'sdc', 'upf') if a.get(k)}
    docs = [contained(d) for d in a.get('docs') or []]
    if 'filelist' not in paths and 'rtl_dir' not in paths:
        raise ToolError('give filelist or rtl_dir')
    ns = argparse.Namespace(project=a['project'], block=a['block'], phase=a['phase'], top=a['top'],
                            filelist=paths.get('filelist'), rtl_dir=paths.get('rtl_dir'), sdc=paths.get('sdc'),
                            upf=paths.get('upf'), docs=docs, lib_tag=a.get('lib_tag'),
                            work=contained(a['work'], must_exist=False) if a.get('work') else None, out=None)
    _quiet(rev.cmd_intake, ns)
    w = ns.work or os.path.join(R.project_cfg(a['project']).get('workarea_path') or os.path.join(ROOT, 'workarea'),
                                a['block'], 'reverse')
    _quiet(rev.cmd_index, argparse.Namespace(work=w))
    ctx = json.load(open(os.path.join(w, 'ctx.json')))
    idx = _index(w)
    big = sorted((r for r in idx if r['kind'] == 'module'), key=lambda r: -r['lines'])[:8]
    return {'work': short(w), 'out': short(ctx['out']), 'sources': len(ctx['sources']),
            'packages': [r['name'] for r in idx if r['kind'] == 'package'],
            'modules': sum(1 for r in idx if r['kind'] == 'module'), 'rtl_lines': sum(r['lines'] for r in idx),
            'largest_modules': [f"{r['name']} {r['lines']}" for r in big], 'incdirs': len(ctx['incdirs']),
            'sdc': short(ctx['sdc']) or '-', 'upf': short(ctx['upf']) or '-', 'docs': [short(d) for d in ctx['docs']],
            'lib_tag': ctx['lib_tag'], 'memory_macros': len(ctx['mem_lef']),
            'facts': os.path.isfile(os.path.join(w, 'facts.json')),
            'next': 'facts(work) — confidentiality: confirm the owner allows the RTL to be read before R2'}


# ── facts ──────────────────────────────────────────────────────────────────
@srv.tool('facts', 'Extraction summary of the original design (ports, clocks, resets, memories, bus / FSM candidates, '
          'SDC, UPF, module tree) and module -> file:line for the modules named, so only those lines are read.',
          dict(WORK, modules={'type': 'array', 'items': {'type': 'string'}, 'description': 'modules to locate'}),
          required=['work'])
def facts(a):
    w, ctx = _load(a)
    if not os.path.isfile(os.path.join(w, 'index.json')):
        _quiet(rev.cmd_index, argparse.Namespace(work=w))
    idx = _index(w)
    loc = {r['name']: f"{short(r['file'])}:{r['start']}-{r['end']}" for r in idx}
    out = {'work': short(w), 'top': ctx['top']}
    fp = os.path.join(w, 'facts.json')
    if not os.path.isfile(fp):
        out.update({'facts': 'MISSING', 'why': 'R1 elaboration (yosys + slang) is an EDA tool run: it needs a CBflow node '
                    'that writes the elaborated design JSON, and none exists yet',
                    'next': 'stop and propose the node to the user (cmd-manager / flow-manager); meanwhile the module '
                            'index below lets R2 start from the RTL',
                    'modules': {m: loc.get(m, 'not found') for m in a.get('modules') or []} or
                    {r['name']: loc[r['name']] for r in idx[:30]}})
        return out
    f = json.load(open(fp))
    tree = f['tree']
    flops = {t['module']: 0 for t in tree}
    for t in tree:
        flops[t['module']] += t['flops']
    s, u = f['sdc'], f['upf']
    out.update({
        'ports': len(f['ports']), 'port_bits': sum(p['width'] for p in f['ports']),
        'instances': len(tree), 'modules': len(flops), 'flops': sum(t['flops'] for t in tree),
        'clocks': [f"{c['net']} {c['edge']} {c['flops']}ff" + ('' if c['top_port'] else ' INTERNAL') for c in f['clocks']][:10],
        'resets': [f"{r['net']} {r['kind']} active-{r['active']} {r['flops']}ff" + ('' if r['top_port'] else ' INTERNAL')
                   for r in f['resets']][:10],
        'derived_reset_flops': f.get('derived_reset_flops', 0),
        'memories': sorted({f"{m['macro']} x{sum(1 for x in f['memories'] if x['macro'] == m['macro'])}" for m in f['memories']}),
        'inferred_memories': [f"{m['path']} {m['depth']}x{m['width']}" for m in f['inferred_memories']][:8],
        'interfaces': [f"{c['protocol']} {c.get('prefix') or c.get('name')} ({c['mode']})" for c in f['interfaces']],
        'fsm_candidates': [f"{os.path.basename(x['file'])}:{x['line']} {x['registers']} {len(x['states'])} states"
                           for x in f['fsm_candidates']][:15],
        'sdc': f"{len(s['clocks'])} clocks, {len(s['generated'])} generated, {len(s['input_delay'])}/{len(s['output_delay'])} "
               f"in/out delays, {s['false_paths']} false paths: " + ', '.join(f"{c['name']} {c['period_ns']}ns" for c in s['clocks']),
        'upf': f"{len(u['domains'])} domains, {len(u['isolation'])} isolation, {u['level_shifters']} LS, {u['switches']} switches",
        'docs': {os.path.basename(k): (v if isinstance(v, str) else str(v))[:120] for k, v in f.get('docs', {}).items()},
        'flops_per_module': dict(sorted(flops.items(), key=lambda kv: -kv[1])[:15]),
    })
    if a.get('modules'):
        out['located'] = {m: {'at': loc.get(m, 'not found'), 'flops': flops.get(m),
                              'fsm': [f"{x['line']} {x['registers']}" for x in f['fsm_candidates']
                                      if os.path.basename(x['file']) in loc.get(m, '')][:4]} for m in a['modules']}
    h, secs = srv.store({'index': [f"{r['kind']} {r['name']} {loc[r['name']]} ({r['lines']} lines)" for r in idx],
                         'tree': [f"{t['path']} ({t['module']}) {t['flops']}ff" for t in tree],
                         'fsm_candidates': f['fsm_candidates'], 'ports': f['ports'], 'sdc': s, 'upf': u},
                        ['index', 'tree', 'fsm_candidates', 'ports'])
    out.update({'handle': h, 'sections': secs,
                'next': 'Read only the modules you describe (located / detail index); write spec, RDL, uarch.md with file:line'})
    return out


# ── skeleton ───────────────────────────────────────────────────────────────
@srv.tool('skeleton', 'Write the mechanical spec YAML (TBD where only the owner knows), copy the RTL to <I>/rtl + '
          '<block>.f, and create uarch.md / questions / recovery (never overwrites those). force keeps a .bak of the spec.',
          dict(WORK, force={'type': 'boolean'}, **CONFIRM_SCHEMA), required=['work'])
def skeleton(a):
    w, ctx = _load(a)
    if not os.path.isfile(os.path.join(w, 'facts.json')):
        raise ToolError('facts.json missing — the extraction (R1) has not run (facts tool)')
    sp = os.path.join(ctx['out'], 'spec')
    spec = os.path.join(sp, f"{ctx['block']}.spec.yaml")
    keep = [short(os.path.join(sp, f)) for f in ('uarch.md', f"{ctx['block']}_questions.md", 'recovery.md')
            if os.path.exists(os.path.join(sp, f))]
    if os.path.exists(spec) and not a.get('force'):
        raise ToolError(f'{short(spec)} exists — force=true to overwrite it (a .bak is kept)')
    pv = confirm_or_preview(a, {'write': short(spec) + (' (overwrite, .bak kept)' if os.path.exists(spec) else ''),
                                'copy': f"{len(ctx['sources'])} RTL files -> {short(os.path.join(ctx['out'], 'rtl'))} + "
                                        f"{ctx['block']}.f",
                                'create_if_missing': ['uarch.md', f"{ctx['block']}_questions.md", 'recovery.md'],
                                'kept': keep})
    if pv:
        return pv
    _, out = _quiet(rev.cmd_skeleton, argparse.Namespace(work=w, force=bool(a.get('force'))))
    return {'result': out.strip()[-600:], 'next': 'R2: interfaces, registers (RDL), uarch.md, features, diagram, questions'}


# ── verify ─────────────────────────────────────────────────────────────────
def _uc_runs(ctx, flow, key, value):
    """run dirs of the block's `flow` runs whose user config sets key == value (newest last)."""
    out = []
    for u in R.ucs(ctx['WA'], ctx['phase'], [flow]):
        s = R.tcl_sets(os.path.join(ctx['WA'], u['uc']))
        if u['exists'] and os.path.realpath(s.get(key, '') or '/-') == os.path.realpath(value):
            out.append(os.path.join(ctx['WA'], u['run_dir']))
    return sorted(out, key=os.path.getmtime)


def _external(ctx, w):
    spec = rev.spec_yaml(ctx)
    G = {}
    tb = os.path.join(w, 'rev_regtb.sv')
    rd = _uc_runs(ctx, 'RTL_LINT', 'rtl_lint(oss,tbsim,tb)', tb)
    if not rd:
        G['register_readback'] = ('FAIL', 'NOT RUN — regtb(work) launches the RTL_LINT tbsim1 run on the original RTL')
    else:
        rd = rd[-1]
        rp = os.path.join(rd, 'work', 'RTL_LINT', 'tbsim1', 'reports')
        rpt = open(os.path.join(rp, 'tbsim.rpt'), errors='replace').read() if os.path.isfile(os.path.join(rp, 'tbsim.rpt')) else ''
        log = open(os.path.join(rp, 'tbsim.log'), errors='replace').read() if os.path.isfile(os.path.join(rp, 'tbsim.log')) else ''
        m = re.search(r'REGTB checks=(\d+) errors=(\d+)', log)
        st = re.search(r'Status\s*:\s*(\w+)', rpt)
        fresh = os.path.isfile(tb) and os.path.isfile(os.path.join(rp, 'tbsim.rpt')) and \
            os.path.getmtime(os.path.join(rp, 'tbsim.rpt')) > os.path.getmtime(tb)
        fails = [l for l in log.splitlines() if l.startswith('REGFAIL')][:3]
        ok = bool(m) and m.group(2) == '0' and fresh
        G['register_readback'] = ('PASS' if ok else 'FAIL', (f'{m.group(1)} check(s) on the original RTL, {m.group(2)} '
                                  f'error(s)' if m else f'no REGTB line (tbsim {st.group(1) if st else "not run"})') +
                                  ('' if fresh else ' — STALE: testbench newer than the run') + (f': {fails}' if fails else '') +
                                  f' ({short(rd)})')
    rs = _uc_runs(ctx, 'RTL_SPEC', 'rtl_spec(input,spec)', spec)
    if not rs:
        G['regs_regen'] = ('FAIL', 'NOT RUN — runs(work, flows=[RTL_SPEC]) regenerates the block from the RDL and '
                                   'checks the core RTL against it')
    else:
        rd = rs[-1]
        rdl = re.search(r'registers:\s*(\S+)', open(spec).read())
        rdlp = os.path.join(os.path.dirname(spec), rdl.group(1)) if rdl else spec
        prt = os.path.join(rd, 'work', 'RTL_SPEC', 'gen_collateral1', 'reports', 'ports.rpt')
        mm = re.search(r'Mismatches\s*:\s*(\d+)', open(prt).read()) if os.path.isfile(prt) else None
        states = dict(R.status(rd))
        fresh = os.path.isfile(prt) and os.path.getmtime(prt) > max(os.path.getmtime(rdlp) if os.path.isfile(rdlp) else 0,
                                                                     os.path.getmtime(spec))
        sj = json.load(open(os.path.join(w, 'spec.json'))) if os.path.isfile(os.path.join(w, 'spec.json')) else {}
        gen = glob.glob(os.path.join(rd, 'work', 'RTL_SPEC', 'gen_regs1', 'outputs', 'regs', 'rtl', '*.sv'))
        defs = lambda p: set(re.findall(r'^\s*(?:module|package)\s+(\w+)', open(p, errors='replace').read(), re.M))
        gnames = set().union(*(defs(g) for g in gen)) if gen else set()
        dup = [os.path.basename(s) for s in sj.get('rtl', {}).get('sources', []) if os.path.isfile(s) and defs(s) & gnames]
        ok = states.get('gen_regs1') == 'DONE' and states.get('gen_collateral1') == 'DONE' and mm and mm.group(1) == '0' \
            and fresh and not dup
        G['regs_regen'] = ('PASS' if ok else 'FAIL',
                           f"RTL_SPEC {os.path.basename(rd)}: gen_regs1 {states.get('gen_regs1', '-')}, ports mismatches "
                           f"{mm.group(1) if mm else '-'}" + ('' if fresh else ', STALE (spec / RDL newer)') +
                           (f', rtl.sources defines the generated block again: {dup}' if dup else ''))
    return G


@srv.tool('verify', 'Run the gates on the ORIGINAL RTL: schema, ports + memories, clocks, resets, SDC, UPF, uarch '
          'coverage, features; register read-back and regeneration from their CBflow runs. Writes <W>/verify.json.',
          WORK, required=['work'])
def verify(a):
    w, ctx = _load(a)
    if not os.path.isfile(os.path.join(w, 'facts.json')):
        raise ToolError('facts.json missing — the extraction (R1) has not run (facts tool)')
    if not os.path.isfile(rev.spec_yaml(ctx)):
        raise ToolError(f'{short(rev.spec_yaml(ctx))} missing — skeleton first')
    rev.RUNNER, rev.EXTERNAL_GATES = _host, None
    try:
        rev.EXTERNAL_GATES = _external(ctx, w)
        try:
            _quiet(rev.cmd_verify, argparse.Namespace(work=w))
        except ToolError as e:
            if not os.path.isfile(os.path.join(w, 'verify.json')):
                raise
            if 'verify:' not in str(e) and 'FAIL schema' not in str(e):
                raise
    finally:
        rev.RUNNER, rev.EXTERNAL_GATES = None, None
    v = json.load(open(os.path.join(w, 'verify.json')))
    gates = [f"{g['status']:5s} {g['gate']}: {g['detail'][:220]}" for g in v['gates']]
    rounds = os.path.join(w, 'mcp_verify_rounds.json')
    hist = json.load(open(rounds)) if os.path.isfile(rounds) else {}
    for g in v['gates']:
        if g['status'] == 'FAIL' and not g['detail'].startswith('NOT RUN'):
            hist[g['gate']] = hist.get(g['gate'], 0) + 1
    json.dump(hist, open(rounds, 'w'))
    over = [k for k, n in hist.items() if n >= 3]
    return {'verdict': v['verdict'], 'gates': gates, 'fail_rounds': hist,
            'stop': over and f'3 rounds reached for {over}: stop and report what blocks them',
            'next': 'fix the spec / RDL / uarch (never the original RTL, never weaken a gate) and verify again'
                    if v['verdict'] == 'FAIL' else 'R4: runs(work) for the hand-off flows'}


# ── regtb ──────────────────────────────────────────────────────────────────
def _regtb_uc(ctx, w):
    f = os.path.join(w, 'original.f')
    sets = {'project(name)': ctx['project'], 'flow(type)': 'RTL_LINT', 'flow(design_name)': ctx['block'],
            'flow(run_name)': 'reverse_regtb', 'flow(test_mode)': 'false', 'flow(use_lsf)': 'false',
            'flow(use_xterm)': 'true', 'project(phase)': ctx['phase'], 'project(release,phase)': ctx['phase'],
            'project(lib_config_tag)': ctx['lib_tag'], 'rtl_lint(tool,name)': 'verilator', 'rtl_lint(input,rtl)': f,
            'rtl_lint(oss,top)': ctx['top'], 'rtl_lint(oss,tbsim,tb)': os.path.join(w, 'rev_regtb.sv'),
            'project(release,tag)': 'REV_REGTB'}
    body = [f'# register read-back on the ORIGINAL RTL (reverse-engineering MCP {time.strftime("%Y-%m-%d")})']
    body += [f'set {k:<30} "{v}"' for k, v in sets.items()] + ['lappend rtl_lint(stages)       tbsim1']
    flist = [f'+incdir+{d}' for d in ctx['incdirs']] + ctx['sources']
    return f'uc_RTL_LINT_{ctx["phase"]}_regtb.tcl', '\n'.join(body) + '\n', f, '\n'.join(flist) + '\n'


@srv.tool('regtb', 'Register read-back proof: write <W>/rev_regtb.sv from the spec + RDL (container python), and '
          'run it as the RTL_LINT tbsim1 node on the ORIGINAL RTL (CBflow run, background). Confirm needed.',
          dict(WORK, **CONFIRM_SCHEMA), required=['work'])
def regtb(a):
    w, ctx = _load(a)
    if not os.path.isfile(rev.spec_yaml(ctx)):
        raise ToolError('spec missing — skeleton + the RDL first')
    uc, text, fpath, ftext = _regtb_uc(ctx, w)
    ucp = os.path.join(ctx['WA'], uc)
    planned = R.plan(ctx['WA'], [[{'uc': uc, 'content': text}]])
    pv = confirm_or_preview(a, {'1': 'write <W>/rev_regtb.sv (spec check + RDL elaboration in the cbflow-oss container)',
                                '2': {'filelist': short(fpath), 'files': len(ctx['sources']), 'user_config': short(ucp),
                                      'text': text},
                                '3': planned, 'then': 'verify(work) reads tbsim1 (REGTB checks / errors)'})
    if pv:
        return pv
    rev.RUNNER = None
    r, out = _quiet(rev.write_regtb, ctx)
    if r is None:
        return {'result': out.strip(), 'note': 'nothing to read back'}
    open(fpath, 'w').write(ftext)
    open(ucp, 'w').write(text)
    st = R.launch(ctx['WA'], w, 'regtb_' + time.strftime('%Y%m%d_%H%M%S'), planned, a['reason'])
    return {'status': 'started', 'tb': short(r[0]), 'registers': len(r[1]), 'label': st['label'], 'log': short(st['log']),
            'next': 'results(work) until DONE, then verify(work)'}


# ── runs / results ─────────────────────────────────────────────────────────
@srv.tool('runs', 'R4 hand-off: plan the block\'s CBflow runs of the phase (RTL_SPEC first, then RTL_LINT / RTL_CDC / '
          'UPF_CHECK in parallel; retrace when the run exists); confirm launches them in the background.',
          dict(WORK, flows={'type': 'array', 'items': {'type': 'string'}, 'description': 'default RTL_SPEC RTL_LINT RTL_CDC UPF_CHECK'},
               ucs={'type': 'array', 'items': {'type': 'string'}}, **CONFIRM_SCHEMA), required=['work'])
def runs(a):
    w, ctx = _load(a)
    have = [u for u in R.ucs(ctx['WA'], ctx['phase']) if not u['uc'].endswith('_regtb.tcl')]
    if a.get('ucs'):
        pick = [u for u in have if u['uc'] in a['ucs']]
    else:
        pick, miss = [], []
        for fl in a.get('flows') or HANDOFF:
            c = [u for u in have if u['flow'] == fl]
            if fl == 'RTL_SPEC':        # the user config that reads the recovered spec first
                c.sort(key=lambda u: os.path.realpath(R.tcl_sets(os.path.join(ctx['WA'], u['uc'])).get(
                    'rtl_spec(input,spec)', '')) != os.path.realpath(rev.spec_yaml(ctx)))
            (pick.append(c[0]) if c else miss.append(fl))
        if miss and not pick:
            raise ToolError(f'no {ctx["phase"]} user configs for {miss} in {short(ctx["WA"])} — write them '
                            f'(spec2rtl / project-kickoff); have {[u["uc"] for u in have]}')
    groups = [g for g in ([{'uc': u['uc']} for u in pick if u['flow'] == 'RTL_SPEC'],
                          [{'uc': u['uc']} for u in pick if u['flow'] != 'RTL_SPEC']) if g]
    try:
        planned = R.plan(ctx['WA'], groups)
    except R.RunError as e:
        raise ToolError(str(e))
    pv = confirm_or_preview(a, {'workarea': short(ctx['WA']), 'runs': planned,
                                'missing_flows': [f for f in (a.get('flows') or HANDOFF) if f not in {u['flow'] for u in pick}]})
    if pv:
        return pv
    st = R.launch(ctx['WA'], w, time.strftime('%Y%m%d_%H%M%S'), planned, a['reason'])
    return {'status': 'started', 'label': st['label'], 'log': short(st['log']), 'runs': [p['run_dir'] for p in planned],
            'next': 'results(work); then `cbflow run summary` per run and recovery.md'}


@srv.tool('results', 'The launched chain (runs / regtb) and each of its runs: node states, report verdicts, violation '
          'counts, first error of a failed node.',
          dict(WORK, label={'type': 'string'}), required=['work'])
def results(a):
    w, ctx = _load(a)
    ch = R.chain_state(w, a.get('label'))
    if not ch:
        raise ToolError('nothing launched from this work dir (runs / regtb)')
    res, full = {}, {}
    for r in ch['runs']:
        rd = os.path.join(ctx['WA'], r['run_dir'])
        if not os.path.isdir(rd):
            continue
        nr = R.node_results(rd)
        full[r['run_dir']] = nr
        res[r['run_dir']] = {'states': ' '.join(f"{x['node']}:{x['state']}" for x in nr),
                             'verdicts': [v for x in nr for v in x.get('reports', [])][:6],
                             'violations': {x['node']: x['violations'] for x in nr if x.get('violations')},
                             'failed': [{'node': x['node'], 'first_error': x.get('first_error', [])[:10]}
                                        for x in nr if x['state'] == 'FAIL']}
    h, secs = srv.store({'runs': full}, ['runs'])
    return {'chain': {k: ch[k] for k in ('label', 'started', 'verdict', 'runs', 'log_tail')}, 'runs': res,
            'handle': h, 'sections': secs}


if __name__ == '__main__':
    srv.serve()
