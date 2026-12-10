#!/usr/bin/env python3
"""cbflow-rtl-timing — MCP server of the rtl-timing skill (stdio).

Coarse tools over rtt.py (round configs / collect / report / path / compare),
timing-eco's timing_summary and the CBflow CLI; results stay small, the big
parts behind a handle (`detail`). Tools that write or launch need confirm + reason.

  triage       placed timing (PNR or STA run) per path group -> structural (RTL)
               or repair (timing-eco / PNR) per group
  run_round    (confirm) one analysis round as CBflow runs: SYNTH (hierarchy kept)
               -> STA (ideal buffering), then collect — in the background
  status       the round's progress; first error of a failed node
  analyze      families (start module -> end module), worst path per module
               sequence with flags, non-artefact families, ripple-carry paths
  path         worst-per-endpoint paths by name, module segments [+ cells], each
               module located in the RTL (file:line)
  compare      two rounds: WNS / TNS / endpoints / area, families moved / gone / new
  new_version  (confirm) copy the RTL phase dir inputs/<p>/<b>/<P> to the next
               phase and repoint its filelist / spec paths
"""
import argparse
import glob
import io
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(HERE)
ROOT = os.path.realpath(os.path.join(SK, '..', '..', '..'))
sys.path[:0] = [os.path.join(ROOT, 'global', 'utils', 'mcp'), os.path.join(SK, 'scripts'),
                os.path.join(ROOT, '.claude', 'skills', 'timing-eco', 'scripts')]

from skill_mcp import SkillServer, ToolError, contained, short, confirm_or_preview, CONFIRM_SCHEMA  # noqa: E402
import rtt as RT  # noqa: E402
import log_triage  # noqa: E402

srv = SkillServer('cbflow-rtl-timing')
CB = os.path.join(ROOT, 'bin', 'cbflow')
RTT = os.path.join(SK, 'scripts', 'rtt.py')
REPAIR_NS = 0.5          # SKILL §1: a few hundred ps is timing-eco territory
STRUCT_FRACTION = 0.2    # a large share of the clock -> structural


def _rtt(fn, *a, **k):
    try:
        return fn(*a, **k)
    except RttErrors as e:
        raise ToolError(str(e))


RttErrors = (RT.RttError, OSError)


def _r(v, d=2):
    return round(v, d) if isinstance(v, float) else v


def _seg(s):
    return f"{s['mod']} +{s['d']:.2f} ({s['n']})"


def _round_paths(block, project, tag):
    pr, wa_root = _rtt(RT.project_paths, block, project)
    d = os.path.join(wa_root, block, 'timing')
    return pr, os.path.join(wa_root, block), os.path.join(d, f'rtt_{tag}.sh'), os.path.join(d, f'rtt_{tag}.log')


def _run_status(run_dir):
    """{node: STATUS} from `cbflow run status` (the table is logged on stderr)."""
    if not os.path.isdir(run_dir):
        return {}
    r = subprocess.run([CB, 'run', 'status'], cwd=run_dir, capture_output=True, text=True, timeout=300)
    return {m.group(2): m.group(1).strip() for m in re.finditer(
        r'\[(DONE|FAIL|RUN |RUN|RDY |RDY|BYP |BYP|INV |INV|PEND|WAIT)\s*\]\s+(\S+)', r.stdout + r.stderr)}


# ── triage ─────────────────────────────────────────────────────────────────
PG_ROW = re.compile(r'^(\S+)\s+(Setup|Hold)\s+(\S+)\s+(-?[\d.]+|N/A|-)\s+(-?[\d.]+|N/A|-)\s+(\d+|N/A|-)', re.M)
REQ_RE = re.compile(r'(-?\d+\.\d+)\s+data required time')


