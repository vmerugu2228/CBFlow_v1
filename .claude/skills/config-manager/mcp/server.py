#!/usr/bin/env python3
"""cbflow-config-manager — MCP server of the config-manager skill (stdio).

Coarse tools over scripts/cfgm.py; results stay small, the big parts behind
a handle (`detail`). `change` writes a config only with confirm + reason and
keeps every cfgm gate: the ownership gate (project configs), --framework
(framework / tech / exit / registry), --restricted (edit-restricted
variables), the run-owner gate, backup, source + cascade check with
automatic revert, and the change log.

  locate    every setter of a key in the cascade, the winner, the sourced
            effective value for a flow / tool, run-level setters, guards
  search    regex over the cascade files
  cascade   the cascade files in order, by scope
  owners    who may edit each scope of a project (and whether I may)
  change    (confirm) one edit: preview = old -> new + gates; apply = cfgm set --apply
  history   the change log (who, when, old -> new, reason, backup)
"""
import glob
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(HERE)
ROOT = os.path.realpath(os.path.join(SK, '..', '..', '..'))
sys.path[:0] = [os.path.join(ROOT, 'global', 'utils', 'mcp'), os.path.join(SK, 'scripts')]

from skill_mcp import SkillServer, ToolError, contained, short, confirm_or_preview, CONFIRM_SCHEMA  # noqa: E402
import cfgm  # noqa: E402

srv = SkillServer('cbflow-config-manager')
DISC_SCHEMA = {'type': 'array', 'items': {'type': 'string'},
               'description': f'limit to these: {", ".join(cfgm.DISCS)}, global (default all)'}
BASE = {'project': {'type': 'string'}, 'disc': DISC_SCHEMA,
        'flow': {'type': 'string', 'description': 'e.g. PNR (limits node configs to this flow)'},
        'tool': {'type': 'string', 'description': 'tool overlay, e.g. openroad'}}
VALIDATE = {'mmmc': 'mmmc-manager validate', 'lib': 'library-manager check', 'exit': 'cbflow flow checklist list-checks',
            'framework': 'cbflow test --static'}


def _lib(fn, *a, **k):
    try:
        return fn(*a, **k)
    except ValueError as e:
        raise ToolError(str(e))
    except re.error as e:
        raise ToolError(f'bad regex: {e}')


def _discs(a):
    d = a.get('disc') or None
    bad = [x for x in d or [] if x not in cfgm.DISCS + ('global',)]
    if bad:
        raise ToolError(f'unknown discipline {bad}; one of {list(cfgm.DISCS) + ["global"]}')
    return d


def _run_setters(run, key):
    """Setters of key in a run's user_config + override_config[.*].tcl (applied in that order)."""
    sd = os.path.join(contained(run), 'setup')
    files = [os.path.join(sd, 'user_config.tcl'), os.path.join(sd, 'override_config.tcl')] + \
        sorted(glob.glob(os.path.join(sd, 'override_config.*.tcl')))
    out = []
    for f in files:
        if os.path.isfile(f):
            out += [{'file': short(f), 'line': ln, 'var': var, 'value': val[:120]}
                    for ln, var, val in cfgm.find_sets(f, key)]
    return out


# ── locate ─────────────────────────────────────────────────────────────────
@srv.tool('locate', 'Where a key is set across the cascade (glob ok: pnr(oss,*)), which setter wins, the '
          'sourced effective value for a flow/tool, run-level setters, and info-exists guards.',
          dict(BASE, key={'type': 'string', 'description': "array(key), e.g. 'pnr(oss,place,density)'"},
               run={'type': 'string', 'description': 'run dir: also its user_config / override_config*'}),
          required=['project', 'key'])
