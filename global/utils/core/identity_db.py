"""CBflow Core — the site-wide identity DB (one identity for web and CLI).

Holds the SmartGrid v3 users (email, name, password hash, unix_login, status),
memberships (project, role, domain), block ownership, invites, sessions, login
failures and audit, plus the CLI side:

  cli_memberships   CBflow roles with no SmartGrid equivalent:
                    flow_owner.<DISC>, viewer, grant_read (direct CLI grants)
  cli_settings      'enforce' = {default, framework, projects: {p: bool}}

core/access.py builds its roles dict (the roles.json shape) from here with
to_roles_dict(); global/config/access/roles.json is only the fallback when the
DB does not exist (and an export: `cbflow flow access export`).

Role mapping (SmartGrid -> CLI, to_roles_dict):
  Super Admin, CAD Manager          cad_admin
  CAD Member                        viewer on every project
  Project Manager                   viewer
  Chip Lead                         chip_lead
  Project Lead                      discipline_lead.<every discipline>
  Domain Lead ARCH / RTL / INT      discipline_lead.RTL
  Domain Lead DV/DFT/PD/AD/AL       discipline_lead.<same>
  Engineer                          engineer
  Full Chip Lead / Engineer         engineer (the lead also owns the chip top:
                                    block_owner.<top>, set when the invite is made)
  block ownership (owner)           block_owner.<block>
  cli_memberships                   flow_owner.<D> / viewer / grant_read as named
The CLI user is the uid login (access.whoami()), matched on users.unix_login;
disabled users hold no CLI role.

Location: $CBFLOW_IDENTITY_DB, else $CBFLOW_SG3_DB (the legacy SmartGrid v3
test override), else flow(identity,db) of flow_registry.tcl (~ expanded).
Directory 0700, file 0600. Standard library only; importing has no side effects.
"""
import datetime
import glob
import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import time

SCHEMA_VERSION = 2

# ── SmartGrid roles ────────────────────────────────────────────────────────
SUPER_ADMIN = 'super_admin'
ROLES = ('super_admin', 'cad_manager', 'cad_member', 'project_manager', 'chip_lead', 'project_lead',
         'full_chip_lead', 'domain_lead', 'full_chip_engineer', 'engineer')
ROLE_LABEL = {'super_admin': 'Super Admin', 'cad_manager': 'CAD Manager', 'cad_member': 'CAD Member',
              'project_manager': 'Project Manager', 'chip_lead': 'Chip Lead', 'project_lead': 'Project Lead',
              'full_chip_lead': 'Full Chip Lead', 'domain_lead': 'Domain Lead',
              'full_chip_engineer': 'Full Chip Engineer', 'engineer': 'Engineer'}
GLOBAL_ROLES = ('super_admin', 'cad_manager', 'cad_member')          # memberships with project '*'
TECH_ROLES = ('project_lead', 'full_chip_lead', 'domain_lead', 'full_chip_engineer', 'engineer')  # invited by the Chip Lead
FULL_CHIP_ROLES = ('full_chip_lead', 'full_chip_engineer')          # the chip top + integration, every block in view
DISCIPLINES = ('ARCH', 'RTL', 'DV', 'INT', 'DFT', 'PD', 'AD', 'AL')
DISCIPLINE_LABEL = {'ARCH': 'Architecture', 'RTL': 'Design (RTL)', 'DV': 'Verification', 'INT': 'Integration',
                    'DFT': 'DFT', 'PD': 'Physical Design', 'AD': 'Analog Design', 'AL': 'Analog Layout'}
SUPER_ADMIN_EMAIL = 'varun@smartsocs.com'
# SmartGrid domain -> CBflow discipline of discipline_lead.<D>
DOMAIN_TO_CLI = {'ARCH': 'RTL', 'RTL': 'RTL', 'INT': 'RTL', 'DV': 'DV', 'DFT': 'DFT', 'PD': 'PD', 'AD': 'AD',
                 'AL': 'AL'}