def _pnr_groups(run):
    """{group: (wns, tns, nvp, view)} from the latest stage's <stage>_path_groups.rpt (setup)."""
    order = ['signoff', 'pro', 'route', 'cts_opt', 'cts', 'place']
    rpts = glob.glob(os.path.join(run, 'work', 'PNR', '*', 'reports', '*_path_groups.rpt'))
    rpts.sort(key=lambda p: next((i for i, s in enumerate(order) if os.path.basename(p).startswith(s + '_')), 99))
    if not rpts:
        return None, {}
    out = {}
    for m in PG_ROW.finditer(open(rpts[0], errors='replace').read()):
        view, chk, g, w, t, n = m.groups()
        if chk != 'Setup' or w in ('N/A', '-'):
            continue
        w = float(w)
        if g not in out or w < out[g][0]:
            out[g] = (w, float(t), int(n), view)
    return rpts[0], out


def _required(run, group):
    for f in glob.glob(os.path.join(run, 'work', 'PNR', '*', 'reports', f'*_setup_{group}_*.rpt'))[:1]:
        m = REQ_RE.search(open(f, errors='replace').read(200000))
        if m:
            return float(m.group(1))
    return None


@srv.tool('triage', 'Placed timing per path group (PNR or STA run): structural (RTL, this skill) or repair (timing-eco '
          '/ PNR) per group, with the group\'s meaning. Step 1: decide it is an RTL problem.',
          {'run': {'type': 'string', 'description': 'PNR run (latest <stage>_path_groups.rpt) or STA run / release'}},
          required=['run'])
def triage(a):
    run = contained(a['run'])
    groups, src = {}, ''
    if glob.glob(os.path.join(run, 'work', 'PNR')):
        src, pg = _pnr_groups(run)
        for g, (w, t, n, v) in pg.items():
            groups[g] = {'wns': w, 'tns': t, 'nvp': n, 'scenario': v, 'required': _required(run, g) if w < 0 else None}
        if not pg:
            f = os.path.join(run, 'work', 'PNR', 'place1', 'reports', 'place_qor.tcl')
            q = RT.read_qor(f) if os.path.isfile(f) else {}
            if not q:
                raise ToolError('no <stage>_path_groups.rpt / place_qor.tcl in this PNR run')
            groups['(all)'] = {'wns': float(q.get('wns_setup', 0)), 'tns': float(q.get('tns_setup', 0)), 'nvp': None,
                               'scenario': '', 'required': None}
            src = f
    else:
        import timing_summary as TS
        try:
            doc = TS.summarize(run, paths=1)
        except ValueError as e:
            raise ToolError(str(e))
        src = 'timing_summary'
        for g, v in doc.get('groups', {}).get('setup', {}).items():
            if v.get('wns') is None:
                continue
            req = next((p.get('required') for p in doc['paths'] if p['check'] == 'setup' and p.get('group') == g), None)
            groups[g] = {'wns': v['wns'], 'tns': v['tns'], 'nvp': v['nvp'], 'scenario': v['scenario'], 'required': req}
    meaning = {'R2R': 'logic depth between flops', 'CG': 'clock-gate enable logic: compute it a cycle earlier or register it',
               'MEM_OUT': 'logic after an SRAM read: register the read data', 'MEM_IN': 'address / data / enable into an '
               'SRAM: register it or compute earlier', 'I2R': 'IO budget (SDC first)', 'R2O': 'IO budget (SDC first)',
               'I2O': 'IO budget (SDC first)'}
    rows = []
    for g, v in sorted(groups.items(), key=lambda x: x[1]['wns']):
        w, req = v['wns'], v.get('required')
        if w >= 0:
            verdict = 'met'
        elif g in ('I2R', 'R2O', 'I2O'):
            verdict = 'SDC budget first'
        elif -w <= REPAIR_NS:
            verdict = 'repair (timing-eco / PNR)'
        elif -w > 2.0 or (req and -w > STRUCT_FRACTION * abs(req)):
            verdict = 'structural -> RTL (this skill)'
        else:
            verdict = 'borderline: rtl-timing analysis, then PNR repair'
        rows.append({'group': g, 'wns': _r(w, 3), 'tns': _r(v['tns'], 1), 'nvp': v['nvp'], 'scenario': v['scenario'],
                     **({'required': _r(req, 2)} if req else {}), 'verdict': verdict, 'meaning': meaning.get(g, '')})
    rtl = [r['group'] for r in rows if r['verdict'].startswith(('structural', 'borderline'))]
    return {'run': short(run), 'source': short(src), 'groups': rows,
            'rule': f'repair when |WNS| <= {REPAIR_NS} ns; structural when > 2 ns or > {int(STRUCT_FRACTION * 100)}% of '
                    'the required time; synthesis settings do not close a structural gap (abc maps for best delay)',
            'next': (f'run_round for the RTL analysis ({", ".join(rtl)})' if rtl else
                     'not an RTL problem: timing-eco (repair) or the SDC budgets')}


