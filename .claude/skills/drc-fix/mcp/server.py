#!/usr/bin/env python3
"""cbflow-drc-fix — MCP server of the drc-fix skill (stdio).

Coarse tools over the skill's scripts (drc_summary / compare_drc), the
verified-fix store and the CBflow CLI; results stay small, the hotspot lists
behind a handle (`detail`). Tools that launch or record need confirm + reason.

  analyze   PV (or PNR / ECO) run -> totals per rule, each rule classified
            (stream-out / routing / antenna / child / not ECO-fixable) with its
            fix, the top hotspots (nets / cells), known fixes; writes
            <work>/drc_before.json
  propose   repair plan for ECO<n>: route scope, min_area_layers, the change
            file <work>/drc<n>_changes.tcl (draft, for the user to approve)
  run_fix   (confirm) ECO (drc mode) -> PV on its release [-> STA] as CBflow
            runs, in the background; returns at once
  status    the chain's progress; first error of a failed node
  verify    after-PV summary + the DRC gate + LVS + router DRC [+ timing]
            -> ACCEPT / REJECT / USER_REVIEW / UNVERIFIED
  record    (confirm) one rule's outcome into the verified-fix store
"""
import argparse
import contextlib
import datetime
import glob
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
                os.path.join(ROOT, '.claude', 'skills', 'checklist', 'scripts'),
                os.path.join(ROOT, '.claude', 'skills', 'timing-eco', 'scripts')]

from skill_mcp import SkillServer, ToolError, contained, short, confirm_or_preview, CONFIRM_SCHEMA  # noqa: E402
import drc_summary as DS  # noqa: E402
import compare_drc as CD  # noqa: E402
import log_triage  # noqa: E402

srv = SkillServer('cbflow-drc-fix')
CB = os.path.join(ROOT, 'bin', 'cbflow')
CAPS = {'reroute_nets': 200, 'moves': 20}          # reference.md: eco(oss,limit,*)
OPENRCX_CUTOFF = '2026-11-25'                       # releases before: wiring re-encoded -> scope full
SYSTEMIC = 200                                      # hundreds spread everywhere -> congestion, not ECO
# reference.md: sky130 min-area rules fixed at stream-out (gds layer, datatype, min area um2)
MIN_AREA = {'m2.6': (69, 20, 0.0676), 'm3.6': (70, 20, 0.24), 'm4.4': (71, 20, 0.24), 'm4.4a': (71, 20, 0.24)}
FEOL = ('li', 'licon', 'ct', 'poly', 'difftap', 'diff', 'nwell', 'tap', 'hvi', 'npc', 'nsd', 'psd')
ROUTER_ROUTING = ('short', 'metal spacing', 'min area', 'cut spacing', 'eol', 'ns metal', 'spacing', 'enclosure')


# ── helpers ────────────────────────────────────────────────────────────────
def _state(work):
    p = os.path.join(work, 'drc_state.json')
    return json.load(open(p)) if os.path.isfile(p) else {}


def _save_state(work, st):
    json.dump(st, open(os.path.join(work, 'drc_state.json'), 'w'), indent=1)


def _classify(rule, layer):
    """(class, fix) of one own-geometry rule (reference.md rule table)."""
    r = rule.lower()
    base = r.split('.')[0]
    if r in MIN_AREA:
        g = MIN_AREA[r]
        return 'stream-out', f'eco(oss,export,min_area_layers) {{{g[0]} {g[1]} {g[2]}}}, route scope none'
    if '.ant' in r or 'antenna' in r:
        return 'antenna', 'repair_antennas_after_grt (+ reroute the nets)'
    if base in FEOL:
        return 'not-ECO', 'FEOL rule (cell / tap / placement geometry): check the cell or fix in PNR'
    if re.fullmatch(r'(m[1-5]|via[2-4]?|mcon)', base) or any(k in r for k in ROUTER_ROUTING):
        return 'routing', 'eco_reroute_nets of the hotspot nets (scope nets); layer adjustment / padding if dense'
    return 'unknown', 'not in the rule table: read the rule in the deck before proposing'


