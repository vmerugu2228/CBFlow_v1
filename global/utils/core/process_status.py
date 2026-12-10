"""CBflow Core — the discipline-stage status engine: the per-block RTL-side
process boards (Architecture / Design / Verification / Integration) and their
stage status. Shared by SmartGrid v3 (v3/process.py is this module), the CLI
(`cbflow flow process`) and the RACE engine hook (record_after_job).

The boards and the CBflow evidence of every stage are data
(config/process_disciplines.json). A stage's status comes only from CBflow:

  evidence   the first matcher that finds something wins
             {flow, node}   the newest run of that stage for the block in the phase (RACE DB)
             {exit}         the block's complete release of that exit / tag in the phase
             {artifact}     the file exists (optionally naming the block)
             -> done (DONE / PASS) | stopped (FAIL) | running | skipped (BYPASSED) | not_run
  approval   a 'stage' request (approvals.py) approved by the board's Domain Lead
             (or the Project / Chip Lead) turns done into approved; evidence newer
             than the evidence the approval saw -> reapprove

Precedence: approved > reapprove > running > stopped > done > skipped > not_run.
Nothing is invented: a stage with no matcher, or no matching evidence, is not_run
with "no CBflow evidence".

History: every evaluation records the stages whose status / evidence /
approval changed in the project's process DB (core/process_db.py stage_status),
so the history is change-only.

Importing this module reads nothing; the SmartGrid v3 data layer
(project_dashboard/v3/data.py: RACE DB / release readers) is imported lazily,
so policy.py can use the light config helpers.
"""
import glob
import json
import os
import re
import threading
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, 'config', 'process_disciplines.json')
UTILS = os.path.dirname(HERE)
STATUSES = ('approved', 'reapprove', 'running', 'stopped', 'done', 'skipped', 'not_run')
STATUS_LABEL = {'approved': 'approved', 'reapprove': 're-approval needed', 'running': 'running',
                'stopped': 'stopped', 'done': 'done', 'skipped': 'skipped', 'not_run': 'not run'}
_RAW = {'DONE': 'done', 'FAIL': 'stopped', 'RUNNING': 'running', 'BYPASSED': 'skipped'}
_lock = threading.Lock()
_cfg = {'mt': None, 'data': None}


# ── config ────────────────────────────────────────────────────────────────
def config():
    """The parsed config (re-read when the file changes)."""
    mt = os.path.getmtime(CONFIG)
    with _lock:
        if _cfg['mt'] != mt:
            with open(CONFIG, encoding='utf-8') as fh:
                d = json.load(fh)
            _validate(d)
            _cfg.update(mt=mt, data=d)
        return _cfg['data']


def _validate(d):
    ids = set()
    for b in d['boards']:
        if b['id'] in ids:
            raise ValueError(f'duplicate board {b["id"]}')
        ids.add(b['id'])
        sids = [s['id'] for s in b['stages']]
        if len(set(sids)) != len(sids):
            raise ValueError(f'duplicate stage id in board {b["id"]}')
        for s in b['stages']:
            for a in s.get('after', []):
                if a not in sids:
                    raise ValueError(f'{b["id"]}/{s["id"]}: after {a!r} is not a stage of the board')
            for m in s.get('evidence', []):
                if not (('flow' in m and m.get('node')) or 'exit' in m or 'artifact' in m):
                    raise ValueError(f'{b["id"]}/{s["id"]}: matcher {m} needs flow+node, exit or artifact')
    for b in d.get('flow_boards', []):
        if b['id'] in ids:
            raise ValueError(f'duplicate board {b["id"]}')
        ids.add(b['id'])


def all_boards():
    """[{id, label, domain, kind: process | flows, summary, source}] in display order."""
    c = config()
    out = [{'id': b['id'], 'label': b['label'], 'domain': b['domain'], 'kind': 'process',
            'summary': b.get('summary', ''), 'source': b.get('source', '')} for b in c['boards']]
    out += [{'id': b['id'], 'label': b['label'], 'domain': b['domain'], 'kind': 'flows', 'summary': '',
             'source': ''} for b in c.get('flow_boards', [])]
    return out


def board_def(bid):
    return next((b for b in config()['boards'] if b['id'] == bid), None)


def board_info(bid):
    return next((b for b in all_boards() if b['id'] == bid), None)


def board_flows(bid):
    """The flows a process board reads evidence from."""
    b = board_def(bid)
    return {m['flow'] for s in (b['stages'] if b else []) for m in s.get('evidence', []) if m.get('flow')}


def registry_flows(domains):
    """Flows whose flow(discipline,*) is one of the domains."""
    try:
        from core import registry
        return {f for f in registry.flow_types() if registry.flow_discipline(f) in domains}
    except Exception:
        return set()


