"""SmartGrid v3 — the modern project dashboard, served next to the classic
SmartGrid and SmartGrid v2 by v3/server.py (cbflow-smartgrid-v3).

Every page and API needs a signed-in session (server.py gates the request;
policy.py decides what the user sees). Public: /login, /invite/<token>,
/v3/app.js and /v3/api/auth/*.

Pages (one HTML shell + app.js, hash-routed in the browser):
  GET /  /v3  /project/<p>  /login  /invite/<token>     the v3 app
  GET /v3/app.js                                        the front-end module

Auth API:
  GET  /v3/api/auth/me                   the user, roles, csrf token, projects, permissions
  GET  /v3/api/auth/invite?token=        what an invite link grants (public)
  POST /v3/api/auth/login | logout | accept | password

Project API (<p> = a configured project the user may open; objects outside the
user's scope answer 404):
  /v3/api/projects                       projects home (only the user's projects / blocks)
  /v3/api/p/<p>/nav                      nav badges + what the user may reach
  /v3/api/p/<p>/overview | blocks | jobs | releases | checklists | compute
  /v3/api/p/<p>/graph?phase=             Blocks Graph tab: hierarchy + release / library-tag edges (taggraph.py)
  /v3/api/p/<p>/chip/explorer?top=&n=&cand=   Full chip · Explorer tab: the fullchip-explorer skill's plans
                                         (<workarea>/<top>/fce/<n>/, read-only; explorer.py)
  /v3/api/p/<p>/chip?top=                Full Chip Explorer: the chip top, its children and their status
                                         (floorplans through block/<top>/design; policy 'chip')
  /v3/api/p/<p>/block/<b>[/stage|timing|dash|releases|checklist]
  /v3/api/p/<p>/block/<b>/process?board=&phase=       the discipline switcher + a process board
  /v3/api/p/<p>/block/<b>/process/<board>/<stage>     one stage: evidence + approval history
  (a domain-scoped user — Domain Lead / Engineer — sees only the flows of their
  disciplines: policy.visible_flows; Timing / Design Browser need PD / DFT)
  /v3/api/p/<p>/file?path=               a report / log (view_files)
  /v3/api/p/<p>/team                     Chip Lead: members, invites, block-ownership matrix
  POST /v3/api/p/<p>/team/invite | team/block | team/remove | team/disable
  /v3/api/p/<p>/settings                 agent mode + classes, approval-gate modes (Chip Lead edits)
  POST /v3/api/p/<p>/settings/agents | settings/gates
  /v3/api/p/<p>/approvals?tab=needs|mine|all     /v3/api/p/<p>/approvals/<id>
  POST /v3/api/p/<p>/requests            file a release / waiver / signoff / access / ownership request
  POST /v3/api/requests/<id>/decision | cancel | comment
  /v3/api/skills  /v3/api/activity       agent catalogue / MCP activity (project-wide roles)
Admin API (Super Admin): /v3/api/admin/users | sessions | audit | export_roles | cli,
  POST /v3/api/admin/invite | user_status | membership_remove | session_revoke | enforce
Stores: the identity DB (users / roles / sessions, shared with the CBflow CLI)
and the project's process DB (requests, settings, stage history) — store.py.
"""
import json
import os
import re
from urllib.parse import unquote

HERE = os.path.dirname(os.path.abspath(__file__))
_PAGE = os.path.join(HERE, 'page.html')
_JS = os.path.join(HERE, 'app.js')
_NAME = re.compile(r'^[A-Za-z0-9_.-]{1,80}$')


def _q(query, k, default=''):
    return (query.get(k) or [default])[0]


def _json(handler, obj, code=200):
    handler._send(code, 'application/json', json.dumps(obj, default=str))
    return True


def _nf(handler, what='not found'):
    return _json(handler, {'error': what}, 404)


def page(project, pre=''):
    from core import branding
    with open(_PAGE, encoding='utf-8') as fh:
        html = fh.read()
    return (html.replace('__PROJECT__', project).replace('__LOGO__', branding.logo_data_uri())
            .replace('__COMPANY__', branding.value('company')).replace('__PRODUCT__', branding.value('product'))
            .replace('__COPYRIGHT__', branding.value('copyright')).replace('__PRE__', pre)
            .replace('src="/v3/app.js"', f'src="/v3/app.js?v={_js_version()}"'))


def _js_version():
    """Content hash of app.js: a new version gets a new URL, so no browser runs a stale copy."""
    import hashlib
    with open(_JS, 'rb') as fh:
        return hashlib.sha1(fh.read()).hexdigest()[:10]


def is_page(project, path):
    return path in ('/', '/index.html', '/v3', '/v3/', '/login', f'/project/{project}', f'/project/{project}/') \
        or bool(re.match(r'^/invite/[A-Za-z0-9_-]{10,200}$', path))


# ── context helpers ───────────────────────────────────────────────────────
def _all_projects():
    from . import data
    return [p for p in data.registry_projects() if data.NAME_RE.match(p)]


def _blocks_of(p):
    from . import data
    return list(data.dash_config.hierarchy(p))


def _restricted(con, p):
    from . import store
    return store.setting(con, p, 'restricted_blocks', []) or []


def _process_db_path(p):
    from . import store
    try:
        return store.process_db_path(p)
    except Exception as e:  # noqa: BLE001
        return f'(no process DB location: {e})'


def perms(con, sc, p):
    """What the user may reach in a project (the UI mirrors it)."""
    from . import policy
    return {'view': policy.can(sc, 'view', p), 'wide': policy.wide(sc, p),
            'files': policy.can(sc, 'view_files', p, None) or bool(policy.own_blocks(sc, p)) and
            not policy.roles_in(sc, p) <= {'project_manager'},
            'pm_only': policy.roles_in(sc, p) <= {'project_manager'},
            'team': policy.can(sc, 'team', p), 'agents_edit': policy.can(sc, 'set_agent_mode', p),
            'classic': policy.can(sc, 'classic', p), 'admin': policy.can(sc, 'admin'),
            'request_release': policy.can(sc, 'request:release', p),
            'request_signoff': policy.can(sc, 'request:signoff', p),
            'roles': sorted(policy.roles_in(sc, p)),
            'chip': policy.can(sc, 'chip', p),
            'disciplines': sorted(sc['projects'].get(p, {}).get('disciplines', set())),
            'domains': None if policy.domains(sc, p) is None else sorted(policy.domains(sc, p)),
            'physical': policy.sees_physical(sc, p),
            'my_blocks': sorted(policy.own_blocks(sc, p))}