def _release_date(rel):
    try:
        return datetime.date.fromtimestamp(os.path.getmtime(os.path.realpath(rel))).isoformat()
    except (OSError, TypeError):
        return ''


def _known(run, rule, layer):
    try:
        import ckl_common as C
        import fixdb
        ctx = C.run_context(run)
        hits = fixdb.lookup(ctx['tech'], ctx['block'], {'kind': 'drc', 'rule': rule, 'layer': layer or '*'})
        return [f"{'+' if e['outcome'] == 'accepted' else '-'} {e['date']} {e.get('block', '')}: {e['fix']} "
                f"[{e['evidence']['verdict']}]" for e in hits[:3]]
    except (Exception, SystemExit):    # the store is advisory
        return []


def _hot(h, nets=6):
    o = {'rule': h['rule'], 'count': h['count'], 'bbox': h['bbox']}
    if h.get('scope') == 'child':
        o['cell'] = h.get('cell')
        return o
    o['nets'] = h['nets'][:nets] + ([f'+{len(h["nets"]) - nets} more'] if len(h['nets']) > nets else [])
    o['cells'] = len(h.get('insts') or [])
    return o


def _summ(run):
    try:
        return DS.summarize(run)
    except ValueError as e:
        raise ToolError(str(e))


def _run_status(run_dir):
    """{node: STATUS} from `cbflow run status` (compact)."""
    if not os.path.isdir(run_dir):
        return {}
    r = subprocess.run([CB, 'run', 'status'], cwd=run_dir, capture_output=True, text=True, timeout=300)
    out = {}
    # the status table is logged on stderr ([INFO] lines)
    for m in re.finditer(r'\[(DONE|FAIL|RUN |RUN|RDY |RDY|BYP |BYP|INV |INV|PEND|WAIT)\s*\]\s+(\S+)', r.stdout + r.stderr):
        out[m.group(2)] = m.group(1).strip()
    return out


def _uc(path_from, edits, drop=()):
    """A user config copied from path_from with `set <key> <value>` lines replaced / added."""
    keep = [ln for ln in open(path_from).read().splitlines()
            if not any(re.match(rf'\s*set\s+{re.escape(k)}\s', ln) for k in list(edits) + list(drop))]
    return '\n'.join(keep + [f'set {k:<30} "{v}"' for k, v in edits.items()]) + '\n'


def _default_work(src):
    """<workarea>/<block>/eco/drc<k>: the one already analysing this run, else the next free."""
    base = os.path.join(os.path.dirname(src['run']), 'eco')
    k = 1
    while True:
        w = os.path.join(base, f'drc{k}')
        b = os.path.join(w, 'drc_before.json')
        if not os.path.exists(w):
            return w
        if os.path.isfile(b):
            try:
                if json.load(open(b))['source']['run'] == src['run']:
                    return w
            except (ValueError, KeyError):
                pass
        k += 1


# ── analyze ────────────────────────────────────────────────────────────────
@srv.tool('analyze', 'DRC of a PV run (or PNR / ECO router markers): totals per rule, each rule classified with its '
          'fix, top hotspots (nets / cells), known fixes. Writes <work>/drc_before.json.',
          {'run': {'type': 'string', 'description': 'PV run directory (signoff DRC first) or a PNR / ECO run'},
           'work': {'type': 'string', 'description': 'work dir (default <workarea>/<block>/eco/drc<k>)'},
           'hotspots': {'type': 'integer', 'description': 'hotspots shown (default 8; the rest via detail)'}},
          required=['run'])
