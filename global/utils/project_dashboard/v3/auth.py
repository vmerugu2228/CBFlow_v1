"""SmartGrid v3 authentication — passwords, sessions, CSRF, login rate limit,
invites and the Super Admin bootstrap.

  passwords   pbkdf2-sha256, 310 000 iterations, 16-byte per-user salt;
              at least 12 characters
  sessions    a random token (secrets) in the HttpOnly SameSite=Strict cookie
              sg3_session (Secure under TLS), stored only as its sha256;
              idle 8 h, absolute 7 days; one CSRF token per session, required
              as X-CSRF-Token on every POST
  pre-login   a random token in the HttpOnly cookie sg3_pre, echoed into the
              page; login / invite POSTs must send it as X-CSRF-Token
  rate limit  5 failed logins per email or per IP in 15 minutes lock both out
  invites     one-time links (7 days), stored as sha256; the setup link of
              the Super Admin is an invite with purpose 'setup'

Passwords and tokens are never logged; only the one-time bootstrap / invite
links are shown, by design, to the terminal / the inviter.
"""
import hashlib
import hmac
import json
import secrets

from . import store

ITERATIONS = 310_000
MIN_PASSWORD = 12
FAIL_WINDOW_S = 15 * 60
FAIL_MAX = 5
COOKIE = 'sg3_session'
PRE_COOKIE = 'sg3_pre'


class AuthError(Exception):
    """Shown to the user as is (never includes a secret)."""


# ── passwords ─────────────────────────────────────────────────────────────
def hash_password(pw, salt=None, iterations=ITERATIONS):
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac('sha256', pw.encode(), salt, iterations)
    return f'pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}'


def verify_password(pw, stored):
    try:
        algo, it, salt, dk = (stored or '').split('$')
        if algo != 'pbkdf2_sha256':
            return False
        got = hashlib.pbkdf2_hmac('sha256', (pw or '').encode(), bytes.fromhex(salt), int(it))
        return hmac.compare_digest(got.hex(), dk)
    except (ValueError, TypeError):
        return False


def check_password_rules(pw, email=''):
    if not isinstance(pw, str) or len(pw) < MIN_PASSWORD:
        raise AuthError(f'the password needs at least {MIN_PASSWORD} characters')
    if len(pw) > 256:
        raise AuthError('the password is too long')
    if email and pw.lower() == email.lower():
        raise AuthError('the password must not be the email address')


_DUMMY = hash_password('x' * 16, salt=b'\0' * 16)


# ── rate limit ────────────────────────────────────────────────────────────
def locked(con, email, ip):
    t = store.now() - FAIL_WINDOW_S
    n_e = con.execute('SELECT COUNT(*) FROM login_failures WHERE email=? AND at>?', (email, t)).fetchone()[0]
    n_i = con.execute('SELECT COUNT(*) FROM login_failures WHERE ip=? AND at>?', (ip, t)).fetchone()[0]
    return n_e >= FAIL_MAX or n_i >= FAIL_MAX


def _fail(con, email, ip, why):
    con.execute('INSERT INTO login_failures(email, ip, at) VALUES (?,?,?)', (email, ip, store.now()))
    store.audit(con, email, 'login_failed', email, {'why': why}, ip)


# ── sessions ──────────────────────────────────────────────────────────────
def create_session(con, uid, ip=''):
    tok, csrf = store.new_token(), secrets.token_urlsafe(24)
    t = store.now()
    con.execute('INSERT INTO sessions(token_hash, user_id, csrf, created, last_seen, ip) VALUES (?,?,?,?,?,?)',
                (store.sha256(tok), uid, csrf, t, t, ip or ''))
    return tok, csrf