def me_payload(con, sc, sess):
    from . import policy, store
    u = sc['user']
    projs = policy.projects(sc, _all_projects())
    return {'user': {'id': u['id'], 'email': u['email'], 'name': u['name'], 'unix_login': u['unix_login'] or '',
                     'must_change': bool(u['must_change'])},
            'csrf': sess['csrf'], 'global_roles': sorted(sc['global']),
            'memberships': [{'project': m['project'], 'role': m['role'], 'role_label': store.ROLE_LABEL[m['role']],
                             'discipline': m['discipline']} for m in store.memberships(con, u['id'])],
            'projects': projs, 'admin': 'super_admin' in sc['global'],
            # Super Admin preview ("View as"): the banner + switcher
            'can_view_as': bool(sc.get('real_admin')),
            'view_as': (sc.get('viewing_as') or {}).get('label', ''),
            'read_only': bool(sc.get('viewing_as')),
            'role_labels': store.ROLE_LABEL, 'disciplines': list(store.DISCIPLINES),
            'discipline_labels': store.DISCIPLINE_LABEL}


# ── filters (data.py stays data-only; results are filtered here) ──────────
def _filter_home(sc, home):
    from . import policy
    allowed = set(policy.projects(sc, [p['project'] for p in home['projects']]))
    out = []
    for ent in home['projects']:
        if ent['project'] not in allowed:
            continue
        ent = dict(ent)
        if ent.get('blocks') and not policy.wide(sc, ent['project']):
            mine = policy.own_blocks(sc, ent['project'])
            ent['blocks'] = [b for b in ent['blocks'] if b['name'] in mine]
            ent.pop('published', None)
        out.append(ent)
    import collections
    c = collections.Counter(p['bucket'] for p in out)
    return {'projects': out, 'counts': {'all': len(out), 'in_progress': c['in_progress'], 'completed': c['completed'],
                                        'on_hold': c['on_hold']}}


def _filter_jobs(sc, p, j):
    from . import policy, data
    if policy.roles_in(sc, p) <= {'project_manager'}:          # status, no logs
        j = dict(j, jobs=[dict(x, error='') for x in j['jobs']])
    if policy.wide(sc, p):
        return j
    mine = policy.own_blocks(sc, p)
    vf = policy.visible_flows(sc, p)
    rows = [x for x in j['jobs'] if x['block'] in mine and (vf is None or x['flow'] in vf)]
    j = dict(j, jobs=rows)
    j['counts'] = {'all': len(rows), 'needs_you': sum(1 for x in rows if x['needs_you']),
                   'running': sum(1 for x in rows if x['kind'] == 'running'),
                   'failed': sum(1 for x in rows if x['kind'] == 'failed'),
                   'done': sum(1 for x in rows if x['kind'] == 'done')}
    j['scoped'] = True
    return j


def _filter_overview(sc, p, ov):
    from . import policy
    if policy.wide(sc, p):
        return ov
    mine = policy.own_blocks(sc, p)
    ov = json.loads(json.dumps(ov, default=str))
    for d in ov['disciplines']:
        for ph in d['phases']:
            for e in ph['exits']:
                e['blocks'] = [b for b in e['blocks'] if b in mine]
                e['released'] = len(e['blocks'])
            ph['total'] = len(ph['exits']) * len(mine)
            ph['done'] = sum(e['released'] for e in ph['exits'])
            ph['pct'] = round(100.0 * ph['done'] / ph['total']) if ph['total'] else None
    ov['events'] = [e for e in ov['events'] if e.get('block') in mine]
    ov['running'] = [r for r in ov['running'] if r.get('block') in mine]
    for g in ov.get('gates') or []:
        for k in ('released', 'blocked'):
            if isinstance(g.get(k), list):
                g[k] = [b for b in g[k] if b in mine]
    ov['blocks'] = len(mine)
    from . import data
    ov['runs'] = sum(1 for r in data.run_index(p) if r['block'] in mine)
    ov['published'] = sum(1 for r in data.published_rows(p) if r['block'] in mine)
    ov['scoped'] = True
    return ov


def _filter_releases(sc, p, rel):
    from . import policy
    if policy.wide(sc, p):
        return rel
    mine = policy.own_blocks(sc, p)
    rel = json.loads(json.dumps(rel, default=str))
    rel['order'] = [b for b in rel.get('order', []) if b in mine]
    rel['depth'] = {b: v for b, v in rel.get('depth', {}).items() if b in mine}
    for ph in rel.get('phases', []):
        ph['blocks'] = {b: v for b, v in ph['blocks'].items() if b in mine}
        for e in ph['by_exit']:
            cells = [v['exits'].get(e['exit']) for v in ph['blocks'].values() if e['exit'] in v['exits']]
            e['released'] = sum(1 for c in cells if c['state'] != 'none')
            e['full'] = sum(1 for c in cells if c['state'] == 'full')
            e['out_of_order'] = sum(1 for c in cells if not c['order_ok'])
        ph['total_blocks'] = len(ph['blocks'])
        ph['released_blocks'] = sum(1 for v in ph['blocks'].values() if v.get('highest'))
        ph['tags'] = None
    rel['scoped'] = True
    return rel