def analyze(a):
    run = contained(a['run'])
    doc = _summ(run)
    src, tot = doc['source'], doc['totals']
    work = a.get('work') or _default_work(src)
    work = contained(work, must_exist=False)
    os.makedirs(work, exist_ok=True)
    json.dump(doc, open(os.path.join(work, 'drc_before.json'), 'w'), indent=1)
    rel_date = _release_date(src.get('release_dir', ''))
    old_db = bool(rel_date) and rel_date < OPENRCX_CUTOFF
    layer_of = {}
    for h in doc['hotspots']:
        if h.get('scope') == 'own':
            layer_of.setdefault(h['rule'], h.get('layer', ''))
    rules = []
    for r, n in sorted(tot['by_rule'].items(), key=lambda x: -x[1]):
        cls, fix = _classify(r, layer_of.get(r, ''))
        spots = [h for h in doc['hotspots'] if h.get('scope') == 'own' and h['rule'] == r]
        no_net = sum(1 for h in spots if not h['nets'])
        row = {'rule': r, 'layer': layer_of.get(r, ''), 'count': n, 'hotspots': len(spots), 'class': cls, 'fix': fix}
        if cls == 'routing' and old_db:
            row['scope'] = 'full (release before 2026-11-25: OpenRCX-encoded wiring, DRT-1010 on nets)'
        if spots and no_net == len(spots) and cls in ('routing', 'antenna'):
            row['note'] = 'no signal net under any hotspot: power-grid / cell geometry? (not ECO — PDN / FP / PNR)'
        k = _known(run, r, layer_of.get(r, ''))
        if k:
            row['known'] = k
        rules.append(row)
    own = tot['total']
    verdict = ('clean' if own == 0 else
               f'systemic: {own} violations in {len(doc["hotspots"])} hotspots — congestion (PNR density / floorplan), not an ECO'
               if own > SYSTEMIC and len(doc['hotspots']) > SYSTEMIC // 4 else
               'ECO-fixable' if all(r['class'] in ('stream-out', 'routing', 'antenna') for r in rules) else
               'partly ECO-fixable (see class per rule)')
    child = [{'cell_rule': k, 'count': v} for k, v in sorted(tot.get('child_by_rule', {}).items(), key=lambda x: -x[1])]
    n = int(a.get('hotspots') or 8)
    own_spots = [h for h in doc['hotspots'] if h.get('scope') == 'own']
    h, secs = srv.store(doc, ['hotspots'])
    return {'source': {'run': short(run), 'kind': src.get('kind'), 'design': src.get('design'), 'phase': src.get('phase'),
                       'release_tag': src.get('release_tag', ''), 'release_dir': short(src.get('release_dir', '')),
                       'release_date': rel_date, 'lib_tag': src.get('lib_tag'), 'def': short(src.get('def', ''))},
            'work': short(work), 'total_own': own, 'by_layer': tot['by_layer'], 'verdict': verdict, 'rules': rules,
            'child': child[:10] and {'total': tot.get('child_total', 0), 'rules': child[:10],
                                     'note': 'inside child blocks / macros: fix in the child\'s release (its own PV), '
                                             'update the library tag, re-stream — not this ECO'},
            'top_hotspots': [_hot(x) for x in own_spots[:n]],
            'handle': h, 'sections': secs,
            'next': 'propose(work, n=1) for the ECO-fixable rules; say which rules are not ECO-fixable and why'}


# ── propose ────────────────────────────────────────────────────────────────
@srv.tool('propose', 'Repair plan for DRC ECO<n>: route scope, min_area_layers, reroute / antenna commands within the '
          'caps (reroute 200 nets, moves 20); writes the draft <work>/drc<n>_changes.tcl for the user to approve.',
          {'work': {'type': 'string'}, 'n': {'type': 'integer', 'description': 'iteration (1..3)'},
           'rules': {'type': 'array', 'items': {'type': 'string'}, 'description': 'only these rules (default all ECO-fixable)'},
           'extra': {'type': 'array', 'items': {'type': 'string'},
                     'description': 'extra change-file lines the agent chose (eco_move_inst / set_placement_padding / '
                                    'set_global_routing_layer_adjustment), each checked against the allowed commands'}},
          required=['work', 'n'])
