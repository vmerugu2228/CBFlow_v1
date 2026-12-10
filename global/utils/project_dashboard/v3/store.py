"""SmartGrid v3 store — a thin wrapper over the two CBflow databases:

  identity DB (site-wide)      global/utils/core/identity_db.py
      users, memberships, block ownership, invites, sessions, login failures,
      audit (+ the CLI roles core/access.py reads)
  process DB (one per project) global/utils/core/process_db.py
      approval requests + events, settings (agent mode, gate modes, restricted
      blocks), discipline-stage status history

The API is the one the v3 server (auth / policy / approvals / viewas) and the
MCP base used with the old single store: `connect()` returns a connection
whose `execute()` reads every table by its plain name — the identity tables
directly, the process tables through TEMP views over the attached per-project
process DBs (UNION ALL) — and routes writes to the right DB: an INSERT by its
project (request_events by their request), an UPDATE / DELETE to every
attached process DB (only the matching rows change).

Locations: identity DB $CBFLOW_IDENTITY_DB | $CBFLOW_SG3_DB (legacy test
override) | flow(identity,db); process DBs $CBFLOW_PROCESS_DB_DIR |
<project(race,db_path)>/<project>_process.db. Secrets are never stored in clear:
passwords as pbkdf2-sha256 (auth.py), session and invite tokens as sha256 hex.
Standard library only; importing has no side effects.
"""
import os
import re
import sys
import time

_UTILS = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
if _UTILS not in sys.path:
    sys.path.insert(0, _UTILS)

from core import identity_db as _id  # noqa: E402
from core import process_db as _pd  # noqa: E402

# ── identity (re-exported) ────────────────────────────────────────────────
SCHEMA_VERSION = _id.SCHEMA_VERSION
SUPER_ADMIN = _id.SUPER_ADMIN
ROLES = _id.ROLES
ROLE_LABEL = _id.ROLE_LABEL
GLOBAL_ROLES = _id.GLOBAL_ROLES
TECH_ROLES = _id.TECH_ROLES
FULL_CHIP_ROLES = _id.FULL_CHIP_ROLES
DISCIPLINES = _id.DISCIPLINES
DISCIPLINE_LABEL = _id.DISCIPLINE_LABEL
SUPER_ADMIN_EMAIL = _id.SUPER_ADMIN_EMAIL
IDLE_S, ABSOLUTE_S, INVITE_S = _id.IDLE_S, _id.ABSOLUTE_S, _id.INVITE_S
now, sha256, new_token, iso = _id.now, _id.sha256, _id.new_token, _id.iso
norm_email, user, user_by_unix, memberships = _id.norm_email, _id.user, _id.user_by_unix, _id.memberships
split_disciplines, add_membership, remove_membership = _id.split_disciplines, _id.add_membership, _id.remove_membership
block_rows, set_block, audit = _id.block_rows, _id.set_block, _id.audit

# ── process (re-exported) ─────────────────────────────────────────────────
REQUEST_KINDS, STATUSES = _pd.REQUEST_KINDS, _pd.STATUSES
AUTO_ELIGIBLE, CLASS_LABEL, NEVER_AUTO, CLASS_MAP = _pd.AUTO_ELIGIBLE, _pd.CLASS_LABEL, _pd.NEVER_AUTO, _pd.CLASS_MAP
APPROVAL_VALID_S = _pd.APPROVAL_VALID_S
GATE_MODES, GATE_KINDS, GATE_DEFAULT = _pd.GATE_MODES, _pd.GATE_KINDS, _pd.GATE_DEFAULT
setting, set_setting, agent_settings = _pd.setting, _pd.set_setting, _pd.agent_settings
gate_modes, set_gate_mode = _pd.gate_modes, _pd.set_gate_mode
tapeout_exits, args_hash, classify, run_context = _pd.tapeout_exits, _pd.args_hash, _pd.classify, _pd.run_context
flow_discipline, new_request_id, insert_request = _pd.flow_discipline, _pd.new_request_id, _pd.insert_request
add_event, request, agent_steps = _pd.add_event, _pd.request, _pd.agent_steps
check_agent_approval, pending_agent_request = _pd.check_agent_approval, _pd.pending_agent_request
requests_where, events, approved_step_users, update_payload = (_pd.requests_where, _pd.events,
                                                               _pd.approved_step_users, _pd.update_payload)
stage_history = _pd.stage_history


def consume(con, rid, label='agent', text=''):
    _pd.consume(con, rid, label, text)


def cbflow_root():
    return os.environ.get('CBFLOW_ROOT') or os.path.realpath(
        os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))


def db_path():
    """The identity DB (the store's main DB)."""
    return _id.db_path()


def process_db_path(project):
    return _pd.db_path(project)


def exists(path=None):
    return _id.exists(path)


# ── the routing connection ────────────────────────────────────────────────
_PROC = _pd.TABLES
_WRITE = re.compile(r'^\s*(?P<verb>INSERT(?:\s+OR\s+\w+)?\s+INTO|UPDATE(?:\s+OR\s+\w+)?|DELETE\s+FROM)\s+'
                    r'(?P<table>\w+)\b', re.I)
_MENTION = re.compile(r'\b(' + '|'.join(_PROC) + r')\b')
_KEY_COL = {'requests': 'project', 'settings': 'project', 'stage_status': 'project', 'request_events': 'request_id'}
RESCAN_S = 2.0