# CLI-only roles (cli_memberships.role)
CLI_ONLY_ROLES = ('flow_owner', 'viewer', 'grant_read')
CLI_PLACEHOLDER_DOMAIN = 'cli.invalid'                 # e-mail of a CLI-only placeholder user

IDLE_S = 8 * 3600
ABSOLUTE_S = 7 * 86400
INVITE_S = 7 * 86400

ENFORCE_DEFAULT = {'default': False, 'framework': False, 'projects': {}}

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL DEFAULT '',
  pw_hash TEXT, unix_login TEXT, status TEXT NOT NULL CHECK (status IN ('active','invited','disabled')),
  must_change INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS memberships (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id), project TEXT NOT NULL,
  role TEXT NOT NULL, discipline TEXT NOT NULL DEFAULT '', granted_by INTEGER, at REAL NOT NULL,
  UNIQUE (user_id, project, role, discipline));
CREATE TABLE IF NOT EXISTS block_owners (
  id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL, block TEXT NOT NULL,
  user_id INTEGER NOT NULL REFERENCES users(id), kind TEXT NOT NULL CHECK (kind IN ('owner','member')),
  assigned_by INTEGER, at REAL NOT NULL, UNIQUE (project, block, user_id));
CREATE TABLE IF NOT EXISTS invites (
  id INTEGER PRIMARY KEY AUTOINCREMENT, token_hash TEXT NOT NULL UNIQUE, purpose TEXT NOT NULL DEFAULT 'invite',
  email TEXT NOT NULL, project TEXT NOT NULL, role TEXT NOT NULL, discipline TEXT NOT NULL DEFAULT '',
  blocks TEXT NOT NULL DEFAULT '[]', inviter INTEGER, created REAL NOT NULL, expires REAL NOT NULL, used_at REAL);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), csrf TEXT NOT NULL,
  created REAL NOT NULL, last_seen REAL NOT NULL, ip TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS login_failures (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT, ip TEXT, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, actor TEXT NOT NULL DEFAULT '', action TEXT NOT NULL,
  target TEXT NOT NULL DEFAULT '', detail TEXT NOT NULL DEFAULT '{}', ip TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS cli_memberships (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id), project TEXT NOT NULL,
  role TEXT NOT NULL, qualifier TEXT NOT NULL DEFAULT '', granted_by TEXT NOT NULL DEFAULT '', at REAL NOT NULL,
  UNIQUE (user_id, project, role, qualifier));