def propose(a):
    work = contained(a['work'])
    n = int(a['n'])
    src_json = os.path.join(work, 'drc_before.json' if n == 1 else f'drc_after{n - 1}.json')
    if not os.path.isfile(src_json):
        raise ToolError(f'{short(src_json)} missing — analyze (n=1) or verify the previous iteration first')
    doc = json.load(open(src_json))
    want = set(a.get('rules') or [])
    rel_date = _release_date(doc['source'].get('release_dir', '')) if n == 1 else ''
    old_db = bool(rel_date) and rel_date < OPENRCX_CUTOFF
    min_area, nets, antenna, skipped, lines = [], [], False, [], [f'# DRC ECO{n} draft (drc-fix propose) — review before run_fix', '']
    rejected = {}
    try:
        import ckl_common as C
        import fixdb
        ctx = C.run_context(doc['source']['run'])
        for e in fixdb.lookup(ctx['tech'], ctx['block'], {'kind': 'drc'}):
            if e['outcome'] != 'accepted':
                rejected[(e['signature'].get('rule'), e['fix'])] = e['date']
    except (Exception, SystemExit):
        pass
    spots = [h for h in doc['hotspots'] if h.get('scope') == 'own']
    for r, cnt in sorted(doc['totals']['by_rule'].items(), key=lambda x: -x[1]):
        if want and r not in want:
            continue
        rs = [h for h in spots if h['rule'] == r]
        cls, fix = _classify(r, rs[0].get('layer', '') if rs else '')
        if cls == 'stream-out':
            g = MIN_AREA[r.lower()]
            if f'{g[0]} {g[1]} {g[2]}' not in min_area:
                min_area.append(f'{g[0]} {g[1]} {g[2]}')
        elif cls == 'routing':
            hn = [x for h in rs for x in h['nets']]
            if not hn:
                skipped.append(f'{r}: no signal net under its hotspots (power / cell geometry) — not rerouted')
                continue
            lines.append(f'# {r}: {cnt} violation(s) in {len(rs)} hotspot(s) — reroute the nets under them')
            new = [x for x in dict.fromkeys(hn) if x not in nets]
            room = CAPS['reroute_nets'] - len(nets)
            if len(new) > room:
                skipped.append(f'{r}: {len(new) - room} net(s) over the reroute cap {CAPS["reroute_nets"]}')
                new = new[:max(room, 0)]
            nets += new
            if new:
                lines.append('eco_reroute_nets ' + ' '.join('{%s}' % x if re.search(r'[\[\]\s$]', x) else x for x in new))
        elif cls == 'antenna':
            antenna = True
        else:
            skipped.append(f'{r} ({cls}): {fix}')
    if antenna:
        lines += [f'# antenna: diodes after the global route', 'repair_antennas_after_grt']
    allowed = ('eco_reroute_nets', 'eco_move_inst', 'set_placement_padding', 'set_global_routing_layer_adjustment',
               'repair_antennas_after_grt')
    moves = 0
    for x in a.get('extra') or []:
        cmd = x.split()[0] if x.split() else ''
        if cmd not in allowed:
            raise ToolError(f'extra line {x!r}: not an allowed DRC command ({", ".join(allowed)})')
        moves += cmd == 'eco_move_inst'
        lines += ['# extra (agent)', x]
    if moves > CAPS['moves']:
        raise ToolError(f'{moves} eco_move_inst > cap {CAPS["moves"]}')
    routing = bool(nets) or antenna or bool(a.get('extra'))
    scope = 'none' if not routing else ('full' if old_db else 'nets')
    if not routing and not min_area:
        return {'status': 'nothing ECO-fixable', 'skipped': skipped,
                'note': 'the remaining rules need the child release, PNR or the floorplan — say so'}
    cf = os.path.join(work, f'drc{n}_changes.tcl')
    if routing:
        open(cf, 'w').write('\n'.join(lines) + '\n')
    settings = {'eco(oss,mode)': 'drc', 'eco(oss,route,scope)': scope}
    if min_area:
        settings['eco(oss,export,min_area_layers)'] = '{' + ' '.join(min_area) + '}'
    if routing:
        settings['eco(input,change_file)'] = cf
    plan = {'n': n, 'settings': settings, 'rerouted_nets': len(nets), 'antenna': antenna, 'skipped': skipped,
            'timing_gate': routing}
    json.dump(plan, open(os.path.join(work, f'drc{n}_plan.json'), 'w'), indent=1)
    prev = [f'{r}: {f} (rejected {d})' for (r, f), d in rejected.items() if not want or r in want]
    return {'plan': short(os.path.join(work, f'drc{n}_plan.json')), 'settings': {k: short(v) for k, v in settings.items()},
            'change_file': short(cf) if routing else None, 'rerouted_nets': len(nets), 'antenna': antenna,
            'change_lines': [ln for ln in lines if ln and not ln.startswith('#')][:20],
            'skipped': skipped, 'previously_rejected': prev[:5],
            'timing_gate': 'required (nets rerouted / cells moved): pass sta_uc to run_fix' if routing else 'not needed',
            'scope_note': f'release {rel_date} < {OPENRCX_CUTOFF}: scope full' if old_db and routing else '',
            'next': 'show the plan to the user; on approval run_fix(work, n, exit, confirm=true, reason=...)'}