# ── run_round ──────────────────────────────────────────────────────────────
@srv.tool('run_round', 'One analysis round as CBflow runs in the block workarea: SYNTH (hierarchy kept) -> STA (ideal '
          'buffering, one setup scenario) -> collect, in the background. Without confirm: the preview.',
          dict({'block': {'type': 'string'}, 'phase': {'type': 'string'},
                'tag': {'type': 'string', 'description': 'round name (letters, digits, _), e.g. P1_r2'},
                'project': {'type': 'string'}, 'synth_uc': {'type': 'string', 'description': 'base SYNTH user config'},
                'synth_run': {'type': 'string', 'description': 'base: this SYNTH run\'s user config'},
                'filelist': {'type': 'string', 'description': 'new RTL filelist (next phase dir)'},
                'sdc': {'type': 'string'}, 'lib_tag': {'type': 'string'}, 'scenario': {'type': 'string'},
                'max_fanout': {'type': 'integer'}, 'force': {'type': 'boolean', 'description': 'overwrite this tag\'s user configs'}},
               **CONFIRM_SCHEMA), required=['block', 'phase', 'tag'])
def run_round(a):
    ns = argparse.Namespace(**{k: a.get(k) for k in ('block', 'phase', 'tag', 'project', 'synth_uc', 'synth_run',
                                                    'filelist', 'sdc', 'lib_tag', 'scenario', 'max_fanout')})
    for k in ('synth_uc', 'synth_run', 'filelist', 'sdc'):
        if getattr(ns, k):
            setattr(ns, k, contained(getattr(ns, k)))
    r = _rtt(RT.round_configs, ns)
    exists = [p for p, _ in r['files'] if os.path.exists(p)]
    if exists and not a.get('force'):
        raise ToolError(f'{", ".join(short(p) for p in exists)} exist (another round with this tag?) — new tag or force')
    runs_there = [short(p) for p in (r['synth_run'], r['sta_run']) if os.path.isdir(p)]
    syn_set = {ln.split()[1]: ' '.join(ln.split()[2:]).strip('"') for ln in r['files'][0][1].split('# rtt overrides\n', 1)[1].splitlines()}
    chain_cmds = [f'cd "{r["workarea"]}" && "{CB}" workspace create --config {os.path.basename(r["files"][0][0])}',
                  f'cd "{r["synth_run"]}" && "{CB}" run all',
                  f'cd "{r["workarea"]}" && "{CB}" workspace create --config {os.path.basename(r["files"][1][0])}',
                  f'cd "{r["sta_run"]}" && "{CB}" run bypass --stages extraction1 && "{CB}" run all',
                  f'python3 "{RTT}" collect "{r["sta_run"]}"']
    pv = confirm_or_preview(a, {
        'user_configs': {os.path.basename(r['files'][0][0]): {'copy_of': short(r['base']), 'set': syn_set},
                         os.path.basename(r['files'][1][0]): r['files'][1][1]},
        'in': short(r['workarea']), 'scenario': r['scenario'], 'lib_tag': r['lib_tag'], 'synth_release': r['syn_tag'],
        'commands': [c.replace(f'"{CB}"', 'cbflow').replace(f'"{r["workarea"]}"', '<workarea>')
                     .replace(r['workarea'] + '/', '').replace(f'"{RTT}"', 'rtt.py') for c in chain_cmds],
        **({'warning': f'runs exist ({", ".join(runs_there)}): use `cbflow run retrace --from <first stage>` there '
                       'instead (or a new tag)'} if runs_there else {})})
    if pv:
        return pv
    if runs_there:
        raise ToolError(f'runs exist ({", ".join(runs_there)}): pick a new tag')
    for p, txt in r['files']:
        open(p, 'w').write(txt)
    _, _, sh, log = _round_paths(a['block'], r['project'], a['tag'])
    os.makedirs(os.path.dirname(sh), exist_ok=True)
    body = ['#!/bin/bash', 'set -o pipefail']
    for i, c in enumerate(chain_cmds):
        rd = [r['synth_run'], r['synth_run'], r['sta_run'], r['sta_run'], ''][i]
        body += [f'echo "== step {i + 1}"', f'( {c} ) || {{ echo "FAILED {os.path.basename(rd) or "collect"}"; exit 1; }}']
        if i in (1, 3):
            body.append(f'echo "DONE {os.path.basename(rd)}"')
    body.append('echo CHAIN_DONE')
    open(sh, 'w').write('\n'.join(body) + '\n')
    os.chmod(sh, 0o755)
    p = subprocess.Popen(['bash', sh], stdout=open(log, 'w'), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         start_new_session=True)
    st = os.path.join(os.path.dirname(sh), 'rtt_state.json')
    s = json.load(open(st)) if os.path.isfile(st) else {}
    s[a['tag']] = {'pid': p.pid, 'log': log, 'synth_run': r['synth_run'], 'sta_run': r['sta_run'], 'reason': a['reason']}
    json.dump(s, open(st, 'w'), indent=1)
    return {'status': 'started', 'pid': p.pid, 'log': short(log), 'runs': [short(r['synth_run']), short(r['sta_run'])],
            'next': f'status(block, tag) until CHAIN_DONE, then analyze({short(r["sta_run"])})'}


