"""CBflow Core — the per-project process DB.

One SQLite DB per project, next to the project's RACE DBs:
    <project(race,db_path)>/<project>_process.db
($CBFLOW_PROCESS_DB_DIR/<project>_process.db overrides the directory; with only
the legacy SmartGrid v3 test override $CBFLOW_SG3_DB set, <its dir>/process/.)

Tables
  requests / request_events   approval requests (release, waiver, signoff,
                              access, ownership, stage, agent_action) + history
  settings                    per-project settings: agent mode / classes,
                              restricted blocks, approval-gate modes
                              (gate_mode.<kind> = off | warn | enforce)
  stage_status                discipline-stage status history (change-only rows)

Every function takes a connection whose SQL names the tables unqualified, so it
works on a plain process-DB connection and on the SmartGrid v3 store's routing
connection (v3/store.py) alike. Standard library only; importing has no side
effects.
"""
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time

SCHEMA_VERSION = 1
NAME_RE = re.compile(r'^[A-Za-z0-9_.-]{1,80}$')

REQUEST_KINDS = ('agent_action', 'release', 'waiver', 'access', 'ownership', 'signoff', 'stage')
STATUSES = ('pending', 'approved', 'rejected', 'cancelled', 'expired', 'auto-approved')
APPROVAL_VALID_S = 7 * 86400

# approval gates on CBflow commands (core/approval_gate.py)
GATE_MODES = ('off', 'warn', 'enforce')
GATE_KINDS = ('release', 'signoff', 'waiver')
GATE_DEFAULT = 'warn'

# ── agent action classes ───────────────────────────────────────────────────
AUTO_ELIGIBLE = ('analysis_write', 'run_launch', 'eco_repair', 'override_snippet')
CLASS_LABEL = {'analysis_write': 'Analysis writes (learned store, notes, specs)',
               'run_launch': 'Run launches in the workarea',
               'eco_repair': 'ECO / repair runs',
               'override_snippet': 'Override snippets (run-local override_config)',
               'release': 'Releases (exit / publish / override / promotion)',
               'waiver': 'Waivers', 'access': 'Access / ownership', 'framework': 'Framework config / commands',
               'library_tag': 'Library-tag changes / freeze', 'project_config': 'Project config edits',
               'tapeout': 'Anything at a tape-out exit (BTO / MTO)', 'other': 'Other actions'}
NEVER_AUTO = ('release', 'waiver', 'access', 'framework', 'library_tag', 'project_config', 'tapeout', 'other')
CLASS_MAP = {
    ('checklist', 'apply_override'): 'override_snippet', ('checklist', 'learn'): 'analysis_write',
    ('checklist', 'record_fix'): 'analysis_write',
    ('cmd-manager', 'scaffold'): 'framework', ('cmd-manager', 'edit'): 'framework',
    ('cmd-manager', 'retire'): 'framework', ('cmd-manager', 'test'): 'run_launch',
    ('config-manager', 'change'): 'project_config',
    ('drc-fix', 'run_fix'): 'eco_repair', ('drc-fix', 'record'): 'analysis_write',
    ('floorplan', 'probe_run'): 'run_launch', ('floorplan', 'refine'): 'override_snippet',
    ('flow-diagram', 'publish'): 'run_launch',
    ('flow-manager', 'new_version'): 'framework', ('flow-manager', 'cut'): 'framework',
    ('flow-manager', 'pin'): 'framework',
    ('library-manager', 'tag_op'): 'library_tag',
    ('lsf-manager', 'apply'): 'project_config', ('lsf-manager', 'close'): 'other',
    ('mmmc-manager', 'validate_run'): 'run_launch', ('mmmc-manager', 'rerun'): 'run_launch',
    ('openip', 'resolve'): 'analysis_write', ('openip', 'maintain'): 'other',
    ('project-kickoff', 'apply'): 'framework', ('project-kickoff', 'validate'): 'run_launch',
    ('reverse-engineering', 'skeleton'): 'analysis_write', ('reverse-engineering', 'regtb'): 'run_launch',
    ('reverse-engineering', 'runs'): 'run_launch',
    ('rfp2proposal', 'intake'): 'analysis_write', ('rfp2proposal', 'analysis'): 'analysis_write',
    ('rfp2proposal', 'answer'): 'analysis_write',
    ('rtl-timing', 'run_round'): 'run_launch', ('rtl-timing', 'new_version'): 'other',
    ('rtl2gds', 'launch'): 'release',
    ('spec2rtl', 'brief'): 'analysis_write', ('spec2rtl', 'scaffold'): 'analysis_write',
    ('spec2rtl', 'runs'): 'run_launch',
    ('timing-eco', 'run_eco'): 'eco_repair', ('timing-eco', 'record'): 'analysis_write',
    ('user-manager', 'grant'): 'access', ('user-manager', 'revoke'): 'access', ('user-manager', 'enforce'): 'access',
}
_NOT_HASHED = ('confirm', 'reason', 'approval_id')