# ── run_fix ────────────────────────────────────────────────────────────────
@srv.tool('run_fix', 'Run DRC ECO<n> as CBflow runs: ECO (drc mode) -> PV on its release [-> STA], in the background. '
          'Without confirm: the preview (user configs + commands).',
          dict({'work': {'type': 'string'}, 'n': {'type': 'integer'},
                'exit': {'type': 'string', 'description': 'the exit the repaired release belongs to, e.g. PRO_EXIT (tag <exit>_ECO<n>)'},
                'sta_uc': {'type': 'string', 'description': 'the block\'s STA user config to copy (needed when nets are rerouted / cells moved)'}},
               **CONFIRM_SCHEMA), required=['work', 'n', 'exit'])
def run_fix(a):
    work = contained(a['work'])
    n, ex = int(a['n']), a['exit']
    pj = os.path.join(work, f'drc{n}_plan.json')
    if not os.path.isfile(pj):
        raise ToolError(f'{short(pj)} missing — propose first')
    plan = json.load(open(pj))
    before = json.load(open(os.path.join(work, 'drc_before.json')))
    pv = before['source']['run']
    if before['source'].get('kind') != 'pv':
        raise ToolError('the repair starts from a PV run (signoff DRC) — analyze the PV run of the exit')
    blockdir = os.path.dirname(pv)
    uc = DS.tcl_sets(os.path.join(pv, 'setup', 'user_config.tcl'))
    phase = uc.get('project(phase)', '')
    st = _state(work)
    src_tag = before['source'].get('release_tag', '') if n == 1 else st.get('accepted_tag', '')
    if not src_tag:
        raise ToolError(f'no accepted repair before ECO{n} — ECO{n} starts from the last ACCEPTed release')
    tag, rn = f'{ex}_ECO{n}', f'{phase.lower()}_drc{n}'
    eco = {'project(name)': uc.get('project(name)', ''), 'flow(type)': 'ECO', 'flow(design_name)': uc.get('flow(design_name)', ''),
           'flow(run_name)': rn, 'flow(run_type)': uc.get('flow(run_type)', 'hier'), 'flow(test_mode)': 'false',
           'flow(use_lsf)': uc.get('flow(use_lsf)', 'false'), 'flow(use_xterm)': uc.get('flow(use_xterm)', 'true'),
           'project(phase)': phase, 'project(release,phase)': uc.get('project(release,phase)', phase),
           'project(lib_config_tag)': uc.get('project(lib_config_tag)', ''), 'eco(tool,name)': 'openroad',
           'eco(input,release_tag)': src_tag, **plan['settings'], 'project(release,tag)': tag}
    lines = [f'# DRC ECO{n} of {eco["flow(design_name)"]} (drc-fix MCP): {", ".join(before["totals"]["by_rule"])} '
             f'in the PV run of {src_tag}']
    for k, v in eco.items():
        lines.append(f'set {k:<30} {v}' if v.startswith('{') else f'set {k:<30} "{v}"')
    pk, src_uc = f'uc_PV_{phase}_{ex}_ECO{n}.tcl', {}
    copied = {pk: {'flow(run_name)': rn, 'pv(input,release_tag)': tag}}
    src_uc[pk] = os.path.join(pv, 'setup', 'user_config.tcl')
    sta = a.get('sta_uc')
    if sta:
        sk = f'uc_STA_{phase}_{ex}_ECO{n}_drc.tcl'
        src_uc[sk] = contained(sta if os.path.isabs(sta) else os.path.join(blockdir, sta))
        copied[sk] = {'flow(run_name)': rn, 'sta(input,release_tag)': tag}
    ucs = {f'uc_ECO_{phase}_{ex}_DRC{n}.tcl': '\n'.join(lines) + '\n'}
    ucs.update({k: _uc(src_uc[k], copied[k]) for k in copied})
    exists = [k for k in ucs if os.path.exists(os.path.join(blockdir, k))]
    design = eco['flow(design_name)']
    runs_there = [os.path.basename(r) for r in glob.glob(os.path.join(blockdir, f'{phase}_run_*_{design}_{rn}'))]
    shown = {k: v if k.startswith('uc_ECO_') else {'copy_of': short(src_uc[k]), 'set': copied[k]} for k, v in ucs.items()}
    pvw = confirm_or_preview(a, {'user_configs': shown, 'in': short(blockdir), 'existing_runs': runs_there,
                                 'commands': [f'cbflow workspace create --config {k} && cbflow run all' for k in ucs],
                                 'release': f'{tag} (repair release; promoting it to {ex} stays the user\'s command)',
                                 'overwrites': exists,
                                 **({'warning': 'a run with this name exists: workspace create will refuse or archive it — '
                                    'pick another n or retrace there'} if runs_there else {}),
                                 'note': '' if sta or not plan.get('timing_gate') else
                                 'no sta_uc: nets are rerouted, verify cannot ACCEPT without the timing gate'})
    if pvw:
        return pvw
    for k, v in ucs.items():
        open(os.path.join(blockdir, k), 'w').write(v)
    chain, log = os.path.join(work, f'run_drc{n}.sh'), os.path.join(work, f'run_drc{n}.log')
    body = ['#!/bin/bash', 'set -o pipefail', f'cd "{blockdir}"']
    for k in ucs:
        body += [f'echo "== {k}"', f'"{CB}" workspace create --config {k} || exit 1',
                 'RD=$(ls -td */ | grep -m1 _run_ | tr -d /)', 'echo "RUN_DIR $RD"',
                 f'( cd "$RD" && "{CB}" run all ) || {{ echo "FAILED $RD"; exit 1; }}', 'echo "DONE $RD"']
    body.append('echo CHAIN_DONE')
    open(chain, 'w').write('\n'.join(body) + '\n')
    os.chmod(chain, 0o755)
    p = subprocess.Popen(['bash', chain], stdout=open(log, 'w'), stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, start_new_session=True)
    st.setdefault('ecos', {})[str(n)] = {'tag': tag, 'source_tag': src_tag, 'pid': p.pid, 'log': log,
                                         'ucs': list(ucs), 'reason': a['reason'], 'sta': bool(sta)}
    _save_state(work, st)
    return {'status': 'started', 'pid': p.pid, 'log': short(log), 'runs': list(ucs),
            'next': 'status(work, n) until CHAIN_DONE, then verify(work, n)'}