# ── GET ───────────────────────────────────────────────────────────────────
def handle(handler, project, path, query, ctx):
    """Serve a v3 GET for a signed-in user; False when the path is not a v3 path."""
    from . import data, policy, store, approvals
    con, sc = ctx['con'], ctx['sc']
    if is_page(project, path):
        handler._send(200, 'text/html; charset=utf-8', page(project, ctx.get('pre', '')))
        return True
    if path == '/v3/app.js':
        with open(_JS, encoding='utf-8') as fh:
            handler._send(200, 'text/javascript; charset=utf-8', fh.read())
        return True
    if not path.startswith('/v3/api/'):
        return False
    rest = path[len('/v3/api/'):]
    if rest == 'auth/me':
        return _json(handler, me_payload(con, sc, ctx['sess']))
    if rest == 'projects':
        return _json(handler, _filter_home(sc, data.projects_home()))
    if rest == 'skills':
        return _json(handler, data.skills())
    if rest == 'activity':
        if not any(policy.wide(sc, p) for p in policy.projects(sc, _all_projects())):
            return _nf(handler)
        return _json(handler, data.activity())
    if rest.startswith('admin/'):
        return _admin_get(handler, con, sc, rest[6:], query)
    m = re.match(r'^p/([A-Za-z0-9_.-]+)/(.*)$', rest)
    if not m:
        return _nf(handler)
    p, sub = m.group(1), m.group(2)
    if not data.known_project(p) or not policy.can(sc, 'view', p):
        return _nf(handler, f'unknown project {p!r}')
    phase = _q(query, 'phase')
    if phase and not data.NAME_RE.match(phase):
        return _json(handler, {'error': 'bad phase'}, 400)
    wide = policy.wide(sc, p)
    mine = None if wide else policy.own_blocks(sc, p)
    if sub == 'nav':
        nav = data.nav_counts(p)
        j = _filter_jobs(sc, p, data.jobs(p, 'needs_you', 100000))
        nav.update({'needs_you': j['counts']['needs_you'], 'running': j['counts']['running']})
        c = approvals.counts(con, sc, p)
        nav['approvals'] = c['needs']
        nav['my_pending'] = c['mine_pending']
        nav['perms'] = perms(con, sc, p)
        if not nav['perms']['classic']:
            nav.pop('classic_port', None)
            nav.pop('v2_port', None)
        return _json(handler, nav)
    if sub == 'overview':
        return _json(handler, _filter_overview(sc, p, data.overview(p)))
    if sub == 'blocks':
        b = data.blocks(p, phase or None)
        if not wide:
            b = dict(b, blocks=[x for x in b['blocks'] if x['name'] in mine], scoped=True)
        return _json(handler, b)
    if sub == 'graph':
        return _json(handler, _filter_graph(sc, p, block_graph(p, phase or None)))
    if sub == 'chip/explorer':
        if not policy.can(sc, 'chip', p):
            return _nf(handler)
        from . import explorer
        top = _q(query, 'top')
        tops = sorted(policy.chip_tops(p))
        top = top if top in tops else (tops[0] if tops else '')
        n, cand = _q(query, 'n'), _q(query, 'cand')
        if (n and not re.match(r'^\d{1,6}$', n)) or (cand and not _NAME.match(cand)):
            return _json(handler, {'error': 'bad n / cand'}, 400)
        return _json(handler, dict(explorer.view(p, top, n or None, cand or None), tops=tops))
    if sub == 'chip':
        if not policy.can(sc, 'chip', p):
            return _nf(handler)
        return _json(handler, chip_view(p, _q(query, 'top'), phase or None))
    if sub == 'jobs':
        f = _q(query, 'filter', 'all')
        f = f if f in ('all', 'needs_you', 'running', 'failed', 'done') else 'all'
        j = _filter_jobs(sc, p, data.jobs(p, 'all', 100000))
        sel = j['jobs'] if f == 'all' else [x for x in j['jobs'] if (x['needs_you'] if f == 'needs_you' else x['kind'] == f)]
        return _json(handler, dict(j, filter=f, jobs=sel[:400], truncated=len(sel) > 400))
    if sub == 'releases':
        return _json(handler, _filter_releases(sc, p, data.project_releases(p)))
    if sub == 'checklists':
        c = data.project_checklists(p)
        if not wide:
            rows = [r for r in c['rows'] if r['block'] in mine]
            c = {'rows': rows, 'milestones': list(dict.fromkeys(r['milestone'] for r in rows)), 'scoped': True}
        return _json(handler, c)
    if sub == 'compute':
        return _json(handler, data.compute(p, None if wide else mine))
    if sub == 'file':
        fp = unquote(_q(query, 'path'))
        if not fp or not data.allowed_file(p, fp):
            return _nf(handler)
        blk = data.file_block(p, fp)
        if not policy.can(sc, 'view_files', p, blk or None, restricted=_restricted(con, p)):
            return _nf(handler)
        vf = policy.visible_flows(sc, p)
        if vf is not None and _file_flow(p, fp) not in vf:
            return _nf(handler)
        handler._send(200, 'text/plain; charset=utf-8', data.read_file(fp))
        return True
    if sub == 'team':
        if not policy.can(sc, 'team', p):
            return _nf(handler)
        return _json(handler, team(con, sc, p))
    if sub == 'settings':
        a = store.agent_settings(con, p)
        return _json(handler, {'agents': a, 'eligible': [{'id': c, 'label': store.CLASS_LABEL[c]}
                                                        for c in store.AUTO_ELIGIBLE],
                               'never': [{'id': c, 'label': store.CLASS_LABEL[c]} for c in store.NEVER_AUTO],
                               'can_edit': policy.can(sc, 'set_agent_mode', p),
                               'restricted_blocks': _restricted(con, p),
                               'gates': store.gate_modes(con, p), 'gate_modes': list(store.GATE_MODES),
                               'gate_kinds': [{'id': 'release', 'label': 'Releases (cbflow run release, release node, '
                                               'candidate set, release lock; --publish / --override / --to-phase)'},
                                              {'id': 'signoff', 'label': 'Checklist sign-off'},
                                              {'id': 'waiver', 'label': 'Checklist waivers (waiver --action add)'}],
                               'process_db': _process_db_path(p),
                               'auto_recent': [approvals.summary(store.request(con, r['id'])) for r in con.execute(
                                   "SELECT id FROM requests WHERE project=? AND status='auto-approved' "
                                   "ORDER BY created DESC LIMIT 30", (p,))
                                   if approvals.can_see(sc, store.request(con, r['id']))]})
    if sub == 'approvals':
        tab = _q(query, 'tab', 'needs')
        tab = tab if tab in ('needs', 'mine', 'all') else 'needs'
        return _json(handler, {'tab': tab, 'items': approvals.listing(con, sc, p, tab),
                               'counts': approvals.counts(con, sc, p)})
    ma = re.match(r'^approvals/([A-Za-z0-9-]{4,40})$', sub)
    if ma:
        d = approvals.detail(con, sc, ma.group(1))
        if not d or d['project'] != p:
            return _nf(handler)
        return _json(handler, d)
    # Design Browser: the block's published DEF floorplans (scope = the block's)
    md = re.match(r'^block/([A-Za-z0-9_.-]+)/design(?:/(\d{1,9})(?:/(pins|blockages|cell))?)?$', sub)
    if md:
        from . import design
        b = md.group(1)
        if b not in data.dash_config.hierarchy(p) or not policy.can(sc, 'view', p, b) \
                or not policy.sees_physical(sc, p):
            return _nf(handler, f'unknown block {b!r}')
        if md.group(2) is None:
            return _json(handler, {'block': b, 'published': design.published(p, b)})
        pid, what = int(md.group(2)), md.group(3)
        if what is None:
            v = design.floorplan_view(p, b, pid)
        elif what == 'pins':
            v = design.pins(p, b, pid)
        elif what == 'blockages':
            v = design.blockages(p, b, pid)
        else:
            v = design.cell(p, b, pid, unquote(_q(query, 'inst')))
        return _json(handler, v) if v is not None else _nf(handler, 'no floorplan / DEF for this run of the block')
    mp = re.match(r'^block/([A-Za-z0-9_.-]+)/process(?:/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+))?$', sub)
    if mp:
        b = mp.group(1)
        if b not in data.dash_config.hierarchy(p) or not policy.can(sc, 'view', p, b):
            return _nf(handler, f'unknown block {b!r}')
        if mp.group(2):
            st = process_stage(con, sc, p, b, mp.group(2), mp.group(3), phase or None)
            return _json(handler, st) if st else _nf(handler, 'unknown stage')
        return _json(handler, process_page(con, sc, p, b, _q(query, 'board'), phase or None))
    mb = re.match(r'^block/([A-Za-z0-9_.-]+)(?:/(stage|timing|dash|releases|checklist|requestform))?$', sub)
    if mb:
        b, what = mb.group(1), mb.group(2)
        if b not in data.dash_config.hierarchy(p) or not policy.can(sc, 'view', p, b):
            return _nf(handler, f'unknown block {b!r}')
        vf = policy.visible_flows(sc, p)
        if what is None:
            exp = _q(query, 'exp')
            if exp and not data.NAME_RE.match(exp):
                return _json(handler, {'error': 'bad exp'}, 400)
            d = data.block_page(p, b, phase or None, exp or None, vf)
            d['perms'] = {'files': policy.can(sc, 'view_files', p, b, restricted=_restricted(con, p)),
                          'request': policy.can(sc, 'request:release', p, b),
                          'signoff': policy.can(sc, 'request:signoff', p, b),
                          'physical': policy.sees_physical(sc, p), 'scoped': vf is not None}
            return _json(handler, d)
        if what in ('timing',) and not policy.sees_physical(sc, p):
            return _nf(handler)
        if what == 'stage':
            if not policy.can(sc, 'view_files', p, b, restricted=_restricted(con, p)):
                return _nf(handler)
            r = data.find_run(p, _q(query, 'run'))
            if not r or r['block'] != b or (vf is not None and r['flow'] not in vf):
                return _nf(handler, 'unknown run / stage')
            st = data.stage_detail(p, _q(query, 'run'), _q(query, 'stage'))
            return _json(handler, st if st else {'error': 'unknown run / stage'}, 200 if st else 404)
        if what == 'timing':
            return _json(handler, data.timing(p, b, phase or None, _q(query, 'src') or None))
        if what == 'dash':
            return _json(handler, data.block_dash(p, b, phase or None, vf))
        if what == 'releases':
            rel = data.block_releases(p, b)
            if vf is not None:
                rel = dict(rel, phases=[dict(ph, releases=[x for x in ph['releases'] if x.get('flow') in vf])
                                        for ph in rel['phases']], scoped=True)
            return _json(handler, rel)
        if what == 'checklist':
            return _json(handler, data.block_checklist(p, b))
        if what == 'requestform':
            return _json(handler, request_form(p, b, phase or None))
    return _nf(handler)