# column order of every table (the v3 store's union views list them explicitly)
COLUMNS = {
    'requests': ('id', 'kind', 'project', 'block', 'discipline', 'title', 'payload', 'requester_id',
                 'requester_label', 'status', 'steps', 'step', 'agent_server', 'agent_tool', 'args_hash',
                 'action_class', 'decided_by', 'decided_label', 'decided_role', 'decided_at', 'consumed_at',
                 'created', 'updated'),
    'request_events': ('id', 'request_id', 'at', 'user_id', 'label', 'role', 'step', 'event', 'text'),
    'settings': ('project', 'key', 'value', 'updated_by', 'at'),
    'stage_status': ('id', 'project', 'block', 'phase', 'discipline', 'board', 'stage', 'status', 'evidence',
                     'approval_id', 'recorded_at', 'source'),
}
TABLE_DDL = {
    'requests': """CREATE TABLE IF NOT EXISTS {s}requests (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, project TEXT NOT NULL, block TEXT NOT NULL DEFAULT '',
  discipline TEXT NOT NULL DEFAULT '', title TEXT NOT NULL, payload TEXT NOT NULL DEFAULT '{{}}',
  requester_id INTEGER, requester_label TEXT NOT NULL DEFAULT '', status TEXT NOT NULL,
  steps TEXT NOT NULL DEFAULT '[]', step INTEGER NOT NULL DEFAULT 0,
  agent_server TEXT NOT NULL DEFAULT '', agent_tool TEXT NOT NULL DEFAULT '', args_hash TEXT NOT NULL DEFAULT '',
  action_class TEXT NOT NULL DEFAULT '', decided_by INTEGER, decided_label TEXT NOT NULL DEFAULT '',
  decided_role TEXT NOT NULL DEFAULT '', decided_at REAL, consumed_at REAL, created REAL NOT NULL, updated REAL NOT NULL)""",
    'request_events': """CREATE TABLE IF NOT EXISTS {s}request_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL, at REAL NOT NULL,
  user_id INTEGER, label TEXT NOT NULL DEFAULT '', role TEXT NOT NULL DEFAULT '', step INTEGER,
  event TEXT NOT NULL, text TEXT NOT NULL DEFAULT '')""",
    'settings': """CREATE TABLE IF NOT EXISTS {s}settings (
  project TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, updated_by INTEGER, at REAL NOT NULL,
  PRIMARY KEY (project, key))""",
    'stage_status': """CREATE TABLE IF NOT EXISTS {s}stage_status (
  id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL, block TEXT NOT NULL, phase TEXT NOT NULL,
  discipline TEXT NOT NULL DEFAULT '', board TEXT NOT NULL, stage TEXT NOT NULL, status TEXT NOT NULL,
  evidence TEXT NOT NULL DEFAULT '{{}}', approval_id TEXT NOT NULL DEFAULT '', recorded_at REAL NOT NULL,
  source TEXT NOT NULL DEFAULT '')""",
}
INDEX_DDL = ("CREATE INDEX IF NOT EXISTS {s}ix_req_proj ON requests(project, status)",
             "CREATE INDEX IF NOT EXISTS {s}ix_req_hash ON requests(args_hash, status)",
             "CREATE INDEX IF NOT EXISTS {s}ix_ev_req ON request_events(request_id)",
             "CREATE INDEX IF NOT EXISTS {s}ix_stage ON stage_status(project, block, phase, board, stage)")
