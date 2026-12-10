#!/usr/bin/env python3
"""cbflow-user-manager — MCP server of the user-manager skill (stdio).

Coarse tools over scripts/um.py and core/access.py; every write goes through
`cbflow flow access grant|revoke|enforce` (its permission checks, last-cad_admin
guard, backup and CHANGELOG) and needs confirm + reason. Previews predict the
outcome with access_cmd's own checks on a copy of roles.json (nothing saved).

  review     who holds what (users x projects x roles), problems, enforcement, me
  check      can <user> do <action> on <project>? why, and who holds the roles needed
  audit      access decisions (allow / deny / would-deny), counts + last rows
  readiness  who enforcement would block on a project
  grant      (confirm) onboard: one role to a login / group
  revoke     (confirm) offboard: one role, or every role a user holds (on a project)
  enforce    (confirm) enforcement on / off for a project, the default or framework
"""
import argparse
import collections
import contextlib
import copy
import glob
import io
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(HERE)
ROOT = os.path.realpath(os.path.join(SK, '..', '..', '..'))
sys.path[:0] = [os.path.join(ROOT, 'global', 'utils', 'mcp'), os.path.join(SK, 'scripts')]


def _launcher_env():
    """The env the cbflow launcher exports (global/bin/_cbflow_paths.sh); core/access reads it strictly."""
    r = subprocess.run(['bash', '-c', f'source "{ROOT}/global/bin/_cbflow_paths.sh" >/dev/null 2>&1; env -0'],
                       capture_output=True, text=True)
    for kv in r.stdout.split('\0'):
        k, _, v = kv.partition('=')
        if k.startswith('CBFLOW_') or k.endswith('_VERSION'):
            os.environ.setdefault(k, v)


_launcher_env()
os.environ.pop('CBFLOW_ACCESS_TEST', None)     # never impersonate

from skill_mcp import SkillServer, ToolError, confirm_or_preview, CONFIRM_SCHEMA  # noqa: E402
import um  # noqa: E402
import access_cmd  # noqa: E402
from core import access  # noqa: E402

srv = SkillServer('cbflow-user-manager')
ROLES = list(access_cmd.GLOBAL_ROLES + access_cmd.PROJECT_ROLES)


def _lib(fn, *a, **k):
    try:
        return fn(*a, **k)
    except ValueError as e:
        raise ToolError(str(e))


def _predict(op, user, role, project=None, disc=None, block=None):
    """access_cmd's own grant / revoke checks on a copy of roles.json: (ok, message). Nothing saved."""
    d = access.load_roles()
    if d is None:
        return False, 'access not configured — cbflow flow access seed --apply (cad_admin)'
    d = copy.deepcopy(d)
    ns = argparse.Namespace(role=role, user=user, project=project, disc=disc, block=block, reason='preview')
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            if not (user.startswith('group:') or access_cmd.login_like(user)):
                return False, f'{user}: not a login (or group:<unix group>)'
            if not access_cmd._may_grant(d, ns):
                return False, (f'{access.whoami()} may not {op} {role}' + (f' on {project}' if project else '')
                               + ' — cad_admin, or the project\'s chip lead for its roles')
            lst = access_cmd._target(d, ns)
    except SystemExit:
        return False, err.getvalue().replace('ERROR: ', '').strip()
    if op == 'revoke':
        if user not in lst:
            return False, f'{user} does not hold {role}'
        if role == 'cad_admin' and len(lst) == 1:
            return False, 'refusing to remove the last cad_admin'
        return True, 'would revoke'
    if user in lst:
        return False, f'{user} already holds {role}'
    return True, 'would grant'


def _unregistered(d, project=None):
    """Projects in master_projects.json with no roles.json entry (nobody but cad_admin may act there)."""
    try:
        reg = json.load(open(os.path.join(ROOT, 'global', 'config', 'master_projects.json'))).get('projects', {})
    except (OSError, ValueError):
        return []
    have = d.get('projects') or {}
    return [f'{p}: registered project with no roles in roles.json (only cad_admin can act; grant its chip lead)'
            for p in sorted(reg) if p not in have and (not project or p == project)]


