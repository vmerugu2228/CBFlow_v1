"""SmartGrid v3 approval workflow.

kinds   agent_action | release | waiver | access | ownership | signoff | stage
status  pending -> approved | rejected | cancelled | expired ; auto-approved (agent, Auto mode)

Routing comes from policy.route; a decision needs policy.eligible. What an
approval does:
  access / ownership   applied to the store (audited)
  stage                a process-board stage (process.py) is approved; the request keeps
                       the evidence it saw, so newer evidence asks for re-approval
  release / waiver / signoff   recorded; the exact cbflow command is shown to the
                       requester — the web server never executes anything
  agent_action         the agent resumes with approval_id (skill_mcp checks it)
"""
import json
import re
import shlex

from . import policy, store

NAME_RE = re.compile(r'^[A-Za-z0-9_.-]{1,80}$')


def _q(s):
    return shlex.quote(str(s))


def waiver_policy():
    """waiver_policy array of global/config/exit/<ver>/waiver_config.tcl (read-only)."""
    import glob
    import os
    out = {}
    for p in sorted(glob.glob(os.path.join(store.cbflow_root(), 'global', 'config', 'exit', 'v*', 'waiver_config.tcl'))):
        with open(p, errors='replace') as fh:
            m = re.search(r'array\s+set\s+waiver_policy\s+\{(.*?)\n\}', fh.read(), re.S)
        if m:
            for ln in m.group(1).splitlines():
                parts = ln.split(None, 1)
                if len(parts) == 2:
                    out[parts[0]] = parts[1].strip().strip('"')
    return out


def command_for(req):
    """The cbflow command the requester runs after approval (release / waiver / signoff)."""
    pl, k = req['payload'], req['kind']
    if k == 'release':
        cmd = ['cbflow', 'run', 'release']
        if pl.get('run_dir'):
            cmd = ['cd', pl['run_dir'], '&&'] + cmd
        cmd += ['--tag', pl.get('exit', '')]
        if pl.get('to_phase'):
            cmd += ['--from-run', pl.get('run_dir') or '.', '--to-phase', pl['to_phase']]
        if pl.get('override'):
            cmd.append('--override')
        cmd.append('--publish' if pl.get('publish') else '--no-publish')
        return ' '.join(c if c == '&&' else _q(c) for c in cmd)
    if k == 'waiver':
        return ' '.join(_q(c) for c in ['cbflow', 'flow', 'checklist', 'waiver', '--action', 'add', '--milestone',
                                        pl.get('exit', ''), '--check', pl.get('check', ''), '--reason',
                                        pl.get('reason', '')])
    if k == 'signoff':
        return ' '.join(_q(c) for c in ['cbflow', 'flow', 'checklist', 'sign-off', '--milestone', pl.get('exit', ''),
                                        '--run-dir', pl.get('run_dir') or '.'])
    return ''