TABLES = tuple(COLUMNS)


class ProcessDBError(Exception):
    """No process DB location for a project (message for the user)."""


def schema_sql(schema=''):
    s = f'{schema}.' if schema else ''
    out = [TABLE_DDL[t].format(s=s) for t in TABLES]
    out += [i.format(s=s) for i in INDEX_DDL]
    out.append(f'CREATE TABLE IF NOT EXISTS {s}meta (key TEXT PRIMARY KEY, value TEXT)')
    return ';\n'.join(out) + ';'


# ── location / connection ─────────────────────────────────────────────────
def cbflow_root():
    return os.environ.get('CBFLOW_ROOT') or os.path.realpath(
        os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))


def override_dir():
    """$CBFLOW_PROCESS_DB_DIR, else <dir of $CBFLOW_SG3_DB>/process (tests), else ''."""
    d = os.environ.get('CBFLOW_PROCESS_DB_DIR')
    if d:
        return d
    sg = os.environ.get('CBFLOW_SG3_DB')
    if sg and not os.environ.get('CBFLOW_IDENTITY_DB'):
        return os.path.join(os.path.dirname(sg), 'process')
    return ''


def race_dir(project):
    """project(race,db_path) of the project's config cascade (ProcessDBError if unset)."""
    from core import registry
    try:
        v = registry.project_value(project, 'race,db_path')
    except registry.RegistryError as e:
        raise ProcessDBError(f'{project}: {e}')
    if not v:
        raise ProcessDBError(f'project(race,db_path) is not set for {project} — no process DB location')
    return os.path.expandvars(os.path.expanduser(v))


def db_path(project):
    if not project or not NAME_RE.match(project):
        raise ProcessDBError(f'bad project name {project!r}')
    d = override_dir() or race_dir(project)
    return os.path.join(d, f'{project}_process.db')


def exists(project):
    try:
        return os.path.isfile(db_path(project))
    except ProcessDBError:
        return False


def known_projects():
    """Projects of master_projects.json plus any process DB in the override dir."""
    out = []
    try:
        from core.paths import get_master_projects_path
        p = get_master_projects_path()
        if p:
            with open(p) as fh:
                out = [x for x in json.load(fh).get('projects', {}) if NAME_RE.match(x)]
    except Exception:
        out = []
    d = override_dir()
    if d and os.path.isdir(d):
        for f in sorted(os.listdir(d)):
            if f.endswith('_process.db'):
                n = f[:-len('_process.db')]
                if NAME_RE.match(n) and n not in out:
                    out.append(n)
    return out


def ensure_schema(con, schema=''):
    con.executescript(schema_sql(schema))
    s = f'{schema}.' if schema else ''
    con.execute(f"INSERT OR REPLACE INTO {s}meta(key, value) VALUES('schema_version', ?)", (str(SCHEMA_VERSION),))
    con.execute(f"INSERT OR IGNORE INTO {s}meta(key, value) VALUES('kind', 'cbflow_process')")


def _prepare(path):
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    if not os.path.isfile(path):
        fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def connect(project=None, create=True, path=None):
    """A connection to the project's process DB (schema ensured). create=False
    returns None when it does not exist."""
    path = path or db_path(project)
    if not os.path.isfile(path):
        if not create:
            return None
        _prepare(path)
    con = sqlite3.connect(path, timeout=10, isolation_level=None, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA busy_timeout=10000')
    ensure_schema(con)
    return con


def now():
    return time.time()


def iso(ts):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(ts)) if ts else ''


# ── settings ──────────────────────────────────────────────────────────────
def setting(con, project, key, default=None):
    r = con.execute('SELECT value FROM settings WHERE project=? AND key=?', (project, key)).fetchone()
    if not r:
        return default
    try:
        return json.loads(r['value'])
    except ValueError:
        return default


def set_setting(con, project, key, value, by=None):
    con.execute('INSERT INTO settings(project, key, value, updated_by, at) VALUES (?,?,?,?,?) '
                'ON CONFLICT(project, key) DO UPDATE SET value=excluded.value, updated_by=excluded.updated_by, '
                'at=excluded.at', (project, key, json.dumps(value), by, now()))


