#!/usr/bin/env python3
"""cbflow-rtl2gds — MCP server of the rtl2gds skill (stdio).

Coarse tools over scripts/r2g.py (plan / run / board), the preflight checks
(tag_audit, library-manager check, port_compat, mmmc-manager validate, release
disks) and log_triage; results stay small, the big parts behind a handle
(`detail`). Only `launch` starts anything, and only with confirm + reason.

  plan       write the plan (plan.json + per-step user configs; no run) -> levels,
             steps, library tag per level, NOTE / PROBLEM
  preflight  tag / dependency audit, library check (+ port compat), MMMC
             validate, release disks -> one verdict per check
  launch     (confirm) r2g.py run in the background (fresh or --resume);
             refused while the plan has PROBLEMs or a runner is alive
  board      the grid blocks x steps, counts, failed steps, new key events since
             a cursor; wait=<s> blocks until the next key event (replaces Monitor)
  triage     per failed step: the step message, first error of the step log and
             of the run's failing node, the playbook entry (skill to call)
  report     per block: releases, signoff verdicts, STA per scenario / path group,
             checklist, locks, library tags, waivers; tag audit of the plan blocks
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
                os.path.join(ROOT, '.claude', 'skills', 'checklist', 'scripts'),
                os.path.join(ROOT, '.claude', 'skills', 'timing-eco', 'scripts')]

from skill_mcp import SkillServer, ToolError, contained, short, confirm_or_preview, CONFIRM_SCHEMA  # noqa: E402
import r2g  # noqa: E402
import log_triage  # noqa: E402

srv = SkillServer('cbflow-rtl2gds')
CB = os.path.join(ROOT, 'bin', 'cbflow')
R2G = os.path.join(SK, 'scripts', 'r2g.py')
KEY_EV = re.compile(r'DONE|FAILED|blocked|finished|Traceback')
PLAYBOOK = [   # (flow / kind, message regex, first look, skill / action) — reference.md failure playbook
    ('flow', r'workspace create failed', 'step log: mandatory inputs, missing release tag, lib tag',
     'fix the input tag / release the upstream; library-manager if a block view is missing'),
    ('SYNTH', r'', 'yosys log: syntax, missing module', 'spec2rtl / RTL owner; child module missing -> library tag'),
    ('FP', r'', 'floorplan reports', 'floorplan skill (die size, macro placement, probe)'),
    ('PNR', r'not released', 'release node log (exit order gate)', 'release the earlier exit first, or check project(phase_exits)'),
    ('PNR', r'', 'work/PNR/route*/ logs, congestion', 'floorplan skill (utilization) or density in the config'),
    ('STA', r'verdict', 'release metrics.rpt, reports/sta/<scenario>/setup.rpt', 'timing-eco skill; mmmc-manager for corner choice'),
    ('PV', r'', 'DRC / LVS report in the PV release (TIMEOUT: lsf / runtime,timeout)', 'drc-fix skill'),
    ('LEC', r'', 'LEC report', 'check LEC golden = the SYNTH tag the PNR used'),
    ('checklist', r'', 'checklist status JSON', 'checklist skill (triage, fixes, gate waiver within policy)'),
    ('lock', r'', 'the exit is locked by someone else', 'ask the locker / chip lead'),
    ('libtag', r'', 'library-manager log (port mismatch, missing view)', 'library-manager skill (port_compat.py)'),
    ('clone', r'', 'release clone log', 'check the BTO release / exit order'),
]


# ── helpers ────────────────────────────────────────────────────────────────
def _quiet(fn, *a, **k):
    """Call a CLI-style function; prints are captured, sys.exit / errors become a ToolError."""
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rv = fn(*a, **k)
    except SystemExit as e:
        raise ToolError(str(e.code) if e.code not in (None, 0) else buf.getvalue().strip() or 'failed')
    except r2g.R2GError as e:
        raise ToolError(str(e))
    return rv, buf.getvalue()


def _plan_dir(p):
    d = contained(p)
    if not os.path.isfile(os.path.join(d, 'plan.json')):
        raise ToolError(f'{short(d)}: no plan.json (plan first)')
    return d


def _side(d):
    p = os.path.join(d, 'mcp.json')
    return json.load(open(p)) if os.path.isfile(p) else {}


def _save_side(d, s):
    json.dump(s, open(os.path.join(d, 'mcp.json'), 'w'), indent=1)


def _alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


def _runner(d):
    ls = _side(d).get('launches') or []
    if not ls:
        return 'never launched by the MCP (CLI runs are not tracked)', None
    last = ls[-1]
    return ('running' if _alive(last['pid']) else 'exited'), last


def _sh(cmd, timeout=900):
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    return r.returncode, re.sub(r'\x1b\[[0-9;]*m', '', r.stdout + r.stderr)


ASCII = {'✓': 'done', '⟳': 'running', '✗': 'failed', '⊘': 'blocked', '·': '.', '–': '-', '—': '-', '…': '...',
         '→': '->', '←': '<-', '†': '+'}


def _clean(t):
    """drop box-rule lines and map the common symbols to ASCII (the JSON escapes each non-ASCII char)"""
    t = '\n'.join(l for l in str(t).splitlines() if not re.fullmatch(r'[\s\[\]A-Z]*[═─=━-]{8,}\s*', l))
    for k, v in ASCII.items():
        t = t.replace(k, v)
    return t


def _key(lines, rx=r'FAIL|ERROR|MISSING|PROBLEM|STALE', n=8):
    out = [re.sub(r'^\[\w+\]\s*', '', l).strip() for l in lines if re.search(rx, l)]
    return [l[:200] for l in out if l][:n]


def _group_notes(notes):
    """'b F: user config derived from X - review <path>' -> one line per source block"""
    by, rest = {}, []
    for n in notes:
        m = re.match(r'(\S+) (\w+): user config derived (from \S+)', n)
        if m:
            by.setdefault(m.group(3), []).append(f'{m.group(1)} {m.group(2)}')
        else:
            rest.append(n)
    return [f'user configs derived {k} (review): {", ".join(v)}' for k, v in by.items()] + rest


# ── plan ───────────────────────────────────────────────────────────────────
@srv.tool('plan', 'Write the rtl2gds plan (plan.json + per-step user configs; launches nothing): levels, library '
          'tag per level, steps per block, NOTE / PROBLEM. PROBLEMs block launch.',
          {'project': {'type': 'string'}, 'phase': {'type': 'string'},
           'exit': {'type': 'string', 'description': 'release tag to reach: PRO_EXIT, BTO, MTO ...'},
           'blocks': {'type': 'array', 'items': {'type': 'string'}}, 'top': {'type': 'string'},
           'run_name': {'type': 'string'}, 'signoff': {'type': 'string', 'description': '"STA PV LEC" (default) or a subset'},
           'lib_tag': {'type': 'string'}, 'base_tag': {'type': 'string'},
           'lock': {'type': 'boolean', 'description': 'lock child exits (default true)'},
           'publish': {'type': 'boolean'}, 'allow_signoff_fail': {'type': 'boolean', 'description': 'exploration only'},
           'release_path': {'type': 'string', 'description': 'sandbox release dir'}, 'out': {'type': 'string'}},
          required=['project', 'phase', 'exit'])
def plan(a):
    if a.get('out'):
        contained(a['out'], must_exist=False)
    if a.get('release_path'):
        contained(a['release_path'], must_exist=False)
    ns = argparse.Namespace(project=a['project'], phase=a['phase'], exit=a['exit'], blocks=a.get('blocks'),
                            top=a.get('top'), run_name=a.get('run_name'), signoff=a.get('signoff'),
                            lib_tag=a.get('lib_tag'), base_tag=a.get('base_tag'), no_lock=a.get('lock') is False,
                            publish=bool(a.get('publish')), allow_signoff_fail=bool(a.get('allow_signoff_fail')),
                            release_path=a.get('release_path'), out=a.get('out'))
    r, _ = _quiet(r2g.make_plan, ns)
    p = r['plan']
    d = p['dir']
    _save_side(d, dict(_side(d), problems=r['problems'], notes=r['notes'], planned=time.strftime('%Y-%m-%dT%H:%M:%S')))
    per_block = {}
    for sid, st in p['steps'].items():
        per_block[st['block']] = (per_block.get(st['block'], '') + ' ' + sid.split(':')[1]).strip()
    ucs = [{'step': sid, 'uc': short(st['uc']), 'run_dir': short(st['run_dir']),
            'exists': os.path.isdir(st['run_dir'])} for sid, st in p['steps'].items() if st.get('uc')]
    h, secs = srv.store({'ucs': ucs, 'steps': [{'step': s, **{k: v for k, v in st.items() if k != 'uc'}}
                                               for s, st in p['steps'].items()]}, ['ucs', 'steps'])
    return {'plan_dir': short(d), 'id': p['id'], 'target': f"{p['project']} {p['phase']} -> {p['exit']}",
            'pnr_releases': p['pnr_exit'], 'synth_tag': p['synth_tag'], 'signoff': p['signoff'],
            'levels': r['levels'], 'steps_per_block': per_block, 'n_steps': len(p['steps']),
            'base_tag': p['base_tag'], 'lock': p['lock'], 'publish': p['publish'], 'strict': p['strict'],
            'sandbox': p['release'] if p['release_override'] else None,
            'existing_run_dirs': sum(1 for u in ucs if u['exists']),
            'notes': _group_notes(r['notes']), 'problems': r['problems'],
            'handle': h, 'sections': secs,
            'next': ('resolve the PROBLEMs (ask the user) and plan again' if r['problems']
                     else 'preflight(plan_dir), then show plan + preflight and launch only on the user\'s yes')}


# ── preflight ──────────────────────────────────────────────────────────────
def _tag_audit(p, rebuilt):
    import tag_audit as TA
    from collections import defaultdict
    cfg, _ = _quiet(TA.project_values, p['project'])
    cfg['project'] = p['project']
    every, _ = _quiet(TA.all_releases, cfg)
    aud = {k: v for k, v in every.items() if v.phase == p['phase'] and v.block in p['blocks']}
    if not aud:
        return {'verdict': 'PASS', 'summary': 'no releases of the plan blocks yet'}, {}
    bf = defaultdict(set)
    newest, _ = _quiet(TA.audit, cfg, every, aud, bf)
    (steps, edits), _ = _quiet(TA.plan, cfg, aud, newest, bf)
    finds = []
    for r in aud.values():
        rb = any(r.id.endswith(x) for x in rebuilt)
        finds += [{'sev': s, 'release': r.id, 'code': c, 'msg': m[:160], 'rebuilt_by_plan': rb}
                  for s, c, m in r.findings if s != 'INFO']
    for (ph, b), fs in bf.items():
        finds += [{'sev': s, 'release': f'{ph}/{b}', 'code': c, 'msg': m[:160], 'rebuilt_by_plan': False}
                  for s, c, m in fs if s != 'INFO']
    finds.sort(key=lambda f: (f['rebuilt_by_plan'], f['sev'] != 'ERROR', f['release']))
    open_ = [f for f in finds if not f['rebuilt_by_plan'] and f['sev'] == 'ERROR']
    return ({'verdict': 'FAIL' if open_ else 'PASS',
             'counts': {s: sum(1 for f in finds if f['sev'] == s) for s in ('ERROR', 'WARN')},
             'errors_not_rebuilt_by_plan': len(open_),
             'top': _grouped(finds)[:8],
             'rebuild_plan': [s['cmd'][:220] for s in steps[:5]]},
            {'tag_audit_findings': finds, 'tag_audit_plan': steps})


def _grouped(finds):
    """findings with the same severity / code / message -> one line naming every release"""
    g = {}
    for f in finds:
        k = (f['rebuilt_by_plan'], f['sev'], f['code'], f['msg'])
        g.setdefault(k, []).append(f['release'].split('/', 2)[-1])
    return [f"{sev} {code} x{len(rs)} [{', '.join(rs[:6])}]: {msg}" + (' (rebuilt by the plan)' if rb else '')
            for (rb, sev, code, msg), rs in g.items()]


@srv.tool('preflight', 'Read-only checks before launch: tag / dependency audit of the plan blocks, library check of '
          'the bottom tag (+ port compat for parents), MMMC validate, release disks. One verdict per check.',
          {'plan_dir': {'type': 'string'}}, required=['plan_dir'])
def preflight(a):
    d = _plan_dir(a['plan_dir'])
    p = json.load(open(os.path.join(d, 'plan.json')))
    c, _ = _quiet(r2g.project_cfg, p['project'])
    tech, tag = c['tech'], p['lib_tag_start']
    rebuilt = {f"/{st['flow']}/{st['release']}" for st in p['steps'].values() if st['kind'] == 'flow'}
    checks, full = {}, {}
    try:
        checks['tag_audit'], extra = _tag_audit(p, rebuilt)
        full.update(extra)
    except ToolError as e:
        checks['tag_audit'] = {'verdict': 'ERROR', 'summary': str(e)[:300]}
    rc, out = _sh([CB, 'flow', 'library-manager', 'check', '--tech', tech, '--lib_tag', tag])
    m = re.search(r'Overall:\s*(\S+)', out)
    mv = re.search(r'Missing views:\s*(\d+)', out)
    checks['library'] = {'verdict': 'PASS' if m and m.group(1).startswith('PASS') else 'FAIL', 'tag': tag,
                         'missing_views': int(mv.group(1)) if mv else None,
                         'issues': _key([l for l in out.splitlines() if '= present' not in l], r'MISSING|FAIL|ERROR')}
    full['library_check'] = out.splitlines()
    kind, _b = r2g.tag_kind(dict(c, project=p['project']), tag)
    parents = [b for b in p['blocks'] if p['blocks'][b] > 1]
    lc = os.path.join(c['libroot'], tech, 'projects', p['project'], tag, 'lib_config.tcl')
    if kind == 'project' and os.path.isfile(os.path.join(os.path.dirname(lc), 'blocks_config.tcl')):
        rc, out = _sh(['python3', os.path.join(ROOT, '.claude', 'skills', 'library-manager', 'scripts', 'port_compat.py'),
                       '--lib-config', lc, '--project', p['project']])
        checks['port_compat'] = {'verdict': 'PASS' if rc == 0 else 'FAIL',
                                 'issues': _key(out.splitlines(), r'MISMATCH|FAIL|ERROR|missing')}
        full['port_compat'] = out.splitlines()
    else:
        checks['port_compat'] = {'verdict': 'N/A', 'why': f'{tag} carries no hard blocks' +
                                 (f' (parents {parents} get theirs from the plan\'s new tags)' if parents else '')}
    rc, out = _sh([CB, 'flow', 'mmmc-manager', 'validate', '--tech', tech, '--project', p['project'], '--lib-tag', tag])
    checks['mmmc'] = {'verdict': 'PASS' if re.search(r'^\s*PASSED', out, re.M) and rc == 0 else 'FAIL',
                      'issues': _key(out.splitlines(), r'^\s*FAIL|ERROR')}
    full['mmmc_validate'] = out.splitlines()
    rc, out = _sh([CB, 'flow', 'release', 'disks', '--project', p['project']], timeout=300)
    disks = [l.split() for l in out.splitlines() if l.startswith('/')]
    checks['disks'] = {'verdict': 'PASS' if rc == 0 else 'FAIL',
                       'disks': [{'disk': x[0], 'free_gb': x[2], 'used': x[3]} for x in disks if len(x) > 3],
                       'note': f'each of {len(p["blocks"])} block(s) needs space for about 4 releases'}
    s = _side(d)
    s['preflight'] = {'at': time.strftime('%Y-%m-%dT%H:%M:%S'), 'verdicts': {k: v['verdict'] for k, v in checks.items()}}
    _save_side(d, s)
    h, secs = srv.store(full, list(full))
    bad = [k for k, v in checks.items() if v['verdict'] in ('FAIL', 'ERROR')]
    return {'verdict': 'FAIL' if bad else 'PASS', 'failing': bad, 'checks': checks,
            'plan_problems': s.get('problems', []), 'handle': h, 'sections': secs,
            'next': 'fix or report the failing checks; show plan + preflight to the user; launch on their yes'}


# ── launch ─────────────────────────────────────────────────────────────────
@srv.tool('launch', 'Start the plan in the background (r2g.py run; fresh or resume = rerun failed / blocked steps, '
          'finished stages kept). Without confirm: the preview (steps, retraces, locks, library tags, command).',
          dict({'plan_dir': {'type': 'string'}, 'max_parallel': {'type': 'integer', 'description': 'default 3'},
                'resume': {'type': 'boolean'}}, **CONFIRM_SCHEMA), required=['plan_dir'])
def launch(a):
    d = _plan_dir(a['plan_dir'])
    p = json.load(open(os.path.join(d, 'plan.json')))
    s = _side(d)
    if s.get('problems'):
        raise ToolError('the plan has PROBLEMs - resolve them and plan again: ' + '; '.join(s['problems'])[:800])
    st, last = _runner(d)
    if st == 'running':
        raise ToolError(f'a runner is already running this plan (pid {last["pid"]}) - board(plan_dir) to watch it')
    resume = bool(a.get('resume'))
    sp = os.path.join(d, 'state.json')
    state = json.load(open(sp)) if os.path.isfile(sp) else {}
    todo = [sid for sid in p['steps'] if not (resume and state.get(sid, {}).get('status') == 'done')]
    retrace = [short(p['steps'][x]['run_dir']) for x in todo if p['steps'][x]['kind'] == 'flow'
               and os.path.isdir(p['steps'][x]['run_dir'])]
    n = int(a.get('max_parallel') or 3)
    cmd = ['python3', R2G, 'run', '--plan', d, '--max-parallel', str(n)] + (['--resume'] if resume else [])
    warn = []
    if state and not resume:
        warn.append('fresh launch of a plan that already ran: every step reruns (existing runs retraced from their '
                    'first node) - resume=true keeps the done steps')
    if 'preflight' not in s:
        warn.append('preflight not run for this plan')
    elif any(v in ('FAIL', 'ERROR') for v in s['preflight']['verdicts'].values()):
        warn.append(f"preflight FAIL: {s['preflight']['verdicts']}")
    locks = [f"{x['block']} {p['pnr_exit']}" for x in p['steps'].values() if x['kind'] == 'lock']
    tags = sorted({x['tag'] for x in p['steps'].values() if x['kind'] == 'libtag'})
    pv = confirm_or_preview(a, {
        'plan': f"{p['id']}: {p['project']} {p['phase']} -> {p['exit']} (PNR releases {p['pnr_exit']})",
        'steps_to_run': len(todo), 'steps_kept_done': len(p['steps']) - len(todo),
        'new_runs': sum(1 for x in todo if p['steps'][x]['kind'] == 'flow') - len(retrace),
        'retraced_runs': retrace[:12], 'releases': sorted({f"{x['flow']}/{x['release']}" for x in p['steps'].values()
                                                           if x['kind'] == 'flow'}),
        'locks': locks, 'new_library_tags': tags, 'publish': p['publish'], 'strict_gating': p['strict'],
        'sandbox': p['release'] if p['release_override'] else None, 'max_parallel': n,
        'command': ' '.join(cmd), 'warnings': warn})
    if pv:
        return pv
    log = os.path.join(d, 'logs', 'runner.log')
    os.makedirs(os.path.dirname(log), exist_ok=True)
    proc = subprocess.Popen(cmd, cwd=ROOT, stdout=open(log, 'a'), stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, start_new_session=True)
    ev = os.path.join(d, 'events.txt')
    s.setdefault('launches', []).append({'pid': proc.pid, 'at': time.strftime('%Y-%m-%dT%H:%M:%S'), 'resume': resume,
                                         'max_parallel': n, 'reason': a['reason'], 'log': log,
                                         'event_cursor': len(open(ev).read().splitlines()) if os.path.isfile(ev) else 0})
    _save_side(d, s)
    return {'status': 'started', 'pid': proc.pid, 'runner_log': short(log), 'steps': len(todo),
            'cursor': s['launches'][-1]['event_cursor'],
            'next': 'board(plan_dir, since=cursor, wait=300) to follow; relay each finished level briefly'}


# ── board ──────────────────────────────────────────────────────────────────
@srv.tool('board', 'Progress grid (blocks x steps: ✓ ⟳ ✗ ⊘ ·), counts, failed steps and the key events since a '
          'cursor; wait=<seconds> blocks until the next key event or the runner ends.',
          {'plan_dir': {'type': 'string'}, 'since': {'type': 'integer', 'description': 'event cursor (line) from the last call'},
           'wait': {'type': 'integer', 'description': 'seconds to wait for a new key event (max 600, default 0)'},
           'all_events': {'type': 'boolean', 'description': 'every event, not only DONE / FAILED / blocked / finished'}},
          required=['plan_dir'])
def board(a):
    d = _plan_dir(a['plan_dir'])
    ev = os.path.join(d, 'events.txt')
    since = a.get('since')
    deadline = time.time() + min(int(a.get('wait') or 0), 600)

    def events():
        return open(ev).read().splitlines() if os.path.isfile(ev) else []
    while True:
        lines = events()
        start = since if since is not None else max(0, len(lines) - 6)
        new = [l for l in lines[start:] if a.get('all_events') or KEY_EV.search(l)]
        st, last = _runner(d)
        if new or time.time() >= deadline or st != 'running':
            break
        time.sleep(5)
    b = r2g.board_data(d)
    p = b['plan']
    grid = {f"{r['block']} L{r['level']}": _clean(' | '.join(f"{c} {r['cells'][c]}" for c in b['cols'] if r['cells'][c]))
            for r in b['rows']}
    running = [sid for sid, s in b['state'].items() if s.get('status') == 'running']
    out = {'plan': f"{p['id']} {p['project']} {p['phase']} -> {p['exit']} (PNR {p['pnr_exit']})", 'time': b['time'],
           'runner': st, 'grid': grid, 'counts': {k: v for k, v in b['counts'].items() if v}, 'total': b['total'],
           'failed': [_clean(f'{sid}: {m[:240]}') for sid, m in b['failed']],
           'events': [_clean(l[:240]) for l in new[-15:]], 'cursor': len(lines)}
    if st == 'exited' and running:
        out['stale'] = f'runner exited while {running} are marked running - launch(resume=true) after a look'
    if st == 'running' and not new:
        out['note'] = 'no new key event'
    return out


# ── triage ─────────────────────────────────────────────────────────────────
def _tri(path, n=30):
    lines, has = log_triage.triage(path, 4, 8, n, False)
    return lines, has


@srv.tool('triage', 'Failed (or given) steps: step message, first error of the step log and of the run\'s failing '
          'node (log_triage), signoff verdict lines, and the playbook entry naming the skill to call.',
          {'plan_dir': {'type': 'string'}, 'step': {'type': 'string', 'description': 'e.g. gcd:PV (default: every failed step)'}},
          required=['plan_dir'])
def triage(a):
    d = _plan_dir(a['plan_dir'])
    p = json.load(open(os.path.join(d, 'plan.json')))
    sp = os.path.join(d, 'state.json')
    state = json.load(open(sp)) if os.path.isfile(sp) else {}
    sids = [a['step']] if a.get('step') else [s for s, v in state.items() if v.get('status') == 'failed']
    if not sids:
        return {'failed': 0, 'note': 'no failed step'}
    res, full = [], {}
    for sid in sids[:6]:
        st = p['steps'].get(sid)
        if not st:
            raise ToolError(f'no step {sid}; steps: {list(p["steps"])[:30]}')
        msg = state.get(sid, {}).get('msg', '')
        item = {'step': sid, 'status': state.get(sid, {}).get('status', 'pending'), 'msg': _clean(msg[:300])}
        slog = os.path.join(d, 'logs', sid.replace(':', '_') + '.log')
        if os.path.isfile(slog):
            lines, has = _tri(slog)
            if has:
                item['step_log'] = _clean('\n'.join(lines[1:]))[-1800:]
            full[sid + ' step_log'] = lines
            txt = open(slog, errors='replace').read()
            node = (re.findall(r'FAILED: (\S+)', txt) or [None])[-1]
            rd = st.get('run_dir')
            if node and rd and os.path.isdir(rd):
                nd = re.sub(r'_(run|setup)$', '', node)
                logs = log_triage.run_logs(rd, nd) or log_triage.run_logs(rd, None)
                hit = None
                for lg in logs:
                    ll, has = _tri(lg)
                    if has:
                        hit = ll
                        break
                item['failing_node'] = nd
                item['node_error'] = _clean('\n'.join(hit))[-1800:] if hit else (
                    f'no error line in the {len(logs)} log(s) of {nd} - killed / timed out (see step_log exit code)')
        if st['kind'] == 'flow' and st['flow'] in r2g.SIGNOFF:
            m = os.path.join(p['release'], p['phase'], st['block'], st['flow'], st['release'], 'metrics.rpt')
            if os.path.isfile(m):
                item['metrics'] = _key(open(m, errors='replace').read().splitlines(), r'Status|FAIL|WNS|TNS|violation', 8)
        kind = st['flow'] if st['kind'] == 'flow' else st['kind']
        for k, rx, look, act in PLAYBOOK:
            if (k == kind or (k == 'flow' and st['kind'] == 'flow')) and re.search(rx, msg):
                item['first_look'], item['action'] = look, act
                break
        res.append(item)
    h, secs = srv.store({'logs': full}, ['logs'])
    return {'steps': res, 'more_failed': max(0, len(sids) - 6), 'handle': h, 'sections': secs,
            'after_fix': 'launch(plan_dir, resume=true, confirm...) - done steps are kept',
            'waiver': 'a known issue the user accepts: give them `bin/cbflow flow release waive ...` (reason, expiry, '
                      'approver; BTO/MTO deferred to a parent) - never waive yourself'}


# ── report ─────────────────────────────────────────────────────────────────
def _sta(rel):
    try:
        import timing_summary as TS
        doc = TS.summarize(rel, paths=0)
    except (Exception, SystemExit) as e:   # advisory
        return {'error': str(e)[:200]}
    r3 = lambda v: round(v, 3) if isinstance(v, float) else v  # noqa: E731
    worst = {}
    for chk in ('setup', 'hold'):
        rows = [s for s in doc['scenarios'] if s.get(f'wns_{chk}') is not None]
        if rows:
            w = min(rows, key=lambda s: s[f'wns_{chk}'])
            worst[chk] = [r3(w[f'wns_{chk}']), r3(w.get(f'nvp_{chk}')), w['name']]
    groups = {f'{c} {g}': ('N/A' if v.get('wns') is None else [r3(v['wns']), r3(v.get('nvp')), v.get('scenario')])
              for c, gs in (doc.get('groups') or {}).items() for g, v in gs.items()}
    return {'worst': worst, 'groups': groups or 'no path-group data in this release'}


@srv.tool('report', 'Finish report: per block releases, signoff verdicts, STA worst setup / hold and per path group, '
          'checklist, locks, library tags, active waivers; tag audit of the plan blocks; next-step commands.',
          {'plan_dir': {'type': 'string'}}, required=['plan_dir'])
def report(a):
    d = _plan_dir(a['plan_dir'])
    p = json.load(open(os.path.join(d, 'plan.json')))
    sp = os.path.join(d, 'state.json')
    state = json.load(open(sp)) if os.path.isfile(sp) else {}
    c, _ = _quiet(r2g.project_cfg, p['project'])
    blocks = {}
    for sid, st in p['steps'].items():
        b, k = sid.split(':')
        s = state.get(sid, {})
        e = blocks.setdefault(b, {'level': p['blocks'][b], 'steps': {}, 'releases': []})
        e['steps'][k] = s.get('status', 'pending') + (f" {s['verdict']}" if s.get('verdict') else '')
        if st['kind'] == 'flow':
            rel = os.path.join(p['release'], p['phase'], b, st['flow'], st['release'])
            rc = os.path.join(rel, 'RELEASE_COMPLETE')
            if os.path.isfile(rc) and s.get('status') == 'done':
                e['releases'].append(f"{st['flow']}/{st['release']}")
            if st['flow'] == 'STA' and os.path.isdir(rel):
                e['sta'] = _sta(rel)
    for b in blocks:
        lk = r2g.read_locks(dict(c, release=p['release']), p['phase'], b)
        if lk:
            blocks[b]['locks'] = [f"{k} by {v[2]}" for k, v in lk.items() if len(v) > 2]
    tags = {}
    for sid, st in p['steps'].items():
        if st['kind'] == 'libtag' and state.get(sid, {}).get('status') == 'done':
            tags.setdefault(st['tag'], []).append(st['block'])
    cmd = [CB, 'flow', 'release', 'waivers', '--project', p['project'], '--phase', p['phase'], '--active', '--json'] + \
        (['--release-path', p['release']] if p.get('release_override') else [])
    rc, out = _sh(cmd, timeout=300)
    try:
        wv = [w for w in json.loads(out.strip().splitlines()[-1]) if w.get('block') in p['blocks']] if rc == 0 else []
    except (ValueError, IndexError):
        wv = []
    rebuilt = {f"/{st['flow']}/{st['release']}" for st in p['steps'].values() if st['kind'] == 'flow'}
    try:
        ta, _ = _tag_audit(p, rebuilt)
        stale = [x for x in ta.get('top', []) if re.search(r'STALE|MISSING', x)]
        ta = {'verdict': 'PASS' if not stale else 'FAIL', 'stale_or_missing': stale, 'counts': ta.get('counts')}
    except ToolError as e:
        ta = {'verdict': 'ERROR', 'summary': str(e)[:200]}
    # publishing is offered only for blocks whose checklist step passed (strict gates held)
    ok_blocks = {sid.split(':')[0] for sid, s in state.items() if sid.endswith(':CKL') and s.get('status') == 'done'}
    runs = [st['run_dir'] for st in p['steps'].values() if st['kind'] == 'flow' and st['flow'] == 'PNR'
            and st['block'] in ok_blocks]
    nxt = [f'cd {r} && {CB} run release --from-run . --publish' for r in runs[:4]] if not p['publish'] else []
    if tags:
        last = sorted(tags)[-1]
        nxt.append(f"{CB} flow library-manager project-tag freeze --tech {c['tech']} --project {p['project']} --tag {last}")
    return {'plan': f"{p['id']} {p['project']} {p['phase']} -> {p['exit']} (PNR {p['pnr_exit']})",
            'done': sum(1 for s in state.values() if s.get('status') == 'done'), 'total': len(p['steps']),
            'blocks': blocks, 'library_tags': tags,
            'waivers': [f"{w['id']} {w['block']} {w['exit']} {w['check']} until {w['expires']}"
                        + (f" deferred to {w['defer_to']}" if w.get('defer_to') else '') for w in wv],
            'tag_audit': ta, 'offer': nxt + ['the next exit of the phase (plan again)']}


if __name__ == '__main__':
    srv.serve()