def block_graph(p, phase):
    from . import data, taggraph
    from v2 import state as v2state
    h = data.project_header(p)
    ph = phase if phase in h['phases'] else h['current_phase']
    g = data.cached(('graph', p, ph), 20, lambda: taggraph.graph(
        p, ph, data.run_index(p), [x['exit'] for x in v2state.exit_plan(p, ph)]))
    return dict(g, phases=h['phases'])


def _filter_graph(sc, p, g):
    """A block-scoped user sees their blocks, plus their parent / children as names only."""
    from . import policy
    if policy.wide(sc, p):
        return g
    mine = policy.own_blocks(sc, p)
    g = json.loads(json.dumps(g, default=str))
    keep = {n['name'] for n in g['nodes'] if n['name'] in mine}
    near = {n['parent'] for n in g['nodes'] if n['name'] in keep} | \
        {c for n in g['nodes'] if n['name'] in keep for c in n['children']}
    nodes = []
    for n in g['nodes']:
        if n['name'] in keep:
            nodes.append(n)
        elif n['name'] in near:
            nodes.append({'name': n['name'], 'level': n['level'], 'parent': n['parent'], 'children': n['children'],
                          'hidden': True, 'releases': [], 'exit': '', 'lib_tag': '', 'lib_tag_src': ''})
    g['nodes'] = nodes
    g['edges'] = [e for e in g['edges'] if e['child'] in keep or e['parent'] in keep]
    g['tags'] = []
    g['scoped'] = True
    return g


def chip_view(p, top, phase):
    """The chip top(s), the selected top's children (hierarchy) with their status and floorplans."""
    from . import data, design, policy
    hier = data.dash_config.hierarchy(p)
    tops = sorted(policy.chip_tops(p))
    if not tops:
        return {'tops': [], 'top': '', 'children': [], 'published': []}
    top = top if top in tops else tops[0]
    bl = {b['name']: b for b in data.blocks(p, phase)['blocks']}
    kids = []

    def walk(b, depth):
        for c in hier.get(b, {}).get('children') or [x for x, sx in hier.items() if sx.get('parent') == b]:
            x = bl.get(c, {})
            kids.append({'block': c, 'parent': b, 'depth': depth, 'level': hier.get(c, {}).get('level', ''),
                         'description': hier.get(c, {}).get('description', ''), 'exit': x.get('exit', ''),
                         'next_exit': x.get('next_exit', ''), 'exits_done': x.get('exits_done', 0),
                         'exits_total': x.get('exits_total', 0), 'active': x.get('active', 0),
                         'failing': x.get('failing', 0), 'floorplans': len(design.published(p, c))})
            walk(c, depth + 1)
    walk(top, 1)
    t = bl.get(top, {})
    return {'tops': tops, 'top': top, 'phase': data.blocks(p, phase)['phase'],
            'meta': {'description': hier.get(top, {}).get('description', ''), 'level': hier.get(top, {}).get('level', ''),
                     'exit': t.get('exit', ''), 'next_exit': t.get('next_exit', ''), 'active': t.get('active', 0),
                     'failing': t.get('failing', 0)},
            'children': kids, 'published': design.published(p, top)}


def _file_flow(p, fp):
    """The flow a project file belongs to: its run's flow, or <release>/<phase>/<block>/<FLOW>/…; '' if none."""
    from . import data
    try:
        real = os.path.realpath(fp)
    except (OSError, ValueError):
        return ''
    for r in data.run_index(p):
        rd = os.path.realpath(r['run_dir']) if r['run_dir'] else ''
        if rd and (real == rd or real.startswith(rd + os.sep)):
            return r['flow']
    rel = data.dash_config.project_value(p, 'release,path')
    if rel:
        rr = os.path.realpath(rel)
        if real.startswith(rr + os.sep):
            parts = os.path.relpath(real, rr).split(os.sep)
            if len(parts) >= 4:
                return parts[2]
    return ''