# ── status ─────────────────────────────────────────────────────────────────
def _chain(work, n):
    e = _state(work).get('ecos', {}).get(str(n))
    if not e:
        raise ToolError(f'DRC ECO{n} was not started (run_fix)')
    txt = open(e['log']).read() if os.path.isfile(e['log']) else ''
    blockdir = os.path.dirname(json.load(open(os.path.join(work, 'drc_before.json')))['source']['run'])
    return e, txt, blockdir


@srv.tool('status', 'Progress of the DRC ECO<n> chain (ECO / PV / STA runs): node states, first error of a failed node.',
          {'work': {'type': 'string'}, 'n': {'type': 'integer'}}, required=['work', 'n'])
def status(a):
    work = contained(a['work'])
    e, txt, blockdir = _chain(work, a['n'])
    out = {'chain': 'done' if 'CHAIN_DONE' in txt else 'failed' if 'FAILED ' in txt else 'running', 'runs': {}}
    for rd in re.findall(r'^RUN_DIR (\S+)', txt, re.M):
        sts = _run_status(os.path.join(blockdir, rd))
        out['runs'][rd] = {s: sum(1 for x in sts.values() if x == s) for s in sorted(set(sts.values()))}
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
    if 'failed' in str(out['chain']) and not any('failed' in v for v in out['runs'].values()):
        out['log_tail'] = txt[-800:]
    return out