def validate_payload(kind, project, block, pl, ctx=None):
    """Normalized payload or ValueError. ctx: {'blocks': [...], 'phases': [...],
    'plan': fn(phase) -> [exits], 'users': fn(email)->user} (server supplies it)."""
    ctx = ctx or {}
    out = {}
    if block and ctx.get('blocks') is not None and block not in ctx['blocks']:
        raise ValueError(f'unknown block {block!r}')
    if kind in ('release', 'waiver', 'signoff'):
        if not block:
            raise ValueError('a block is required')
        ex = str(pl.get('exit') or '').strip()
        if not NAME_RE.match(ex):
            raise ValueError('an exit / milestone is required')
        out['exit'] = ex
        ph = str(pl.get('phase') or '').strip()
        if ph:
            if ctx.get('phases') is not None and ph not in ctx['phases']:
                raise ValueError(f'unknown phase {ph!r}')
            out['phase'] = ph
            plan = ctx['plan'](ph) if ctx.get('plan') else None
            if plan is not None and kind == 'release' and ex.split('_ECO')[0] not in plan:
                raise ValueError(f'{ex} is not an exit of phase {ph} ({", ".join(plan) or "none"})')
            if plan is not None and kind == 'release' and ctx.get('released'):
                done = ctx['released'](ph)
                base = ex.split('_ECO')[0]
                missing = [e for e in plan[:plan.index(base)] if e not in done] if base in plan else []
                if missing:
                    out['order_warning'] = (f'earlier exits of {ph} not released yet: {", ".join(missing)} — '
                                            'the release gate will refuse until they are')
        rd = str(pl.get('run_dir') or '').strip()
        if rd:
            if ctx.get('run_ok') and not ctx['run_ok'](rd):
                raise ValueError('run_dir is not a run of this block')
            out['run_dir'] = rd
        if kind == 'release':
            out['publish'] = bool(pl.get('publish'))
            out['override'] = bool(pl.get('override'))
            tp = str(pl.get('to_phase') or '').strip()
            if tp:
                if ctx.get('phases') is not None and tp not in ctx['phases']:
                    raise ValueError(f'unknown phase {tp!r}')
                out['to_phase'] = tp
        if kind == 'waiver':
            ck = str(pl.get('check') or '').strip()
            if not re.match(r'^[A-Za-z0-9_.-]{1,40}$', ck):
                raise ValueError('a check id is required (e.g. TMG-010)')
            out['check'] = ck
            out['reason'] = str(pl.get('reason') or '').strip()[:500]
            if not out['reason']:
                raise ValueError('a waiver needs a reason')
    elif kind == 'access':
        role = pl.get('role') or ''
        if role not in store.ROLES or role == 'super_admin':
            raise ValueError(f'role must be one of the {len(store.ROLES) - 1} assignable roles')
        out['role'] = role
        out['email'] = store.norm_email(pl.get('email') or '')
        d = pl.get('discipline') or ''
        if role == 'domain_lead' and d not in store.DISCIPLINES:
            raise ValueError('a Domain Lead needs a discipline')
        out['discipline'] = d if d in store.DISCIPLINES else ''
    elif kind == 'ownership':
        out['email'] = store.norm_email(pl.get('email') or '')
        k = pl.get('kind') or 'owner'
        if k not in ('owner', 'member', ''):
            raise ValueError('kind is owner | member | "" (remove)')
        out['kind'] = k
        if not block:
            raise ValueError('a block is required')
    elif kind == 'agent_action':
        out = {k: pl.get(k) for k in ('server', 'tool', 'class', 'preview', 'args') if k in pl}
    elif kind == 'stage':
        # the server evaluates the stage itself: the evidence snapshot never comes from the client
        if not block:
            raise ValueError('a block is required')
        bid, sid, ph = (str(pl.get(k) or '').strip() for k in ('board', 'stage', 'phase'))
        if not (NAME_RE.match(bid) and NAME_RE.match(sid) and NAME_RE.match(ph)):
            raise ValueError('board, stage and phase are required')
        if ctx.get('phases') is not None and ph not in ctx['phases']:
            raise ValueError(f'unknown phase {ph!r}')
        if not ctx.get('stage_eval'):
            raise ValueError('stage approvals are filed from the block page')
        st = ctx['stage_eval'](bid, sid, ph)
        if not st:
            raise ValueError(f'unknown stage {bid}/{sid}')
        if st['status'] not in ('done', 'reapprove'):
            raise ValueError(f'{st["label"]} is {st["status_label"]}: only a done stage (CBflow evidence passed) '
                             'can be approved')
        if st['pending']:
            raise ValueError(f'an approval of {st["label"]} is already pending ({st["pending"]})')
        ev = dict(st['evidence'] or {})
        out = {'board': bid, 'board_label': st.get('board_label', bid), 'stage': sid, 'stage_label': st['label'],
               'phase': ph, 'domain': st.get('domain', ''), 'evidence': ev,
               'reapproval': st['status'] == 'reapprove'}
    else:
        raise ValueError(f'unknown request kind {kind!r}')
    out['note'] = str(pl.get('note') or '').strip()[:1000]
    return out


def create(con, sc, kind, project, block='', discipline='', title='', payload=None, ctx=None, ip='',
           tapeout=None):
    if kind not in store.REQUEST_KINDS or kind == 'agent_action':
        raise ValueError('agent actions are filed by the agents themselves')
    if not policy.can(sc, f'request:{kind}', project, block or None, discipline or None):
        raise PermissionError(f'you may not request {kind} here')
    if discipline and discipline not in store.DISCIPLINES:
        raise ValueError(f'unknown discipline {discipline!r}')
    if kind == 'stage':                       # the board's domain decides who may ask, before any evaluation
        from . import process
        info = process.board_info(str((payload or {}).get('board') or ''))
        if not info or info['kind'] != 'process':
            raise ValueError('unknown discipline board')
        if not policy.can(sc, 'request:stage', project, block or None, info['domain']):
            raise PermissionError(f'you may not request approvals in {info["label"]}')
    pl = validate_payload(kind, project, block, payload or {}, ctx)
    steps = policy.route(kind, pl, tapeout or store.tapeout_exits(), waiver_policy())
    if kind == 'signoff' and not discipline:
        raise ValueError('a sign-off names the discipline whose Domain Lead signs step 1')
    if kind == 'release' and not discipline:
        discipline = 'PD'
    if kind == 'stage':
        discipline = pl.get('domain') or discipline            # routed to the board's Domain Lead
    u = sc['user']
    title = title.strip()[:200] if title else {
        'release': f'Release {pl.get("exit")} of {block}', 'waiver': f'Waive {pl.get("check")} at {pl.get("exit")} '
        f'for {block}', 'signoff': f'Sign off {pl.get("exit")} of {block}',
        'access': f'Give {pl.get("email")} {store.ROLE_LABEL.get(pl.get("role"), "")}',
        'ownership': f'{pl.get("kind") or "Remove"} {pl.get("email")} on {block}',
        'stage': f'{"Re-approve" if pl.get("reapproval") else "Approve"} {pl.get("stage_label")} '
                 f'({pl.get("board_label")}) of {block} · {pl.get("phase")}'}[kind]
    rid = store.insert_request(con, kind, project, title, steps, pl, block, discipline, u['id'],
                               u['email'], 'pending')
    store.audit(con, u['email'], f'request_{kind}', rid, {'project': project, 'block': block}, ip)
    return rid