def _stage_eval(con, p, b, bid, sid, phase):
    """A process stage's status (the server-side evidence snapshot of a stage request)."""
    from . import process
    st = process.stage_status(con, p, b, phase, bid, sid)
    if st:
        info = process.board_info(bid)
        st['board_label'], st['domain'] = info['label'], info['domain']
    return st


def process_boards_for(sc, p, b, page_lanes=None):
    """The discipline switcher: [{id, label, kind, mine, flows}] the user may open."""
    from . import policy, process
    out = []
    for bid, mine in policy.process_boards(sc, p):
        info = process.board_info(bid)
        out.append(dict(info, mine=mine))
    return out


def process_page(con, sc, p, b, bid, phase):
    """Switcher + the selected board (a process board, or a flow board's flow list)."""
    from . import data, policy, process
    boards = process_boards_for(sc, p, b)
    ids = [x['id'] for x in boards]
    ds = policy.domains(sc, p)
    if bid and bid not in ids and bid != 'ALL':
        bid = ''
    if not bid:
        mine = [x['id'] for x in boards if x['mine']]
        bid = mine[0] if mine else ('ALL' if ds is None else (ids[0] if ids else ''))
    ph = process.default_phase(p, b, phase)
    out = {'project': p, 'block': b, 'phase': ph, 'boards': boards, 'all_flows': ds is None, 'board_id': bid,
           'domains': None if ds is None else sorted(ds), 'labels': {x['id']: x['label'] for x in boards}}
    info = process.board_info(bid) if bid != 'ALL' else None
    if info and info['kind'] == 'process':
        out['board'] = process.evaluate(con, p, b, ph, bid)
        out['board']['mine'] = next(x['mine'] for x in boards if x['id'] == bid)
        out['board']['can_request'] = policy.can(sc, 'request:stage', p, b, info['domain'])
    elif info:
        reg = process.registry_flows({info['domain']})
        vf = policy.visible_flows(sc, p)
        out['board'] = {'id': bid, 'label': info['label'], 'domain': info['domain'], 'kind': 'flows',
                        'flows': sorted(f for f in reg if vf is None or f in vf),
                        'mine': next(x['mine'] for x in boards if x['id'] == bid)}
    else:
        out['board'] = {'id': 'ALL', 'label': 'All flows', 'kind': 'flows', 'flows': None, 'mine': False}
    return out


def process_stage(con, sc, p, b, bid, sid, phase):
    """One process stage: status, evidence, the matchers tried, approval history, what the user may do."""
    from . import approvals, policy, process, store
    if bid not in [x for x, _ in policy.process_boards(sc, p)]:
        return None
    info = process.board_info(bid)
    if not info or info['kind'] != 'process':
        return None
    ph = process.default_phase(p, b, phase)
    st = _stage_eval(con, p, b, bid, sid, ph)
    if not st:
        return None
    hist = process.stage_requests(con, p, b).get(process.stage_key(bid, sid, ph), [])
    st['history'] = [approvals.detail(con, sc, q['id']) or approvals.summary(q) for q in reversed(hist)]
    for h in st['history']:
        h.pop('payload', None)
    pend = store.request(con, st['pending']) if st['pending'] else None
    can_decide = False
    if pend:
        ok, _ = policy.eligible(sc, pend)
        prior = {e['user_id'] for e in con.execute(
            "SELECT user_id FROM request_events WHERE request_id=? AND event='approved_step'", (pend['id'],))}
        can_decide = ok and sc['uid'] not in prior
    ev = st.get('evidence') or {}
    vf = policy.visible_flows(sc, p)
    visible = not ev.get('flow') or vf is None or ev['flow'] in vf
    files = policy.can(sc, 'view_files', p, b, restricted=_restricted(con, p)) and visible
    st['since'], st['status_history'] = process.since(con, p, b, ph, bid, sid)
    st.update({'phase': ph, 'board': bid, 'board_label': info['label'], 'block': b,
               'can_request': (st['status'] in ('done', 'reapprove') and not st['pending']
                               and policy.can(sc, 'request:stage', p, b, info['domain'])),
               'can_decide': can_decide, 'open_run': files and ev.get('kind') == 'node' and ev.get('block') == b,
               'files': files, 'outside': not visible})
    if not files and ev:
        for k in ('run_dir', 'path', 'error'):
            ev.pop(k, None)
    return st


def request_form(p, b, phase):
    """Exit plan per phase + released exits, for the Request… forms."""
    from . import data
    from v2 import state as v2state
    h = data.project_header(p)
    rel = data.block_releases(p, b)
    done = {x['phase']: sorted({r['exit'] for r in x['releases'] if r.get('complete') and not r.get('variant')})
            for x in rel['phases']}
    runs = [{'run': r['run'], 'run_dir': r['run_dir'], 'flow': r['flow'], 'phase': r['phase']}
            for r in data.run_index(p) if r['block'] == b][:60]
    return {'phases': h['phases'], 'current_phase': h['current_phase'],
            'plan': {ph: [g['exit'] for g in v2state.exit_plan(p, ph)] for ph in h['phases']},
            'released': done, 'runs': runs, 'disciplines': ['RTL', 'DV', 'DFT', 'PD', 'AD', 'AL', 'ARCH', 'INT']}


def request_ctx(p, b, con=None):
    from . import data
    form = request_form(p, b, None) if b else None
    return {'blocks': _blocks_of(p), 'phases': form['phases'] if form else None,
            'stage_eval': (lambda bid, sid, ph: _stage_eval(con, p, b, bid, sid, ph)) if b else None,
            'plan': (lambda ph: form['plan'].get(ph, [])) if form else None,
            'released': (lambda ph: form['released'].get(ph, [])) if form else None,
            'run_ok': (lambda rd: any(r['run_dir'] == rd and r['block'] == b for r in data.run_index(p)))}