def locate(a):
    key, p = a['key'], a['project']
    hits = _lib(cfgm.where_hits, p, key, _discs(a), a.get('flow'), a.get('tool'))
    eff = [h for h in hits if h['effective']]
    out = {'project': p, 'key': key, 'setters': len(hits), 'vars': len(eff)}
    if len(eff) == 1:
        h = eff[0]
        out['effective'] = {'value': h['value'][:200], 'at': f"{h['file']}:{h['line']}", 'scope': h['scope']}
    elif eff:
        byf = {}
        for h in eff[:40]:
            byf.setdefault(f"{h['file']} [{h['scope']}]", []).append(f"L{h['line']} {h['var']} = {h['value'][:70]}")
        out['effective'] = byf
        if len(eff) > 40:
            out['more_vars'] = len(eff) - 40
    shadowed = [f"{h['var']} @ {h['file']}:{h['line']} = {h['value'][:60]}" for h in hits if not h['effective']]
    if shadowed:
        out['overridden'] = shadowed[:15]
    guards = []
    for f in sorted({h['file'] for h in hits}):
        t = open(os.path.join(cfgm.ROOT, f), errors='replace').read()
        if re.search(r'info\s+exists\s+' + re.escape(key.split('(')[0]) + r'\(', t):
            guards.append(f)
    if guards:
        out['guarded_in'] = guards[:10]
        out['guard_note'] = 'an `if {![info exists …]}` setter keeps an earlier value (first writer wins there)'
    if a.get('flow') and not any(c in key for c in '*?['):
        rows_, nfiles = _lib(cfgm.show_rows, p, key, a['flow'], a.get('tool'))
        out['sourced'] = ({'value': rows_[-1][1][:200], 'set_last_by': rows_[-1][0],
                           'changes': [f'{f}: {v[:60]}' for f, v in rows_]} if rows_
                          else f'not set after sourcing {nfiles} files')
    if a.get('run'):
        rs = _run_setters(a['run'], key)
        out['run_setters'] = rs or 'none (the cascade value stands for this run)'
        if rs:
            out['run_note'] = 'user_config, then override_config.tcl -> .<stage> -> .<branch> -> .<node>; last writer wins'
    if not hits and not out.get('run_setters'):
        out['note'] = f'not set in the {", ".join(a.get("disc") or ["all"])} cascade — `search` for a near name'
    if len(hits) > 45:
        h, secs = srv.store({'setters': hits}, ['setters'])
        out.update(handle=h, sections=secs)
    return out


# ── search ─────────────────────────────────────────────────────────────────
@srv.tool('search', 'Regex search over the project\'s cascade files (limited by disc / flow). Returns the '
          'first matches; the rest behind a handle.',
          dict(BASE, text={'type': 'string', 'description': 'regex'},
               max={'type': 'integer', 'description': 'matches shown (default 40)'}),
          required=['project', 'text'])
def search(a):
    hits = _lib(cfgm.grep_hits, a['project'], a['text'], _discs(a), a.get('flow'), a.get('tool'))
    n = int(a.get('max') or 40)
    files = {}
    for x in hits:
        files[x['file']] = files.get(x['file'], 0) + 1
    out = {'matches': len(hits), 'files': len(files),
           'hits': [f"{x['file']}:{x['line']}: {x['text'].strip()[:130]}" for x in hits[:n]]}
    if len(hits) > n:
        h, secs = srv.store({'hits': hits, 'per_file': files}, ['hits', 'per_file'])
        out.update(per_file=dict(sorted(files.items(), key=lambda kv: -kv[1])[:15]), handle=h, sections=secs)
    return out


# ── cascade ────────────────────────────────────────────────────────────────
@srv.tool('cascade', 'The project\'s config cascade in order (project -> overlays -> tech -> registry -> flow -> '
          'node configs -> mmmc -> exit), grouped by scope; full list behind a handle.', BASE, required=['project'])
def cascade(a):
    rows = _lib(cfgm.files_list, a['project'], _discs(a), a.get('flow'), a.get('tool'))
    groups = []
    for r in rows:
        d, f = os.path.split(r['file'])
        if groups and groups[-1]['scope'] == r['scope'] and groups[-1]['dir'] == d:
            groups[-1]['files'].append(f)
        else:
            groups.append({'scope': r['scope'], 'dir': d, 'files': [f]})
    for g in groups:
        if len(g['files']) > 8:
            g['files'] = g['files'][:6] + [f'… +{len(g["files"]) - 6} more']
    h, secs = srv.store({'files': rows}, ['files'])
    return {'project': a['project'], 'files': len(rows), 'order': groups, 'handle': h, 'sections': secs,
            'run_level': '<run>/setup/user_config.tcl, then override_config.tcl -> .<stage> -> .<branch> -> .<node>'}


# ── owners ─────────────────────────────────────────────────────────────────
@srv.tool('owners', 'Who may edit each scope of a project\'s configs (chip lead, discipline owners) and '
          'whether the current user may.', {'project': {'type': 'string'}}, required=['project'])
def owners(a):
    t = _lib(cfgm.owners_table, a['project'])
    return {'project': t['project'], 'chip_lead': t['chip_lead'] or 'unset', 'me': t['me'],
            'scopes': {r['scope']: {'owners': r['owners'], 'me': 'may edit' if r['may_edit'] else 'read-only'}
                       for r in t['scopes']},
            'framework': 'framework / tech / exit / registry affect every project: only with the user\'s explicit '
                         'go-ahead (framework=true)'}


# ── change ─────────────────────────────────────────────────────────────────
def _validate_hint(key, scope):
    if key.startswith(('mmmc', 'mmmc_config')) or 'mmmc' in key:
        return VALIDATE['mmmc']
    if 'lib' in key and 'tag' in key:
        return VALIDATE['lib']
    if scope == 'exit':
        return VALIDATE['exit']
    if scope in ('framework', 'registry', 'tech'):
        return VALIDATE['framework']
    return None


