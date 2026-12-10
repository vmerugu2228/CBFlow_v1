"""Super Admin "View as": see SmartGrid v3 exactly as another person or role does.

Two modes, chosen per session (kept in memory, keyed by the session's
token hash; a server restart or sign-out ends it):
  user   the scope of an existing active user (policy.scope of that user)
  role   a role that nobody may hold yet: role + project (+ discipline for a
         Domain Lead, + blocks for an Engineer / Domain Lead)

While viewing as someone the session is READ-ONLY: every POST except
stopping the preview and signing out is refused (server.py), so nothing is
ever done under another identity. Start and stop are audited.
"""
import json
import threading

from . import policy, store

_LOCK = threading.Lock()
_ACTIVE = {}                      # session token_hash -> spec


def _is_admin(sc):
    return bool(sc) and 'super_admin' in sc['global']


def active(sess):
    with _LOCK:
        return _ACTIVE.get(sess['token_hash']) if sess else None


def _label(spec):
    if spec['mode'] == 'user':
        return f"{spec['name'] or spec['email']} ({spec['email']})"
    s = (f"{spec['email']} (invited) — " if spec.get('invited') else '') + store.ROLE_LABEL[spec['role']]
    if spec.get('discipline'):
        s += f" {spec['discipline']}"
    if spec.get('project') and spec['project'] != '*':
        s += f" · {spec['project']}"
    if spec.get('blocks'):
        s += f" · blocks {', '.join(spec['blocks'])}"
    return s


def start(con, sess, real_sc, req, all_projects, blocks_of, ip=''):
    """Validate and start a preview; returns the spec. ValueError on a bad request."""
    if not _is_admin(real_sc):
        raise PermissionError('only the Super Admin can view as another role')
    mode = req.get('mode')
    if mode == 'user':
        try:
            uid = int(req.get('user_id'))
        except (TypeError, ValueError):
            raise ValueError('user_id required')
        u = store.user(con, uid=uid)
        if not u or u['status'] != 'active':
            raise ValueError('no active user with that id')
        if u['id'] == real_sc['uid']:
            raise ValueError('that is you')
        spec = {'mode': 'user', 'user_id': u['id'], 'email': u['email'], 'name': u['name'] or ''}
    elif mode == 'role':
        role = req.get('role')
        if role not in store.ROLE_LABEL or role == 'super_admin':
            raise ValueError('pick a role other than Super Admin')
        project = '*' if role in store.GLOBAL_ROLES else (req.get('project') or '')
        if project != '*' and project not in all_projects:
            raise ValueError('pick a project for this role')
        discipline = ''
        if role in ('domain_lead', 'engineer'):
            discipline = req.get('discipline') or ''
            if role == 'domain_lead' and discipline not in store.DISCIPLINES:
                raise ValueError('pick a discipline for a Domain Lead')
            if discipline and discipline not in store.DISCIPLINES:
                raise ValueError(f'unknown discipline {discipline!r}')
        blocks = []
        if role in ('engineer', 'domain_lead'):
            known = set(blocks_of(project))
            blocks = [b for b in (req.get('blocks') or []) if b in known]
        spec = {'mode': 'role', 'role': role, 'project': project, 'discipline': discipline, 'blocks': blocks}
    elif mode == 'invite':
        # a person invited but not signed in yet: preview what the invite grants
        try:
            iid = int(req.get('invite_id'))
        except (TypeError, ValueError):
            raise ValueError('invite_id required')
        inv = con.execute("SELECT * FROM invites WHERE id=? AND used_at IS NULL AND expires>? AND purpose='invite'",
                          (iid, store.now())).fetchone()
        if not inv:
            raise ValueError('no open invite with that id (used or expired)')
        known = set(blocks_of(inv['project'])) if inv['project'] != '*' else set()
        discs = store.split_disciplines(inv['discipline'] or '')
        spec = {'mode': 'role', 'role': inv['role'], 'project': inv['project'],
                'discipline': discs[0] if discs else '', 'disciplines': discs,
                'blocks': [b for b in json.loads(inv['blocks'] or '[]') if b in known],
                'email': inv['email'], 'invited': True}
    else:
        raise ValueError("mode must be 'user', 'role' or 'invite'")
    spec['label'] = _label(spec)
    with _LOCK:
        _ACTIVE[sess['token_hash']] = spec
    store.audit(con, real_sc['user']['email'], 'view_as.start', spec['label'], spec, ip)
    return spec