def team(con, sc, p):
    from . import store
    users = {}
    for m in con.execute("SELECT m.*, u.email, u.name, u.status, u.unix_login FROM memberships m JOIN users u "
                         "ON u.id=m.user_id WHERE m.project=? ORDER BY m.role, u.email", (p,)):
        ent = users.setdefault(m['user_id'], {'id': m['user_id'], 'email': m['email'], 'name': m['name'],
                                              'status': m['status'], 'unix_login': m['unix_login'] or '',
                                              'roles': []})
        ent['roles'].append({'membership_id': m['id'], 'role': m['role'], 'label': store.ROLE_LABEL[m['role']],
                             'discipline': m['discipline']})
    owners = store.block_rows(con, p)
    inv = [{'email': r['email'], 'role': r['role'], 'discipline': r['discipline'], 'blocks': json.loads(r['blocks']),
            'expires': store.iso(r['expires'])} for r in con.execute(
        "SELECT * FROM invites WHERE project=? AND used_at IS NULL AND expires>? AND purpose='invite' "
        "ORDER BY created DESC", (p, store.now()))]
    return {'project': p, 'members': list(users.values()), 'blocks': _blocks_of(p),
            'matrix': [{'block': o['block'], 'user_id': o['user_id'], 'kind': o['kind']} for o in owners],
            'invites': inv, 'invitable': list(store.TECH_ROLES), 'disciplines': list(store.DISCIPLINES),
            'discipline_labels': store.DISCIPLINE_LABEL}


def _admin_get(handler, con, sc, sub, query):
    from . import policy, store
    from core import identity_db
    if not policy.can(sc, 'admin'):
        return _nf(handler)
    if sub == 'users':
        out = []
        for u in con.execute('SELECT * FROM users ORDER BY email'):
            out.append({'id': u['id'], 'email': u['email'], 'name': u['name'], 'status': u['status'],
                        'unix_login': u['unix_login'] or '', 'created': store.iso(u['created']),
                        'roles': [{'membership_id': m['id'], 'project': m['project'], 'role': m['role'],
                                   'label': store.ROLE_LABEL[m['role']], 'discipline': m['discipline']}
                                  for m in store.memberships(con, u['id'])],
                        'cli_only': identity_db.is_placeholder(dict(u)),
                        'cli_roles': sorted({f'{r}' + ('' if pp == '*' else f' ({pp})')
                                             for pp, r in identity_db.cli_roles_of_user(con, dict(u))})})
        return _json(handler, {'users': out, 'projects': _all_projects(), 'role_labels': store.ROLE_LABEL})
    if sub == 'cli':
        e = identity_db.enforce_settings(con)
        return _json(handler, {'identity_db': store.db_path(), 'enforce': e, 'projects': _all_projects(),
                               'mapping': [['Super Admin, CAD Manager', 'cad_admin'], ['CAD Member', 'viewer (every project)'],
                                           ['Project Manager', 'viewer'], ['Chip Lead', 'chip_lead'],
                                           ['Project Lead', 'discipline_lead.<every discipline>'],
                                           ['Domain Lead ARCH / RTL / INT', 'discipline_lead.RTL'],
                                           ['Domain Lead DV / DFT / PD / AD / AL', 'discipline_lead.<same>'],
                                           ['Engineer', 'engineer'],
                                           ['Full Chip Lead / Engineer', 'engineer (+ block_owner.<top> for the lead)'],
                                           ['Block owner', 'block_owner.<block>'],
                                           ['CLI grant', 'flow_owner.<D> / viewer / grant_read']]})
    if sub == 'sessions':
        rows = [{'id': r['token_hash'][:12], 'email': r['email'], 'ip': r['ip'], 'created': store.iso(r['created']),
                 'last_seen': store.iso(r['last_seen'])} for r in con.execute(
            'SELECT s.*, u.email FROM sessions s JOIN users u ON u.id=s.user_id ORDER BY s.last_seen DESC')]
        return _json(handler, {'sessions': rows})
    if sub == 'audit':
        rows = [{'at': store.iso(r['at']), 'actor': r['actor'], 'action': r['action'], 'target': r['target'],
                 'detail': json.loads(r['detail'] or '{}'), 'ip': r['ip']} for r in con.execute(
            'SELECT * FROM audit ORDER BY id DESC LIMIT 300')]
        return _json(handler, {'audit': rows})
    if sub == 'export_roles':
        return _json(handler, export_roles_preview(con))
    return _nf(handler)


def export_roles_preview(con):
    """roles.json vs the CLI roles generated from the identity DB (core/access.py
    reads the DB itself; roles.json is the fallback / an export). A PREVIEW:
    writing it is `cbflow flow access export` (CLI)."""
    from core import identity_db
    try:
        from core import registry
        cur = json.load(open(os.path.join(registry.root(), 'global', 'config', 'access', 'roles.json')))
    except Exception:
        cur = {}
    gen = identity_db.to_roles_dict(con)

    def flat(d):
        out = set()
        for x in d.get('cad_admin') or []:
            out.add(f'cad_admin: {x}')
        for k, v in (d.get('flow_owner') or {}).items():
            out |= {f'flow_owner.{k}: {x}' for x in v}
        for p, pr in (d.get('projects') or {}).items():
            for role, v in pr.items():
                if isinstance(v, list):
                    out |= {f'projects.{p}.{role}: {x}' for x in v}
                else:
                    for q, vv in v.items():
                        out |= {f'projects.{p}.{role}.{q}: {x}' for x in vv}
        e = d.get('enforce') or {}
        out.add(f'enforce: default={bool(e.get("default"))} framework={bool(e.get("framework"))} '
                + ' '.join(f'{k}={bool(v)}' for k, v in sorted((e.get('projects') or {}).items())))
        return out
    a, b = flat(cur), flat(gen)
    notes = [f'{u["email"]}: no unix login linked — no CLI roles' for u in con.execute(
        "SELECT u.email FROM users u WHERE u.status='active' AND (u.unix_login IS NULL OR u.unix_login='') "
        "AND EXISTS (SELECT 1 FROM memberships m WHERE m.user_id=u.id)")]
    return {'diff': [f'+ {x}' for x in sorted(b - a)] + [f'- {x}' for x in sorted(a - b)], 'notes': notes,
            'apply': 'the CLI reads the identity DB directly; `cbflow flow access export` rewrites roles.json '
                     '(the fallback / review copy) from it'}