# ── verify ─────────────────────────────────────────────────────────────────
def _grep(path, rx):
    if not path or not os.path.isfile(path):
        return None
    m = re.findall(rx, open(path, errors='replace').read())
    return m[-1] if m else None


@srv.tool('verify', 'Gate DRC ECO<n>: after-PV vs before (own total down, no rule up, no new rule; new hotspots for '
          'review), LVS match, router DRC 0, timing not regressed when rerouted -> ACCEPT / REJECT / USER_REVIEW / UNVERIFIED.',
          {'work': {'type': 'string'}, 'n': {'type': 'integer'},
           'sta_before': {'type': 'string', 'description': 'the STA run of the source release (timing gate when rerouted)'}},
          required=['work', 'n'])
def verify(a):
    work = contained(a['work'])
    n = int(a['n'])
    e, txt, blockdir = _chain(work, n)
    runs = re.findall(r'^DONE (\S+)', txt, re.M)
    eco_rd = next((r for r in runs if '_run_ECO_' in r), None)
    pv_rd = next((r for r in runs if '_run_PV_' in r), None)
    sta_rd = next((r for r in runs if '_run_STA_' in r), None)
    if not (eco_rd and pv_rd):
        raise ToolError('the ECO and PV runs have not both finished — status first')
    prev = os.path.join(work, 'drc_before.json' if n == 1 else f'drc_after{n - 1}.json')
    after = _summ(os.path.join(blockdir, pv_rd))
    json.dump(after, open(os.path.join(work, f'drc_after{n}.json'), 'w'), indent=1)
    gate = CD.compare(json.load(open(prev)), after)
    cj = os.path.join(work, f'compare_drc{n}.json')
    json.dump(gate, open(cj, 'w'), indent=1)
    lvs = _grep(os.path.join(blockdir, pv_rd, 'work', 'PV', 'lvs1', 'outputs', 'lvs.rpt'), r'result\s+(.+)')
    rdrc = _grep(os.path.join(blockdir, eco_rd, 'work', 'ECO', 'eco1', 'run', 'eco1_run.log'),
                 r'Post-ECO detailed-route DRC violations: (\d+)')
    plan = json.load(open(os.path.join(work, f'drc{n}_plan.json')))
    extra, timing = [], 'not needed (no reroute / move)'
    if lvs and 'match uniquely' not in lvs:
        extra.append(f'LVS: {lvs}')
    if rdrc not in (None, '0'):
        extra.append(f'router DRC after the ECO: {rdrc}')
    if plan.get('timing_gate'):
        timing = 'missing (no STA run in the chain or no sta_before)'
        if sta_rd and a.get('sta_before'):
            import timing_summary as TS
            import compare_qor as CQ
            try:
                tb = TS.summarize(contained(a['sta_before']), paths=0)
                ta = TS.summarize(os.path.join(blockdir, sta_rd), paths=0)
            except ValueError as ex:
                raise ToolError(str(ex))
            tg = CQ.compare(tb, ta)
            json.dump(tg, open(os.path.join(work, f'compare_qor_drc{n}.json'), 'w'), indent=1)
            timing = tg['verdict']
            if tg['verdict'] == 'REJECT':
                extra.append('timing regressed: ' + '; '.join(tg['reasons'][:4]))
    v = gate['verdict']
    cells = {(h['rule'], tuple(h['bbox'])): h.get('cell') for h in after['hotspots'] if h.get('scope') == 'child'}
    for h in gate['new_hotspots']:
        if cells.get((h['rule'], tuple(h['bbox']))):
            h['in_child'] = cells[(h['rule'], tuple(h['bbox']))]
    if extra or v == 'REJECT':
        verdict = 'REJECT'
    elif lvs is None or (plan.get('timing_gate') and timing not in ('ACCEPT',)):
        verdict = 'UNVERIFIED'
    elif v == 'ACCEPT_NEW_HOTSPOTS':
        verdict = 'USER_REVIEW'
    else:
        verdict = 'ACCEPT'
    st = _state(work)
    if verdict == 'ACCEPT':
        st['accepted_tag'] = e['tag']
    st['ecos'][str(n)]['verdict'] = verdict
    _save_state(work, st)
    return {'verdict': verdict, 'drc_gate': v, 'total': gate['total'],
            'rules': {r['rule']: f"{r['before']} -> {r['after']}" for r in gate['rules']},
            'reasons': (gate['reasons'] + extra)[:10], 'new_hotspots': gate['new_hotspots'][:8],
            **({'new_hotspots_note': 'all inside child cells (the child\'s library-tag view changed) — not this '
                                     'block\'s geometry; say so, the user decides'}
               if gate['new_hotspots'] and all(h.get('in_child') for h in gate['new_hotspots']) else {}),
            'child_changed': [c for c in gate['child_cells'] if c['before'] != c['after']][:6],
            'lvs': lvs or 'no lvs.rpt', 'router_drc': rdrc, 'timing': timing, 'evidence': short(cj),
            'next': {'ACCEPT': f"record(confirm) per targeted rule; promoting {e['tag']} is the user's command",
                     'REJECT': 'record(confirm) the dead end; never start the next iteration from it',
                     'USER_REVIEW': 'show the new hotspots: the user accepts (record with accepted_by_user) or the '
                                    'next iteration fixes them',
                     'UNVERIFIED': 'the missing gate (LVS / timing) first; the user decides'}[verdict]}