def session(con, token, touch=True):
    """(session row, user) for a live session token, else (None, None)."""
    if not token or len(token) > 200:
        return None, None
    h = store.sha256(token)
    r = con.execute('SELECT * FROM sessions WHERE token_hash=?', (h,)).fetchone()
    if not r:
        return None, None
    t = store.now()
    if t - r['last_seen'] > store.IDLE_S or t - r['created'] > store.ABSOLUTE_S:
        con.execute('DELETE FROM sessions WHERE token_hash=?', (h,))
        return None, None
    u = store.user(con, uid=r['user_id'])
    if not u or u['status'] != 'active':
        con.execute('DELETE FROM sessions WHERE token_hash=?', (h,))
        return None, None
    if touch and t - r['last_seen'] > 30:
        con.execute('UPDATE sessions SET last_seen=? WHERE token_hash=?', (t, h))
    return dict(r), u


def end_session(con, token):
    con.execute('DELETE FROM sessions WHERE token_hash=?', (store.sha256(token or ''),))


def end_user_sessions(con, uid):
    con.execute('DELETE FROM sessions WHERE user_id=?', (uid,))


def csrf_ok(sess, header):
    return bool(sess and header) and hmac.compare_digest(str(sess['csrf']), str(header))


def login(con, email, password, ip=''):
    """(token, csrf, user) or AuthError (one message for every failure)."""
    email = (email or '').strip().lower()
    if locked(con, email, ip):
        store.audit(con, email, 'login_locked', email, {}, ip)
        raise AuthError('too many failed sign-ins — try again in 15 minutes')
    u = store.user(con, email=email)
    if not u or not u['pw_hash']:
        verify_password(password, _DUMMY)               # same work for unknown users
        _fail(con, email, ip, 'unknown user or no password')
        raise AuthError('wrong email or password')
    if not verify_password(password, u['pw_hash']):
        _fail(con, email, ip, 'bad password')
        raise AuthError('wrong email or password')
    if u['status'] != 'active':
        _fail(con, email, ip, f'status {u["status"]}')
        raise AuthError('this account is not active')
    tok, csrf = create_session(con, u['id'], ip)
    store.audit(con, email, 'login', email, {}, ip)
    return tok, csrf, u


def change_password(con, uid, old, new, ip=''):
    u = store.user(con, uid=uid)
    if not u or not verify_password(old, u['pw_hash']):
        raise AuthError('the current password is wrong')
    check_password_rules(new, u['email'])
    con.execute('UPDATE users SET pw_hash=?, must_change=0, updated=? WHERE id=?',
                (hash_password(new), store.now(), uid))
    store.audit(con, u['email'], 'password_changed', u['email'], {}, ip)


# ── invites ───────────────────────────────────────────────────────────────
def create_invite(con, inviter_uid, email, project, role, discipline='', blocks=(), purpose='invite'):
    """The raw one-time token (shown once to the inviter); stored as sha256."""
    email = store.norm_email(email)
    if role not in store.ROLES:
        raise AuthError(f'unknown role {role!r}')
    if role in store.GLOBAL_ROLES:
        project = '*'
    try:
        discs = store.split_disciplines(discipline)        # one or several domains ('RTL,DV')
    except ValueError as e:
        raise AuthError(str(e))
    if role == 'domain_lead' and not discs:
        raise AuthError('a Domain Lead invite needs a discipline')
    discipline = ','.join(discs)
    tok = store.new_token()
    t = store.now()
    # a newer invite for the same email / project / role replaces older unused ones
    con.execute('UPDATE invites SET used_at=? WHERE email=? AND project=? AND role=? AND used_at IS NULL',
                (t, email, project, role))
    con.execute('INSERT INTO invites(token_hash, purpose, email, project, role, discipline, blocks, inviter, '
                'created, expires) VALUES (?,?,?,?,?,?,?,?,?,?)',
                (store.sha256(tok), purpose, email, project, role, discipline or '', json.dumps(list(blocks or [])),
                 inviter_uid, t, t + store.INVITE_S))
    return tok


def create_reset(con, issuer_uid, email):
    """One-time password-reset link (core.identity_db.create_reset): using it
    sets a new password and ends the account's other sessions; roles and
    blocks are untouched."""
    from core import identity_db
    try:
        return identity_db.create_reset(con, issuer_uid, email)
    except ValueError as e:
        raise AuthError(str(e))