# ── POST ──────────────────────────────────────────────────────────────────
def handle_post(handler, project, path, body, ctx):
    """POST for a signed-in user (session + CSRF already checked); False = not a v3 route."""
    from . import approvals, auth, data, policy, store
    con, sc, ip = ctx['con'], ctx['sc'], ctx['ip']
    try:
        req = json.loads(body or b'{}')
        if not isinstance(req, dict):
            raise ValueError('expected a JSON object')
    except ValueError:
        return _json(handler, {'ok': False, 'error': 'bad JSON'}, 400)
    email = sc['user']['email']
    try:
        if path == '/v3/api/auth/password':
            auth.change_password(con, sc['uid'], req.get('old', ''), req.get('new', ''), ip)
            return _json(handler, {'ok': True})
        m = re.match(r'^/v3/api/requests/([A-Za-z0-9-]{4,40})/(decision|cancel|comment)$', path)
        if m:
            rid, what = m.groups()
            if what == 'decision':
                r = approvals.decide(con, sc, rid, req.get('decision'), req.get('reason', ''), ip)
                return _json(handler, {'ok': True, 'status': r['status'], 'step': r['step'],
                                       'command': r['payload'].get('command', ''),
                                       'result': r['payload'].get('result', '')})
            if what == 'cancel':
                approvals.cancel(con, sc, rid, ip)
            else:
                approvals.comment(con, sc, rid, req.get('text', ''))
            return _json(handler, {'ok': True})
        if path.startswith('/v3/api/admin/'):
            return _admin_post(handler, con, sc, path[len('/v3/api/admin/'):], req, ip)
        m = re.match(r'^/v3/api/p/([A-Za-z0-9_.-]+)/(.+)$', path)
        if not m:
            return False
        p, sub = m.groups()
        if not data.known_project(p) or not policy.can(sc, 'view', p):
            return _nf(handler)
        if sub == 'requests':
            kind, b = req.get('kind', ''), req.get('block', '') or ''
            if b and (not _NAME.match(b) or not policy.can(sc, 'view', p, b)):
                return _nf(handler)
            rid = approvals.create(con, sc, kind, p, b, req.get('discipline', '') or '', req.get('title', ''),
                                   req.get('payload') or {}, request_ctx(p, b, con) if b else {'blocks': _blocks_of(p)},
                                   ip)
            return _json(handler, {'ok': True, 'id': rid, 'request': approvals.detail(con, sc, rid)})
        if sub == 'settings/agents':
            if not policy.can(sc, 'set_agent_mode', p):
                return _json(handler, {'ok': False, 'error': 'only the Chip Lead sets the agent mode'}, 403)
            mode = req.get('mode')
            if mode not in ('human', 'auto'):
                raise ValueError('mode is human | auto')
            classes = [c for c in (req.get('classes') or []) if c in store.AUTO_ELIGIBLE]
            bad = [c for c in (req.get('classes') or []) if c not in store.AUTO_ELIGIBLE]
            if bad:
                raise ValueError(f'never allowed in Auto: {", ".join(map(str, bad))}')
            store.set_setting(con, p, 'agent_mode', mode, sc['uid'])
            store.set_setting(con, p, 'agent_auto_classes', classes, sc['uid'])
            if 'restricted_blocks' in req:
                rb = [b for b in (req.get('restricted_blocks') or []) if b in _blocks_of(p)]
                store.set_setting(con, p, 'restricted_blocks', rb, sc['uid'])
            store.audit(con, email, 'agent_mode', p, {'mode': mode, 'classes': classes}, ip)
            return _json(handler, {'ok': True, 'agents': store.agent_settings(con, p)})
        if sub == 'settings/gates':
            if not policy.can(sc, 'set_agent_mode', p):
                return _json(handler, {'ok': False, 'error': 'only the Chip Lead sets the approval gates'}, 403)
            gates = req.get('gates') or {}
            if not isinstance(gates, dict) or not gates:
                raise ValueError('gates: {kind: off | warn | enforce}')
            for k, v in gates.items():
                store.set_gate_mode(con, p, k, v, sc['uid'])
            store.audit(con, email, 'gate_modes', p, gates, ip)
            return _json(handler, {'ok': True, 'gates': store.gate_modes(con, p)})
        if sub.startswith('team/'):
            if not policy.can(sc, 'team', p):
                return _json(handler, {'ok': False, 'error': 'only the Chip Lead manages the team'}, 403)
            return _team_post(handler, con, sc, p, sub[5:], req, ip)
        return False
    except PermissionError as e:
        return _json(handler, {'ok': False, 'error': str(e)}, 403)
    except LookupError as e:
        return _json(handler, {'ok': False, 'error': str(e)}, 404)
    except (ValueError, auth.AuthError, policy.PolicyError) as e:
        return _json(handler, {'ok': False, 'error': str(e)}, 400)


def _link(handler, tok):
    host = handler.headers.get('Host', '')
    scheme = 'https' if getattr(handler.server, 'tls', False) else 'http'
    return f'{scheme}://{host}/invite/{tok}'


def _team_post(handler, con, sc, p, what, req, ip):
    from . import auth, policy, store
    email = sc['user']['email']
    if what == 'invite':
        role = req.get('role', '')
        if not policy.can(sc, 'invite', p, role=role):
            return _json(handler, {'ok': False, 'error': f'the Chip Lead invites only {", ".join(store.TECH_ROLES)}'}, 403)
        d = ','.join(store.split_disciplines(req.get('disciplines') or req.get('discipline') or ''))
        if role in ('engineer', 'domain_lead') and not d:
            raise ValueError('an Engineer / Domain Lead invite needs at least one discipline')
        blocks = [b for b in (req.get('blocks') or []) if b in _blocks_of(p)]
        if role == 'full_chip_lead':              # the Full Chip Lead owns the chip top (CLI block_owner.<top>)
            blocks += [b for b in sorted(policy.chip_tops(p)) if b not in blocks]
        tok = auth.create_invite(con, sc['uid'], req.get('email', ''), p, role, d, blocks)
        store.audit(con, email, 'invite', store.norm_email(req.get('email', '')),
                    {'project': p, 'role': role, 'discipline': d, 'blocks': blocks}, ip)
        return _json(handler, {'ok': True, 'link': _link(handler, tok), 'expires_days': 7})
    if what == 'reset_password':
        if not policy.can(sc, 'team', p):
            raise PermissionError('only the Chip Lead resets passwords of the project team')
        u = store.user(con, uid=int(req.get('user_id') or 0))
        if not u or not any(m['project'] == p and m['role'] in store.TECH_ROLES for m in store.memberships(con, u['id'])):
            raise ValueError('not a technical member (Project / Full Chip / Domain Lead, Engineer) of this project')
        tok = auth.create_reset(con, sc['uid'], u['email'])
        store.audit(con, email, 'reset_link_issued', u['email'], {'project': p}, ip)
        return _json(handler, {'ok': True, 'link': _link(handler, tok), 'expires_days': 7, 'email': u['email']})
    if what == 'block':
        b = req.get('block', '')
        if b not in _blocks_of(p):
            raise ValueError(f'unknown block {b!r}')
        u = store.user(con, uid=int(req.get('user_id') or 0))
        if not u or not any(m['project'] == p for m in store.memberships(con, u['id'])):
            raise ValueError('not a member of this project')
        kind = req.get('kind', '')
        store.set_block(con, p, b, u['id'], kind, sc['uid'])
        store.audit(con, email, 'assign_block', f'{p}/{b}', {'user': u['email'], 'kind': kind}, ip)
        return _json(handler, {'ok': True})
    if what == 'remove':
        mid = int(req.get('membership_id') or 0)
        m = con.execute('SELECT * FROM memberships WHERE id=? AND project=?', (mid, p)).fetchone()
        if not m or m['role'] not in store.TECH_ROLES:
            raise ValueError('the Chip Lead removes only technical memberships (Project / Full Chip / Domain Lead, '
                             'Full Chip Engineer, Engineer)')
        store.remove_membership(con, mid)
        if not con.execute('SELECT 1 FROM memberships WHERE user_id=? AND project=?', (m['user_id'], p)).fetchone():
            con.execute('DELETE FROM block_owners WHERE user_id=? AND project=?', (m['user_id'], p))
        store.audit(con, email, 'membership_removed', str(m['user_id']), {'project': p, 'role': m['role']}, ip)
        return _json(handler, {'ok': True})
    if what == 'disable':
        u = store.user(con, uid=int(req.get('user_id') or 0))
        if not u:
            raise ValueError('no such user')
        ms = store.memberships(con, u['id'])
        if not ms or any(m['role'] not in store.TECH_ROLES or m['project'] not in sc['projects'] or
                         'chip_lead' not in sc['projects'][m['project']]['roles'] for m in ms):
            raise PermissionError('this user has roles outside your projects — ask the Super Admin')
        status = 'active' if req.get('enable') else 'disabled'
        con.execute('UPDATE users SET status=?, updated=? WHERE id=?', (status, store.now(), u['id']))
        if status == 'disabled':
            auth.end_user_sessions(con, u['id'])
        store.audit(con, email, f'user_{status}', u['email'], {'project': p}, ip)
        return _json(handler, {'ok': True})
    return _nf(handler)


