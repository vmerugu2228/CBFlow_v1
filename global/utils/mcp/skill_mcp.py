#!/usr/bin/env python3
"""Shared base for the per-skill CBflow MCP servers (stdio, JSON-RPC 2.0).

One server per skill (.claude/skills/<skill>/mcp/server.py). Each server
registers coarse tools with @server.tool(...) — a tool does the skill's
multi-step work itself and returns a compact result:

  * every result is at most MAX_CHARS of compact JSON; a larger payload is
    stored as a handle (<CBFLOW_ROOT>/.mcp_cache/<server>/<handle>.json) and
    the result carries {"handle", "sections"}; the shared `detail` tool pages
    one section of a handle;
  * a tool that writes, launches or records takes confirm + reason; without
    them it returns only a preview (confirm_or_preview). With the CBflow
    identity DB (core/identity_db.py, shared with SmartGrid v3) the preview also
    files an approval request in the project's process DB (core/process_db.py)
    and returns its approval_id; the tool proceeds with an approved
    approval_id, or by itself in the project's Auto mode for allowed classes
    (never release / waiver / access / framework / tape-out);
  * paths are confined to the CBflow install, the registered projects'
    workareas / release areas and CBFLOW_MCP_EXTRA_ROOTS (contained);
  * every call is logged to ~/.claude/cbflow_mcp_usage.jsonl (server, tool,
    ms, result chars) for the token measurement.

Standard library only (the `mcp` SDK is not a dependency).
"""
import glob
import hashlib
import json
import os
import re
import sys
import threading
import time
import traceback

PROTOCOL = '2024-11-05'
MAX_CHARS = int(os.environ.get('CBFLOW_MCP_MAX_CHARS', '6000'))

CBFLOW_ROOT = os.environ.get('CBFLOW_ROOT') or os.path.realpath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
GLOBAL_UTILS = os.path.join(CBFLOW_ROOT, 'global', 'utils')
for _p in (GLOBAL_UTILS, os.path.join(GLOBAL_UTILS, 'commands')):
    if _p not in sys.path:
        sys.path.insert(0, _p)

USAGE_LOG = os.path.expanduser('~/.claude/cbflow_mcp_usage.jsonl')


class ToolError(Exception):
    """A tool failure reported to the agent as isError (no traceback)."""


# ── containment ────────────────────────────────────────────────────────────
def _roots():
    roots = [CBFLOW_ROOT]
    # every registered project's workarea / release area (PD overlays)
    for f in glob.glob(os.path.join(CBFLOW_ROOT, 'PD', 'config', 'project', '*', '*', '*_pd_config.tcl')):
        try:
            t = open(f, errors='replace').read()
        except OSError:
            continue
        for m in re.finditer(r'^\s*set\s+project\((?:workarea_path|release,path)\)\s+"?([^"\s]+)"?', t, re.M):
            roots.append(m.group(1))
    roots += [p for p in os.environ.get('CBFLOW_MCP_EXTRA_ROOTS', '').split(os.pathsep) if p]
    out = []
    for r in roots:
        r = os.path.realpath(r)
        if r not in out:
            out.append(r)
    return out


_ROOTS = None


def contained(path, must_exist=True):
    """Absolute real path of `path` (relative = to CBFLOW_ROOT) if it lies in
    an allowed root, else ToolError."""
    global _ROOTS
    if not path:
        raise ToolError('path is empty')
    if _ROOTS is None:
        _ROOTS = _roots()
    p = path if os.path.isabs(path) else os.path.join(CBFLOW_ROOT, path)
    real = os.path.realpath(p)
    if not any(real == r or real.startswith(r + os.sep) for r in _ROOTS):
        raise ToolError(f'path outside the CBflow roots: {real} (CBFLOW_MCP_EXTRA_ROOTS extends them)')
    if must_exist and not os.path.exists(real):
        raise ToolError(f'no such path: {real}')
    return real


def short(path):
    """A path relative to CBFLOW_ROOT when inside it (fewer tokens)."""
    try:
        r = os.path.relpath(path, CBFLOW_ROOT)
        return path if r.startswith('..') else r
    except ValueError:
        return path


# ── confirmation + SmartGrid v3 approvals ─────────────────────────────────
# SkillServer.call records the current server / tool here so the hook knows
# what it is gating (confirm_or_preview keeps its old signature).
_CALL = threading.local()


