"""SmartGrid v3 policy — the single source of the access rules.

The server enforces these; the UI only mirrors them.

  scope(con, user)                      what a user covers (projects, roles, disciplines, blocks)
  can(sc, action, project, block, discipline, role)
      view | view_files | classic | chip | invite | assign_block | set_agent_mode | admin
      | request:<kind> | approve:<kind>
  chip_tops(project)                     the chip top(s): hierarchy blocks with no parent
  visible_blocks(sc, project, all_blocks)    the blocks a user may see in a project
  domains(sc, project)                   the user's domains (None = every domain)
  visible_flows(sc, project)             the flows a domain-scoped user may see (None = all)
  process_boards(sc, project)            the process / flow boards (disciplines) the user may open
  route(kind, payload, tapeout)          the approver steps of a request
  eligible(sc, req)                      may this user decide the request's current step?

Standard library only (imported by the MCP base too, through store.py).
"""
from . import store

PROJECT_WIDE = ('super_admin', 'cad_manager', 'cad_member', 'project_manager', 'chip_lead', 'project_lead')
# Full Chip Lead / Engineer: every block in view (integration), acting on the chip top only
FULL_CHIP = store.FULL_CHIP_ROLES
VIEW_WIDE = PROJECT_WIDE + FULL_CHIP
# who appoints whom (role -> roles the appointer must hold; chip_lead / cad_manager are per scope)
APPOINTERS = {'chip_lead': ('super_admin',), 'project_manager': ('super_admin',), 'cad_manager': ('super_admin',),
              'cad_member': ('super_admin', 'cad_manager'), 'project_lead': ('chip_lead',),
              'full_chip_lead': ('chip_lead',), 'full_chip_engineer': ('chip_lead',),
              'domain_lead': ('chip_lead',), 'engineer': ('chip_lead',), 'super_admin': ()}
TECH_REQUEST = ('chip_lead', 'project_lead', 'domain_lead', 'engineer', *FULL_CHIP)
# Full Chip Explorer: the top floorplan with its children (project-wide technical roles)
CHIP_VIEW = ('super_admin', 'cad_manager', 'cad_member', 'chip_lead', 'project_lead', *FULL_CHIP)


class PolicyError(Exception):
    """A request the rules refuse (shown to the user)."""


def scope(con, user):
    """{'user', 'global': set(roles), 'projects': {p: {'roles', 'disciplines', 'blocks'}},
    'team_blocks': {p: {block: set(disciplines of the owner)}}}"""
    if not user or user.get('status') != 'active':
        return None
    sc = {'user': user, 'uid': user['id'], 'global': set(), 'projects': {}, 'lead_blocks': {}}
    for m in store.memberships(con, user['id']):
        if m['project'] == '*':
            sc['global'].add(m['role'])
            continue
        p = sc['projects'].setdefault(m['project'], {'roles': set(), 'disciplines': set(), 'blocks': set()})
        p['roles'].add(m['role'])
        if m['discipline']:
            p['disciplines'].add(m['discipline'])
        elif m['role'] in ('engineer', 'domain_lead'):
            p['any_discipline'] = True            # a legacy membership without a domain: every domain
    for b in store.block_rows(con, uid=user['id']):
        if b['project'] in sc['projects']:
            sc['projects'][b['project']]['blocks'].add(b['block'])
    # a Domain Lead also sees the blocks of the engineers in their disciplines
    for p, ent in sc['projects'].items():
        if 'domain_lead' not in ent['roles']:
            continue
        rows = con.execute(
            "SELECT b.block FROM block_owners b JOIN memberships m ON m.user_id=b.user_id AND m.project=b.project "
            "JOIN users u ON u.id=b.user_id WHERE b.project=? AND m.role='engineer' AND u.status='active' "
            f"AND m.discipline IN ({','.join('?' * len(ent['disciplines']))})",
            [p, *sorted(ent['disciplines'])]).fetchall() if ent['disciplines'] else []
        sc['lead_blocks'][p] = {r['block'] for r in rows}
    return sc


def roles_in(sc, project):
    """All roles the user holds for a project (global roles included)."""
    if not sc:
        return set()
    out = set(sc['global'])
    if project and project in sc['projects']:
        out |= sc['projects'][project]['roles']
    return out


def projects(sc, all_projects):
    """The projects a user may open."""
    if not sc:
        return []
    if sc['global']:
        return list(all_projects)
    return [p for p in all_projects if p in sc['projects']]


def wide(sc, project):
    """Project-wide visibility (every block)."""
    return bool(roles_in(sc, project) & set(VIEW_WIDE))