def _admin_post(handler, con, sc, what, req, ip):
    from . import auth, policy, store
    email = sc['user']['email']
    if what == 'invite':
        role = req.get('role', '')
        if not policy.can(sc, 'invite', req.get('project') or '*', role=role):
            raise PermissionError('the Super Admin appoints Chip Lead / Project Manager / CAD Manager / CAD Member')
        p = req.get('project') or '*'
        if role not in store.GLOBAL_ROLES and p not in _all_projects():
            raise ValueError('choose a project')
        tok = auth.create_invite(con, sc['uid'], req.get('email', ''), p, role, '', [])
        store.audit(con, email, 'invite', store.norm_email(req.get('email', '')), {'project': p, 'role': role}, ip)
        return _json(handler, {'ok': True, 'link': _link(handler, tok), 'expires_days': 7})
    if not policy.can(sc, 'admin'):
        raise PermissionError('Super Admin only')
    if what == 'reset_password':
        u = store.user(con, uid=int(req.get('user_id') or 0))
        if not u:
            raise ValueError('unknown user')
        tok = auth.create_reset(con, sc['uid'], u['email'])
        store.audit(con, email, 'reset_link_issued', u['email'], {}, ip)
        return _json(handler, {'ok': True, 'link': _link(handler, tok), 'expires_days': 7, 'email': u['email']})
    if what == 'user_status':
        u = store.user(con, uid=int(req.get('user_id') or 0))
        st = req.get('status')
        if not u or st not in ('active', 'disabled'):
            raise ValueError('user_id + status active | disabled')
        if u['id'] == sc['uid']:
            raise ValueError('you cannot disable yourself')
        if st == 'active' and not u['pw_hash']:
            raise ValueError('the user has not set a password yet (re-invite)')
        con.execute('UPDATE users SET status=?, updated=? WHERE id=?', (st, store.now(), u['id']))
        if st == 'disabled':
            auth.end_user_sessions(con, u['id'])
        store.audit(con, email, f'user_{st}', u['email'], {}, ip)
        return _json(handler, {'ok': True})
    if what == 'unix_login':
        u = store.user(con, uid=int(req.get('user_id') or 0))
        login = (req.get('unix_login') or '').strip()
        if not u or (login and not re.match(r'^[a-z_][a-z0-9_.-]{0,31}$', login)):
            raise ValueError('user_id + a unix login')
        con.execute('UPDATE users SET unix_login=?, updated=? WHERE id=?', (login or None, store.now(), u['id']))
        store.audit(con, email, 'unix_login', u['email'], {'unix_login': login}, ip)
        return _json(handler, {'ok': True})
    if what == 'membership_remove':
        m = con.execute('SELECT * FROM memberships WHERE id=?', (int(req.get('membership_id') or 0),)).fetchone()
        if not m:
            raise ValueError('no such membership')
        if m['role'] == 'super_admin' and m['user_id'] == sc['uid']:
            raise ValueError('you cannot remove your own Super Admin role')
        store.remove_membership(con, m['id'])
        store.audit(con, email, 'membership_removed', str(m['user_id']), {'project': m['project'], 'role': m['role']}, ip)
        return _json(handler, {'ok': True})
    if what == 'grant':
        u = store.user(con, uid=int(req.get('user_id') or 0))
        role, p = req.get('role', ''), req.get('project') or '*'
        if not u or role not in ('chip_lead', 'project_manager', 'cad_manager', 'cad_member'):
            raise ValueError('the Super Admin grants Chip Lead / Project Manager / CAD Manager / CAD Member')
        if role in ('chip_lead', 'project_manager') and p not in _all_projects():
            raise ValueError('choose a project')
        store.add_membership(con, u['id'], p, role, '', sc['uid'])
        store.audit(con, email, 'grant', u['email'], {'project': p, 'role': role}, ip)
        return _json(handler, {'ok': True})
    if what == 'enforce':
        from core import identity_db
        scope, on = req.get('scope') or 'default', bool(req.get('on'))
        e = identity_db.enforce_settings(con)
        if scope in ('default', 'framework'):
            e[scope] = on
        elif scope in _all_projects():
            e['projects'][scope] = on
        else:
            raise ValueError('scope is default | framework | <project>')
        identity_db.set_cli_setting(con, 'enforce', e, email)
        store.audit(con, email, 'cli_enforce', scope, {'on': on}, ip)
        return _json(handler, {'ok': True, 'enforce': e})
    if what == 'session_revoke':
        prefix = re.sub(r'[^0-9a-f]', '', req.get('id', ''))
        if len(prefix) < 12:
            raise ValueError('session id')
        con.execute('DELETE FROM sessions WHERE token_hash LIKE ?', (prefix + '%',))
        store.audit(con, email, 'session_revoked', prefix, {}, ip)
        return _json(handler, {'ok': True})
    return _nf(handler)
