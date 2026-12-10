#!/usr/bin/env python3
"""cbflow-flow-manager — MCP server of the flow-manager skill (stdio).

Coarse tools over scripts/flowm.py; results stay small, the big parts behind
a handle (`detail`). Every framework / project change (a new component
version, a release cut, a project pin) needs confirm + reason; the pin goes
through config-manager's `set` (owner gate, backup, check, change log).

  overview     releases, current, each project's pin and state, drift / stale counts,
               (project) newer releases + framework commits since its release
  changes      drift (released components edited since) or stale (what a new release captures)
  issues       failing jobs grouped by flow / stage / first error (+ command-file audit)
  new_version  (confirm) copy-on-write: edit in place, or branch the next / a named version
  cut          (confirm) copy + `cbflow flow release create` + freeze
  pin          (confirm) project(cbflow_release) via config-manager
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(HERE)
ROOT = os.path.realpath(os.path.join(SK, '..', '..', '..'))
sys.path[:0] = [os.path.join(ROOT, 'global', 'utils', 'mcp'), os.path.join(SK, 'scripts')]


def _launcher_env():
    """The env the cbflow launcher exports (global/bin/_cbflow_paths.sh: CBFLOW_*, *_VERSION);
    flowm / release_cmd read FLOW_CONFIG_VERSION etc. strictly."""
    r = subprocess.run(['bash', '-c', f'source "{ROOT}/global/bin/_cbflow_paths.sh" >/dev/null 2>&1; env -0'],
                       capture_output=True, text=True)
    for kv in r.stdout.split('\0'):
        k, _, v = kv.partition('=')
        if k.startswith('CBFLOW_') or k.endswith('_VERSION'):
            os.environ.setdefault(k, v)


_launcher_env()

from skill_mcp import SkillServer, ToolError, short, confirm_or_preview, CONFIRM_SCHEMA  # noqa: E402
import flowm  # noqa: E402

srv = SkillServer('cbflow-flow-manager')


def _lib(fn, *a, **k):
    try:
        return fn(*a, **k)
    except ValueError as e:
        raise ToolError(str(e))
    except FileNotFoundError as e:
        raise ToolError(f'not found: {e.filename}')


def _group(names, depth=2):
    """['cmds.PNR.opensource.openroad', …] -> {'cmds.PNR': ['opensource.openroad', …]} (fewer tokens)."""
    out = {}
    for n in names:
        parts = n.split('.')
        out.setdefault('.'.join(parts[:depth]), []).append('.'.join(parts[depth:]) or '-')
    return out


# ── overview ───────────────────────────────────────────────────────────────
@srv.tool('overview', 'Flow releases, the current one, each project\'s pin (latest / behind / unset), drift '
          'and stale counts; with project: newer releases and framework commits since its release.',
          {'project': {'type': 'string'}, 'drift': {'type': 'boolean', 'description': 'count drift of each pinned '
           'release (default true; pre-hash releases use git history)'}})
def overview(a):
    s = _lib(flowm.status_data)
    out = {'current': s['current'] or '-', 'latest': s['latest'],
           'releases': [f"{r['version']} {r['created']} {r['components']} comps ({r['hashed']} hashed): "
                        f"{r['description'][:80]}" for r in s['releases']],
           'projects': {p: f"{x['release'] or '-'} ({x['state']})" for p, x in s['projects'].items()}}
    st = _lib(flowm.stale_data, s['latest'] or None)
    out['stale_vs_latest'] = {'new': len(st['new']), 'newer': len(st['newer']), 'gone': len(st['gone']),
                              'on_disk': s['on_disk'], 'in_latest': s['in_latest']}
    if a.get('drift', True):
        used = sorted({x['release'] for x in s['projects'].values() if x['release'] in [r['version'] for r in s['releases']]}
                      | ({s['current']} if s['current'] else set()))
        out['drift'] = {}
        for v in used:
            d = _lib(flowm.drift_data, v)
            kinds = {}
            for _, k, _ in d['changed']:
                kinds[k] = kinds.get(k, 0) + 1
            out['drift'][v] = f"{len(d['changed'])}/{d['total']} changed {kinds}" + (
                f" ({d['nohash']} pre-hash: git history)" if d['nohash'] else '')
    if a.get('project'):
        w = _lib(flowm.watch_data, a['project'])
        if not w['ok']:
            out['watch'] = f"{a['project']}: project(cbflow_release) {w['pin'] or 'unset'} is not a release"
        else:
            out['watch'] = {'runs': w['pin'], 'created': w['created'][:10],
                            'newer': [f'{v}: {d[:120]}' for v, d in w['newer']],
                            'framework_commits': len(w['commits']), 'recent': w['commits'][:8]}
    out['next'] = 'changes(kind=drift|stale, release) for the component list; pin(project, release) to retag'
    return out


# ── changes ────────────────────────────────────────────────────────────────
@srv.tool('changes', 'drift: components of a release edited / missing / committed since it was cut. stale: '
          'components on disk a new release would add or move. Names grouped; details behind a handle.',
          {'kind': {'type': 'string', 'enum': ['drift', 'stale']},
           'release': {'type': 'string', 'description': 'default: current (drift) / latest (stale)'}},
          required=['kind'])
def changes(a):
    if a['kind'] == 'drift':
        d = _lib(flowm.drift_data, a.get('release'))
        by = {}
        for name, k, why in d['changed']:
            by.setdefault(k, []).append(name)
        rows = [{'component': n, 'kind': k, 'why': w} for n, k, w in d['changed']]
        h, secs = srv.store({'changed': rows}, ['changed'])
        return {'release': d['release'], 'created': d['created'][:10], 'changed': len(rows), 'of': d['total'],
                'pre_hash': d['nohash'], 'by_kind': {k: _group(v) for k, v in by.items()},
                'handle': h, 'sections': secs,
                'meaning': 'projects pinned to this release run the edited files; never fix drift by editing a '
                           'released version — cut a new release or branch a version'}
    s = _lib(flowm.stale_data, a.get('release'))
    rows = ([{'component': k, 'state': 'NEW', 'version': c, 'path': p} for k, p, c in s['new']]
            + [{'component': k, 'state': 'NEWER', 'version': f'{o} -> {c}'} for k, o, c in s['newer']]
            + [{'component': k, 'state': 'GONE'} for k in s['gone']])
    h, secs = srv.store({'components': rows}, ['components'])
    return {'release': s['release'] or '(none)', 'new': len(s['new']), 'newer': len(s['newer']), 'gone': len(s['gone']),
            'new_components': _group([k for k, _, _ in s['new']]),
            'newer_versions': {k: f'{o} -> {c}' for k, o, c in s['newer'][:25]},
            'gone_components': s['gone'][:25], 'handle': h, 'sections': secs,
            **({'next': 'a new release would capture these: cut(version, desc)'} if s['new'] or s['newer'] else {})}


# ── issues ─────────────────────────────────────────────────────────────────
@srv.tool('issues', 'Failing jobs from the RACE databases grouped by flow / stage / first error (most frequent '
          'first), optionally with the command-file audit\'s missing handlers.',
          {'project': {'type': 'string'}, 'days': {'type': 'integer', 'description': 'default 7'},
           'audit': {'type': 'boolean'}, 'max': {'type': 'integer', 'description': 'groups shown (default 20)'}})
def issues(a):
    days = int(a.get('days') or 7)
    g = _lib(flowm.issues_data, a.get('project'), days)
    rows = [{'n': len(runs), 'flow': f, 'stage': st, 'error': e or '(no error text)', 'runs': sorted(set(runs))}
            for (f, st, e), runs in sorted(g.items(), key=lambda kv: -len(kv[1]))]
    n = int(a.get('max') or 20)
    out = {'days': days, 'project': a.get('project') or 'all', 'failed_jobs': sum(r['n'] for r in rows),
           'groups': len(rows),
           'top': [f"{r['n']}x {r['flow']} {r['stage']}: {r['error'][:110]} [{', '.join(r['runs'][:2])}"
                   f"{' …' if len(r['runs']) > 2 else ''}]" for r in rows[:n]]}
    data = {'groups': rows}
    if a.get('audit'):
        al = flowm.audit_lines()
        out['audit'] = {'missing': len(al) - 1, 'summary': al[-1] if al else '', 'first': al[:-1][:10]}
        data['audit'] = al
    if len(rows) > n or a.get('audit'):
        h, secs = srv.store(data, list(data))
        out.update(handle=h, sections=secs)
    out['triage'] = ('flow issue (command file / handler / utility / tool config) -> cmd-manager / config-manager / '
                     'code fix; design or run issue (inputs, constraints, QoR) -> the run\'s skill '
                     '(rtl2gds, timing-eco, drc-fix, checklist)')
    return out


# ── new_version ────────────────────────────────────────────────────────────
@srv.tool('new_version', 'Before editing a versioned component / file: says edit-in-place (unreleased, or '
          'freezing off) or branches the next version (or `to`). Branching needs confirm.',
          dict({'component': {'type': 'string', 'description': 'e.g. cmds.PNR.opensource.openroad'},
                'file': {'type': 'string', 'description': 'a file inside a versioned component'},
                'to': {'type': 'string', 'description': 'branch to this version explicitly (patch)'},
                'from': {'type': 'string', 'description': 'with to: source version (default current)'}},
               **CONFIRM_SCHEMA))
def new_version(a):
    if bool(a.get('component')) == bool(a.get('file')) and not (a.get('to') and a.get('component')):
        raise ToolError('give component or file (patch with `to` needs component)')
    if a.get('to'):
        p = _lib(flowm.plan_patch, a['component'], a['to'], a.get('from'))
        view = {'component': p['component'], 'copy': f"{short(str(p['src']))} -> {short(str(p['dst']))}",
                'note': f"{p['from']} stays as released; projects not pinned to the new release keep it"}
        pv = confirm_or_preview(a, view)
        if pv:
            return pv
        dst = flowm.apply_patch(p)
    else:
        fp = os.path.join(ROOT, a['file']) if a.get('file') and not os.path.isabs(a['file']) else a.get('file')
        p = _lib(flowm.plan_edit, a.get('component'), fp)
        if p['action'] != 'new_version':
            why = ('not in any release' if p['action'] == 'in_place_unreleased' else
                   'released, but freezing is off (flow(release,freeze) false) — shows as drift until the next release')
            return {'component': p['component'], 'version': p['top'], 'action': 'edit in place',
                    'target': short(p['target']), 'why': why}
        view = {'component': p['component'], 'version': p['top'],
                'state': ('frozen (read-only)' if p['locked'] else 'released') + (f" in {', '.join(p['releases'])}" if p['releases'] else ''),
                'copy': f"{p['top']} -> {p['next']}"}
        pv = confirm_or_preview(a, view)
        if pv:
            return pv
        dst = flowm.apply_edit(p)
    return {'created': short(dst), 'next': ['edit there (cmd-manager for command files, lint after)',
                                            'test: cbflow test --e2e --flows <F>; a sandbox run pinned with <arr>(tool,version)',
                                            'cut(version, desc) then pin(project, release)']}


# ── cut ────────────────────────────────────────────────────────────────────
@srv.tool('cut', 'Cut flow release vX.Y.Z: copy the selected components\' newest versions to it, `cbflow flow '
          'release create`, freeze them (when flow(release,freeze) is on). Preview first; needs confirm.',
          dict({'version': {'type': 'string'}, 'desc': {'type': 'string', 'description': 'what changed'},
                'components': {'type': 'string', 'description': 'cmds (default) | all | comma list'}},
               **CONFIRM_SCHEMA), required=['version', 'desc'])
def cut(a):
    comps = a.get('components') or 'cmds'
    c = _lib(flowm.plan_cut, a['version'], comps)
    st = _lib(flowm.stale_data)
    view = {'version': a['version'], 'desc': a['desc'], 'mode': 'freeze' if c['freeze'] else 'copy (freezing off)',
            'copied': len(c['plan']), 'selected': comps,
            'copies': [f'{n} {t} -> {a["version"]}' for n, _, t in c['plan'][:10]],
            'captured_at_newest': len(c['disk']) - len(c['plan']),
            'vs_latest': f"{len(st['new'])} new, {len(st['newer'])} newer, {len(st['gone'])} gone",
            'before_cutting': 'bin/cbflow test --static + the e2e of the flows that changed'}
    if len(c['plan']) > 10:
        view['more'] = len(c['plan']) - 10
    pv = confirm_or_preview(a, view)
    if pv:
        return pv
    lines = []
    r = _lib(flowm.apply_cut, c, a['desc'], lines.append)
    return {'release': a['version'], 'components': r['components'], 'frozen': r['frozen'], 'log': lines[-8:],
            'next_for_user': [f'cbflow flow release set-current --version {a["version"]}  (if it should be the default)',
                              f'pin(project, {a["version"]}) per project']}


# ── pin ────────────────────────────────────────────────────────────────────
@srv.tool('pin', 'Retag a project to a flow release: project(cbflow_release) through config-manager (owner '
          'gate, backup, check, log). Preview first; needs confirm. New runs get it; existing runs keep theirs.',
          dict({'project': {'type': 'string'}, 'release': {'type': 'string'},
                'why': {'type': 'string', 'description': 'reason for the change log'}}, **CONFIRM_SCHEMA),
          required=['project', 'release', 'why'])
def pin(a):
    code, out = _lib(flowm.pin_run, a['project'], a['release'], a['why'], False)
    lines = [l.strip() for l in out.splitlines() if l.strip()]
    if code:
        return {'status': 'REFUSED', 'config_manager': lines,
                'note': 'not an owner -> a change request for the chip lead (config-manager owners)'}
    pv = confirm_or_preview(a, {'config_manager': lines[:2]})
    if pv:
        return pv
    code, out = _lib(flowm.pin_run, a['project'], a['release'], f"{a['why']} (approved: {a['reason'].strip()})", True)
    lines = [l.strip() for l in out.splitlines() if l.strip()]
    if code:
        raise ToolError('; '.join(lines)[-600:])
    return {'status': 'APPLIED', 'config_manager': lines,
            'effect': f"new runs of {a['project']} use flow release {a['release']}; existing runs keep their "
                      'environment (retrace / recreate to pick it up)'}


if __name__ == '__main__':
    srv.serve()