def chip_tops(project):
    """The chip top(s) of a project: hierarchy blocks with no parent (lazy: config read only)."""
    try:
        from . import data
        h = data.dash_config.hierarchy(project)
    except Exception:  # noqa: BLE001 — no config: no top
        return set()
    return {b for b, spec in h.items() if not spec.get('parent')}


def own_blocks(sc, project):
    ent = (sc or {}).get('projects', {}).get(project)
    if not ent:
        return set()
    out = set(ent['blocks']) | sc['lead_blocks'].get(project, set())
    if ent['roles'] & set(FULL_CHIP):
        out |= chip_tops(project)
    return out


def _acts_wide(sc, project):
    """May act (request) on any block: the project-wide roles; full-chip roles act on the top only."""
    return bool(roles_in(sc, project) & set(PROJECT_WIDE))


def visible_blocks(sc, project, all_blocks):
    if not sc or not roles_in(sc, project):
        return []
    if wide(sc, project):
        return list(all_blocks)
    mine = own_blocks(sc, project)
    return [b for b in all_blocks if b in mine]


def disciplines(sc, project):
    """None = every discipline; else the Domain Lead's set."""
    r = roles_in(sc, project)
    if r & set(VIEW_WIDE) or 'engineer' in r:
        return None
    return set(sc['projects'].get(project, {}).get('disciplines', set())) or None


def domains(sc, project):
    """The user's domains in a project: None = every domain (project-wide roles, and
    legacy Engineer memberships that name no domain); else the set of the user's
    Domain Lead / Engineer domains (ARCH / RTL / DV / INT / DFT / PD / AD / AL)."""
    r = roles_in(sc, project)
    if not r:
        return set()
    if r & set(VIEW_WIDE):
        return None
    ent = sc['projects'].get(project, {})
    if ent.get('any_discipline'):
        return None
    return set(ent.get('disciplines', set()))


def visible_flows(sc, project):
    """None = every flow; else the flows of the user's process boards (from
    config/process_disciplines.json) plus the flows whose flow(discipline,*) is one
    of the user's domains (global flow_registry.tcl)."""
    ds = domains(sc, project)
    if ds is None:
        return None
    from . import process                            # lazy: config + registry reads only
    return process.domain_flows(ds)


def sees_physical(sc, project):
    """Timing / Design Browser: project-wide roles and PD / DFT domains."""
    ds = domains(sc, project)
    return ds is None or bool(ds & {'PD', 'DFT'})


def process_boards(sc, project):
    """[(board id, mine)] the user may open, in board order: every board for
    project-wide roles (mine = False); else the boards of the user's domains."""
    from . import process
    ds = domains(sc, project)
    out = []
    for b in process.all_boards():
        if ds is None:
            out.append((b['id'], False))
        elif b['domain'] in ds:
            out.append((b['id'], True))
    return out


def can(sc, action, project=None, block=None, discipline=None, role=None, restricted=()):
    """True when the user may do `action` (see module doc)."""
    if not sc:
        return False
    r = roles_in(sc, project)
    if action == 'admin':
        return 'super_admin' in sc['global']
    if action == 'invite':
        if role in ('chip_lead', 'project_manager', 'cad_manager'):
            return 'super_admin' in sc['global']
        if role == 'cad_member':
            return bool(sc['global'] & {'super_admin', 'cad_manager'})
        if role in store.TECH_ROLES:
            return project in sc['projects'] and 'chip_lead' in sc['projects'][project]['roles']
        return False
    if action in ('assign_block', 'set_agent_mode', 'team'):
        return project in sc['projects'] and 'chip_lead' in sc['projects'][project]['roles']
    if not r:
        return False
    if action == 'view':
        return True if block is None else (wide(sc, project) or block in own_blocks(sc, project))
    if action == 'classic':
        return wide(sc, project)
    if action == 'chip':
        return bool(r & set(CHIP_VIEW)) and sees_physical(sc, project)
    if action == 'view_files':
        if r <= {'project_manager'}:
            return False
        if r & {'super_admin', 'chip_lead', 'project_lead'}:
            return True
        if r & {'cad_manager', 'cad_member', *FULL_CHIP} and not (r & {'domain_lead', 'engineer'}):
            return block not in set(restricted or ())
        return block is not None and block in own_blocks(sc, project)
    if action.startswith('request:'):
        kind = action.split(':', 1)[1]
        if kind == 'signoff':
            ok = bool(r & {'project_manager', *TECH_REQUEST})
        elif kind == 'stage':                     # a stage approval of a process board
            ds = domains(sc, project)
            ok = bool(r & set(TECH_REQUEST)) and (ds is None or not discipline or discipline in ds)
        elif kind == 'access':
            ok = True
        elif kind == 'agent_action':
            ok = bool(r & {'cad_manager', 'cad_member', *TECH_REQUEST})
        elif kind in ('release', 'waiver', 'ownership'):
            ok = bool(r & set(TECH_REQUEST))
        else:
            return False
        if ok and block and not (_acts_wide(sc, project) or block in own_blocks(sc, project)):
            return False
        return ok
    if action.startswith('approve:'):
        kind = action.split(':', 1)[1]
        if kind in ('access', 'ownership', 'waiver'):
            return 'chip_lead' in r
        if kind in ('release', 'agent_action', 'signoff', 'stage'):
            if r & {'chip_lead', 'project_lead'}:
                return True
            if 'domain_lead' in r:
                ds = sc['projects'][project]['disciplines']
                if (not discipline or discipline in ds) and (block is None or block in own_blocks(sc, project)):
                    return True
            if 'full_chip_lead' in r and block in chip_tops(project):
                return True
        if kind == 'framework':
            return 'cad_manager' in sc['global']
        return False
    return False