def _apply(con, req, by_uid):
    pl = req['payload']
    if req['kind'] == 'access':
        u = store.user(con, email=pl['email'])
        if not u:
            return f'no account for {pl["email"]} yet — invite them from Team (the approval is recorded)'
        store.add_membership(con, u['id'], req['project'], pl['role'], pl.get('discipline', ''), by_uid)
        return f'{pl["email"]} is now {store.ROLE_LABEL[pl["role"]]} on {req["project"]}'
    if req['kind'] == 'ownership':
        u = store.user(con, email=pl['email'])
        if not u:
            return f'no account for {pl["email"]}'
        store.set_block(con, req['project'], req['block'], u['id'], pl.get('kind', 'owner'), by_uid)
        return f'{pl["email"]}: {pl.get("kind") or "removed"} on {req["block"]}'
    return ''


def decide(con, sc, rid, decision, reason, ip=''):
    req = store.request(con, rid)
    if not req or not can_see(sc, req):
        raise LookupError('no such request')
    if decision not in ('approve', 'reject'):
        raise ValueError('decision is approve | reject')
    reason = (reason or '').strip()
    if decision == 'reject' and not reason:
        raise ValueError('a rejection needs a reason')
    ok, role = policy.eligible(sc, req)
    if not ok:
        raise PermissionError('you are not an eligible approver for this step')
    prior = {r['user_id'] for r in con.execute(
        "SELECT user_id FROM request_events WHERE request_id=? AND event='approved_step'", (rid,))}
    if sc['uid'] in prior:
        raise PermissionError('you already approved an earlier step of this request')
    u, t = sc['user'], store.now()
    if decision == 'reject':
        con.execute("UPDATE requests SET status='rejected', decided_by=?, decided_label=?, decided_role=?, "
                    'decided_at=?, updated=? WHERE id=?', (u['id'], u['email'], role, t, t, rid))
        store.add_event(con, rid, 'rejected', reason, u['id'], u['email'], role, req['step'])
        store.audit(con, u['email'], 'request_rejected', rid, {'reason': reason}, ip)
        return store.request(con, rid)
    store.add_event(con, rid, 'approved_step', reason, u['id'], u['email'], role, req['step'])
    if req['step'] + 1 < len(req['steps']):
        con.execute('UPDATE requests SET step=step+1, updated=? WHERE id=?', (t, rid))
        store.audit(con, u['email'], 'request_step_approved', rid, {'step': req['step']}, ip)
        return store.request(con, rid)
    con.execute("UPDATE requests SET status='approved', decided_by=?, decided_label=?, decided_role=?, "
                'decided_at=?, updated=? WHERE id=?', (u['id'], u['email'], role, t, t, rid))
    req = store.request(con, rid)
    applied = _apply(con, req, u['id'])
    cmd = command_for(req)
    if applied or cmd:
        req['payload']['result'] = applied
        req['payload']['command'] = cmd
        con.execute('UPDATE requests SET payload=? WHERE id=?', (json.dumps(req['payload']), rid))
    store.add_event(con, rid, 'approved', applied or cmd, u['id'], u['email'], role, req['step'])
    store.audit(con, u['email'], 'request_approved', rid, {'applied': applied, 'command': cmd}, ip)
    return store.request(con, rid)