# ── status ─────────────────────────────────────────────────────────────────
@srv.tool('status', 'Progress of an analysis round (SYNTH / STA runs + collect): node states, first error of a failed node.',
          {'block': {'type': 'string'}, 'tag': {'type': 'string'}, 'project': {'type': 'string'}},
          required=['block', 'tag'])
def status(a):
    _, _, sh, log = _round_paths(a['block'], a.get('project'), a['tag'])
    st = os.path.join(os.path.dirname(sh), 'rtt_state.json')
    e = (json.load(open(st)) if os.path.isfile(st) else {}).get(a['tag'])
    if not e:
        raise ToolError(f'round {a["tag"]} was not started (run_round)')
    txt = open(log).read() if os.path.isfile(log) else ''
    out = {'chain': 'done' if 'CHAIN_DONE' in txt else 'failed' if 'FAILED ' in txt else 'running', 'runs': {}}
    for rd in (e['synth_run'], e['sta_run']):
        sts = _run_status(rd)
        if not sts:
            continue
        o = out['runs'][short(rd)] = {s: sum(1 for x in sts.values() if x == s) for s in sorted(set(sts.values()))}
        bad = [k for k, v in sts.items() if v == 'FAIL']
        if bad:
            for lg in log_triage.run_logs(rd, bad[0]):
                lines, has_err = log_triage.triage(lg, 4, 8, 30, False)
                if has_err:
                    o['failed'], o['first_error'] = bad, '\n'.join(lines)[-2500:]
                    break
    if out['chain'] == 'failed' and not any('failed' in v for v in out['runs'].values()):
        out['log_tail'] = txt[-800:]
    return out


# ── analyze ────────────────────────────────────────────────────────────────
def _work_of(src, scenario):
    if os.path.isfile(os.path.join(src, 'meta.json')) and os.path.isfile(os.path.join(src, 'summary.rpt')):
        return src
    work, _ = _rtt(RT.collect, src, scenario)
    return work