def _collapse(rows):
    """Consecutive identical decisions -> one line with a count and the last time."""
    out, prev, n, last = [], None, 0, ''
    for r in rows + [None]:
        k = r and (r['decision'], r['user'], r['action'], r.get('project', ''), r.get('why', '')[:100])
        if k != prev and prev:
            out.append(f"{last} {prev[0]} {prev[1]} {prev[2]} {prev[3]}: {prev[4]}" + (f' (x{n})' if n > 1 else ''))
            n = 0
        if r:
            prev, last, n = k, r['at'], n + 1
    return out


def _cmd(args):
    return 'cbflow flow access ' + ' '.join(f'"{x}"' if ' ' in x else x for x in args)


# ── review ─────────────────────────────────────────────────────────────────
@srv.tool('review', 'Who holds which role (users x projects x roles), problems (missing leads, logins not on '
          'this host, a single cad_admin), enforcement per project, and the requester\'s own roles.',
          {'project': {'type': 'string'}, 'user': {'type': 'string', 'description': 'only this login'}})
def review(a):
    r = _lib(um.report_data, a.get('project'))
    d = access.load_roles() or {}
    users = {}
    for u, roles in r['users'].items():
        if a.get('user') and u != a['user']:
            continue
        g = collections.defaultdict(list)
        for x in roles:
            role, _, proj = x.partition('@')
            g[proj or 'global'].append(role)
        users[u] = {p: ', '.join(v) for p, v in g.items()}
    me = access.whoami()
    projs = [a['project']] if a.get('project') else sorted((d.get('projects') or {}))
    out = {'me': {'login': me, 'global': sorted(access.roles_of(me, None, d)),
                  'may_change': 'every role + enforcement' if 'cad_admin' in access.roles_of(me, None, d) else
                  'roles of projects where I am chip lead (not chip_lead itself)'},
           'users': users, 'problems': r['problems'] + _unregistered(d, a.get('project')),
           'enforcement': {p: 'ON' if access.enforced(p, d) else 'audit only' for p in projs},
           'framework_enforced': access.enforced(None, d)}
    if len(json.dumps(users)) > 3000:
        h, secs = srv.store({'users': r['users']}, ['users'])
        out.update(handle=h, sections=secs)
    return out


# ── check ──────────────────────────────────────────────────────────────────
@srv.tool('check', 'Can a user do an action on a project (e.g. release.exit:BTO, config.project:PD, run.mutate)? '
          'The decision, why, the roles needed and who holds them. Read-only (no audit line).',
          {'action': {'type': 'string'}, 'project': {'type': 'string'}, 'user': {'type': 'string'},
           'disc': {'type': 'string'}, 'block': {'type': 'string'}}, required=['action'])
def check(a):
    try:
        need = sorted(access.allowed_roles(a['action'], a.get('disc'), a.get('block')) | {'cad_admin'})
    except ValueError as e:
        raise ToolError(str(e))
    user = a.get('user') or access.whoami()
    ok, why = access.can(a['action'], a.get('project'), a.get('disc'), a.get('block'), user)
    enf = access.enforced(a.get('project'))
    who = {r: v for r, v in access.holders(a.get('project')).items() if v and r in need}
    return {'decision': 'ALLOW' if ok else ('DENY' if enf else 'WOULD-DENY (audit only: proceeds, logged)'),
            'why': why, 'user': user, 'roles_needed': need, 'held_by': who,
            'enforced': enf}


# ── audit ──────────────────────────────────────────────────────────────────
@srv.tool('audit', 'Access decisions from the audit log (test decisions excluded): counts by decision / action / '
          'user and the last rows; filter by user, project, decision.',
          {'user': {'type': 'string'}, 'project': {'type': 'string'},
           'decision': {'type': 'string', 'enum': ['allow', 'deny', 'would-deny']},
           'days': {'type': 'integer', 'description': 'only the last N days'},
           'tail': {'type': 'integer', 'description': 'rows shown (default 15)'}})