class _Result:
    def __init__(self, rowcount=0, lastrowid=None):
        self.rowcount, self.lastrowid = rowcount, lastrowid

    def fetchone(self):
        return None

    def fetchall(self):
        return []

    def __iter__(self):
        return iter(())


def _split_top(s):
    """Split a parenthesised SQL list at top-level commas."""
    out, depth, cur, q = [], 0, '', None
    for ch in s:
        if q:
            cur += ch
            if ch == q:
                q = None
            continue
        if ch in "'\"":
            q = ch
        elif ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        if ch == ',' and depth == 0:
            out.append(cur.strip())
            cur = ''
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


class StoreCon:
    """sqlite3-like connection over the identity DB (main) + attached process DBs."""

    def __init__(self, path):
        self._c = _id.connect(path)
        self._alias = {}                      # project -> schema alias
        self._scan_at = 0.0
        for t in _PROC:
            self._c.execute(_pd.TABLE_DDL[t].format(s='temp._e_'))
        self._views()
        self.refresh(force=True)

    # sqlite3.Connection passthrough
    def __getattr__(self, name):
        return getattr(self._c, name)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def close(self):
        try:
            self._c.close()
        except Exception:
            pass

    # process DBs
    def _views(self):
        for t in _PROC:
            cols = ', '.join(_pd.COLUMNS[t])
            parts = [f'SELECT {cols} FROM temp._e_{t}'] + [f'SELECT {cols} FROM {a}.{t}'
                                                           for a in self._alias.values()]
            self._c.execute(f'DROP VIEW IF EXISTS temp.{t}')
            self._c.execute(f'CREATE TEMP VIEW {t} AS ' + ' UNION ALL '.join(parts))

    def attach(self, project, create=False):
        """Attach the project's process DB (created when create); its alias or None."""
        if project in self._alias:
            return self._alias[project]
        path = _pd.db_path(project)
        if not os.path.isfile(path):
            if not create:
                return None
            _pd.connect(path=path).close()
        alias = f'p{len(self._alias)}'
        self._c.execute(f'ATTACH DATABASE ? AS {alias}', (path,))
        _pd.ensure_schema(self._c, alias)
        self._alias[project] = alias
        self._views()
        return alias

    def refresh(self, force=False):
        """Attach process DBs that appeared (another connection created them):
        the candidate list is re-read every RESCAN_S; existence is checked on
        every call (a few stat()s)."""
        t = time.time()
        if force or t - self._scan_at >= RESCAN_S:
            self._scan_at = t
            cands = {}
            for p in _pd.known_projects():
                try:
                    cands[p] = _pd.db_path(p)
                except _pd.ProcessDBError:
                    continue
            self._cands = cands
        for p, path in getattr(self, '_cands', {}).items():
            if p not in self._alias and os.path.isfile(path):
                self.attach(p, create=False)

    def projects(self):
        return dict(self._alias)

    def process_con(self, project):
        """A plain connection to one project's process DB (created)."""
        return _pd.connect(project)

    # SQL
    def execute(self, sql, params=()):
        m = _WRITE.match(sql)
        if m and m.group('table') in _PROC:
            return self._write(sql, params, m)
        if _MENTION.search(sql):
            self.refresh()
        return self._c.execute(sql, params)

    def _qualify(self, sql, m, alias):
        return sql[:m.start('table')] + f'{alias}.' + sql[m.start('table'):]

    def _write(self, sql, params, m):
        table, verb = m.group('table'), m.group('verb').upper()
        if verb.startswith('INSERT'):
            key = self._insert_key(sql, params, m, table)
            if table == 'request_events':
                self.refresh(force=True)
                r = self._c.execute('SELECT project FROM requests WHERE id=?', (key,)).fetchone()
                if not r:
                    raise LookupError(f'request {key} is in no process DB')
                key = r['project']
            alias = self.attach(key, create=True)
            return self._c.execute(self._qualify(sql, m, alias), params)
        self.refresh()
        n = 0
        for alias in list(self._alias.values()):
            n += self._c.execute(self._qualify(sql, m, alias), params).rowcount
        return _Result(n)

    def _insert_key(self, sql, params, m, table):
        rest = sql[m.end('table'):]
        mc = re.match(r'\s*\(([^)]*)\)\s*VALUES\s*\(', rest, re.S | re.I)
        if not mc:
            raise ValueError(f'unsupported INSERT into {table} (needs a column list and VALUES)')
        cols = [c.strip() for c in mc.group(1).split(',')]
        body, depth = '', 1
        for ch in rest[mc.end():]:
            depth += {'(': 1, ')': -1}.get(ch, 0)
            if depth == 0:
                break
            body += ch
        vals = _split_top(body)
        col = _KEY_COL[table]
        i = cols.index(col)
        if vals[i] != '?':
            return vals[i].strip("'\"")
        return params[sum(1 for v in vals[:i] if v == '?')]


def connect(path=None, create=True):
    """The store (identity DB + process DBs). create=False returns None when the
    identity DB does not exist (the MCP hook then behaves as without SmartGrid v3)."""
    path = path or db_path()
    if not os.path.isfile(path) and not create:
        return None
    return StoreCon(path)