def invite(con, token):
    """The live invite row for a token, else None."""
    if not token or len(token) > 200:
        return None
    r = con.execute('SELECT * FROM invites WHERE token_hash=?', (store.sha256(token),)).fetchone()
    if not r or r['used_at'] or store.now() > r['expires']:
        return None
    return dict(r)


def accept_invite(con, token, name, password, ip=''):
    """Activate (or extend) the invited user; returns the user. Single use."""
    inv = invite(con, token)
    if not inv:
        raise AuthError('this invite link is invalid, used or expired')
    check_password_rules(password, inv['email'])
    t = store.now()
    cur = con.execute('UPDATE invites SET used_at=? WHERE id=? AND used_at IS NULL', (t, inv['id']))
    if cur.rowcount != 1:
        raise AuthError('this invite link is invalid, used or expired')
    u = store.user(con, email=inv['email'])
    if u and u['status'] == 'disabled':
        raise AuthError('this account is disabled — ask your Chip Lead / Super Admin')
    if inv['purpose'] == 'reset':
        if not u:
            raise AuthError('this reset link is for an account that no longer exists')
        con.execute("UPDATE users SET pw_hash=?, status='active', must_change=0, updated=? WHERE id=?",
                    (hash_password(password), t, u['id']))
        end_user_sessions(con, u['id'])                 # every other device signs in again
        store.audit(con, u['email'], 'password_reset', u['email'], {'issued_by': inv['inviter']}, ip)
        return store.user(con, uid=u['id'])
    if u and u['status'] == 'active' and inv['purpose'] == 'invite':
        # an existing user joining another project keeps their password
        if not verify_password(password, u['pw_hash']):
            raise AuthError('you already have an account: enter your current password to accept')
    elif u:
        con.execute("UPDATE users SET pw_hash=?, status='active', name=COALESCE(NULLIF(?,''), name), must_change=0, "
                    'updated=? WHERE id=?', (hash_password(password), (name or '').strip()[:120], t, u['id']))
    else:
        con.execute("INSERT INTO users(email, name, pw_hash, status, must_change, created, updated) "
                    "VALUES (?,?,?,'active',0,?,?)", (inv['email'], (name or '').strip()[:120],
                                                     hash_password(password), t, t))
    u = store.user(con, email=inv['email'])
    for d in (store.split_disciplines(inv['discipline']) or ['']):     # one membership per domain
        store.add_membership(con, u['id'], inv['project'], inv['role'], d, inv['inviter'])
    for b in json.loads(inv['blocks'] or '[]'):
        store.set_block(con, inv['project'], b, u['id'], 'owner', inv['inviter'])
    store.audit(con, u['email'], 'invite_accepted', u['email'],
                {'project': inv['project'], 'role': inv['role'], 'purpose': inv['purpose']}, ip)
    return u


# ── bootstrap ─────────────────────────────────────────────────────────────
def bootstrap(con):
    """On every start: when no ACTIVE Super Admin exists, (re)create
    varun@smartsocs.com as invited and return a fresh one-time setup token
    (older setup links are revoked). None when a Super Admin is active."""
    r = con.execute("SELECT u.* FROM users u JOIN memberships m ON m.user_id=u.id "
                    "WHERE m.role='super_admin' AND u.status='active'").fetchone()
    if r:
        return None
    email = store.SUPER_ADMIN_EMAIL
    u = store.user(con, email=email)
    t = store.now()
    if not u:
        con.execute("INSERT INTO users(email, name, status, created, updated) VALUES (?,?,'invited',?,?)",
                    (email, 'Super Admin', t, t))
        u = store.user(con, email=email)
        store.audit(con, 'system', 'bootstrap_super_admin', email, {})
    elif u['status'] == 'disabled':
        return None                                     # a deliberate disable is honoured
    con.execute("UPDATE invites SET used_at=? WHERE email=? AND purpose='setup' AND used_at IS NULL", (t, email))
    tok = create_invite(con, None, email, '*', 'super_admin', purpose='setup')
    store.audit(con, 'system', 'setup_link_issued', email, {})
    return tok