def registry_disciplines():
    try:
        from core import registry
        return set(registry.flow_disciplines())
    except Exception:
        return set()


def domain_flows(domains):
    """Flows a user with these domains may drill into (runs, jobs, logs, releases):
    the flows whose flow(discipline,*) is one of the domains, plus, for the
    process-only domains that own no flows (ARCH, INT), the flows their boards
    read. A board stage whose evidence is another discipline's flow (Design ->
    Synthesis = SYNTH, PD) still shows its status and evidence label, not the run."""
    ds = set(domains or ())
    out = registry_flows(ds)
    own = registry_disciplines()
    for b in config()['boards']:
        if b['domain'] in ds and b['domain'] not in own:
            out |= board_flows(b['id'])
    return out


# ── evidence ──────────────────────────────────────────────────────────────
def _ts(iso):
    if not iso:
        return None
    try:
        d = datetime.fromisoformat(str(iso).replace('Z', '+00:00').replace(' ', 'T'))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.astimezone()
    return d.timestamp()


def _iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec='seconds') if ts else ''


def _data():
    """The SmartGrid v3 data layer (RACE DB / release / hierarchy readers)."""
    import sys
    pd = os.path.join(UTILS, 'project_dashboard')
    if pd not in sys.path:
        sys.path.insert(0, pd)
    from v3 import data
    return data


def _root():
    return os.path.realpath(os.environ.get('CBFLOW_ROOT') or os.path.join(UTILS, '..', '..'))


def scope_block(project, block, m):
    data = _data()
    if m.get('scope') == 'parent_or_self':
        meta = data.dash_config.hierarchy(project).get(block) or {}
        return meta.get('parent') or block
    return block


def matcher_label(m):
    sc = ' (parent / subsystem)' if m.get('scope') == 'parent_or_self' else ''
    if m.get('flow'):
        return f'{m["flow"]} · {" or ".join(m["node"])}{sc}'
    if m.get('exit'):
        return f'release {m["exit"]}{sc}'
    return f'file {" | ".join(m["artifact"])}' + (f' naming {m["contains"]}' if m.get('contains') else '') + sc


def _node_evidence(project, blk, phase, m):
    data = _data()
    runs = [r for r in data.run_index(project) if r['block'] == blk and r['phase'] == phase and r['flow'] == m['flow']]
    for name in m['node']:
        best = None
        for r in runs:
            s = next((x for x in r['stages'] if x['stage'] == name), None)
            if not s or s['status'] not in _RAW:          # PENDING / RETRACED: not evidence
                continue
            at = _ts(s['end'] or s['start']) or _ts(r['last_end'] or r['first_start'])
            if best is None or (at or 0) > (best['at_ts'] or 0):
                best = {'kind': 'node', 'status': _RAW[s['status']], 'flow': r['flow'], 'node': name,
                        'engine': s['status'], 'run': r['run'], 'run_dir': r['run_dir'], 'block': blk,
                        'owner': r['owner'], 'at_ts': at, 'at': _iso(at), 'error': s.get('error', ''),
                        'label': f'{r["flow"]} {name} · {s["status"]}'}
        if best:
            return best
    return None


def _exit_evidence(project, blk, phase, m):
    data = _data()
    rel = data.block_releases(project, blk)
    ph = next((x for x in rel['phases'] if x['phase'] == phase), None)
    if not ph:
        return None
    cands = [x for x in ph['releases'] if (x.get('exit') == m['exit'] or x.get('tag') == m['exit'])
             and x.get('complete') and not x.get('variant')]
    if not cands:
        return None
    x = max(cands, key=lambda c: _ts(c.get('timestamp')) or 0)
    at = _ts(x.get('timestamp'))
    st = 'stopped' if str(x.get('verdict') or '').upper() == 'FAIL' else 'done'
    return {'kind': 'release', 'status': st, 'flow': x.get('flow', ''), 'tag': x.get('tag', ''),
            'path': x.get('path', ''), 'verdict': x.get('verdict') or '', 'block': blk, 'at_ts': at, 'at': _iso(at),
            'label': f'release {x.get("flow", "")}/{x.get("tag", "")}' + (f' · {x["verdict"]}' if x.get('verdict') else '')}


def _artifact_evidence(project, blk, block, phase, m):
    root = os.path.realpath(_root())
    want = m.get('contains')
    for pat in m['artifact']:
        g = pat.format(project=project, block=block, phase=phase, scope_block=blk)
        if os.path.isabs(g) or '..' in g.split('/'):
            continue
        for f in sorted(glob.glob(os.path.join(root, g))):
            real = os.path.realpath(f)
            if not real.startswith(root + os.sep) or not os.path.isfile(real):
                continue
            if want and blk != block:                     # the parent must name this block
                needle = want.format(block=block)
                try:
                    with open(real, errors='replace') as fh:
                        txt = fh.read(4 << 20)
                except OSError:
                    continue
                if not re.search(r'(?<![A-Za-z0-9_])' + re.escape(needle) + r'(?![A-Za-z0-9_])', txt):
                    continue
            at = os.path.getmtime(real)
            rel = os.path.relpath(real, root)
            return {'kind': 'artifact', 'status': 'done', 'path': rel, 'block': blk, 'at_ts': at, 'at': _iso(at),
                    'label': f'file {rel}'}
    return None