def audit(a):
    import datetime
    since = (datetime.datetime.now() - datetime.timedelta(days=int(a['days']))) if a.get('days') else None
    rows = []
    for f in sorted(glob.glob(os.path.join(ROOT, '.access_audit', '*.jsonl'))):
        if os.path.basename(f).startswith('test-'):
            continue
        for l in open(f):
            try:
                r = json.loads(l)
            except ValueError:
                continue
            if (a.get('user') and r.get('user') != a['user']) or (a.get('project') and r.get('project') != a['project']) \
                    or (a.get('decision') and r.get('decision') != a['decision']):
                continue
            if since and datetime.datetime.fromisoformat(r['at']) < since:
                continue
            rows.append(r)
    cnt = lambda k: dict(collections.Counter(r.get(k, '') for r in rows).most_common(8))  # noqa: E731
    n = int(a.get('tail') or 15)
    denials = [r for r in rows if r.get('decision') != 'allow']
    out = {'records': len(rows), 'by_decision': cnt('decision'), 'by_action': cnt('action'), 'by_user': cnt('user'),
           'last': _collapse((denials or rows)[-200:])[-n:]}
    if denials:
        out['last_is'] = 'denials / would-denials'
    if len(rows) > n:
        h, secs = srv.store({'rows': rows}, ['rows'])
        out.update(handle=h, sections=secs)
    return out


# ── readiness ──────────────────────────────────────────────────────────────
@srv.tool('readiness', 'Who enforcement would block on a project (deny / would-deny in the audit), before '
          'turning it on.', {'project': {'type': 'string'}, 'days': {'type': 'integer', 'description': 'default 30'}},
          required=['project'])
def readiness(a):
    r = _lib(um.readiness_data, a['project'], int(a.get('days') or 30))
    out = {'project': r['project'], 'enforcement': 'ON' if r['enforced'] else 'OFF (audit only)',
           'decisions': r['decisions'], 'days': r['days'], 'would_block': r['blocked']}
    out['next'] = ('ready: enforce(state=on, project) (cad_admin)' if not r['blocked'] else
                   'grant the missing roles or confirm those users should be blocked, then enforce')
    return out


# ── grant / revoke / enforce ───────────────────────────────────────────────
ROLE_PROPS = {'user': {'type': 'string', 'description': 'login or group:<unix group> (never a display name)'},
              'role': {'type': 'string', 'enum': ROLES}, 'project': {'type': 'string'},
              'disc': {'type': 'string', 'description': 'discipline_lead / flow_owner'},
              'block': {'type': 'string', 'description': 'block_owner'},
              'why': {'type': 'string', 'description': 'reason for the access CHANGELOG'}}


@srv.tool('grant', 'Onboard: grant one role via `cbflow flow access grant` (permission check, backup, log). '
          'Preview predicts the outcome; needs confirm.', dict(ROLE_PROPS, **CONFIRM_SCHEMA),
          required=['user', 'role', 'why'])
def grant(a):
    args = um.onboard_args(a['user'], a['role'], a.get('project'), a.get('disc'), a.get('block'), a['why'])
    ok, msg = _predict('grant', a['user'], a['role'], a.get('project'), a.get('disc'), a.get('block'))
    view = {'command': _cmd(args), 'predicted': msg,
            **({} if um.login_exists(a['user']) else {'warn': f"{a['user']} is not a login on this host"})}
    if not ok:
        return {'status': 'WOULD FAIL — nothing done', **view,
                **({'note': 'route the request to a cad_admin / the project\'s chip lead (review shows them)'}
                   if 'may not' in msg else {})}
    pv = confirm_or_preview(a, view)
    if pv:
        return pv
    code, out = um.access_call(um.onboard_args(a['user'], a['role'], a.get('project'), a.get('disc'), a.get('block'),
                                               f"{a['why']} (approved: {a['reason'].strip()})"))
    if code:
        raise ToolError(out[-600:])
    return {'status': 'APPLIED', 'result': out}