CREATE TABLE IF NOT EXISTS cli_settings (
  key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_by TEXT NOT NULL DEFAULT '', at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS ix_fail ON login_failures(at);
CREATE INDEX IF NOT EXISTS ix_users_unix ON users(unix_login);
"""
TABLES = ('meta', 'users', 'memberships', 'block_owners', 'invites', 'sessions', 'login_failures', 'audit',
          'cli_memberships', 'cli_settings')


class IdentityError(Exception):
    """The identity DB is not configured / readable (message for the user)."""


# ── location / connection ─────────────────────────────────────────────────
def cbflow_root():
    return os.environ.get('CBFLOW_ROOT') or os.path.realpath(
        os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))


def registry_value(key):
    """flow(<key>) of global/config/flow/$FLOW_CONFIG_VERSION/flow_registry.tcl."""
    ver = os.environ.get('FLOW_CONFIG_VERSION', '').strip()
    if not ver:
        raise IdentityError('FLOW_CONFIG_VERSION is not set (exported by the cbflow launcher)')
    p = os.path.join(cbflow_root(), 'global', 'config', 'flow', ver, 'flow_registry.tcl')
    try:
        with open(p, errors='replace') as fh:
            txt = fh.read()
    except OSError as e:
        raise IdentityError(f'cannot read {p}: {e}')
    m = re.search(r'^\s*set\s+flow\(' + re.escape(key) + r'\)\s+(?:"([^"]*)"|\{([^}]*)\}|(\S+))', txt, re.M)
    if not m:
        raise IdentityError(f'flow({key}) is not set in {p}')
    return next(g for g in m.groups() if g is not None)


def db_path():
    p = os.environ.get('CBFLOW_IDENTITY_DB') or os.environ.get('CBFLOW_SG3_DB')
    if p:
        return p
    return os.path.expandvars(os.path.expanduser(registry_value('identity,db')))


def keep_backups():
    return int(registry_value('identity,keep_backups'))


def exists(path=None):
    try:
        return os.path.isfile(path or db_path())
    except IdentityError:
        return False


def _secure_file(path):
    d = os.path.dirname(path)
    os.makedirs(d, mode=0o700, exist_ok=True)
    try:
        os.chmod(d, 0o700)
    except OSError:
        pass
    if not os.path.isfile(path):
        fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
    os.chmod(path, 0o600)


def connect(path=None, create=True):
    """Open the identity DB (schema ensured). create=False returns None when it
    does not exist."""
    path = path or db_path()
    if not os.path.isfile(path):
        if not create:
            return None
    _secure_file(path)
    con = sqlite3.connect(path, timeout=10, isolation_level=None, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA busy_timeout=10000')
    con.execute('PRAGMA foreign_keys=ON')
    con.executescript(SCHEMA)
    con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('schema_version', ?)", (str(SCHEMA_VERSION),))
    con.execute("INSERT OR IGNORE INTO meta(key, value) VALUES('kind', 'cbflow_identity')")
    return con


def now():
    return time.time()


def sha256(s):
    return hashlib.sha256(s.encode()).hexdigest()


def new_token():
    return secrets.token_urlsafe(32)


def iso(ts):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(ts)) if ts else ''


# ── users / memberships (SmartGrid) ───────────────────────────────────────
def norm_email(e):
    e = (e or '').strip().lower()
    if not re.match(r'^[^@\s]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,}$', e):
        raise ValueError(f'not an email address: {e!r}')
    return e


def user(con, uid=None, email=None):
    if uid is not None:
        r = con.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone()
    else:
        r = con.execute('SELECT * FROM users WHERE email=?', ((email or '').strip().lower(),)).fetchone()
    return dict(r) if r else None


def user_by_unix(con, login):
    """The ACTIVE user linked to a unix login (SmartGrid sign-in semantics)."""
    r = con.execute("SELECT * FROM users WHERE unix_login=? AND status='active'", (login,)).fetchone()
    return dict(r) if r else None


def user_by_login_any(con, login):
    """The user linked to a unix login, any status (active first)."""
    r = con.execute("SELECT * FROM users WHERE unix_login=? ORDER BY status='active' DESC, id LIMIT 1",
                    (login,)).fetchone()
    return dict(r) if r else None


def memberships(con, uid):
    return [dict(r) for r in con.execute('SELECT * FROM memberships WHERE user_id=? ORDER BY project, role', (uid,))]


def split_disciplines(v):
    """'RTL,DV' | ['RTL', 'DV'] | '' -> ['RTL', 'DV'] (order kept, duplicates dropped).
    ValueError for an unknown one."""
    items = v if isinstance(v, (list, tuple)) else str(v or '').replace(' ', ',').split(',')
    out = []
    for d in items:
        d = str(d or '').strip().upper()
        if not d:
            continue
        if d not in DISCIPLINES:
            raise ValueError(f'unknown discipline {d!r}')
        if d not in out:
            out.append(d)
    return out


def add_membership(con, uid, project, role, discipline='', by=None):
    if role not in ROLES:
        raise ValueError(f'unknown role {role!r}')
    if role in GLOBAL_ROLES:
        project = '*'
    if role == 'domain_lead' and discipline not in DISCIPLINES:
        raise ValueError('a Domain Lead needs a discipline (' + ' / '.join(DISCIPLINES) + ')')
    if discipline and discipline not in DISCIPLINES:
        raise ValueError(f'unknown discipline {discipline!r}')
    con.execute('INSERT OR IGNORE INTO memberships(user_id, project, role, discipline, granted_by, at) '
                'VALUES (?,?,?,?,?,?)', (uid, project, role, discipline or '', by, now()))


def remove_membership(con, mid):
    con.execute('DELETE FROM memberships WHERE id=?', (mid,))


def block_rows(con, project=None, uid=None):
    q, a = 'SELECT * FROM block_owners WHERE 1=1', []
    if project:
        q += ' AND project=?'
        a.append(project)
    if uid is not None:
        q += ' AND user_id=?'
        a.append(uid)
    return [dict(r) for r in con.execute(q + ' ORDER BY project, block', a)]


def set_block(con, project, block, uid, kind, by=None):
    """kind owner | member | '' (remove)."""
    if not kind:
        con.execute('DELETE FROM block_owners WHERE project=? AND block=? AND user_id=?', (project, block, uid))
        return
    if kind not in ('owner', 'member'):
        raise ValueError('kind is owner | member')
    con.execute('INSERT INTO block_owners(project, block, user_id, kind, assigned_by, at) VALUES (?,?,?,?,?,?) '
                'ON CONFLICT(project, block, user_id) DO UPDATE SET kind=excluded.kind, '
                'assigned_by=excluded.assigned_by, at=excluded.at', (project, block, uid, kind, by, now()))


def create_reset(con, issuer_uid, email):
    """One-time password-reset link token for an existing, not-disabled account
    (purpose 'reset'; older unused reset links of the email are revoked). The
    caller hands the link over (no mail server). ValueError when there is no
    such account."""
    email = norm_email(email)
    u = user(con, email=email)
    if not u or u['status'] == 'disabled':
        raise ValueError('no active account with that email')
    tok = new_token()
    t = now()
    con.execute("UPDATE invites SET used_at=? WHERE email=? AND purpose='reset' AND used_at IS NULL", (t, email))
    con.execute('INSERT INTO invites(token_hash, purpose, email, project, role, discipline, blocks, inviter, '
                "created, expires) VALUES (?,'reset',?,'*','reset','','[]',?,?,?)",
                (sha256(tok), email, issuer_uid, t, t + INVITE_S))
    return tok


def audit(con, actor, action, target='', detail=None, ip=''):
    con.execute('INSERT INTO audit(at, actor, action, target, detail, ip) VALUES (?,?,?,?,?,?)',
                (now(), actor or '', action, target or '', json.dumps(detail or {}, default=str), ip or ''))


# ── CLI side ──────────────────────────────────────────────────────────────
def cli_memberships(con, uid=None):
    q, a = 'SELECT * FROM cli_memberships', ()
    if uid is not None:
        q, a = q + ' WHERE user_id=?', (uid,)
    return [dict(r) for r in con.execute(q + ' ORDER BY project, role, qualifier', a)]


def add_cli_membership(con, uid, role, project='*', qualifier='', by=''):
    if role not in CLI_ONLY_ROLES:
        raise ValueError(f'unknown CLI-only role {role!r}')
    con.execute('INSERT OR IGNORE INTO cli_memberships(user_id, project, role, qualifier, granted_by, at) '
                'VALUES (?,?,?,?,?,?)', (uid, project or '*', role, qualifier or '', by or '', now()))


def remove_cli_membership(con, uid, role, project='*', qualifier=''):
    return con.execute('DELETE FROM cli_memberships WHERE user_id=? AND project=? AND role=? AND qualifier=?',
                       (uid, project or '*', role, qualifier or '')).rowcount


def cli_setting(con, key, default=None):
    r = con.execute('SELECT value FROM cli_settings WHERE key=?', (key,)).fetchone()
    if not r:
        return default
    try:
        return json.loads(r['value'])
    except ValueError:
        return default


def set_cli_setting(con, key, value, by=''):
    con.execute('INSERT INTO cli_settings(key, value, updated_by, at) VALUES (?,?,?,?) ON CONFLICT(key) DO UPDATE '
                'SET value=excluded.value, updated_by=excluded.updated_by, at=excluded.at',
                (key, json.dumps(value), by or '', now()))


def enforce_settings(con):
    e = cli_setting(con, 'enforce', None) or {}
    return {'default': bool(e.get('default', False)), 'framework': bool(e.get('framework', False)),
            'projects': {k: bool(v) for k, v in (e.get('projects') or {}).items()}}


def placeholder_email(login):
    safe = re.sub(r'[^a-z0-9._-]', '.', login.lower().replace('group:', 'group.'))
    return f'{safe}@{CLI_PLACEHOLDER_DOMAIN}'


def ensure_cli_user(con, login, by=''):
    """The user linked to login (any status), else a new CLI-only placeholder
    (status invited, no password: no e-mail sign-in until invited)."""
    u = user_by_login_any(con, login)
    if u:
        return u, False
    email = placeholder_email(login)
    u = user(con, email=email)
    t = now()
    if u:
        con.execute('UPDATE users SET unix_login=?, updated=? WHERE id=?', (login, t, u['id']))
    else:
        con.execute("INSERT INTO users(email, name, unix_login, status, created, updated) "
                    "VALUES (?,?,?,'invited',?,?)", (email, f'{login} (CLI only)', login, t, t))
    audit(con, by or 'cli', 'cli_user_created', email, {'unix_login': login})
    return user(con, email=email), True


def is_placeholder(u):
    return bool(u) and str(u.get('email', '')).endswith('@' + CLI_PLACEHOLDER_DOMAIN)


# ── the CLI roles dict (roles.json shape) ─────────────────────────────────
def _cli_disciplines(disciplines=None):
    if disciplines:
        return tuple(disciplines)
    from core import registry
    return tuple(registry.flow_disciplines())


def _registry_projects():
    try:
        from core.paths import get_master_projects_path
        p = get_master_projects_path()
        if p:
            with open(p) as fh:
                return list(json.load(fh).get('projects', {}))
    except Exception:
        pass
    return []


def _empty_project(discs):
    return {'chip_lead': [], 'discipline_lead': {d: [] for d in discs}, 'block_owner': {}, 'engineer': [],
            'viewer': [], 'grant_read': []}


def cli_roles_of_user(con, u, discs=None):
    """[(project or '*', 'role[.qualifier]')] a user maps to (see module doc)."""
    discs = _cli_disciplines(discs)
    out = []
    if not u or u['status'] == 'disabled' or not u.get('unix_login'):
        return out
    for m in memberships(con, u['id']):
        r, p, d = m['role'], m['project'], m['discipline']
        if r in ('super_admin', 'cad_manager'):
            out.append(('*', 'cad_admin'))
        elif r == 'cad_member':
            out.append(('*', 'viewer'))                      # viewer on every project
        elif r == 'project_manager':
            out.append((p, 'viewer'))
        elif r == 'chip_lead':
            out.append((p, 'chip_lead'))
        elif r == 'project_lead':
            out += [(p, f'discipline_lead.{x}') for x in discs]
        elif r == 'domain_lead':
            if d:
                x = DOMAIN_TO_CLI.get(d)
                if x:
                    out.append((p, f'discipline_lead.{x}'))
            else:                                            # legacy domain-less Domain Lead: every domain
                out += [(p, f'discipline_lead.{x}') for x in discs]
        elif r in ('engineer', *FULL_CHIP_ROLES):
            out.append((p, 'engineer'))
    for b in block_rows(con, uid=u['id']):
        if b['kind'] == 'owner':
            out.append((b['project'], f'block_owner.{b["block"]}'))
    for c in cli_memberships(con, u['id']):
        if c['role'] == 'flow_owner':
            out.append(('*', f'flow_owner.{c["qualifier"]}'))
        else:
            out.append((c['project'], c['role']))
    return out


def to_roles_dict(con, disciplines=None, projects=None):
    """The roles.json-shaped dict core/access.py evaluates."""
    discs = _cli_disciplines(disciplines)
    enf = enforce_settings(con)
    d = {'enforce': enf, 'cad_admin': [], 'flow_owner': {x: [] for x in discs}, 'projects': {}}
    names = list(projects or [])          # + projects with any role / enforcement / imported from roles.json
    names += [r['project'] for r in con.execute("SELECT DISTINCT project FROM memberships WHERE project!='*'")]
    names += [r['project'] for r in con.execute("SELECT DISTINCT project FROM block_owners")]
    names += [r['project'] for r in con.execute("SELECT DISTINCT project FROM cli_memberships WHERE project!='*'")]
    names += list(enf['projects'])
    names += cli_setting(con, 'projects', []) or []
    for p in names:
        if p and p != '*':
            d['projects'].setdefault(p, _empty_project(discs))
    every_viewer = []

    def add(lst, login):
        if login not in lst:
            lst.append(login)

    for u in con.execute("SELECT * FROM users WHERE status!='disabled' AND unix_login IS NOT NULL "
                         "AND unix_login!='' ORDER BY id"):
        u = dict(u)
        login = u['unix_login']
        for p, role in cli_roles_of_user(con, u, discs):
            base, _, q = role.partition('.')
            if role == 'cad_admin':
                add(d['cad_admin'], login)
                continue
            if base == 'flow_owner':
                add(d['flow_owner'].setdefault(q, []), login)
                continue
            if p == '*':                                     # CAD Member / '*' CLI viewer: every project
                if role == 'viewer':
                    every_viewer.append(login)
                continue
            pr = d['projects'].setdefault(p, _empty_project(discs))
            if base == 'discipline_lead':
                add(pr['discipline_lead'].setdefault(q, []), login)
            elif base == 'block_owner':
                add(pr['block_owner'].setdefault(q, []), login)
            else:
                add(pr.setdefault(base, []), login)
    for login in every_viewer:
        for pr in d['projects'].values():
            add(pr['viewer'], login)
    for pr in d['projects'].values():
        for k, v in pr.items():
            if isinstance(v, list):
                v.sort()
            else:
                for vv in v.values():
                    vv.sort()
    d['cad_admin'].sort()
    return d


def load_roles_dict(path=None):
    """to_roles_dict of the identity DB at path (or db_path()); None when it does not exist."""
    con = connect(path, create=False)
    if con is None:
        return None
    try:
        return to_roles_dict(con)
    finally:
        con.close()


# ── CLI role grants (cbflow flow access grant / revoke) ───────────────────
def grant_cli_role(con, login, role, project=None, disc=None, block=None, by=''):
    """Record a CLI role grant in the identity DB. Returns (changed, note)."""
    u, created = ensure_cli_user(con, login, by)
    uid = u['id']
    note = f'new CLI-only user {u["email"]}' if created else ''
    if role == 'cad_admin':
        have = {m['role'] for m in memberships(con, uid) if m['project'] == '*'}
        if have & {'super_admin', 'cad_manager'}:
            return False, note
        add_membership(con, uid, '*', 'cad_manager')
    elif role == 'flow_owner':
        if any(c['role'] == 'flow_owner' and c['qualifier'] == disc for c in cli_memberships(con, uid)):
            return False, note
        add_cli_membership(con, uid, 'flow_owner', '*', disc, by)
    elif role in ('viewer', 'grant_read'):
        if any(c['role'] == role and c['project'] == project for c in cli_memberships(con, uid)):
            return False, note
        add_cli_membership(con, uid, role, project, '', by)
    elif role == 'chip_lead' or role == 'engineer':
        if any(m['role'] == role and m['project'] == project for m in memberships(con, uid)):
            return False, note
        add_membership(con, uid, project, role)
    elif role == 'discipline_lead':
        if any(m['role'] == 'domain_lead' and m['project'] == project and m['discipline'] == disc
               for m in memberships(con, uid)):
            return False, note
        add_membership(con, uid, project, 'domain_lead', disc)
    elif role == 'block_owner':
        if any(b['project'] == project and b['block'] == block and b['kind'] == 'owner'
               for b in block_rows(con, uid=uid)):
            return False, note
        set_block(con, project, block, uid, 'owner')
    else:
        raise ValueError(f'unknown role {role!r}')
    audit(con, by or 'cli', 'cli_grant', u['email'], {'role': role, 'project': project or '', 'disc': disc or '',
                                                       'block': block or '', 'unix_login': login})
    return True, note


def revoke_cli_role(con, login, role, project=None, disc=None, block=None, by=''):
    """Remove the identity-DB rows behind a CLI role. Returns (changed, note)."""
    u = user_by_login_any(con, login)
    if not u:
        return False, f'{login} is not linked to any identity'
    uid, n = u['id'], 0
    note = ''
    if role == 'cad_admin':
        if any(m['role'] == 'super_admin' for m in memberships(con, uid)):
            raise ValueError(f'{login} is the Super Admin ({u["email"]}) — managed in SmartGrid, not revoked here')
        n = con.execute("DELETE FROM memberships WHERE user_id=? AND project='*' AND role='cad_manager'",
                        (uid,)).rowcount
    elif role == 'flow_owner':
        n = remove_cli_membership(con, uid, 'flow_owner', '*', disc)
    elif role in ('viewer', 'grant_read'):
        n = remove_cli_membership(con, uid, role, project, '')
        if role == 'viewer':
            n += con.execute("DELETE FROM memberships WHERE user_id=? AND project=? AND role='project_manager'",
                             (uid, project)).rowcount
    elif role in ('chip_lead', 'engineer'):
        n = con.execute('DELETE FROM memberships WHERE user_id=? AND project=? AND role=?',
                        (uid, project, role)).rowcount
    elif role == 'discipline_lead':
        doms = [k for k, v in DOMAIN_TO_CLI.items() if v == disc]
        n = con.execute(f'DELETE FROM memberships WHERE user_id=? AND project=? AND role=\'domain_lead\' AND '
                        f'discipline IN ({",".join("?" * len(doms))})', (uid, project, *doms)).rowcount
        if any(m['role'] == 'project_lead' and m['project'] == project for m in memberships(con, uid)):
            note = f'{login} still holds discipline_lead.{disc} through Project Lead (SmartGrid)'
    elif role == 'block_owner':
        n = con.execute("DELETE FROM block_owners WHERE user_id=? AND project=? AND block=? AND kind='owner'",
                        (uid, project, block)).rowcount
    else:
        raise ValueError(f'unknown role {role!r}')
    if n:
        audit(con, by or 'cli', 'cli_revoke', u['email'], {'role': role, 'project': project or '',
                                                            'disc': disc or '', 'block': block or ''})
    return bool(n), note


# ── seeding from roles.json ───────────────────────────────────────────────
def _logins(names):
    return [n for n in (names or []) if isinstance(n, str) and n]


def import_roles_json(con, data, links=None, by='migrate'):
    """Merge a roles.json dict into the identity DB (idempotent). links:
    {unix_login: email} links an existing SmartGrid user to a login first.
    Returns a list of report lines."""
    rep = []
    for login, email in (links or {}).items():
        u = user(con, email=email)
        if not u:
            rep.append(f'link {login} <-> {email}: no such SmartGrid user (skipped)')
            continue
        other = user_by_login_any(con, login)
        if other and other['id'] != u['id']:
            if is_placeholder(other):           # a CLI-only placeholder hands its rows over
                for t in ('memberships', 'block_owners', 'cli_memberships'):
                    con.execute(f'UPDATE OR IGNORE {t} SET user_id=? WHERE user_id=?', (u['id'], other['id']))
                    con.execute(f'DELETE FROM {t} WHERE user_id=?', (other['id'],))
                con.execute("UPDATE users SET unix_login=NULL, status='disabled', updated=? WHERE id=?",
                            (now(), other['id']))
            else:
                rep.append(f'link {login} <-> {email}: {login} already linked to {other["email"]} (skipped)')
                continue
        if u.get('unix_login') != login:
            con.execute('UPDATE users SET unix_login=?, updated=? WHERE id=?', (login, now(), u['id']))
            audit(con, by, 'unix_login', email, {'unix_login': login, 'via': 'migration link'})
        rep.append(f'linked {email} <-> unix login {login}')
    discs = tuple((data.get('flow_owner') or {}).keys())
    for login in _logins(data.get('cad_admin')):
        ch, note = grant_cli_role(con, login, 'cad_admin', by=by)
        rep.append(f'cad_admin {login}: ' + ('added' if ch else 'already held') + (f' ({note})' if note else ''))
    for disc in discs:
        for login in _logins((data.get('flow_owner') or {}).get(disc)):
            ch, note = grant_cli_role(con, login, 'flow_owner', disc=disc, by=by)
            rep.append(f'flow_owner.{disc} {login}: ' + ('added' if ch else 'already held'))
    for proj, pr in sorted((data.get('projects') or {}).items()):
        plist = cli_setting(con, 'projects', []) or []
        if proj not in plist:
            set_cli_setting(con, 'projects', sorted(plist + [proj]), by)
        for role in ('chip_lead', 'engineer', 'viewer', 'grant_read'):
            for login in _logins(pr.get(role)):
                ch, note = grant_cli_role(con, login, role, proj, by=by)
                rep.append(f'{proj} {role} {login}: ' + ('added' if ch else 'already held')
                           + (f' ({note})' if note else ''))
        for disc, names in (pr.get('discipline_lead') or {}).items():
            for login in _logins(names):
                if disc not in DISCIPLINES:
                    rep.append(f'{proj} discipline_lead.{disc} {login}: not a SmartGrid domain (skipped)')
                    continue
                ch, note = grant_cli_role(con, login, 'discipline_lead', proj, disc, by=by)
                rep.append(f'{proj} discipline_lead.{disc} {login}: ' + ('added' if ch else 'already held')
                           + (f' ({note})' if note else ''))
        for blk, names in (pr.get('block_owner') or {}).items():
            for login in _logins(names):
                ch, note = grant_cli_role(con, login, 'block_owner', proj, block=blk, by=by)
                rep.append(f'{proj} block_owner.{blk} {login}: ' + ('added' if ch else 'already held'))
    e = data.get('enforce') or {}
    cur = cli_setting(con, 'enforce', None)
    if cur is None:
        set_cli_setting(con, 'enforce', {'default': bool(e.get('default', False)),
                                         'framework': bool(e.get('framework', False)),
                                         'projects': {k: bool(v) for k, v in (e.get('projects') or {}).items()}}, by)
        rep.append(f'enforce: {json.dumps(enforce_settings(con))}')
    return rep


# ── backups ───────────────────────────────────────────────────────────────
def backup_file(src, keep=None, tag=None):
    """SQLite online backup of src to <dir>/backup/<name>.<ts>.db; keeps the
    newest `keep` copies of that DB. Returns the backup path."""
    if not os.path.isfile(src):
        raise IdentityError(f'{src} does not exist')
    bdir = os.path.join(os.path.dirname(src), 'backup')
    os.makedirs(bdir, mode=0o700, exist_ok=True)
    base = os.path.splitext(os.path.basename(src))[0]
    ts = tag or datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    dst = os.path.join(bdir, f'{base}.{ts}.db')
    s = sqlite3.connect(src, timeout=10)
    d = sqlite3.connect(dst)
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()
    os.chmod(dst, 0o600)
    if keep:
        olds = sorted(glob.glob(os.path.join(bdir, f'{base}.*.db')))
        for f in olds[:-int(keep)]:
            os.remove(f)
    return dst


def daily_backup(src, keep):
    """One backup per calendar day (the server calls this on start)."""
    if not os.path.isfile(src):
        return None
    base = os.path.splitext(os.path.basename(src))[0]
    today = datetime.date.today().strftime('%Y%m%d')
    if glob.glob(os.path.join(os.path.dirname(src), 'backup', f'{base}.{today}-*.db')):
        return None
    return backup_file(src, keep)


def copy_file(src, dst):
    shutil.copy2(src, dst)
