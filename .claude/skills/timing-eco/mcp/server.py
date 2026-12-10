#!/usr/bin/env python3
"""cbflow-timing-eco — MCP server of the timing-eco skill (stdio).

Coarse tools over the skill's scripts (timing_summary / candidate_fixes /
compare_qor) and the CBflow CLI; results stay small, the big parts behind a
handle (`detail`). Tools that launch or record need confirm + reason.

  analyze   STA run -> scenario + path-group table, worst paths per failing
            group, ECO / not-ECO per group, known fixes; writes <work>/before.json
  propose   candidate fixes under the caps -> draft <work>/eco<n>_changes.tcl
  run_eco   (confirm) ECO run -> STA on its release -> LEC, as CBflow runs, in
            the background; returns at once
  status    the chain's progress; first error of a failed node
  verify    after-STA summary + the per-group no-regression gate + DRC /
            floating-input / LEC checks -> ACCEPT / REJECT / UNVERIFIED
  record    (confirm) the outcome into the verified-fix store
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
sys.path[:0] = [os.path.join(ROOT, 'global', 'utils', 'mcp'), os.path.join(SK, 'scripts'),
                os.path.join(ROOT, '.claude', 'skills', 'checklist', 'scripts')]

from skill_mcp import SkillServer, ToolError, contained, short, confirm_or_preview, CONFIRM_SCHEMA  # noqa: E402
import timing_summary as TS  # noqa: E402
import compare_qor as CQ  # noqa: E402
import candidate_fixes as CF  # noqa: E402
import log_triage  # noqa: E402

srv = SkillServer('cbflow-timing-eco')
CB = os.path.join(ROOT, 'bin', 'cbflow')
CAPS = {'buffer': 50, 'resize': 50, 'vt_swap': 20, 'removal': 20}   # reference.md: eco(oss,limit,*)
SYSTEMIC_NVP = 100          # SKILL §2: hundreds of endpoints -> not an ECO
SYSTEMIC_FRACTION = 0.2     # SKILL §2: > ~20 % of the period short -> not an ECO
ADVICE = {
    'R2R': 'logic between flops: resize / buffer / hold delay cells (ECO)',
    'CG': 'clock-gate enables: resize / buffer the enable logic or move the ICG; '
          'a large CG failure with a clean R2R is a CTS / ICG-placement issue (PNR), not an ECO',
    'MEM_IN': 'into SRAM macros: check the macro setup arc first (fixed cost); macro placement or '
              'register the inputs (rtl-timing) when it dominates',
    'MEM_OUT': 'from SRAM macros: clock-to-Q is a fixed cost; macro placement or register the read '
               'data (rtl-timing) when it dominates',
    'I2R': 'IO path: check the SDC input delay budget first; ECO only for a real logic share',
    'R2O': 'IO path: check the SDC output delay budget first; ECO only for a real logic share',
    'I2O': 'feed-through IO path: SDC budgets first',
}


# ── helpers ────────────────────────────────────────────────────────────────
def _work(work):
    os.makedirs(work, exist_ok=True)
    return work


def _state(work):
    p = os.path.join(work, 'eco_state.json')
    return json.load(open(p)) if os.path.isfile(p) else {}


def _save_state(work, st):
    json.dump(st, open(os.path.join(work, 'eco_state.json'), 'w'), indent=1)


def _tcl_sets(path):
    return TS.read_tcl_sets(path) if os.path.isfile(path) else {}


def _r(v):
    """3 decimals (ns) / int counts — fewer tokens than full floats"""
    if isinstance(v, float):
        return int(v) if v.is_integer() and abs(v) < 1e9 else round(v, 3)
    return v


def _path_line(p, stages=3):
    slow = sorted(p.get('stages', []), key=lambda s: -s['delay'])[:stages]
    return {'slack': p['slack'], 'scenario': p['scenario'], 'group': p.get('group', ''),
            'from': p.get('startpoint'), 'to': p.get('endpoint'),
            'slowest': [f"{s['inst']} {s['cell'].split('__')[-1]} {s['delay']:.3f}" for s in slow]}


def _known(sta_run, check, scenario):
    try:
        import ckl_common as C
        import fixdb
        ctx = C.run_context(sta_run)
        hits = fixdb.lookup(ctx['tech'], ctx['block'], {'kind': 'timing', 'check': check})
        return [{'outcome': e['outcome'], 'date': e['date'], 'block': e.get('block', ''), 'fix': e['fix'],
                 'verdict': e['evidence']['verdict']} for e in hits[:3]]
    except (Exception, SystemExit):    # the store is advisory
        return []


def _run_status(run_dir):
    """{node: STATUS} from `cbflow run status` (compact)."""
    if not os.path.isdir(run_dir):
        return {}
    r = subprocess.run([CB, 'run', 'status'], cwd=run_dir, capture_output=True, text=True, timeout=300)
    out = {}
    # (cbflow run status prints through the logger: stderr)
    for m in re.finditer(r'\[(DONE|FAIL|RUN |RUN|RDY |RDY|BYP |BYP|INV |INV|PEND|WAIT)\s*\]\s+(\S+)', r.stdout + r.stderr):
        out[m.group(2)] = m.group(1).strip()
    return out


# ── analyze ────────────────────────────────────────────────────────────────
@srv.tool('analyze', 'Timing of an STA run: scenarios, path groups (R2R I2R R2O I2O CG MEM_IN MEM_OUT), worst paths '
          'per failing group, ECO or not per group, known fixes. Writes <work>/before.json.',
          {'sta_run': {'type': 'string', 'description': 'STA run directory (or STA release dir)'},
           'work': {'type': 'string', 'description': 'ECO work dir (default <workarea>/<block>/eco/<release tag>)'},
           'paths_per_group': {'type': 'integer', 'description': 'worst paths shown per failing group (default 3)'}},
          required=['sta_run'])
def analyze(a):
    sta = contained(a['sta_run'])
    try:
        doc = TS.summarize(sta, paths=0)
    except ValueError as e:
        raise ToolError(str(e))
    src = doc['source']
    work = a.get('work') or os.path.join(os.path.dirname(sta), 'eco', src.get('release_tag') or 'sta')
    work = contained(_work(work), must_exist=True)
    json.dump(doc, open(os.path.join(work, 'before.json'), 'w'), indent=1)
    n = int(a.get('paths_per_group') or 3)

    scen = [{'scenario': s['name'], 'setup': [_r(s.get(k)) for k in ('wns_setup', 'tns_setup', 'nvp_setup')],
             'hold': [_r(s.get(k)) for k in ('wns_hold', 'tns_hold', 'nvp_hold')],
             'drv': {k: v for k, v in (s.get('drv') or {}).items() if v}} for s in doc['scenarios']]
    groups, failing = {}, []
    for chk, gs in doc.get('groups', {}).items():
        for g, v in gs.items():
            groups[f'{chk} {g}'] = 'N/A' if v.get('wns') is None else [_r(v['wns']), _r(v['tns']), _r(v['nvp']), v['scenario']]
            if v.get('wns') is not None and v['wns'] < 0:
                failing.append((chk, g, v))
    verdicts = []
    for chk, g, v in sorted(failing, key=lambda x: x[2]['wns']):
        ps = [p for p in doc['paths'] if p['check'] == chk and p.get('group') == g and p['slack'] < 0]
        ps.sort(key=lambda p: p['slack'])
        req = next((p.get('required') for p in ps if p.get('required')), None)
        reasons = []
        if (v.get('nvp') or 0) > SYSTEMIC_NVP:
            reasons.append(f"{int(v['nvp'])} endpoints > {SYSTEMIC_NVP}")
        if chk == 'setup' and req and abs(v['wns']) > SYSTEMIC_FRACTION * abs(req):
            reasons.append(f"WNS {v['wns']} > {int(SYSTEMIC_FRACTION * 100)}% of the required time {req}")
        eco = not reasons and g in ('R2R', 'CG') or (not reasons and chk == 'hold')
        verdicts.append({'group': f'{chk} {g}', 'wns': _r(v['wns']), 'nvp': _r(v['nvp']), 'scenario': v['scenario'],
                         'eco': 'yes' if eco else ('no — systemic: ' + '; '.join(reasons) if reasons else 'check first'),
                         'advice': ADVICE.get(g, ''), 'worst_paths': [_path_line(p) for p in ps[:n]],
                         'known_fixes': _known(sta, chk, v['scenario'])})
    h, secs = srv.store(doc, ['paths', 'cells', 'scenarios'])
    return {'source': {'run': short(sta), 'design': src.get('design'), 'phase': src.get('phase'),
                       'release_tag': src.get('release_tag'), 'lib_tag': src.get('lib_tag'),
                       'release_dir': short(src.get('release_dir', ''))},
            'work': short(work), 'scenarios': scen, 'groups': groups,
            'failing': verdicts or 'none — timing met in every group',
            'handle': h, 'sections': secs,
            'next': 'propose(work=...) for the ECO groups; the others need the change named in advice'}


# ── propose ────────────────────────────────────────────────────────────────
@srv.tool('propose', 'Smallest fix set for the violating paths under the caps (buffers 50, resizes 50, Vt 20); '
          'writes the draft <work>/eco<n>_changes.tcl for the user to approve.',
          {'work': {'type': 'string'}, 'n': {'type': 'integer', 'description': 'ECO iteration (1..3)'},
           'groups': {'type': 'array', 'items': {'type': 'string'},
                      'description': 'only paths of these groups, e.g. ["setup R2R","hold MEM_IN"] (default all failing)'}},
          required=['work', 'n'])
def propose(a):
    work = contained(a['work'])
    n = int(a['n'])
    bj = os.path.join(work, 'before.json' if n == 1 else f'after_eco{n - 1}.json')
    if not os.path.isfile(bj):
        raise ToolError(f'{short(bj)} missing — analyze (n=1) or verify the previous ECO first')
    s = json.load(open(bj))
    want = {tuple(x.split()) for x in a.get('groups') or []}
    if want:
        s = dict(s, paths=[p for p in s['paths'] if (p['check'], p.get('group', '')) in want])
    try:
        c = CF.candidates(s)
    except ValueError as e:
        raise ToolError(str(e))
    json.dump(c, open(os.path.join(work, f'candidates_eco{n}.json'), 'w'), indent=1)
    # one fix sitting on many violating paths first; one fix per instance
    cover = {}
    for p in c['paths']:
        for cd in p['candidates']:
            k = cd['cmd']
            cover.setdefault(k, {'cand': cd, 'paths': []})['paths'].append(f"{p['check']} {p['endpoint']} {p['slack']}")
    kind = {'upsize': 'resize', 'vt_swap': 'vt_swap', 'buffer': 'buffer', 'delay': 'buffer'}
    used, chosen, insts, skipped = {k: 0 for k in CAPS}, [], set(), 0
    for k, v in sorted(cover.items(), key=lambda kv: (-len(kv[1]['paths']), -kv[1]['cand'].get('stage_delay', 0))):
        cd = v['cand']
        if cd.get('inst') in insts:
            continue
        cap = kind.get(cd['fix'], 'resize')
        if used[cap] >= CAPS[cap]:
            skipped += 1
            continue
        used[cap] += 1
        insts.add(cd.get('inst'))
        chosen.append((cd, v['paths']))
    if not chosen:
        return {'status': 'no legal candidate', 'note': 'nothing under the caps / dont_use fits these paths — '
                'the violation is not an ECO (see analyze advice)'}
    lines = [f'# ECO{n} draft (timing-eco propose) — review before run_eco', '']
    for cd, ps in chosen:
        lines.append(f"# {cd['fix']} on {len(ps)} violating path(s), e.g. {ps[0]}")
        lines.append(cd['cmd'])
    cf = os.path.join(work, f'eco{n}_changes.tcl')
    open(cf, 'w').write('\n'.join(lines) + '\n')
    return {'change_file': short(cf), 'fixes': len(chosen), 'caps_used': used, 'skipped_over_caps': skipped,
            'changes': [f"{cd['cmd']}   # {len(ps)} path(s)" for cd, ps in chosen[:40]],
            'next': 'show the change list to the user; on approval run_eco(confirm=true, reason=...)'}


# ── run_eco ────────────────────────────────────────────────────────────────
def _uc(path_from, edits, drop=()):
    """A user config copied from path_from with `set <key> <value>` lines replaced / added."""
    keep = [ln for ln in open(path_from).read().splitlines()
            if not any(re.match(rf'\s*set\s+{re.escape(k)}\s', ln) for k in list(edits) + list(drop))]
    return '\n'.join(keep + [f'set {k:<30} "{v}"' for k, v in edits.items()]) + '\n'


@srv.tool('run_eco', 'Run ECO<n> as CBflow runs: ECO -> signoff STA on its release -> LEC, in the background '
          '(xterms per the STA run settings). Without confirm: the preview (user configs + commands).',
          dict({'work': {'type': 'string'}, 'n': {'type': 'integer'}, 'exit': {'type': 'string',
                'description': 'the exit the ECO release belongs to, e.g. BTO (tag <exit>_ECO<n>)'},
                'lec_uc': {'type': 'string', 'description': 'the block\'s LEC user config to copy (optional)'}},
               **CONFIRM_SCHEMA), required=['work', 'n', 'exit'])
def run_eco(a):
    work = contained(a['work'])
    n, ex = int(a['n']), a['exit']
    before = json.load(open(os.path.join(work, 'before.json')))
    sta = before['source']['dir']
    blockdir = os.path.dirname(sta)
    cf = os.path.join(work, f'eco{n}_changes.tcl')
    if not os.path.isfile(cf):
        raise ToolError(f'{short(cf)} missing — propose first')
    uc = _tcl_sets(os.path.join(sta, 'setup', 'user_config.tcl'))
    phase = uc.get('project(phase)', '')
    st = _state(work)
    src_tag = before['source'].get('release_tag', '') if n == 1 else st.get('accepted_tag', '')
    if not src_tag:
        raise ToolError(f'no accepted ECO before ECO{n} — ECO{n} starts from the last ACCEPTed tag')
    tag = f'{ex}_ECO{n}'
    ucs = {
        f'uc_ECO_{phase}_{ex}_ECO{n}.tcl': '\n'.join([
            f'# ECO{n} of {uc.get("flow(design_name)")} (timing-eco MCP)',
            *[f'set {k:<30} "{v}"' for k, v in {
                'project(name)': uc.get('project(name)', ''), 'flow(type)': 'ECO',
                'flow(design_name)': uc.get('flow(design_name)', ''), 'flow(run_name)': f'{phase.lower()}_eco{n}',
                'flow(run_type)': uc.get('flow(run_type)', 'hier'), 'flow(test_mode)': 'false',
                'flow(use_lsf)': uc.get('flow(use_lsf)', 'false'), 'flow(use_xterm)': uc.get('flow(use_xterm)', 'true'),
                'project(phase)': phase, 'project(release,phase)': uc.get('project(release,phase)', phase),
                'project(lib_config_tag)': uc.get('project(lib_config_tag)', ''), 'eco(tool,name)': 'openroad',
                'eco(input,release_tag)': src_tag, 'eco(oss,mode)': 'changes', 'eco(input,change_file)': cf,
                'project(release,tag)': tag}.items()]]) + '\n',
        f'uc_STA_{phase}_{ex}_ECO{n}.tcl': _uc(os.path.join(sta, 'setup', 'user_config.tcl'),
                                              {'flow(run_name)': f'{uc.get("flow(run_name)", "sta")}_eco{n}',
                                               'sta(input,release_tag)': tag}),
    }
    lec = a.get('lec_uc')
    if lec:
        lec = contained(lec if os.path.isabs(lec) else os.path.join(blockdir, lec))
        lu = _tcl_sets(lec)
        ucs[f'uc_LEC_{phase}_{ex}_ECO{n}.tcl'] = _uc(lec, {'flow(run_name)': f'{lu.get("flow(run_name)", "lec")}_eco{n}',
                                                          'lec(input,netlist_revised_release_tag)': tag})
    pv = confirm_or_preview(a, {'user_configs': {k: v for k, v in ucs.items()}, 'in': short(blockdir),
                                'commands': [f'cbflow workspace create --config {k} && cbflow run all' for k in ucs],
                                'release': f'{tag} (ECO release; promoting it to {ex} stays the user\'s command)',
                                'note': '' if lec else 'no lec_uc given: LEC not run — verify cannot ACCEPT without it'})
    if pv:
        return pv
    for k, v in ucs.items():
        open(os.path.join(blockdir, k), 'w').write(v)
    # the chain: each run created + run all in order; a failure stops it
    chain = os.path.join(work, f'run_eco{n}.sh')
    log = os.path.join(work, f'run_eco{n}.log')
    body = ['#!/bin/bash', 'set -o pipefail', f'cd "{blockdir}"']
    for k in ucs:
        body += [f'echo "== {k}"', f'"{CB}" workspace create --config {k} || exit 1',
                 f'RD=$(ls -td */ | grep -m1 _run_ | tr -d /)', 'echo "RUN_DIR $RD"',
                 f'( cd "$RD" && "{CB}" run all ) || {{ echo "FAILED $RD"; exit 1; }}', 'echo "DONE $RD"']
    body.append('echo CHAIN_DONE')
    open(chain, 'w').write('\n'.join(body) + '\n')
    os.chmod(chain, 0o755)
    p = subprocess.Popen(['bash', chain], stdout=open(log, 'w'), stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, start_new_session=True)
    st.setdefault('ecos', {})[str(n)] = {'tag': tag, 'source_tag': src_tag, 'pid': p.pid, 'log': log,
                                         'ucs': list(ucs), 'reason': a['reason'], 'lec': bool(lec)}
    _save_state(work, st)
    return {'status': 'started', 'pid': p.pid, 'log': short(log), 'runs': list(ucs),
            'next': 'status(work, n) until CHAIN_DONE, then verify(work, n)'}


# ── status ─────────────────────────────────────────────────────────────────
@srv.tool('status', 'Progress of the ECO<n> chain (ECO / STA / LEC runs): node states, first error of a failed node.',
          {'work': {'type': 'string'}, 'n': {'type': 'integer'}}, required=['work', 'n'])
def status(a):
    work = contained(a['work'])
    e = _state(work).get('ecos', {}).get(str(a['n']))
    if not e:
        raise ToolError(f'ECO{a["n"]} was not started (run_eco)')
    txt = open(e['log']).read() if os.path.isfile(e['log']) else ''
    blockdir = os.path.dirname(json.load(open(os.path.join(work, 'before.json')))['source']['dir'])
    runs = re.findall(r'^RUN_DIR (\S+)', txt, re.M)
    out = {'chain': 'done' if 'CHAIN_DONE' in txt else 'failed' if 'FAILED ' in txt else 'running', 'runs': {}}
    for rd in runs:
        sts = _run_status(os.path.join(blockdir, rd))
        out['runs'][rd] = {s: n for s, n in sorted({v: sum(1 for x in sts.values() if x == v) for v in sts.values()}.items())}
        bad = [k for k, v in sts.items() if v == 'FAIL']
        if bad:
            buf = io.StringIO()
            for lg in log_triage.run_logs(os.path.join(blockdir, rd), bad[0]):
                lines, has_err = log_triage.triage(lg, 4, 8, 30, False)
                if has_err:
                    buf.write('\n'.join(lines) + '\n')
                    break
            out['runs'][rd]['failed'] = bad
            out['runs'][rd]['first_error'] = buf.getvalue()[-2500:]
    return out


# ── verify ─────────────────────────────────────────────────────────────────
def _grep(path, rx):
    if not os.path.isfile(path):
        return None
    m = re.findall(rx, open(path, errors='replace').read())
    return m[-1] if m else None


@srv.tool('verify', 'Gate ECO<n>: after-STA vs before per scenario and path group (no regression), DRC, '
          'floating inputs, LEC verdict -> ACCEPT / REJECT / UNVERIFIED.',
          {'work': {'type': 'string'}, 'n': {'type': 'integer'}}, required=['work', 'n'])
def verify(a):
    work = contained(a['work'])
    n = int(a['n'])
    st = _state(work)
    e = st.get('ecos', {}).get(str(n))
    if not e:
        raise ToolError(f'ECO{n} was not started (run_eco)')
    blockdir = os.path.dirname(json.load(open(os.path.join(work, 'before.json')))['source']['dir'])
    runs = re.findall(r'^DONE (\S+)', open(e['log']).read(), re.M) if os.path.isfile(e['log']) else []
    eco_rd = next((r for r in runs if '_run_ECO_' in r), None)
    sta_rd = next((r for r in runs if '_run_STA_' in r), None)
    lec_rd = next((r for r in runs if '_run_LEC_' in r), None)
    if not (eco_rd and sta_rd):
        raise ToolError('the ECO and STA runs have not both finished — status first')
    prev = os.path.join(work, 'before.json' if n == 1 else f'after_eco{n - 1}.json')
    try:
        after = TS.summarize(os.path.join(blockdir, sta_rd), paths=0)
    except ValueError as ex:
        raise ToolError(str(ex))
    json.dump(after, open(os.path.join(work, f'after_eco{n}.json'), 'w'), indent=1)
    gate = CQ.compare(json.load(open(prev)), after)
    json.dump(gate, open(os.path.join(work, f'compare_eco{n}.json'), 'w'), indent=1)
    rpt = os.path.join(blockdir, eco_rd, 'work', 'ECO', 'eco1', 'reports')
    drc = _grep(os.path.join(blockdir, eco_rd, 'work', 'ECO', 'eco1', 'run', 'eco1_run.log'),
                r'Post-ECO detailed-route DRC violations: (\d+)')
    flo = _grep(os.path.join(rpt, 'eco_changes.rpt'), r'Floating signal inputs : (\S+ -> \S+)')
    lec = _grep(os.path.join(blockdir, lec_rd, 'work', 'LEC', 'compare1', 'outputs', 'lec.rpt'),
                r'result\s+(\S+(?: EQUIVALENT)?)') if lec_rd else None
    extra = []
    if drc not in ('0', None):
        extra.append(f'post-ECO DRC violations {drc}')
    if flo and flo.split(' -> ')[1] != flo.split(' -> ')[0]:
        extra.append(f'floating signal inputs {flo}')
    if lec and lec != 'EQUIVALENT':
        extra.append(f'LEC {lec}')
    verdict = gate['verdict']
    if extra:
        verdict = 'REJECT'
    elif verdict == 'ACCEPT' and not lec:
        verdict = 'UNVERIFIED'
    if verdict == 'ACCEPT':
        st['accepted_tag'] = e['tag']
    e['verdict'] = verdict
    _save_state(work, st)
    moved = {}
    for r in gate['scenarios']:
        for gk, gv in r.get('groups', {}).items():
            if gv['before'] != gv['after'] or (gv['after'] is not None and gv['after'] < 0):
                moved[f"{r['scenario']} {gk}"] = f"{gv['before']} -> {gv['after']} (NVP {gv['nvp_before']} -> {gv['nvp_after']})"
    return {'verdict': verdict, 'gate': gate['verdict'], 'reasons': (gate['reasons'] + extra)[:12],
            'more_reasons': max(0, len(gate['reasons']) + len(extra) - 12),
            'unverified': gate['incomplete'][:4], 'drc': drc, 'floating_inputs': flo,
            'lec': lec or 'not run', 'groups_moved': moved,
            'evidence': short(os.path.join(work, f'compare_eco{n}.json')),
            'next': {'ACCEPT': f"record(confirm) the fix; promoting {e['tag']} is the user's command",
                     'REJECT': 'record(confirm) the dead end; never start the next ECO from this one',
                     'UNVERIFIED': 'the user decides (LEC / cut path lists); record only with accepted_by_user'}[verdict]}


# ── record ─────────────────────────────────────────────────────────────────
@srv.tool('record', 'Record ECO<n>\'s outcome (gate JSON as evidence) in the verified-fix store.',
          dict({'work': {'type': 'string'}, 'n': {'type': 'integer'},
                'fix': {'type': 'string', 'description': 'one line: what changed'},
                'check': {'type': 'string', 'description': 'setup | hold | max_slew'},
                'accepted_by_user': {'type': 'string', 'description': 'only for UNVERIFIED: the person\'s reason'}},
               **CONFIRM_SCHEMA), required=['work', 'n', 'fix', 'check'])
def record(a):
    import fixdb
    work = contained(a['work'])
    n = int(a['n'])
    ev = os.path.join(work, f'compare_eco{n}.json')
    if not os.path.isfile(ev):
        raise ToolError('verify first (no gate evidence)')
    sta = json.load(open(os.path.join(work, 'before.json')))['source']['dir']
    ns = argparse.Namespace(run_dir=sta, skill='timing-eco', sig=['kind=timing', f"check={a['check']}"],
                            fix=a['fix'], evidence=ev, check=None, accepted_by_user=a.get('accepted_by_user'))
    pv = confirm_or_preview(a, {'store': 'learned/<tech>/fixes.jsonl', 'signature': ns.sig, 'fix': a['fix'],
                                'evidence': short(ev)})
    if pv:
        return pv
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            fixdb.cmd_record(ns)
    except SystemExit as ex:
        raise ToolError(str(ex))
    return {'recorded': buf.getvalue().strip()}


if __name__ == '__main__':
    srv.serve()