def _sg3():
    """(identity_db, process_db) when the CBflow identity DB exists, else None
    (then the hook behaves exactly as without SmartGrid v3: chat confirm only).
    Agent requests go to the project's process DB
    (<project(race,db_path)>/<project>_process.db); users come from the
    site-wide identity DB (flow(identity,db)) — global/utils/core/."""
    if os.environ.get('CBFLOW_SG3_DISABLE') == '1':
        return None
    for _k in ('FLOW_CONFIG_VERSION', 'UTILITIES_VERSION', 'TECH_CONFIG_VERSION', 'PROJECT_CONFIG_VERSION'):
        os.environ.setdefault(_k, 'v1.0.0')       # what the cbflow launcher exports
    try:
        from core import identity_db, process_db  # noqa: WPS433 (stdlib only)
    except Exception:
        return None
    return (identity_db, process_db) if identity_db.exists() else None


def _login():
    try:
        import pwd
        return pwd.getpwuid(os.getuid()).pw_name
    except (ImportError, KeyError):
        return os.environ.get('USER', '')


def _user(idb, login):
    con = idb.connect(create=False)
    if con is None:
        return None
    try:
        return idb.user_by_unix(con, login)
    finally:
        con.close()


def _audit(idb, actor, action, target, detail):
    try:
        con = idb.connect(create=False)
        if con is not None:
            idb.audit(con, actor, action, target, detail)
            con.close()
    except Exception:                              # the audit never blocks the agent
        pass


def _agent_request(hook, server, tool, args, preview, status):
    """File an agent_action request in the project's process DB: (rid, class, process con)."""
    idb, pdb = hook
    proj, block, flow = pdb.run_context(args)
    cls, tape = pdb.classify(server, tool, args)
    login = _login()
    u = _user(idb, login)
    payload = {'server': server, 'tool': tool, 'class': cls, 'tapeout': tape, 'flow': flow,
               'args': {k: v for k, v in args.items() if k not in ('confirm', 'reason', 'approval_id')},
               'preview': preview, 'unix_login': login}
    con = pdb.connect(proj)
    rid = pdb.insert_request(con, 'agent_action', proj, f'{server.replace("cbflow-", "")}.{tool}' +
                             (f' on {block}' if block else ''), pdb.agent_steps(cls), payload, block,
                             pdb.flow_discipline(flow), u['id'] if u else None,
                             u['email'] if u else f'unix:{login}', status, server, tool,
                             pdb.args_hash(server, tool, args), cls)
    return rid, cls, con


def _find_request(pdb, rid, proj):
    """(process con, request) of an approval id: the call's project first, then every project."""
    for p in ([proj] if proj else []) + [x for x in pdb.known_projects() if x != proj]:
        try:
            con = pdb.connect(p, create=False)
        except pdb.ProcessDBError:
            continue
        if con is None:
            continue
        r = pdb.request(con, rid)
        if r:
            return con, r
        con.close()
    return None, None