@srv.tool('revoke', 'Offboard: revoke one role (role given) or every role the user holds (on project) via '
          '`cbflow flow access revoke`. Preview lists each revoke and its predicted outcome; needs confirm.',
          dict(ROLE_PROPS, **CONFIRM_SCHEMA), required=['user', 'why'])
def revoke(a):
    plans = _lib(um.offboard_plans, a['user'], a.get('project'), a['why'])

    def val(p, k):
        return p[p.index(k) + 1] if k in p else None
    if a.get('role'):
        plans = [p for p in plans if val(p, '--role') == a['role'] and (not a.get('disc') or val(p, '--disc') == a['disc'])
                 and (not a.get('block') or val(p, '--block') == a['block'])]
    if not plans:
        return {'status': 'nothing to revoke', 'note': f"{a['user']} holds no matching role"
                + (f" on {a['project']}" if a.get('project') else '')}
    rows = []
    for p in plans:
        ok, msg = _predict('revoke', a['user'], val(p, '--role'), val(p, '--project'), val(p, '--disc'), val(p, '--block'))
        rows.append({'command': _cmd(p), 'ok': ok, 'predicted': msg})
    bad = [r for r in rows if not r['ok']]
    if bad:
        return {'status': 'WOULD FAIL — nothing done', 'revokes': rows,
                'note': 'drop the failing role(s) (e.g. the last cad_admin) or route to a cad_admin / chip lead'}
    pv = confirm_or_preview(a, {'revokes': [r['command'] for r in rows]})
    if pv:
        return pv
    why = f"{a['why']} (approved: {a['reason'].strip()})"
    done = []
    for p in plans:
        p = list(p)
        p[p.index('--reason') + 1] = why
        code, out = um.access_call(p)
        done.append({'command': _cmd(p[:p.index('--reason')]), 'rc': code, 'out': out[-200:]})
        if code:
            break
    return {'status': 'APPLIED' if all(x['rc'] == 0 for x in done) else 'STOPPED at a failure', 'revokes': done}


@srv.tool('enforce', 'Turn access enforcement on / off for a project, the default, or framework actions via '
          '`cbflow flow access enforce` (cad_admin only). Preview includes readiness; needs confirm.',
          dict({'state': {'type': 'string', 'enum': ['on', 'off']}, 'project': {'type': 'string'},
                'framework': {'type': 'boolean'}, 'why': {'type': 'string'},
                'days': {'type': 'integer', 'description': 'readiness window (default 30)'}}, **CONFIRM_SCHEMA),
          required=['state', 'why'])
def enforce(a):
    args = ['enforce', a['state'], '--reason', a['why']]
    if a.get('framework'):
        args.append('--framework')
    elif a.get('project'):
        args += ['--project', a['project']]
    me = access.whoami()
    d = access.load_roles() or {}
    view = {'command': _cmd(args), 'scope': 'framework' if a.get('framework') else (a.get('project') or 'default')}
    if 'cad_admin' not in access.roles_of(me, None, d):
        return {'status': 'WOULD FAIL — nothing done', **view, 'predicted': 'only a cad_admin turns enforcement on / off'}
    if a.get('project'):
        if a['project'] not in (d.get('projects') or {}):
            raise ToolError(f"{a['project']} not in roles.json")
        r = um.readiness_data(a['project'], int(a.get('days') or 30))
        view['readiness'] = {'decisions': r['decisions'], 'would_block': r['blocked'] or 'nobody'}
    if a['state'] == 'on':
        view['after'] = 'watch audit(decision=deny, project) the first days'
    pv = confirm_or_preview(a, view)
    if pv:
        return pv
    args[args.index('--reason') + 1] = f"{a['why']} (approved: {a['reason'].strip()})"
    code, out = um.access_call(args)
    if code:
        raise ToolError(out[-600:])
    return {'status': 'APPLIED', 'result': out}


if __name__ == '__main__':
    srv.serve()
