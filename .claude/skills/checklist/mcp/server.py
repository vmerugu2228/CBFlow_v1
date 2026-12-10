#!/usr/bin/env python3
"""cbflow-checklist — MCP server of the checklist skill (stdio).

Coarse tools over the skill's scripts (ckl_common / checklist_triage /
missing_checks / learn / fixdb / tag_audit) and `cbflow flow checklist`;
results stay small, the big parts behind a handle (`detail`). Tools that
write (override snippets, learned entries, verified fixes) need confirm +
reason. Waivers, add-check and sign-off are never done here — the tools give
the exact command for the user.

  evaluate        status + ranked blockers (tiers 1-6) + learned / known fixes
  drill           the evidence of one check: report excerpt, node state, log error
  missing         checks the milestone lacks for what the run produces
  apply_override  (confirm) a per-node override snippet into the run's setup/
  learn           (confirm) one learned entry (md store)
  record_fix      (confirm) a verified fix with the status JSON as evidence
  tag_audit       cross-block tag / dependency audit + rebuild plan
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
sys.path[:0] = [os.path.join(ROOT, 'global', 'utils', 'mcp'), os.path.join(SK, 'scripts')]

from skill_mcp import SkillServer, ToolError, contained, short, confirm_or_preview, CONFIRM_SCHEMA  # noqa: E402
import ckl_common as C  # noqa: E402
import checklist_triage as CT  # noqa: E402
import missing_checks as MC  # noqa: E402
import log_triage  # noqa: E402

srv = SkillServer('cbflow-checklist')
CB = os.path.join(ROOT, 'bin', 'cbflow')
TIER = {1: 'mandatory FAIL', 2: 'missing mandatory file', 3: 'critical library FAIL', 4: 'mandatory not run',
        5: 'non-blocking FAIL', 6: 'no data'}
RUN_SCHEMA = {'run': {'type': 'string', 'description': 'run directory'},
              'milestone': {'type': 'string', 'description': 'e.g. PRO_EXIT, STA_SIGNOFF (default: auto-detected)'}}


def _quiet(fn, *a, **k):
    """Call a CLI-style function; its prints and sys.exit become the result / a ToolError."""
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rv = fn(*a, **k)
    except SystemExit as e:
        raise ToolError(str(e.code) if e.code not in (None, 0) else buf.getvalue().strip() or 'failed')
    return rv, buf.getvalue()


def _milestone(run, m):
    if m:
        return m
    fs = sorted(glob.glob(os.path.join(run, 'logs', 'checklist_status_*_*.json')), key=os.path.getmtime)
    if not fs:
        raise ToolError('no checklist status yet and no milestone given')
    return json.load(open(fs[-1]))['milestone']


def _known(ctx, check):
    try:
        import fixdb
        return [f"{'+' if e['outcome'] == 'accepted' else '-'} {e['date']} {e.get('block', '')}: {e['fix']}"
                for e in fixdb.lookup(ctx['tech'], ctx['block'], {'kind': 'checklist', 'check': check})[:2]]
    except (Exception, SystemExit):
        return []


def _item(i, ctx):
    rem = i.get('remediation') or {}
    out = {'tier': i['tier'], 'check': i['name'], 'status': i['status'],
           'value': i.get('value') or '', 'threshold': i.get('threshold') or '',
           'report': i.get('report') or '', 'cause': i.get('cause') or '',
           'node': f"{i.get('node') or '-'}: {i.get('node_state') or '-'}"}
    if i.get('severity'):
        out['severity'] = i['severity']
    if i.get('evidence'):
        out['evidence'] = i['evidence'][:2]
    if i.get('policy_threshold'):
        out['policy'] = i['policy_threshold']
    if rem:
        out['remedy'] = [rem.get('symptom', '')] + rem.get('suggestions', [])[:2]
    if i.get('waivable') and i['tier'] <= 5:
        out['waivable'] = i['waivable']
    if i.get('learned'):
        out['learned'] = [f"{e['date']} {e['kind']}: {e['text'][:120]}" for e in i['learned'][-2:]]
    k = _known(ctx, i['name'])
    if k:
        out['known_fixes'] = k
    return out


# ── evaluate ───────────────────────────────────────────────────────────────
@srv.tool('evaluate', 'Evaluate a run\'s exit checklist and rank what blocks it (tiers 1-5; no-data counted), '
          'with evidence, cause, remedy, waiver eligibility, learned entries and known fixes.',
          dict(RUN_SCHEMA, refresh={'type': 'boolean', 'description': 'rerun `checklist status` (default true)'}),
          required=['run'])
def evaluate(a):
    run = contained(a['run'])
    if a.get('refresh', True):
        cmd = [CB, 'flow', 'checklist', 'status', '--run-dir', run] + (['--milestone', a['milestone']] if a.get('milestone') else [])
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=1800)
        if 'checklist_status' not in r.stdout + r.stderr and r.returncode not in (0, 1):
            raise ToolError(f'checklist status failed: {(r.stderr or r.stdout)[-600:]}')
    M = _milestone(run, a.get('milestone'))
    try:
        t = CT.triage(run, M)
    except ValueError as e:
        raise ToolError(str(e))
    ctx, data, items = t['ctx'], t['data'], t['items']
    ranked = [_item(i, ctx) for i in items if i['tier'] <= 5]
    nodata = {}
    for i in items:
        if i['tier'] == 6:
            nodata.setdefault(i.get('category') or i['kind'], []).append(i['name'])
    h, secs = srv.store({'items': items, 'context': {k: v for k, v in ctx.items() if k != 'db'}}, ['items'])
    learned = C.learned_entries(ctx['tech'], ctx['block'])
    return {'milestone': M, 'run': short(run), 'verdict': data.get('verdict'),
            'completion_pct': round(data.get('completion_pct', 0), 1),
            'context': {k: ctx[k] for k in ('flow', 'phase', 'project', 'block', 'tech')},
            'counts': t['counts'], 'tiers': {TIER[n]: sum(1 for i in items if i['tier'] == n) for n in TIER},
            'blocking': [x for x in ranked if x['tier'] <= 4][:15],
            'non_blocking': [x['check'] for x in ranked if x['tier'] == 5][:20],
            'no_data': {k: len(v) for k, v in nodata.items()},
            'waivers_allowed': t['waivable'] + ('' if t['waivable'].startswith('no') else f" (max {t['max_days']} days)"),
            'learned_entries': len(learned),
            'stale_status': bool(t['newest_rpt']) and data.get('timestamp', '') < time.strftime(
                '%Y-%m-%d %H:%M:%S', time.localtime(t['newest_rpt'])),
            'handle': h, 'sections': secs,
            'next': 'drill(run, check) for evidence; fixes are proposals for the user; waivers are user commands'}


# ── drill ──────────────────────────────────────────────────────────────────
@srv.tool('drill', 'Evidence for one check: report excerpt around the measured value, the producing node\'s '
          'state and, when that node failed, its first log error.',
          dict(RUN_SCHEMA, check={'type': 'string'}, lines={'type': 'integer', 'description': 'report lines (default 30)'}),
          required=['run', 'check'])
def drill(a):
    run = contained(a['run'])
    M = _milestone(run, a.get('milestone'))
    t = CT.triage(run, M)
    it = next((i for i in t['items'] if i['name'] == a['check']), None)
    if not it:
        raise ToolError(f"{a['check']} not in {M}'s non-passing items")
    out = _item(it, t['ctx'])
    out['description'] = it.get('description', '')
    rp = os.path.join(t['ctx']['run_dir'], (it.get('report') or '').split(' (absent)')[0])
    if os.path.isfile(rp):
        lines = open(rp, errors='replace').read().splitlines()
        n = int(a.get('lines') or 30)
        hit = next((k for k, ln in enumerate(lines) if any(e.strip('> ').strip()[:40] in ln for e in it.get('evidence') or [] if e)), 0)
        lo = max(0, hit - n // 3)
        out['report_excerpt'] = {'file': short(rp), 'from_line': lo + 1, 'text': lines[lo:lo + n]}
    node = it.get('node')
    if node and 'FAIL' in (it.get('node_state') or ''):
        for lg in log_triage.run_logs(t['ctx']['run_dir'], node):
            ls, bad = log_triage.triage(lg, 4, 8, 30, False)
            if bad:
                out['node_error'] = ls
                break
    return out


# ── missing ────────────────────────────────────────────────────────────────
@srv.tool('missing', 'Checks the milestone is missing for what the run produces: lax checks, peer gaps, unchecked '
          'metrics, inapplicable library checks, unread reports.',
          dict(RUN_SCHEMA, max={'type': 'integer', 'description': 'unchecked metrics listed (default 15)'}),
          required=['run'])
def missing(a):
    run = contained(a['run'])
    M = _milestone(run, a.get('milestone'))
    r, _ = _quiet(MC.suggest, run, M, int(a.get('max') or 15))
    sug = [{'section': s['section'], 'name': s['name'], 'why': s['why'][:200],
            **({'command': s['command']} if s.get('command') else {}),
            **({'change': s['config_change'][:200]} if s.get('config_change') else {}),
            **({'previously_rejected': s['previously_rejected']} if s.get('previously_rejected') else {})}
           for s in r['sugg']]
    unread = {}
    for u in r['unread']:
        g = re.sub(r'_(I2O|I2R|R2O|R2R|CG|MEM_IN|MEM_OUT)(?=_)', '_<group>', u)
        g = re.sub(r'_[a-z]+_(ss|tt|ff|sf|fs)_[a-z0-9_]+(?=\.\w+$)', '_<scenario>', g)
        unread[g] = unread.get(g, 0) + 1
    h, secs = srv.store({'suggestions': r['sugg'], 'unread': r['unread']}, ['suggestions', 'unread'])
    return {'milestone': M, 'exit_node': r['node'], 'peers': r['peers'], 'suggestions': sug[:25],
            'more_suggestions': max(0, len(sug) - 25), 'unread_reports': unread, 'handle': h, 'sections': secs,
            'note': 'adding a check edits global/config/exit/ — give the user the add-check command'}


# ── apply_override ─────────────────────────────────────────────────────────
@srv.tool('apply_override', 'Append an approved fix snippet to the run\'s setup/override_config[.<node>].tcl '
          '(backup first). Runs nothing — the retrace command is returned for the user.',
          dict({'run': {'type': 'string'}, 'node': {'type': 'string', 'description': 'node / branch / stage (default: run-wide)'},
                'snippet': {'type': 'string', 'description': 'TCL `set` lines'},
                'retrace_from': {'type': 'string', 'description': 'node to retrace from (for the returned command)'}},
               **CONFIRM_SCHEMA), required=['run', 'snippet'])
def apply_override(a):
    run = contained(a['run'])
    snip = a['snippet'].strip()
    bad = [ln for ln in snip.splitlines() if ln.strip() and not ln.strip().startswith(('#', 'set '))]
    if bad:
        raise ToolError(f'only `set` lines and comments: {bad[:2]}')
    f = os.path.join(run, 'setup', 'override_config' + (f".{a['node']}" if a.get('node') else '') + '.tcl')
    cmd = f"cd {short(run)} && cbflow run retrace --from {a.get('retrace_from') or a.get('node') or '<node>'} && cbflow run all"
    pv = confirm_or_preview(a, {'file': short(f), 'append': snip, 'then (user)': cmd})
    if pv:
        return pv
    if os.path.isfile(f):
        shutil.copy2(f, f + time.strftime('.bak.%Y%m%d-%H%M%S'))
    with open(f, 'a') as fh:
        fh.write(f"\n# checklist MCP {time.strftime('%Y-%m-%d %H:%M')}: {a['reason']}\n{snip}\n")
    return {'written': short(f), 'next_for_user': cmd}


# ── learn / record_fix ─────────────────────────────────────────────────────
@srv.tool('learn', 'Add one learned entry (failure / cause / fix / fix-failed / waiver / missing-accepted / '
          'missing-rejected / threshold / note) to the block or tech store.',
          dict({'run': {'type': 'string'}, 'milestone': {'type': 'string'}, 'check': {'type': 'string'},
                'kind': {'type': 'string'}, 'text': {'type': 'string', 'description': 'one fact, < 400 chars'},
                'tech_wide': {'type': 'boolean'}}, **CONFIRM_SCHEMA),
          required=['run', 'milestone', 'check', 'kind', 'text'])
def learn(a):
    import learn as L
    run = contained(a['run'])
    ns = argparse.Namespace(run_dir=run, tech=None, block=None, milestone=a['milestone'], check=a['check'],
                            kind=a['kind'], text=a['text'], tech_wide=bool(a.get('tech_wide')), date=None,
                            phase=None, run=None)
    pv = confirm_or_preview(a, {'store': 'learned/<tech>/' + ('_tech.md' if ns.tech_wide else '<block>.md'),
                                'entry': f"{a['milestone']} | {a['check']} | {a['kind']} | {a['text']}"})
    if pv:
        return pv
    _, out = _quiet(L.cmd_add, ns)
    return {'result': out.strip()}


@srv.tool('record_fix', 'Record a fix verified by the checklist (latest status JSON as evidence) in the '
          'verified-fix store.',
          dict({'run': {'type': 'string'}, 'check': {'type': 'string'}, 'fix': {'type': 'string'},
                'milestone': {'type': 'string'}}, **CONFIRM_SCHEMA), required=['run', 'check', 'fix'])
def record_fix(a):
    import fixdb
    run = contained(a['run'])
    M = _milestone(run, a.get('milestone'))
    src, _ = C.latest_status(run, M)
    if not src or not os.path.isfile(str(src)):
        raise ToolError('no status JSON — evaluate first')
    ns = argparse.Namespace(run_dir=run, skill='checklist', sig=['kind=checklist', f"check={a['check']}"],
                            fix=a['fix'], evidence=src, check=a['check'], accepted_by_user=None)
    pv = confirm_or_preview(a, {'store': 'learned/<tech>/fixes.jsonl', 'signature': ns.sig, 'fix': a['fix'],
                                'evidence': short(src)})
    if pv:
        return pv
    _, out = _quiet(fixdb.cmd_record, ns)
    return {'result': out.strip()}


# ── tag_audit ──────────────────────────────────────────────────────────────
@srv.tool('tag_audit', 'Cross-block library-tag / dependency audit of a project\'s releases and the rebuild plan '
          '(ERROR / WARN findings only).',
          {'project': {'type': 'string'}, 'phase': {'type': 'string'},
           'blocks': {'type': 'array', 'items': {'type': 'string'}}}, required=['project'])
def tag_audit(a):
    import tag_audit as TA
    from collections import defaultdict
    cfg, _ = _quiet(TA.project_values, a['project'])
    cfg['project'] = a['project']
    every, _ = _quiet(TA.all_releases, cfg)
    aud = {k: v for k, v in every.items() if (not a.get('phase') or v.phase == a['phase'])
           and (not a.get('blocks') or v.block in a['blocks'])}
    if not aud:
        raise ToolError('no releases match')
    bf = defaultdict(set)
    newest, _ = _quiet(TA.audit, cfg, every, aud, bf)
    (steps, edits), _ = _quiet(TA.plan, cfg, aud, newest, bf)
    finds = []
    for r in aud.values():
        finds += [{'sev': s, 'release': r.id, 'code': c, 'msg': m[:200]} for s, c, m in r.findings if s != 'INFO']
    for (ph, b), fs in bf.items():
        finds += [{'sev': s, 'release': f'{ph}/{b}', 'code': c, 'msg': m[:200]} for s, c, m in fs if s != 'INFO']
    finds.sort(key=lambda f: (f['sev'] != 'ERROR', f['release']))
    h, secs = srv.store({'findings': finds, 'plan': steps, 'edits': edits}, ['findings', 'plan', 'edits'])
    return {'project': a['project'], 'releases': len(aud),
            'counts': {s: sum(1 for f in finds if f['sev'] == s) for s in ('ERROR', 'WARN')},
            'findings': finds[:20], 'plan': [{'release': s['release'], 'cmd': s['cmd']} for s in steps[:12]],
            'config_lines': edits[:10], 'handle': h, 'sections': secs,
            'note': 'reruns, candidate pins and config edits are the user\'s call'}


if __name__ == '__main__':
    srv.serve()