def confirm_or_preview(args, preview):
    """None when the call may act; otherwise the preview result the tool
    returns instead of acting. Paths to act:
      * confirm=true + reason (the user approved in chat) — unchanged; recorded
        in the project's process DB as a request decided in chat when the
        identity DB exists;
      * approval_id of a SmartGrid v3 request approved by an eligible approver
        for exactly these arguments (single use);
      * the project's agent mode is Auto and the action class is allowed there
        (never releases / waivers / access / framework / tape-out).
    Otherwise, with the identity DB, an agent_action request is filed and its
    approval_id returned with the preview."""
    server = getattr(_CALL, 'server', '')
    tool = getattr(_CALL, 'tool', '')
    hook = _sg3() if server and tool else None
    chat = args.get('confirm') is True and str(args.get('reason') or '').strip()
    if args.get('approval_id'):
        if hook is None:
            return {'status': 'PREVIEW — nothing done', 'approval': 'approval_id given but there is no SmartGrid v3 '
                    'store on this host', 'would': preview}
        idb, pdb = hook
        con, req = _find_request(pdb, str(args['approval_id']), pdb.run_context(args)[0])
        if con is None:
            return {'status': 'PREVIEW — nothing done', 'approval': f'no agent approval request {args["approval_id"]}',
                    'would': preview}
        try:
            ok, r = pdb.check_agent_approval(con, str(args['approval_id']), server, tool, args)
            if not ok:
                return {'status': 'PREVIEW — nothing done', 'approval': r, 'would': preview}
            pdb.consume(con, r['id'])
        finally:
            con.close()
        _audit(idb, f'unix:{_login()}', 'agent_proceeded', r['id'], {'server': server, 'tool': tool})
        args['confirm'] = True
        args['reason'] = f'approved in SmartGrid v3 by {r["decided_label"]} ({r["decided_role"]}), request {r["id"]}'
        return None
    if chat:
        if hook is not None:
            try:
                idb, pdb = hook
                rid, _, con = _agent_request(hook, server, tool, args, preview, 'approved')
                con.execute("UPDATE requests SET decided_label=?, decided_role='chat', decided_at=?, consumed_at=? "
                            'WHERE id=?', (f'chat:{_login()}', pdb.now(), pdb.now(), rid))
                pdb.add_event(con, rid, 'approved', f'in chat: {args.get("reason")}', label=f'chat:{_login()}',
                              role='chat')
                con.close()
            except Exception:                      # recording must never block the chat path
                pass
        return None
    if hook is None:
        return {'status': 'PREVIEW — nothing done',
                'needs': 'the user\'s approval; call again with confirm=true and reason="<the user\'s words>"',
                'would': preview}
    idb, pdb = hook
    proj = pdb.run_context(args)[0]
    cls, tape = pdb.classify(server, tool, args)
    if not proj:
        return {'status': 'PREVIEW — nothing done',
                'needs': 'the user\'s approval; call again with confirm=true and reason="<the user\'s words>" '
                         '(no CBflow project found in the arguments, so no SmartGrid approval request was filed)',
                'would': preview}
    try:
        con = pdb.connect(proj)
    except pdb.ProcessDBError as e:
        return {'status': 'PREVIEW — nothing done',
                'needs': f'the user\'s approval; call again with confirm=true and reason="<the user\'s words>" ({e})',
                'would': preview}
    try:
        mode = pdb.agent_settings(con, proj)
        if mode['mode'] == 'auto' and cls in mode['classes'] and cls not in pdb.NEVER_AUTO and not tape:
            con.close()
            rid, _, con = _agent_request(hook, server, tool, args, preview, 'auto-approved')
            con.execute("UPDATE requests SET decided_label='auto', decided_role='auto', decided_at=?, consumed_at=? "
                        'WHERE id=?', (pdb.now(), pdb.now(), rid))
            pdb.add_event(con, rid, 'auto-approved', f'Auto mode, class {cls}', label='auto')
            _audit(idb, 'auto', 'agent_auto_approved', rid, {'server': server, 'tool': tool, 'class': cls})
            args['confirm'] = True
            args['reason'] = f'auto-approved by the SmartGrid v3 Auto mode of {proj} (class {cls}), request {rid}'
            return None
        rid = pdb.pending_agent_request(con, pdb.args_hash(server, tool, args))
        if not rid:
            con.close()
            rid, _, con = _agent_request(hook, server, tool, args, preview, 'pending')
    finally:
        con.close()
    return {'status': 'PREVIEW — nothing done', 'approval_id': rid,
            'needs': (f'approval of request {rid} in SmartGrid v3 (project {proj}, Approvals; class {cls}'
                      f'{", tape-out" if tape else ""}) — report the approval_id and stop; when told it is approved, '
                      'call again with the same arguments plus approval_id. Or the user\'s approval in chat: '
                      'confirm=true and reason="<the user\'s words>"'),
            'would': preview}


CONFIRM_SCHEMA = {
    'confirm': {'type': 'boolean', 'description': 'true only after the user approved the preview'},
    'reason': {'type': 'string', 'description': 'the user\'s approval, in their words'},
    'approval_id': {'type': 'string', 'description': 'a SmartGrid v3 request id approved for these exact arguments'},
}


# ── the server ─────────────────────────────────────────────────────────────
def _compact(obj):
    # ensure_ascii off: a non-ASCII char (✓ — ═) costs 1 char, not a 6-char \u escape
    return json.dumps(obj, separators=(',', ':'), default=str, ensure_ascii=False)