def agent_settings(con, project):
    """{'mode': 'human'|'auto', 'classes': [allowed in Auto]} — Human by default;
    classes are always intersected with AUTO_ELIGIBLE."""
    mode = setting(con, project, 'agent_mode', 'human')
    classes = setting(con, project, 'agent_auto_classes', []) or []
    return {'mode': 'auto' if mode == 'auto' else 'human',
            'classes': [c for c in classes if c in AUTO_ELIGIBLE and c not in NEVER_AUTO]}


def gate_modes(con, project):
    """{kind: off | warn | enforce} — warn by default (con None: the defaults)."""
    out = {}
    for k in GATE_KINDS:
        v = setting(con, project, f'gate_mode.{k}', GATE_DEFAULT) if con is not None else GATE_DEFAULT
        out[k] = v if v in GATE_MODES else GATE_DEFAULT
    return out


def set_gate_mode(con, project, kind, mode, by=None):
    if kind not in GATE_KINDS:
        raise ValueError(f'gate kind is one of {", ".join(GATE_KINDS)}')
    if mode not in GATE_MODES:
        raise ValueError(f'gate mode is one of {", ".join(GATE_MODES)}')
    set_setting(con, project, f'gate_mode.{kind}', mode, by)


# ── requests ──────────────────────────────────────────────────────────────
def new_request_id():
    return 'R' + time.strftime('%y%m%d') + '-' + secrets.token_hex(3)


def add_event(con, rid, event, text='', user_id=None, label='', role='', step=None):
    con.execute('INSERT INTO request_events(request_id, at, user_id, label, role, step, event, text) '
                'VALUES (?,?,?,?,?,?,?,?)', (rid, now(), user_id, label, role, step, event, text or ''))


def insert_request(con, kind, project, title, steps, payload=None, block='', discipline='', requester_id=None,
                   requester_label='', status='pending', server='', tool='', ahash='', action_class=''):
    rid = new_request_id()
    t = now()
    con.execute('INSERT INTO requests(id, kind, project, block, discipline, title, payload, requester_id, '
                'requester_label, status, steps, step, agent_server, agent_tool, args_hash, action_class, created, '
                'updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,0,?,?,?,?,?,?)',
                (rid, kind, project, block or '', discipline or '', title[:300],
                 json.dumps(payload or {}, default=str), requester_id, requester_label, status,
                 json.dumps(steps), server, tool, ahash, action_class, t, t))
    add_event(con, rid, 'created', label=requester_label, user_id=requester_id)
    return rid


def _row(r):
    d = dict(r)
    d['payload'] = json.loads(d['payload'] or '{}')
    d['steps'] = json.loads(d['steps'] or '[]')
    return d


def request(con, rid):
    r = con.execute('SELECT * FROM requests WHERE id=?', (rid,)).fetchone()
    return _row(r) if r else None


def requests_where(con, project=None, kind=None, status=None, block=None, limit=None, order='created DESC'):
    q, a = 'SELECT * FROM requests WHERE 1=1', []
    for col, v in (('project', project), ('kind', kind), ('status', status), ('block', block)):
        if v is not None:
            q += f' AND {col}=?'
            a.append(v)
    q += ' ORDER BY ' + ('created DESC' if order == 'created DESC' else 'created')
    if limit:
        q += f' LIMIT {int(limit)}'
    return [_row(r) for r in con.execute(q, a)]


def events(con, rid):
    return [dict(e) for e in con.execute('SELECT * FROM request_events WHERE request_id=? ORDER BY at, id', (rid,))]


def approved_step_users(con, rid):
    return {r['user_id'] for r in con.execute(
        "SELECT user_id FROM request_events WHERE request_id=? AND event='approved_step'", (rid,))}


def update_payload(con, rid, payload):
    con.execute('UPDATE requests SET payload=?, updated=? WHERE id=?', (json.dumps(payload, default=str), now(), rid))


def consume(con, rid, label='agent', text=''):
    con.execute('UPDATE requests SET consumed_at=?, updated=? WHERE id=? AND consumed_at IS NULL', (now(), now(), rid))
    add_event(con, rid, 'consumed', text, label=label)