def stage_evidence(project, block, phase, stage):
    """(evidence or None, [matcher labels tried])."""
    tried = []
    for m in stage.get('evidence', []):
        tried.append(matcher_label(m))
        blk = scope_block(project, block, m)
        if m.get('flow'):
            ev = _node_evidence(project, blk, phase, m)
        elif m.get('exit'):
            ev = _exit_evidence(project, blk, phase, m)
        else:
            ev = _artifact_evidence(project, blk, block, phase, m)
        if ev:
            ev['matcher'] = matcher_label(m)
            return ev, tried
    return None, tried


# ── approvals ─────────────────────────────────────────────────────────────
def stage_key(board, stage, phase):
    return f'{board}/{stage}@{phase}'


def stage_requests(con, project, block):
    """{stage key: [request, … oldest first]} of the block's stage approvals."""
    from core import process_db
    out = {}
    if con is None:
        return out
    for r in con.execute("SELECT id FROM requests WHERE kind='stage' AND project=? AND block=? ORDER BY created",
                         (project, block)).fetchall():
        q = process_db.request(con, r['id'])
        pl = q['payload']
        out.setdefault(stage_key(pl.get('board'), pl.get('stage'), pl.get('phase')), []).append(q)
    return out


def combine(ev_status, ev_at, approval):
    """The shown status from the evidence and the latest approval (precedence above)."""
    if approval:
        seen = (approval.get('payload') or {}).get('evidence', {}).get('at_ts') or approval.get('decided_at') or 0
        if ev_at and ev_at > seen + 1:
            return 'reapprove'
        return 'approved'
    return ev_status or 'not_run'


# ── boards ────────────────────────────────────────────────────────────────
def default_phase(project, block, phase=None):
    data = _data()
    if phase:
        return phase
    h = data.project_header(project)
    have = sorted({r['phase'] for r in data.run_index(project) if r['block'] == block and r['phase']},
                  key=lambda p: h['phases'].index(p) if p in h['phases'] else 99)
    if h['current_phase'] in have:
        return h['current_phase']
    return have[-1] if have else h['current_phase']


def evaluate_stage(project, block, phase, bdef, s, reqs):
    ev, tried = stage_evidence(project, block, phase, s)
    hist = reqs.get(stage_key(bdef['id'], s['id'], phase), [])
    approved = [q for q in hist if q['status'] == 'approved']
    last = max(approved, key=lambda q: q.get('decided_at') or 0) if approved else None
    pending = next((q for q in reversed(hist) if q['status'] == 'pending'), None)
    status = combine(ev['status'] if ev else 'not_run', ev['at_ts'] if ev else None, last)
    return {'id': s['id'], 'label': s['label'], 'after': s.get('after', []),
            'source': s.get('source') or bdef.get('source', ''), 'status': status,
            'status_label': STATUS_LABEL[status], 'evidence_status': ev['status'] if ev else 'not_run',
            'evidence': ev, 'sources': tried, 'mapped': bool(s.get('evidence')),
            'approval': {'id': last['id'], 'by': last['decided_label'], 'role': last['decided_role'],
                         'at': _iso(last.get('decided_at'))} if last else None,
            'pending': pending['id'] if pending else ''}


def evaluate(con, project, block, phase, bid, record=True, source='smartgrid'):
    """The board of a block in a phase (process boards only). With a connection
    and record, the stages whose status changed are written to the project's
    process DB (stage_status, change-only); a recording failure never fails
    the evaluation."""
    bdef = board_def(bid)
    if not bdef:
        return None
    reqs = stage_requests(con, project, block)
    stages = [evaluate_stage(project, block, phase, bdef, s, reqs) for s in bdef['stages']]
    if con is not None and record:
        record_stages(con, project, block, phase, bdef, stages, source)
    cnt = {k: sum(1 for s in stages if s['status'] == k) for k in STATUSES}
    nxt = next((s['label'] for s in stages if s['status'] not in ('approved', 'done', 'reapprove', 'skipped')), '')
    return {'id': bdef['id'], 'label': bdef['label'], 'domain': bdef['domain'], 'kind': 'process',
            'summary': bdef.get('summary', ''), 'source': bdef.get('source', ''), 'note': bdef.get('_note', ''),
            'phase': phase, 'stages': stages, 'counts': cnt, 'total': len(stages),
            'approved': cnt['approved'], 'stopped': cnt['stopped'], 'next': nxt,
            'unmapped': [s['label'] for s in stages if not s['mapped']]}


