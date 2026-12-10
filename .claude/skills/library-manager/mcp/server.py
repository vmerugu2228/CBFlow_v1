#!/usr/bin/env python3
"""cbflow-library-manager — MCP server of the library-manager skill (stdio).

Coarse tools over the skill's scripts (latest_releases / port_compat) and
`cbflow flow library-manager`; results stay small, the big parts behind a
handle (`detail`). Tools that create or change a tag need confirm + reason.
Switching runs to a tag (user configs / the PD overlay) is never done here —
the lines are returned for the user.

  tags     base + project tags of a tech (layer, base, FROZEN, blocks) and who uses each tag
  plan     latest block releases + the exact create / add commands for a new project tag
  check    required-view table (+ a design's cells) + port compatibility (+ status), compacted
  compare  a new tag vs a reference tag: lib_config keys and linked files, tag names masked
  tag_op   (confirm) generate | create_project_tag | add | freeze — one library-manager command
"""
import glob
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(HERE)
ROOT = os.path.realpath(os.path.join(SK, '..', '..', '..'))
sys.path[:0] = [os.path.join(ROOT, 'global', 'utils', 'mcp'), os.path.join(SK, 'scripts')]

from skill_mcp import SkillServer, ToolError, contained, short, confirm_or_preview, CONFIRM_SCHEMA  # noqa: E402
import latest_releases as LR  # noqa: E402
import port_compat as PC  # noqa: E402

srv = SkillServer('cbflow-library-manager')
CB = os.path.join(ROOT, 'bin', 'cbflow')
ANSI = re.compile(r'\x1b\[[0-9;]*m')
SET_RE = re.compile(r'^\s*set\s+(\S+)\s+(?:"([^"]*)"|\{([^}]*)\}|(\S+))', re.M)
CATS = ('stdcell', 'memory', 'io', 'ip', 'analog')


# ── helpers ────────────────────────────────────────────────────────────────
def _sets(path):
    if not os.path.isfile(path):
        return {}
    out = {}
    for m in SET_RE.finditer(open(path, errors='replace').read()):
        out[m.group(1)] = next(g for g in m.groups()[1:] if g is not None)
    return out


def _proj(project):
    """{tech, tag_root, default_tag, workarea} of a project (global + PD overlay)."""
    g = _sets(os.path.join(ROOT, 'global', 'config', 'project', project, 'v1.0.0', f'{project}_config.tcl'))
    pd = _sets(os.path.join(ROOT, 'PD', 'config', 'project', project, 'v1.0.0', f'{project}_pd_config.tcl'))
    if not g:
        raise ToolError(f'unknown project {project}')
    return {'tech': g.get('project(technology)', ''), 'tag_root': pd.get('project(lib_tag_root)', ''),
            'default_tag': pd.get('project(lib_config_tag)', ''), 'workarea': pd.get('project(workarea_path)', '')}


def _projects():
    return sorted(os.path.basename(os.path.dirname(os.path.dirname(f)))
                  for f in glob.glob(os.path.join(ROOT, 'global', 'config', 'project', '*', 'v1.0.0', '*_config.tcl'))
                  if os.path.basename(f) == os.path.basename(os.path.dirname(os.path.dirname(f))) + '_config.tcl')


def _blocks(td):
    f = os.path.join(td, 'blocks_config.tcl')
    if not os.path.isfile(f):
        return ''
    return ' '.join(sorted(set(re.findall(r'tech\(block,([^,)]+),', open(f, errors='replace').read()))))


def _tag_dir(p, tag, project):
    for d in (os.path.join(p['tag_root'], p['tech'], 'projects', project, tag), os.path.join(p['tag_root'], p['tech'], tag)):
        if os.path.isfile(os.path.join(d, 'lib_config.tcl')):
            return d
    return None


_USAGE = None
TAG_RX = re.compile(r'^\s*set\s+project\(lib_config_tag\)\s+"?([^"\s;]+)', re.M)