def pending_agent_request(con, ahash):
    r = con.execute("SELECT id FROM requests WHERE kind='agent_action' AND status='pending' AND args_hash=? "
                    "ORDER BY created DESC LIMIT 1", (ahash,)).fetchone()
    return r['id'] if r else None


# ── agent actions (the MCP hook) ──────────────────────────────────────────
def tapeout_exits():
    """TAPEOUT_MILESTONES of the PD release_config, always including BTO / MTO
    (a lookup failure only makes the set stricter, never looser)."""
    out = {'BTO', 'MTO'}
    try:
        import glob
        ver = os.environ.get('FLOW_CONFIG_VERSION', '')
        pats = [os.path.join(cbflow_root(), 'PD', 'config', 'flow', ver, 'release_config.tcl')] if ver else []
        pats += sorted(glob.glob(os.path.join(cbflow_root(), 'PD', 'config', 'flow', 'v*', 'release_config.tcl')))
        for p in pats:
            if os.path.isfile(p):
                with open(p, errors='replace') as fh:
                    m = re.search(r'^\s*set\s+TAPEOUT_MILESTONES\s+\{([^}]*)\}', fh.read(), re.M)
                if m:
                    out |= set(m.group(1).split())
                break
    except OSError:
        pass
    return out


def args_hash(server, tool, args):
    keep = {k: v for k, v in (args or {}).items() if k not in _NOT_HASHED}
    blob = json.dumps({'server': server, 'tool': tool, 'args': keep}, sort_keys=True, default=str,
                      separators=(',', ':'))
    return hashlib.sha256(blob.encode()).hexdigest()


def _strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from _strings(x)
    elif isinstance(v, (list, tuple)):
        for x in v:
            yield from _strings(x)


def classify(server, tool, args):
    """(class, tapeout) for an agent tool call. A call naming a tape-out exit
    is class 'tapeout'; a publish / release flag makes it 'release'."""
    s = (server or '').replace('cbflow-', '', 1)
    cls = CLASS_MAP.get((s, tool), 'other')
    a = args or {}
    if a.get('publish') is True or a.get('override') is True or str(a.get('action', '')).lower() in (
            'release', 'publish', 'promote', 'freeze'):
        cls = 'library_tag' if str(a.get('action', '')).lower() == 'freeze' else 'release'
    tos = tapeout_exits()
    tape = any(re.search(r'(?<![A-Za-z0-9])(' + '|'.join(map(re.escape, sorted(tos))) + r')(?![A-Za-z0-9])', x)
               for x in _strings({k: v for k, v in a.items() if k not in _NOT_HASHED}))
    if tape:
        cls = 'tapeout'
    return cls, tape


def run_context(args):
    """(project, block, flow) from the call's args: an explicit project / block,
    else the first path inside a CBflow run (its .run.cbflow.tcl)."""
    a = args or {}
    proj = a.get('project') if isinstance(a.get('project'), str) else ''
    block = a.get('block') if isinstance(a.get('block'), str) else ''
    flow = ''
    for s in _strings({k: v for k, v in a.items() if k not in _NOT_HASHED}):
        if '/' not in s or len(s) > 1024 or '\n' in s:
            continue
        p = s if os.path.isabs(s) else os.path.join(cbflow_root(), s)
        p = os.path.realpath(p)
        for _ in range(8):
            f = os.path.join(p, '.run.cbflow.tcl')
            if os.path.isfile(f):
                with open(f, errors='replace') as fh:
                    t = fh.read()
                g = lambda k: (re.search(r'CBFLOW_%s\)\s+"([^"]*)"' % k, t) or [None, ''])[1]  # noqa: E731
                proj = proj or g('PROJECT_NAME')
                block = block or g('BLOCK_NAME') or g('DESIGN_NAME')
                flow = g('FLOW_TYPE')
                return proj, block, flow
            parent = os.path.dirname(p)
            if parent == p:
                break
            p = parent
    return proj, block, flow


def flow_discipline(flow):
    if not flow:
        return ''
    p = os.path.join(cbflow_root(), 'global', 'config', 'flow', os.environ.get('FLOW_CONFIG_VERSION', 'v1.0.0'),
                     'flow_registry.tcl')
    try:
        with open(p) as fh:
            m = re.search(r'^\s*set\s+flow\(discipline,%s\)\s+"?(\w+)' % re.escape(flow), fh.read(), re.M)
        return m.group(1) if m else ''
    except OSError:
        return ''