def stage_status(con, project, block, phase, bid, sid):
    """One stage (status + evidence), or None."""
    bdef = board_def(bid)
    s = next((x for x in (bdef or {}).get('stages', []) if x['id'] == sid), None)
    if not s:
        return None
    return evaluate_stage(project, block, phase, bdef, s, stage_requests(con, project, block))


# ── history (process DB stage_status) ─────────────────────────────────────
def record_stages(con, project, block, phase, bdef, stages, source=''):
    """Record evaluated stages (change-only). Returns the number of rows written;
    never raises."""
    from core import process_db
    n = 0
    for s in stages:
        try:
            n += process_db.record_stage_status(
                con, project, block, phase, bdef['id'], s['id'], s['status'], s.get('evidence'),
                (s.get('approval') or {}).get('id', ''), bdef.get('domain', ''), source)
        except Exception:                                  # noqa: BLE001 — history is best effort
            continue
    return n


def since(con, project, block, phase, bid, sid):
    """(recorded_at iso of the current status, [history rows newest first])."""
    from core import process_db
    try:
        rows = process_db.stage_history(con, project, block, phase, bid, sid, limit=50)
    except Exception:                                      # noqa: BLE001
        return '', []
    cur = rows[0]['status'] if rows else ''
    at = ''
    for r in rows:
        if r['status'] != cur:
            break
        at = r['at']
    return at, [{'status': r['status'], 'at': r['at'], 'evidence': (r['evidence'] or {}).get('flow') and
                 f"{r['evidence'].get('flow')} {r['evidence'].get('node') or ''}".strip() or
                 (r['evidence'] or {}).get('path') or (r['evidence'] or {}).get('tag') or '',
                 'approval_id': r['approval_id'], 'source': r['source']} for r in rows]


def boards_for(flow=None, node=None):
    """Process boards with a stage whose evidence names the flow (and node)."""
    out = []
    for b in config()['boards']:
        for s in b['stages']:
            if any(m.get('flow') == flow and (node is None or node in m.get('node', []))
                   for m in s.get('evidence', [])):
                out.append(b['id'])
                break
    return out


def evaluate_block(con, project, block, phase=None, boards=None, record=True, source='cli'):
    """[board] for a block (every process board, or the given ids)."""
    ph = default_phase(project, block, phase)
    out = []
    for b in config()['boards']:
        if boards and b['id'] not in boards:
            continue
        out.append(evaluate(con, project, block, ph, b['id'], record=record, source=source))
    return out


def _hook_log(msg, project=''):
    """<process DB dir>/process_hook.log (else ~/.cbflow/process_hook.log)."""
    try:
        from core import process_db
        try:
            d = os.path.dirname(process_db.db_path(project))
        except Exception:                                  # noqa: BLE001
            d = os.path.expanduser('~/.cbflow')
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, 'process_hook.log'), 'a') as fh:
            fh.write(f'{datetime.now().isoformat(timespec="seconds")} {msg}\n')
    except OSError:
        pass


def record_after_job(project, block, phase, flow, node, wait=False):
    """RACE engine hook (job finished): re-evaluate the block's boards whose
    evidence names this flow / node and record the changes — in a daemon thread,
    every exception swallowed into <process DB dir>/process_hook.log. A quick
    no-op when the project has no process DB (or no location configured), the
    flow feeds no board, or CBFLOW_PROCESS_HOOK=0. Returns the thread or None."""
    try:
        if os.environ.get('CBFLOW_PROCESS_HOOK') == '0' or not (project and block and flow and node):
            return None
        from core import process_db
        if not process_db.exists(project):
            return None
        bids = boards_for(flow, node)
        if not bids:
            return None
    except Exception as e:                                 # noqa: BLE001
        _hook_log(f'{project}/{block} {flow}/{node}: {type(e).__name__}: {e}', project)
        return None

    def work():
        try:
            con = process_db.connect(project, create=False)
            if con is None:
                return
            try:
                n = 0
                for bid in bids:
                    b = evaluate(con, project, block, default_phase(project, block, phase or None), bid,
                                 record=False)
                    if b:
                        n += record_stages(con, project, block, b['phase'], board_def(bid), b['stages'],
                                           f'race:{flow}/{node}')
                if n:
                    _hook_log(f'{project}/{block} {flow}/{node}: {n} stage change(s) recorded', project)
            finally:
                con.close()
        except Exception as e:                             # noqa: BLE001
            _hook_log(f'{project}/{block} {flow}/{node}: {type(e).__name__}: {e}', project)

    t = threading.Thread(target=work, name='cbflow-process-hook', daemon=True)
    t.start()
    if wait:
        t.join()
    return t