def route(kind, payload=None, tapeout=frozenset({'BTO', 'MTO'}), waiver_policy=None):
    """Approver steps for a request; PolicyError for a request the rules refuse."""
    pl = payload or {}
    ex = str(pl.get('exit') or '').upper()
    if kind == 'release':
        if ex in tapeout or pl.get('publish') or pl.get('override') or pl.get('to_phase'):
            return [{'roles': ['chip_lead'], 'label': 'Chip Lead'}]
        return [{'roles': ['domain_lead', 'full_chip_lead', 'project_lead', 'chip_lead'],
                 'label': 'Domain Lead / Full Chip Lead (chip top) / Project Lead / Chip Lead'}]
    if kind == 'waiver':
        wp = waiver_policy or {}
        base = ex.split('_ECO')[0]
        if base in tapeout and str(wp.get(f'allow_{base.lower()}_waivers', 'false')).lower() != 'true':
            raise PolicyError(f'waivers are not allowed at {base} (waiver_config: allow_{base.lower()}_waivers false)')
        return [{'roles': ['chip_lead'], 'label': 'Chip Lead'}]
    if kind in ('access', 'ownership'):
        role = pl.get('role') or ''
        if role in ('chip_lead', 'project_manager', *store.GLOBAL_ROLES):
            if role == 'cad_member':
                return [{'roles': ['super_admin', 'cad_manager'], 'label': 'Super Admin / CAD Manager'}]
            return [{'roles': ['super_admin'], 'label': 'Super Admin'}]
        return [{'roles': ['chip_lead'], 'label': 'Chip Lead'}]
    if kind == 'signoff':
        return [{'roles': ['domain_lead', 'full_chip_lead'], 'label': 'Domain Lead / Full Chip Lead (step 1)'},
                {'roles': ['chip_lead'], 'label': 'Chip Lead (step 2)'}]
    if kind == 'agent_action':
        return store.agent_steps(pl.get('class') or 'other')
    if kind == 'stage':
        d = pl.get('domain') or ''
        lab = store.DISCIPLINE_LABEL.get(d, d)
        return [{'roles': ['domain_lead', 'full_chip_lead', 'project_lead', 'chip_lead'],
                 'label': f'Domain Lead ({lab}) / Full Chip Lead (chip top) / Project Lead / Chip Lead'}]
    raise PolicyError(f'unknown request kind {kind!r}')


def eligible(sc, req):
    """(ok, role) — may this user decide the request's current step?"""
    if not sc or req['status'] != 'pending':
        return False, ''
    if req.get('requester_id') == sc['uid']:
        return False, ''                                   # nobody approves their own request
    steps = req['steps'] or []
    if req['step'] >= len(steps):
        return False, ''
    need = steps[req['step']]['roles']
    have = roles_in(sc, req['project'])
    for role in need:                                      # first matching role, in the step's order
        if role not in have:
            continue
        if role == 'domain_lead':
            ds = sc['projects'].get(req['project'], {}).get('disciplines', set())
            if req.get('discipline') and req['discipline'] not in ds:
                continue
            if req.get('block') and req['block'] not in own_blocks(sc, req['project']):
                continue
            if not req.get('discipline') and not req.get('block'):
                continue
        if role == 'full_chip_lead' and req.get('block') not in chip_tops(req['project']):
            continue                                       # the Full Chip Lead decides for the chip top only
        if role == 'chip_lead' and req['project'] not in sc['projects']:
            continue
        return True, role
    return False, ''