@srv.tool('analyze', 'Families (start module -> end module: endpoints, worst slack, RTL flops), the worst path per '
          'module sequence with flags (artefact / ripple / falling edge), non-artefact families and ripple-carry paths.',
          {'source': {'type': 'string', 'description': 'the round\'s STA run (collected first) or an rtt work dir'},
           'scenario': {'type': 'string', 'description': 'STA scenario (default the worst)'},
           'families': {'type': 'integer', 'description': 'families shown (default 10)'},
           'paths': {'type': 'integer', 'description': 'paths shown (default 5)'}},
          required=['source'])
def analyze(a):
    work = _work_of(contained(a['source']), a.get('scenario'))
    nf, np_ = int(a.get('families') or 10), int(a.get('paths') or 5)
    full = _rtt(RT.report_data, work, 200, 60)
    meta = full['meta']
    # flags per family from the worst path of each module sequence that starts / ends in it
    fl = {}
    for p in full['paths']:
        k = (p['segs'][0]['mod'], p['segs'][-1]['mod']) if p['segs'] else None
        for f in p['flags']:
            fl.setdefault(k, set()).add(f.split(' (')[0].split(':')[0])
    fams = []
    for f in full['families']:
        o = {'start': f['start'], 'end': f['end'], 'n': f['n'], 'worst': _r(f['worst']), 'ex': f['ex']}
        if fl.get((f['start'], f['end'])):
            o['flags'] = sorted(fl[(f['start'], f['end'])])
        fams.append(o)
    artefact = lambda f: any(x.startswith('unbuffered fanout') for x in f.get('flags', []))
    real = [f for f in fams if not artefact(f)]
    # every violating worst path: ripple-carry chains (reference.md: do not stop at the worst families)
    ripple = {}
    for p in RT.parse_paths(os.path.join(work, 'worst.rpt')):
        if p['slack'] >= 0:
            break
        if sum(1 for *_, c in p['rows'] if 'maj3' in c) >= 6:
            k = ' -> '.join(dict.fromkeys(s['mod'] for s in RT.segments(p['rows'])))
            v = ripple.setdefault(k, [0, 0.0])
            v[0] += 1
            v[1] = min(v[1], p['slack'])
    paths = [{'start': p['start'], 'end': p['end'], 'slack': _r(p['slack']),
              'segs': [_seg(s) for s in sorted(p['segs'], key=lambda s: -s['d'])[:4]],
              'modules': len(p['segs']), 'flags': p['flags']} for p in full['paths'][:np_]]
    h, secs = srv.store({'families': full['families'], 'paths': full['paths']}, ['families', 'paths'])
    return {'work': short(work),
            'round': {'block': meta.get('block'), 'phase': meta.get('phase'), 'corner': meta.get('lib_set'),
                      'scenario': meta.get('scenario'), 'wns': _r(meta.get('wns')), 'tns': _r(meta.get('tns'), 1),
                      'violating': full['violating'], 'area': _r(meta.get('area'), 0), 'rtl': short(meta.get('filelist') or ''),
                      'release': meta.get('release_tag')},
            'families': fams[:nf], 'families_total': len(full['families']),
            'unflagged_families': len(real), 'worst_unflagged_family': real[0] if real else None,
            'paths': paths, 'paths_note': 'segs = the slowest module segments: "module +delay (cells)"',
            'ripple_carry': [{'modules': k, 'paths': v[0], 'worst': _r(v[1])} for k, v in
                             sorted(ripple.items(), key=lambda x: x[1][1])[:8]],
            'handle': h, 'sections': secs,
            'next': 'path(work, from/to, locate=true) on the worst non-artefact family, then the fix catalogue '
                    '(reference.md)'}


# ── path ───────────────────────────────────────────────────────────────────
MOD_RE = re.compile(r'^\s*module\s+(\w+)', re.M)