def agent_steps(cls):
    """Approver steps of an agent action (policy.route delegates here)."""
    if cls == 'framework':
        return [{'roles': ['cad_manager'], 'label': 'CAD Manager'}]
    if cls in ('tapeout', 'release', 'waiver', 'access', 'library_tag', 'project_config'):
        return [{'roles': ['chip_lead'], 'label': 'Chip Lead'}]
    return [{'roles': ['domain_lead', 'project_lead', 'chip_lead'], 'label': 'Domain Lead / Project Lead / Chip Lead'}]


def _approval_ok(r):
    """(ok, why) shared by agent and command approvals: approved by an eligible
    approver of the last step, not used, not older than APPROVAL_VALID_S."""
    rid = r['id']
    if r['status'] != 'approved':
        return False, f'{rid} is {r["status"]}, not approved'
    if r['consumed_at']:
        return False, f'{rid} was already used at {iso(r["consumed_at"])}'
    if not r['decided_at'] or now() - r['decided_at'] > APPROVAL_VALID_S:
        return False, f'{rid} approval expired'
    last = (r['steps'] or [{}])[-1].get('roles', [])
    if r['decided_role'] not in last:
        return False, f'{rid} was decided by role {r["decided_role"]!r}, not an eligible approver ({last})'
    return True, ''


def check_agent_approval(con, rid, server, tool, args):
    """(ok, why | request) — the request is an agent action for this exact
    server / tool / args, approved by an eligible approver of its last step,
    not used before and not older than APPROVAL_VALID_S."""
    r = request(con, rid)
    if not r or r['kind'] != 'agent_action':
        return False, f'no agent approval request {rid}'
    if r['agent_server'] != server or r['agent_tool'] != tool:
        return False, f'{rid} is for {r["agent_server"]}.{r["agent_tool"]}, not {server}.{tool}'
    if r['args_hash'] != args_hash(server, tool, args):
        return False, f'{rid} was approved for different arguments (args hash mismatch) — file a new request'
    ok, why = _approval_ok(r)
    return (True, r) if ok else (False, why)


# ── discipline-stage status history ───────────────────────────────────────
def last_stage_status(con, project, block, phase, board, stage):
    r = con.execute('SELECT * FROM stage_status WHERE project=? AND block=? AND phase=? AND board=? AND stage=? '
                    'ORDER BY id DESC LIMIT 1', (project, block, phase, board, stage)).fetchone()
    if not r:
        return None
    d = dict(r)
    d['evidence'] = json.loads(d['evidence'] or '{}')
    return d


def _ev_key(ev):
    ev = ev or {}
    return {k: ev.get(k) for k in ('kind', 'status', 'flow', 'node', 'run', 'tag', 'path', 'at')}


def record_stage_status(con, project, block, phase, board, stage, status, evidence=None, approval_id='',
                        discipline='', source=''):
    """Insert a row only when the status, the evidence or the approval changed.
    Returns True when a row was written."""
    ev = _ev_key(evidence)
    last = last_stage_status(con, project, block, phase, board, stage)
    if last and last['status'] == status and (last['approval_id'] or '') == (approval_id or '') \
            and _ev_key(last['evidence']) == ev:
        return False
    con.execute('INSERT INTO stage_status(project, block, phase, discipline, board, stage, status, evidence, '
                'approval_id, recorded_at, source) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                (project, block, phase, discipline or '', board, stage, status, json.dumps(ev, default=str),
                 approval_id or '', now(), source or ''))
    return True


def stage_history(con, project, block=None, phase=None, board=None, stage=None, limit=500):
    q, a = 'SELECT * FROM stage_status WHERE project=?', [project]
    for col, v in (('block', block), ('phase', phase), ('board', board), ('stage', stage)):
        if v:
            q += f' AND {col}=?'
            a.append(v)
    rows = [dict(r) for r in con.execute(q + f' ORDER BY id DESC LIMIT {int(limit)}', a)]
    for r in rows:
        r['evidence'] = json.loads(r['evidence'] or '{}')
        r['at'] = iso(r['recorded_at'])
    return rows