def stop(con, sess, real_sc, ip=''):
    with _LOCK:
        spec = _ACTIVE.pop(sess['token_hash'], None)
    if spec:
        store.audit(con, real_sc['user']['email'], 'view_as.stop', spec['label'], {}, ip)
    return spec


def end(sess):
    """Forget a session's preview (sign-out)."""
    with _LOCK:
        _ACTIVE.pop(sess['token_hash'], None)


def apply(con, sess, real_sc):
    """The scope requests of this session run with: the previewed one, or the
    real one. A previewed scope carries 'viewing_as' (the spec) and
    'real_admin' so the UI can show the banner and the switcher."""
    spec = active(sess) if _is_admin(real_sc) else None
    if real_sc is not None:
        real_sc['real_admin'] = _is_admin(real_sc)
    if not spec:
        return real_sc
    if spec['mode'] == 'user':
        u = store.user(con, uid=spec['user_id'])
        sc = policy.scope(con, u)
        if sc is None:                                  # disabled since: end the preview
            end(sess)
            return real_sc
    else:
        r, p = spec['role'], spec['project']
        user = dict(real_sc['user'], name=f"Preview: {_label(spec)}")
        sc = {'user': user, 'uid': -1, 'global': set(), 'projects': {}, 'lead_blocks': {}}
        if p == '*':
            sc['global'].add(r)
        else:
            sc['projects'][p] = {'roles': {r}, 'disciplines': set(spec.get('disciplines') or ([spec['discipline']] if spec['discipline'] else [])),
                                 'blocks': set(spec['blocks'])}
            if r == 'engineer' and not spec['discipline']:
                sc['projects'][p]['any_discipline'] = True     # an Engineer with no domain: every domain
            if r == 'domain_lead':
                sc['lead_blocks'][p] = set(spec['blocks'])
    sc['viewing_as'] = spec
    sc['real_admin'] = True
    return sc


def options(con, real_sc, all_projects, blocks_of):
    """What the switcher offers: active users (not you), roles, projects with their blocks."""
    users = [dict(r) for r in con.execute(
        "SELECT id, email, name FROM users WHERE status='active' ORDER BY email").fetchall()
        if r['id'] != real_sc['uid']]
    for u in users:
        u['roles'] = sorted({f"{store.ROLE_LABEL[m['role']]}{' ' + m['discipline'] if m['discipline'] else ''}"
                             f"{'' if m['project'] == '*' else ' · ' + m['project']}"
                             for m in store.memberships(con, u['id'])})
    invited = [{'invite_id': r['id'], 'email': r['email'], 'project': r['project'], 'discipline': r['discipline'],
                'role': store.ROLE_LABEL.get(r['role'], r['role']), 'blocks': json.loads(r['blocks'] or '[]')}
               for r in con.execute("SELECT * FROM invites WHERE used_at IS NULL AND expires>? AND purpose='invite' "
                                    "ORDER BY email", (store.now(),)).fetchall()]
    return {'users': users, 'invited': invited,
            'roles': [{'role': r, 'label': store.ROLE_LABEL[r], 'global': r in store.GLOBAL_ROLES}
                      for r in store.ROLE_LABEL if r != 'super_admin'],
            'projects': {p: blocks_of(p) for p in all_projects},
            'disciplines': list(store.DISCIPLINES), 'discipline_labels': store.DISCIPLINE_LABEL}