class SkillServer:
    def __init__(self, name, version='1.0.0'):
        self.name = name
        self.version = version
        self.tools = {}
        self.cache = os.path.join(CBFLOW_ROOT, '.mcp_cache', name)
        self.tool('detail', 'Page one section of a stored result handle (the big parts of a result).',
                  {'handle': {'type': 'string'},
                   'section': {'type': 'string', 'description': 'a section name from the result\'s "sections"'},
                   'filter': {'type': 'string', 'description': 'keep items whose text contains this (optional)'},
                   'offset': {'type': 'integer'}, 'limit': {'type': 'integer', 'description': 'items (default 20)'}},
                  required=['handle', 'section'])(self._detail)

    # registration
    def tool(self, name, description, props, required=()):
        def deco(fn):
            self.tools[name] = {'fn': fn, 'spec': {
                'name': name, 'description': description,
                'inputSchema': {'type': 'object', 'properties': props, 'required': list(required)}}}
            return fn
        return deco

    # handles: big payloads stay on disk
    def store(self, data, sections):
        """Save `data` (a dict); return (handle, {section: item count}) for the
        listed sections (each a key of data holding a list or dict)."""
        os.makedirs(self.cache, exist_ok=True)
        blob = _compact(data)
        h = hashlib.sha1(blob.encode()).hexdigest()[:12]
        with open(os.path.join(self.cache, h + '.json'), 'w') as f:
            f.write(blob)
        return h, {s: len(data.get(s) or []) for s in sections if s in data}

    def _detail(self, a):
        p = os.path.join(self.cache, re.sub(r'[^0-9a-f]', '', a['handle']) + '.json')
        if not os.path.isfile(p):
            raise ToolError(f'unknown handle {a["handle"]} (handles live in {short(self.cache)})')
        data = json.load(open(p))
        sec = a['section']
        if sec not in data:
            raise ToolError(f'no section {sec!r}; sections: {[k for k in data if isinstance(data[k], (list, dict))]}')
        items = data[sec]
        if isinstance(items, dict):
            items = [{'key': k, 'value': v} for k, v in items.items()]
        if not isinstance(items, list):
            return {'section': sec, 'value': items}
        flt = (a.get('filter') or '').lower()
        if flt:
            items = [x for x in items if flt in _compact(x).lower()]
        off, lim = int(a.get('offset') or 0), int(a.get('limit') or 20)
        page = items[off:off + lim]
        return {'section': sec, 'total': len(items), 'offset': off, 'items': page,
                'more': off + lim < len(items)}

    def _fit(self, res, size):
        """An over-budget result: the whole of it behind a handle, and the
        result itself with its lists cut (longest first) until it fits —
        still valid JSON, every scalar kept."""
        lists = [k for k, v in res.items() if isinstance(v, (list, dict))]
        h, secs = self.store(res, lists)
        out = dict(res)
        cut = {}
        while len(_compact(out)) > MAX_CHARS - 300:
            k = max((k for k in lists if isinstance(out.get(k), (list, dict)) and len(out[k]) > 1),
                    key=lambda k: len(_compact(out[k])), default=None)
            if k is None:
                break
            items = out[k]
            keep = len(items) // 2
            out[k] = dict(list(items.items())[:keep]) if isinstance(items, dict) else items[:keep]
            cut[k] = f'{keep} of {secs.get(k, len(items))} shown'
        out['truncated'] = {'chars': size, 'cut': cut, 'handle': h,
                            'more': 'detail(handle, section) pages the rest'}
        return _compact(out)

    # one call
    def call(self, name, args):
        t0 = time.time()
        tool = self.tools.get(name)
        if not tool:
            return {'content': [{'type': 'text', 'text': f'unknown tool {name}'}], 'isError': True}
        err = False
        _CALL.server, _CALL.tool = self.name, name
        try:
            res = tool['fn'](args or {})
            text = _compact(res)
            if len(text) > MAX_CHARS:
                text = self._fit(res if isinstance(res, dict) else {'result': res}, len(text))
        except ToolError as e:
            text, err = f'Error: {e}', True
        except Exception as e:      # a bug: short message, traceback to stderr
            traceback.print_exc(file=sys.stderr)
            text, err = f'Error ({type(e).__name__}): {e}', True
        try:
            os.makedirs(os.path.dirname(USAGE_LOG), exist_ok=True)
            with open(USAGE_LOG, 'a') as f:
                f.write(_compact({'ts': time.strftime('%Y-%m-%dT%H:%M:%S'), 'server': self.name, 'tool': name,
                                  'ms': int((time.time() - t0) * 1000), 'chars': len(text), 'error': err}) + '\n')
        except OSError:
            pass
        out = {'content': [{'type': 'text', 'text': text}]}
        if err:
            out['isError'] = True
        return out

    # JSON-RPC
    def handle(self, req):
        method, rid = req.get('method', ''), req.get('id')
        if 'id' not in req:                 # a notification: never answered
            return None
        if method == 'initialize':
            res = {'protocolVersion': PROTOCOL, 'capabilities': {'tools': {}},
                   'serverInfo': {'name': self.name, 'version': self.version}}
        elif method == 'ping':
            res = {}
        elif method == 'tools/list':
            res = {'tools': [t['spec'] for t in self.tools.values()]}
        elif method == 'tools/call':
            p = req.get('params') or {}
            res = self.call(p.get('name'), p.get('arguments') or {})
        else:
            return {'jsonrpc': '2.0', 'id': rid, 'error': {'code': -32601, 'message': f'unknown method {method}'}}
        return {'jsonrpc': '2.0', 'id': rid, 'result': res}

    def serve(self):
        """stdio loop: one JSON-RPC message per line."""
        # tool output must never reach stdout (it is the protocol channel)
        proto, sys.stdout = sys.stdout, sys.stderr
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except json.JSONDecodeError:
                proto.write(_compact({'jsonrpc': '2.0', 'id': None,
                                      'error': {'code': -32700, 'message': 'parse error'}}) + '\n')
                proto.flush()
                continue
            resp = self.handle(req)
            if resp is not None:
                proto.write(_compact(resp) + '\n')
                proto.flush()