def cancel(con, sc, rid, ip=''):
    req = store.request(con, rid)
    if not req or req.get('requester_id') != sc['uid']:
        raise LookupError('no such request of yours')
    if req['status'] != 'pending':
        raise ValueError(f'the request is {req["status"]}')
    con.execute("UPDATE requests SET status='cancelled', updated=? WHERE id=?", (store.now(), rid))
    store.add_event(con, rid, 'cancelled', '', sc['uid'], sc['user']['email'])
    store.audit(con, sc['user']['email'], 'request_cancelled', rid, {}, ip)


def comment(con, sc, rid, text):
    req = store.request(con, rid)
    if not req or not can_see(sc, req):
        raise LookupError('no such request')
    text = (text or '').strip()[:2000]
    if not text:
        raise ValueError('empty comment')
    store.add_event(con, rid, 'comment', text, sc['uid'], sc['user']['email'])


def can_see(sc, req):
    if not sc:
        return False
    if req.get('requester_id') == sc['uid']:
        return True
    r = policy.roles_in(sc, req['project'])
    if not r:
        return False
    if policy.eligible(sc, req)[0]:
        return True
    if 'super_admin' in sc['global'] and req['kind'] in ('access', 'ownership'):
        return True
    if r & {'chip_lead', 'project_lead'} and req['project'] in sc['projects']:
        return True
    if r & {'cad_manager', 'cad_member'} and not (r & set(policy.TECH_REQUEST)):
        return req['kind'] == 'agent_action'
    if 'project_manager' in r and not (r & set(policy.TECH_REQUEST)):
        return req['kind'] == 'signoff'
    if req.get('block'):
        return policy.can(sc, 'view', req['project'], req['block'])
    return False


def expire(con):
    """Pending requests older than 14 days expire."""
    t = store.now()
    for r in con.execute("SELECT id FROM requests WHERE status='pending' AND created<?", (t - 14 * 86400,)).fetchall():
        con.execute("UPDATE requests SET status='expired', updated=? WHERE id=?", (t, r['id']))
        store.add_event(con, r['id'], 'expired')


def listing(con, sc, project, tab='needs'):
    expire(con)
    rows = [store.request(con, r['id']) for r in con.execute(
        'SELECT id FROM requests WHERE project=? ORDER BY created DESC LIMIT 500', (project,))]
    out = []
    for r in rows:
        if not can_see(sc, r):
            continue
        ok, role = policy.eligible(sc, r)
        if ok:
            prior = {e['user_id'] for e in con.execute(
                "SELECT user_id FROM request_events WHERE request_id=? AND event='approved_step'", (r['id'],))}
            ok = sc['uid'] not in prior
        r['can_decide'], r['as_role'] = ok, role if ok else ''
        if tab == 'needs' and not ok:
            continue
        if tab == 'mine' and r.get('requester_id') != sc['uid']:
            continue
        out.append(summary(r))
    return out


def counts(con, sc, project):
    return {'needs': len(listing(con, sc, project, 'needs')), 'mine_pending': sum(
        1 for r in listing(con, sc, project, 'mine') if r['status'] == 'pending')}


def summary(r):
    keep = ('id', 'kind', 'project', 'block', 'discipline', 'title', 'status', 'step', 'requester_label',
            'decided_label', 'decided_role', 'agent_server', 'agent_tool', 'action_class', 'can_decide', 'as_role')
    d = {k: r.get(k) for k in keep}
    d['steps'] = [s.get('label') for s in r['steps']]
    d['created'] = store.iso(r['created'])
    d['decided_at'] = store.iso(r.get('decided_at'))
    d['exit'] = r['payload'].get('exit', '')
    if r['kind'] == 'stage':
        pl = r['payload']
        d['stage'] = {k: pl.get(k) for k in ('board', 'board_label', 'stage', 'stage_label', 'phase', 'domain')}
        d['evidence'] = (pl.get('evidence') or {}).get('label', '')
    return d


def detail(con, sc, rid):
    r = store.request(con, rid)
    if not r or not can_see(sc, r):
        return None
    ok, role = policy.eligible(sc, r)
    prior = {e['user_id'] for e in con.execute(
        "SELECT user_id FROM request_events WHERE request_id=? AND event='approved_step'", (rid,))}
    ok = ok and sc['uid'] not in prior
    d = summary(r)
    d.update({'can_decide': ok, 'as_role': role if ok else '', 'payload': r['payload'],
              'can_cancel': r.get('requester_id') == sc['uid'] and r['status'] == 'pending',
              'steps_full': r['steps'], 'consumed_at': store.iso(r.get('consumed_at')),
              'events': [{'at': store.iso(e['at']), 'label': e['label'], 'role': e['role'], 'event': e['event'],
                          'text': e['text'], 'step': e['step']} for e in con.execute(
                  'SELECT * FROM request_events WHERE request_id=? ORDER BY at', (rid,))]})
    return d