def _usage():
    """{tag: {project_default, user_configs, runs}} — one pass over the PD overlays, workarea user configs
    and run user_configs of every project."""
    global _USAGE
    if _USAGE is not None:
        return _USAGE
    out = {}

    def ent(t):
        return out.setdefault(t, {'project_default': [], 'user_configs': [], 'runs': 0})
    for pr in _projects():
        try:
            p = _proj(pr)
        except ToolError:
            continue
        if p['default_tag']:
            ent(p['default_tag'])['project_default'].append(pr)
        wa = p['workarea']
        if not wa or not os.path.isdir(wa):
            continue
        for f in glob.glob(os.path.join(wa, '*', 'uc_*.tcl')):
            for t in set(TAG_RX.findall(open(f, errors='replace').read())):
                if short(f) not in ent(t)['user_configs']:
                    ent(t)['user_configs'].append(short(f))
        for f in glob.glob(os.path.join(wa, '*', '*_run_*', 'setup', 'user_config.tcl')):
            for t in set(TAG_RX.findall(open(f, errors='replace').read())):
                ent(t)['runs'] += 1
    _USAGE = out
    return out


def _users(tag):
    return _usage().get(tag, {'project_default': [], 'user_configs': [], 'runs': 0})


def _lm(args, timeout=1800):
    r = subprocess.run([CB, 'flow', 'library-manager'] + args, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    return r.returncode, ANSI.sub('', r.stdout + r.stderr)


def _info(txt):
    return [re.sub(r'^\[(INFO|WARNING|ERROR)\]\s?', lambda m: '' if m.group(1) == 'INFO' else m.group(1) + ' ', ln).rstrip()
            for ln in txt.splitlines()]


# ── tags ───────────────────────────────────────────────────────────────────
@srv.tool('tags', 'Base and project library tags of a tech (layer, base, FROZEN, blocks) and, per tag, who uses it '
          '(project default, workarea user configs, runs).',
          {'project': {'type': 'string', 'description': 'its tech, tag root and project tags'},
           'tag': {'type': 'string', 'description': 'only this tag (with its users)'}}, required=['project'])
def tags(a):
    p = _proj(a['project'])
    root = os.path.join(p['tag_root'], p['tech'])
    out = {'tech': p['tech'], 'root': root, 'project_default': p['default_tag'], 'base': {}, 'project_tags': {}}
    for d in sorted(glob.glob(os.path.join(root, '*', 'lib_config.tcl'))):
        t = os.path.basename(os.path.dirname(d))
        if a.get('tag') and t != a['tag']:
            continue
        td = os.path.dirname(d)
        blk = _blocks(td)
        out['base'][t] = ('combined (legacy) blocks: ' + blk if blk else 'base') + (' FROZEN' if os.path.exists(os.path.join(td, 'FROZEN')) else '')
    for d in sorted(glob.glob(os.path.join(root, 'projects', a['project'], '*', 'lib_config.tcl'))):
        td = os.path.dirname(d)
        t = os.path.basename(td)
        if a.get('tag') and t != a['tag']:
            continue
        base = open(os.path.join(td, 'BASE')).read().strip() if os.path.isfile(os.path.join(td, 'BASE')) else '?'
        blk = _blocks(td)
        out['project_tags'][t] = f'base {base} blocks: {blk or "-"}' + (' FROZEN' if os.path.exists(os.path.join(td, 'FROZEN')) else '')
    names = [a['tag']] if a.get('tag') else list(out['base']) + list(out['project_tags'])
    out['used_by'] = {}
    for t in names:
        u = _users(t)
        if u['project_default'] or u['user_configs'] or u['runs']:
            out['used_by'][t] = {'default_of': u['project_default'], 'runs': u['runs'],
                                 'user_configs': u['user_configs'][:8] + ([f"+{len(u['user_configs']) - 8}"] if len(u['user_configs']) > 8 else [])}
    out['rule'] = 'never modify a tag in used_by — build a new one and let the user switch'
    return out


# ── plan ───────────────────────────────────────────────────────────────────
@srv.tool('plan', 'Latest implementation release per block (phase, exit / ECO, PV sibling, SPEF corners) and the '
          'exact commands for a new project tag: project-tag create, add (PV / --pv-pending), check, switch lines.',
          {'project': {'type': 'string'}, 'tag': {'type': 'string', 'description': 'the new project tag name'},
           'base': {'type': 'string', 'description': 'base tag (default: the previous project tag\'s base)'},
           'from_tag': {'type': 'string', 'description': 'previous project tag to start from'},
           'blocks': {'type': 'array', 'items': {'type': 'string'}}}, required=['project'])
def plan(a):
    pr = a['project']
    p = _proj(pr)
    try:
        r = LR.latest_all(pr, a.get('blocks'))
    except ValueError as e:
        raise ToolError(e.args[0])
    rows = {b: (f"{x['phase']}/{x['flow']}/{x['tag']} PV={'yes' if x['pv'] else 'PENDING'} spef={' '.join(x['spef_corners']) or '-'}"
                if x else 'no implementation release') for b, x in r['blocks'].items()}
    tag = a.get('tag') or '<PTAG>'
    base = a.get('base')
    if not base and a.get('from_tag'):
        bf = os.path.join(p['tag_root'], p['tech'], 'projects', pr, a['from_tag'], 'BASE')
        base = open(bf).read().strip() if os.path.isfile(bf) else None
    base = base or '<BASE>'
    t = ['--tech', p['tech'], '--project', pr]
    cmds = [' '.join(['project-tag create'] + t + ['--tag', tag, '--base', base] + (['--from', a['from_tag']] if a.get('from_tag') else []))]
    if r['with_pv']:
        cmds.append(' '.join(['add'] + t + ['--tag', tag, '--category block --path'] + [short(x) for x in r['with_pv']]))
    if r['no_pv']:
        cmds.append(' '.join(['add'] + t + ['--tag', tag, '--category block --pv-pending --path'] + [short(x) for x in r['no_pv']]))
    cmds.append(f"check --tech {p['tech']} --lib_tag {tag}")
    out = {'project': pr, 'tech': p['tech'], 'latest': rows,
           'commands (cbflow flow library-manager …)': cmds,
           'switch (user edits)': [f'set project(lib_config_tag) "{tag}"   ;# in the run user configs, or the PD overlay for the default'],
           'after_runs_use_it (offer)': [f'project-tag freeze --tech {p["tech"]} --project {pr} --tag {tag}',
                                         'cbflow flow release lock --project %s --phase <P> --block <b> --exit <exit> --reason "in %s"' % (pr, tag)]}
    if a.get('tag'):
        if _tag_dir(p, a['tag'], pr):
            u = _users(a['tag'])
            out['warning'] = f"tag {a['tag']} exists" + (f" and is used ({len(u['user_configs'])} user configs, {u['runs']} runs, default of {u['project_default']}) — pick a new name"
                                                       if u['runs'] or u['user_configs'] or u['project_default'] else ' — add extends it (user\'s yes)')
    out['next'] = 'tag_op(create_project_tag …) then tag_op(add …) for each add command — each after the user\'s approval'
    return out


# ── check ──────────────────────────────────────────────────────────────────
def _parse_check(txt):
    lines = _info(txt)
    rows, hdr, notes, other = [], None, [], []
    for ln in lines:
        s = ln.strip()
        if s.startswith('|'):
            cells = [c.strip() for c in s.strip('|').split('|')]
            if cells[0] in ('category', 'cell'):
                hdr, cols = cells, 2 if cells[0] == 'category' else 3   # library table / cell table
            elif hdr:
                bad = {h: c for h, c in zip(hdr[cols:], cells[cols:]) if c and c not in ('OK', 'OK†', '—', 'n/a')
                       and not re.fullmatch(r'(\d+)/\1\*?', c)}
                if bad or '(none in tag)' not in cells[1]:
                    rows.append(' '.join(cells[:cols]) + ': ' + (' '.join(f'{k}={v}' for k, v in bad.items()) if bad else 'OK'))
        elif s.startswith('NOTE'):
            notes.append(s[4:].strip()[:200])
        elif re.search(r'(MISSING|missing|Missing|FAIL|ERROR|WARNING|Overall|Layers|lib corners|spef corners|instantiated|'
                       r'netlist .* vs|rtl .* vs|Cells with|modules)', s) and not s.startswith(('+', 'OK =')):
            other.append(s[:240])
    return rows, notes, other


@srv.tool('check', 'Check a library tag: required-view table (non-OK cells only), notes, a design\'s instantiated '
          'cells vs the tag (design + netlist_tag / rtl_tag), port compatibility of its blocks, optional status.',
          {'lib_tag': {'type': 'string'}, 'project': {'type': 'string'},
           'design': {'type': 'string'}, 'netlist_tag': {'type': 'string'}, 'rtl_tag': {'type': 'string'},
           'phase': {'type': 'string'}, 'status': {'type': 'boolean', 'description': 'also library-manager status'},
           'parent_netlists': {'type': 'array', 'items': {'type': 'string'},
                               'description': '<parent>=<netlist.v> extra parents for port compatibility'}},
          required=['lib_tag', 'project'])
def check(a):
    pr, tag = a['project'], a['lib_tag']
    p = _proj(pr)
    args = ['check', '--tech', p['tech'], '--lib_tag', tag, '--project', pr]
    for k in ('design', 'netlist_tag', 'rtl_tag', 'phase'):
        if a.get(k):
            args += [f'--{k}', a[k]]
    rc, txt = _lm(args)
    rows, notes, other = _parse_check(txt)
    out = {'command': 'library-manager ' + ' '.join(args), 'rc': rc, 'views': rows, 'notes': notes, 'summary': other}
    td = _tag_dir(p, tag, pr)
    if td:
        try:
            pc = PC.compat(os.path.join(td, 'lib_config.tcl'), [x for x in a.get('parent_netlists') or []], pr)
            out['port_compat'] = {'errors': pc['errors'], 'warnings': pc['warnings'],
                                  'not_ok': [{k: v for k, v in x.items() if v not in ([], 0, '')}
                                             for x in pc['results'] if x['result'] != 'OK']}
        except ValueError as e:
            out['port_compat'] = {'error': str(e)}
    if a.get('status'):
        _, st = _lm(['status', '--tech', p['tech'], '--project', pr, '--lib_tag', tag])
        out['status'] = [ln for ln in _info(st) if ln.strip() and not re.match(r'\s*[╔╚║═─=]', ln)][:40]
    h, secs = srv.store({'raw': _info(txt)}, ['raw'])
    out.update(handle=h, sections=secs)
    return out


# ── compare ────────────────────────────────────────────────────────────────
@srv.tool('compare', 'A tag vs a reference tag: lib_config.tcl keys (tag names masked) and linked files per '
          'category — only the differences.',
          {'project': {'type': 'string'}, 'tag': {'type': 'string'}, 'reference': {'type': 'string'}},
          required=['project', 'tag', 'reference'])
def compare(a):
    p = _proj(a['project'])
    dirs = {}
    for k in ('tag', 'reference'):
        d = _tag_dir(p, a[k], a['project'])
        if not d:
            raise ToolError(f'no tag {a[k]} under {p["tag_root"]}/{p["tech"]}')
        dirs[k] = d

    def keys(d, t):
        txt = open(os.path.join(d, 'lib_config.tcl'), errors='replace').read().replace(d, '<TAG>').replace(t, '<TAG>')
        return {ln.strip() for ln in txt.splitlines() if ln.strip().startswith('set ')}

    def links(d):
        out = set()
        for c in CATS + ('block',):
            for root, _, files in os.walk(os.path.join(d, c)):
                for f in files:
                    fp = os.path.join(root, f)
                    if os.path.islink(fp):
                        out.add(os.path.relpath(fp, d))
        return out
    kt, kr = keys(dirs['tag'], a['tag']), keys(dirs['reference'], a['reference'])
    lt, lr = links(dirs['tag']), links(dirs['reference'])
    only = {'keys_only_in_tag': sorted(kt - kr), 'keys_only_in_reference': sorted(kr - kt),
            'files_only_in_tag': sorted(lt - lr), 'files_only_in_reference': sorted(lr - lt)}
    h, secs = srv.store(only, list(only))
    return {'tag': short(dirs['tag']), 'reference': short(dirs['reference']),
            'counts': {k: len(v) for k, v in only.items()},
            **{k: [x[:200] for x in v[:12]] for k, v in only.items()}, 'handle': h, 'sections': secs,
            'note': 'explain every difference (reference.md lists the known ones) before going on'}


# ── tag_op ─────────────────────────────────────────────────────────────────
@srv.tool('tag_op', 'Run one tag-changing library-manager command: generate (base tag) | create_project_tag | '
          'add | freeze. Refuses a tag in use. Without confirm: the preview (command + checks).',
          dict({'action': {'type': 'string', 'enum': ['generate', 'create_project_tag', 'add', 'freeze']},
                'project': {'type': 'string'}, 'tag': {'type': 'string'},
                'base': {'type': 'string', 'description': 'create_project_tag'},
                'from_tag': {'type': 'string', 'description': 'create_project_tag: previous project tag'},
                'category': {'type': 'string', 'description': 'add: block|memory|io|ip|analog|stdcell'},
                'paths': {'type': 'array', 'items': {'type': 'string'}, 'description': 'add: release / library dirs'},
                'pv_pending': {'type': 'boolean'},
                'generate_args': {'type': 'array', 'items': {'type': 'string'},
                                  'description': 'generate: the flags after --tag (--lib-root … --exclude …)'},
                'in_use_ok': {'type': 'boolean', 'description': 'the user explicitly allowed changing a tag in use'}},
               **CONFIRM_SCHEMA), required=['action', 'project', 'tag'])
def tag_op(a):
    pr, tag, act = a['project'], a['tag'], a['action']
    p = _proj(pr)
    t = ['--tech', p['tech']]
    exists = _tag_dir(p, tag, pr)
    if act == 'generate':
        if exists:
            raise ToolError(f'tag {tag} exists — generate makes a new base tag; use add to extend')
        ga = a.get('generate_args') or []
        if not any(x.startswith('--lib-root') for x in ga) or not any(x.startswith('--stdcell-path') for x in ga):
            raise ToolError('generate needs --lib-root <stdcell lib> and --stdcell-path (reference.md recipe)')
        if any(x.rstrip('/').endswith('libs.ref') for x in ga):
            raise ToolError('--lib-root / path at libs.ref pulls the IO LEFs in — point it at the stdcell library')
        args = ['generate'] + t + ['--tag', tag, '--lib-tag-root', p['tag_root']] + ga
    elif act == 'create_project_tag':
        if exists:
            raise ToolError(f'tag {tag} exists')
        if not a.get('base'):
            raise ToolError('create_project_tag needs base')
        args = ['project-tag', 'create'] + t + ['--project', pr, '--tag', tag, '--base', a['base']] + \
            (['--from', a['from_tag']] if a.get('from_tag') else [])
    elif act == 'add':
        if not exists:
            raise ToolError(f'no tag {tag} — add extends an existing tag (create / generate first)')
        if not a.get('category') or not a.get('paths'):
            raise ToolError('add needs category and paths')
        paths = [contained(x) for x in a['paths']]
        args = ['add'] + t + ['--tag', tag, '--project', pr, '--category', a['category']] + \
            (['--pv-pending'] if a.get('pv_pending') else []) + ['--path'] + paths
    elif act == 'freeze':
        if not exists:
            raise ToolError(f'no tag {tag}')
        args = ['project-tag', 'freeze'] + t + ['--project', pr, '--tag', tag]
    else:
        raise ToolError(f'unknown action {act}')
    users = _users(tag) if exists else {'project_default': [], 'user_configs': [], 'runs': 0}
    in_use = bool(users['project_default'] or users['user_configs'] or users['runs'])
    if in_use and act == 'add' and not a.get('in_use_ok'):
        raise ToolError(f"tag {tag} is used by {users['runs']} runs / {len(users['user_configs'])} user configs / default of "
                        f"{users['project_default']} — build a new tag (plan) or get the user's explicit yes (in_use_ok)")
    if exists and os.path.exists(os.path.join(exists, 'FROZEN')) and act != 'freeze':
        raise ToolError(f'tag {tag} is FROZEN')
    pv = confirm_or_preview(a, {'command': 'cbflow flow library-manager ' + ' '.join(short(x) for x in args),
                                'tag_dir': short(exists) if exists else 'new',
                                'in_use': users if in_use else 'no'})
    if pv:
        return pv
    rc, txt = _lm(args)
    lines = [ln for ln in _info(txt) if ln.strip()]
    errs = [ln for ln in lines if re.search(r'ERROR|Error|refus|FAIL', ln)]
    return {'rc': rc, 'errors': errs[:10], 'tail': lines[-15:],
            'next': 'check(lib_tag, project) — and compare(tag, reference) for a new base tag'}


if __name__ == '__main__':
    srv.serve()