def _modules(filelist):
    """{module: (file, line, body)} of the RTL sources of a filelist."""
    out = {}
    try:
        srcs = RT.filelist_sources(filelist)
    except OSError:
        return out
    for f in srcs:
        if f.startswith(('-', '+')) or not os.path.isfile(f):
            continue
        t = open(f, errors='replace').read()
        for m in MOD_RE.finditer(t):
            end = t.find('endmodule', m.end())
            out.setdefault(m.group(1), (f, t.count('\n', 0, m.start()) + 1, t[m.end():end if end > 0 else len(t)]))
    return out


def _locate(mods, top, inst_path):
    """Walk an instance path (u_a/u_b or u_a.u_b) from the top module: [(instance, module, file:line)]."""
    cur, out = top, []
    for part in [x for x in re.split(r'[/.]', inst_path) if x]:
        leaf = re.sub(r'\[\d+\]$', '', part)
        if cur not in mods:
            break
        body = mods[cur][2]
        m = re.search(r'\b(\w+)\s*(?:#\s*\((?:[^()]|\([^()]*\))*\)\s*)?' + re.escape(leaf) + r'\s*(?:\[[^\]]*\]\s*)?\(', body)
        if not m or m.group(1) in ('module', 'if', 'for', 'case', 'begin', 'assign'):
            continue            # a generate scope or an unresolvable name: stay in this module
        cur = m.group(1)
        if cur in mods:
            out.append({'inst': part, 'module': cur, 'at': f'{short(mods[cur][0])}:{mods[cur][1]}'})
        else:
            out.append({'inst': part, 'module': cur, 'at': 'not in the filelist (IP / macro / library cell)'})
    return out


@srv.tool('path', 'Worst-per-endpoint paths of a round matching names (glob on instance / pin): module segments, flags, '
          'each module located in the RTL (file:line); cells only on request.',
          {'work': {'type': 'string', 'description': 'rtt work dir (analyze returns it)'},
           'from': {'type': 'string'}, 'to': {'type': 'string'}, 'through': {'type': 'string'},
           'max': {'type': 'integer', 'description': 'paths (default 3)'},
           'cells': {'type': 'boolean', 'description': 'add the cell rows (first 30 per path; the rest via detail)'},
           'locate': {'type': 'boolean', 'description': 'map the modules to RTL files (default true)'}},
          required=['work'])
def path(a):
    work = contained(a['work'])
    ps = _rtt(RT.path_data, work, a.get('from'), a.get('to'), a.get('through'), int(a.get('max') or 3))
    meta = json.load(open(os.path.join(work, 'meta.json'))) if os.path.isfile(os.path.join(work, 'meta.json')) else {}
    mods = _modules(meta['filelist']) if a.get('locate', True) and meta.get('filelist') else {}
    out, loc = [], {}
    for p in ps:
        o = {'start': p['start'], 'end': p['end'], 'slack': _r(p['slack']), 'flags': p['flags'],
             'segs': [f"{s['t']:.2f} +{s['d']:.2f} ({s['n']}) {s['mod']}" for s in p['segs']]}
        if a.get('cells'):
            o['cells'] = [f"{fo or ''} {d:.2f} {t:.2f} {pin} {cell.split('__')[-1]}" for fo, d, t, pin, cell in p['rows'][:30]]
            o['cells_total'] = len(p['rows'])
        out.append(o)
        for s in p['segs']:
            if mods and s['mod'] not in loc and s['mod'] != '(top)':
                loc[s['mod']] = _locate(mods, meta.get('design'), s['mod'])
    res = {'paths': out, 'segs': 'arrival +delay (cells) module, in path order'}
    if mods:
        top = mods.get(meta.get('design'))
        res['rtl'] = {'(top)': f'{short(top[0])}:{top[1]}' if top else 'top module not in the filelist', **{
            k: (v[-1] if v else 'not resolved') for k, v in loc.items()}}
    if a.get('cells'):
        h, secs = srv.store({'rows': [r for p in ps for r in p['rows']]}, ['rows'])
        res.update(handle=h, sections=secs)
    return res