@srv.tool('change', 'Edit one config statement. Without confirm: preview (old -> new, scope, gates). With '
          'confirm: backup, write, source + cascade check (auto-revert), change log. Gates never bypassed.',
          dict({'file': {'type': 'string', 'description': 'config file (relative to the CBflow root or absolute)'},
                'key': {'type': 'string'}, 'value': {'type': 'string', 'description': 'Tcl value as written: "OSS4", {a b}, 0.25'},
                'why': {'type': 'string', 'description': 'why the change is made (goes in the change log)'},
                'project': {'type': 'string'},
                'add': {'type': 'boolean', 'description': 'append when the key is not set in the file'},
                'framework': {'type': 'boolean', 'description': 'framework/tech/exit/registry file: only on the user\'s explicit yes'},
                'restricted': {'type': 'boolean', 'description': 'edit-restricted variable: only on the user\'s explicit yes'}},
               **CONFIRM_SCHEMA), required=['file', 'key', 'value', 'why'])
def change(a):
    path = contained(a['file'])
    if not a.get('add') and os.path.isfile(path) and any(
            ln for ln, _, _ in cfgm.find_sets(path, a['key'])) and cfgm.replace_stmt(open(path).read(), a['key'], '')[0] is None:
        ln = cfgm.find_sets(path, a['key'])[0][0]
        raise ToolError(f"{a['key']} is an entry of an `array set` block ({short(path)}:{ln}); cfgm rewrites only "
                        "`set` statements — set it in a narrower scope (user_config / project overlay) instead, "
                        "or ask the owner to edit the block")
    plan = _lib(cfgm.plan_set, path, a['key'], a['value'], a.get('why'), a.get('project'),
                bool(a.get('add')), bool(a.get('framework')), bool(a.get('restricted')))
    view = {'file': plan['file'], 'scope': plan['scope'] + (f" {plan['project']}" if plan['project'] else ''),
            'key': plan['key'], 'old': plan['old'][:300], 'new': plan['new'][:300], 'why': a['why']}
    if plan['problems']:
        req = {'file': plan['file'], 'key': plan['key'], 'old': plan['old'][:200], 'new': plan['new'][:200],
               'reason': a['why']}
        if plan['scope'].startswith('project-') and plan['project']:
            try:
                t = cfgm.owners_table(plan['project'])
                req['send_to'] = next((r['owners'] for r in t['scopes'] if r['scope'] == plan['scope']), [])
            except ValueError:
                pass
        return {'status': 'REFUSED', 'gates': plan['problems'], 'change': view,
                'change_request': req,
                'note': 'never edit the file another way; framework / restricted only on the user\'s explicit yes'}
    nxt = _validate_hint(a['key'], plan['scope'])
    pv = confirm_or_preview(a, dict(view, checks='file sources alone' + (' + project cascade sources' if plan['project'] else '')
                                    + '; failure reverts', then=nxt or 'nothing'))
    if pv:
        return pv
    plan['reason'] = f"{a['why']} (approved: {a['reason'].strip()})"
    r = _lib(cfgm.apply_set, plan)
    return {'status': 'APPLIED', 'change': view, 'backup': r['backup'], 'log': r['log'],
            **({'validate_next': nxt} if nxt else {})}


# ── history ────────────────────────────────────────────────────────────────
@srv.tool('history', 'The config-manager change log of a project (who, when, old -> new, reason, backup); '
          'newest first.',
          {'project': {'type': 'string'}, 'file': {'type': 'string', 'description': 'part of the file path'},
           'all_projects': {'type': 'boolean', 'description': 'include other projects\' / framework logs'},
           'max': {'type': 'integer', 'description': 'rows (default 20)'}}, required=['project'])
def history(a):
    rows = _lib(cfgm.history_rows, a['project'], a.get('file'))
    if not a.get('all_projects'):
        rows = [r for r in rows if f"/{a['project']}/" in r.get('file', '')]
    rows = rows[::-1]
    n = int(a.get('max') or 20)
    show = [{'at': r['at'], 'user': r.get('user', ''), 'file': r.get('file', ''), 'key': r.get('key', ''),
             'old': str(r.get('old', ''))[:80], 'new': str(r.get('new', ''))[:80],
             'reason': str(r.get('reason', ''))[:120], 'backup': r.get('backup', '')} for r in rows[:n]]
    out = {'project': a['project'], 'changes': len(rows), 'rows': show}
    if not rows:
        out['note'] = 'no config-manager changes recorded'
    if len(rows) > n:
        h, secs = srv.store({'rows': rows}, ['rows'])
        out.update(handle=h, sections=secs)
    return out


if __name__ == '__main__':
    srv.serve()