# ── record ─────────────────────────────────────────────────────────────────
@srv.tool('record', 'Record one rule\'s outcome of DRC ECO<n> (compare JSON as evidence) in the verified-fix store.',
          dict({'work': {'type': 'string'}, 'n': {'type': 'integer'}, 'rule': {'type': 'string'},
                'layer': {'type': 'string'}, 'fix': {'type': 'string', 'description': 'one line: what changed'},
                'accepted_by_user': {'type': 'string', 'description': 'only for USER_REVIEW: the person\'s reason'}},
               **CONFIRM_SCHEMA), required=['work', 'n', 'rule', 'fix'])
def record(a):
    import fixdb
    work = contained(a['work'])
    n = int(a['n'])
    ev = os.path.join(work, f'compare_drc{n}.json')
    if not os.path.isfile(ev):
        raise ToolError('verify first (no gate evidence)')
    pv = json.load(open(os.path.join(work, 'drc_before.json')))['source']['run']
    sig = ['kind=drc', f"rule={a['rule']}"] + ([f"layer={a['layer']}"] if a.get('layer') else [])
    ns = argparse.Namespace(run_dir=pv, skill='drc-fix', sig=sig, fix=a['fix'], evidence=ev, check=None,
                            accepted_by_user=a.get('accepted_by_user'))
    pvw = confirm_or_preview(a, {'store': 'learned/<tech>/fixes.jsonl', 'signature': sig, 'fix': a['fix'],
                                 'evidence': short(ev)})
    if pvw:
        return pvw
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            fixdb.cmd_record(ns)
    except SystemExit as ex:
        raise ToolError(str(ex))
    return {'recorded': buf.getvalue().strip()}


if __name__ == '__main__':
    srv.serve()