# ── compare ────────────────────────────────────────────────────────────────
@srv.tool('compare', 'Two analysis rounds (work dirs or STA runs): WNS / TNS / violating endpoints / area, and the '
          'families that improved, got worse, are gone or new.',
          {'a': {'type': 'string', 'description': 'previous round'}, 'b': {'type': 'string', 'description': 'new round'},
           'top': {'type': 'integer', 'description': 'families shown (default 15)'}},
          required=['a', 'b'])
def compare(a):
    wa, wb = (_work_of(contained(a[k]), None) for k in ('a', 'b'))
    c = _rtt(RT.compare_data, wa, wb)
    ma, mb = c['meta_a'], c['meta_b']
    rows, gone, new, worse = [], 0, 0, 0
    for (sm, em), va, vb in c['families']:
        if va and not vb:
            gone += 1
        elif vb and not va:
            new += 1
        elif va and vb and vb[1] < va[1] - 0.05:
            worse += 1
        rows.append({'family': f'{sm} -> {em}', 'a': f'{va[0]} {va[1]:.2f}' if va else '-',
                     'b': f'{vb[0]} {vb[1]:.2f}' if vb else 'gone'})
    n = int(a.get('top') or 15)
    h, secs = srv.store({'families': rows}, ['families'])
    return {'a': short(wa), 'b': short(wb),
            'wns': [_r(ma['wns']), _r(mb['wns'])], 'tns': [_r(ma['tns'], 1), _r(mb['tns'], 1)],
            'violating': [c['n_a'], c['n_b']], 'area': [_r(ma.get('area'), 0), _r(mb.get('area'), 0)],
            'families_gone': gone, 'families_new': new, 'families_worse': worse,
            'families': rows[:n], 'handle': h, 'sections': secs}


# ── new_version ────────────────────────────────────────────────────────────
TEXT_EXT = ('.f', '.yaml', '.yml', '.json', '.md', '.sdc', '.upf', '.rdl', '.tcl')


@srv.tool('new_version', 'Copy the RTL phase dir inputs/<project>/<block>/<from> to <to> (never the baseline in use) and '
          'repoint the filelist / spec paths. Without confirm: the preview.',
          dict({'project': {'type': 'string'}, 'block': {'type': 'string'},
                'from_phase': {'type': 'string'}, 'to_phase': {'type': 'string'}}, **CONFIRM_SCHEMA),
          required=['project', 'block', 'from_phase', 'to_phase'])
def new_version(a):
    base = contained(os.path.join(ROOT, 'inputs', a['project'], a['block']))
    src, dst = os.path.join(base, a['from_phase']), os.path.join(base, a['to_phase'])
    if not os.path.isdir(src):
        raise ToolError(f'no {short(src)}')
    if os.path.exists(dst):
        raise ToolError(f'{short(dst)} exists — edit it in place (it is already the new version)')
    old, new = f'/{a["block"]}/{a["from_phase"]}/', f'/{a["block"]}/{a["to_phase"]}/'
    edits = {}
    for dp, _, fs in os.walk(src):
        for f in fs:
            if f.endswith(TEXT_EXT):
                p = os.path.join(dp, f)
                n = open(p, errors='replace').read().count(old)
                if n:
                    edits[os.path.relpath(p, src)] = n
    files = sum(len(fs) for _, _, fs in os.walk(src))
    pv = confirm_or_preview(a, {'copy': f'{short(src)} -> {short(dst)} ({files} files)',
                                'repoint': {'replace': f'{old} -> {new}', 'files': edits},
                                'then': 'add new files to the filelist and the spec\'s rtl.sources; run_round with '
                                        f'filelist={short(dst)}/{a["block"]}.f'})
    if pv:
        return pv
    shutil.copytree(src, dst, symlinks=True)
    for rel in edits:
        p = os.path.join(dst, rel)
        t = open(p, errors='replace').read()
        open(p, 'w').write(t.replace(old, new))
    return {'copied': short(dst), 'repointed': edits}


if __name__ == '__main__':
    srv.serve()
