#!/usr/bin/env python3
"""cbflow-project-kickoff — MCP server of the project-kickoff skill (stdio).

Coarse tools over scripts/kickoff.py. The spec and the staging tree live in
the server's work dir (<CBFLOW_ROOT>/.mcp_cache/cbflow-project-kickoff/work/<name>/),
never in the repo. `apply` (repo + workarea + registry + view definition +
project library tag) and the smoke SYNTH run of `validate` need confirm + reason.

  start     template from a reference project -> spec; what to ASK, what is INVALID,
            the ASSUMED values to confirm
  spec      set spec fields (dotted paths) and / or show sections; re-check
  generate  render the project into the staging tree: files, config diff vs the reference, NOTEs
  apply     (confirm) copy the stage into the repo / workarea (new files only), register, view def, tag
  validate  configs source, project info, mmmc-manager validate, library-manager check;
            (confirm) a test-mode SYNTH smoke run on a leaf block
"""
import difflib
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(HERE)
ROOT = os.path.realpath(os.path.join(SK, '..', '..', '..'))
sys.path[:0] = [os.path.join(ROOT, 'global', 'utils', 'mcp'), os.path.join(SK, 'scripts')]

from skill_mcp import SkillServer, ToolError, short, confirm_or_preview, CONFIRM_SCHEMA  # noqa: E402
import kickoff as K  # noqa: E402

srv = SkillServer('cbflow-project-kickoff')
NAME = {'type': 'string', 'description': 'the new project\'s name'}


def _lib(fn, *a, **k):
    try:
        return fn(*a, **k)
    except ValueError as e:
        raise ToolError(str(e))


def _work(name):
    if not re.match(r'^[a-z][a-z0-9_]{1,31}$', name or ''):
        raise ToolError(f'name {name!r}: lowercase letters / digits / _, starting with a letter')
    return os.path.join(srv.cache, 'work', name)


def _load(name):
    p = os.path.join(_work(name), 'spec.json')
    if not os.path.isfile(p):
        raise ToolError(f'no spec for {name} — start(like, name) first')
    return p, json.load(open(p))


def _assumed(spec):
    """The reference-derived values, compact, for the user to confirm."""
    m = spec.get('mmmc') or {}
    pe = {d: '; '.join(f'{ph}: {" ".join(x)}' for ph, x in plan.items()) for d, plan in (spec.get('phase_exits') or {}).items()}
    return {
        'cbflow_release': spec.get('cbflow_release'), 'technology': spec.get('technology'),
        'phases': ' '.join(spec.get('phases') or []), 'current_phase': spec.get('current_phase'),
        'phase_exits': pe, 'enabled_flows': {d: ' '.join(f) for d, f in (spec.get('enabled_flows') or {}).items()},
        'default_tools': ' '.join(f'{k}={v}' for k, v in (spec.get('default_tools') or {}).items()),
        'process': spec.get('process'), 'sdc_modes': spec.get('sdc_modes'),
        'power': {k: (' '.join(v) if isinstance(v, list) else v) for k, v in (spec.get('power') or {}).items()},
        'pdn_enable': spec.get('pdn_enable'),
        'lib': {k: (spec.get('paths') or {}).get(k) for k in ('lib_root', 'lib_tag_root')},
        'mmmc': {'voltage': m.get('voltage'), 'temperature': m.get('temperature'),
                 'process_corners': ' '.join(m.get('process_corners') or []),
                 'pvt_points': {c: len(v) for c, v in (m.get('pvt') or {}).items()},
                 'rc_corners': ' '.join(m.get('rc_corners') or {})},
        'dft': spec.get('dft'), 'dv_targets': spec.get('dv_targets'), 'lsf': spec.get('lsf')}


def _status(spec, show_assumed=False):
    missing, errs, warns = _lib(K.check_spec, spec)
    hl = spec.get('_help', {})
    secs = {x.split('.')[0] for x in missing}
    out = {'ready': not missing and not errs, 'ask': missing, 'invalid': errs}
    if any(s in hl for s in secs):
        out['ask_help'] = {s: hl[s] for s in sorted(secs) if s in hl}
    if warns:
        out['warnings'] = warns
    if show_assumed:
        out['assumed_from_' + str(spec.get('like'))] = _assumed(spec)
    return out


def _set_path(spec, path, value):
    cur = spec
    parts = path.split('.')
    for p in parts[:-1]:
        if not isinstance(cur.get(p), dict):
            cur[p] = {}
        cur = cur[p]
    cur[parts[-1]] = value


# ── start ──────────────────────────────────────────────────────────────────
@srv.tool('start', 'Start (or resume) a new project\'s spec from a reference project on the same tech / vendor: '
          'what to ASK the user, what is INVALID, and the ASSUMED values to confirm. Writes only the work spec.',
          {'like': {'type': 'string', 'description': 'reference project (open-source sky130 default: opensky)'},
           'name': NAME, 'fresh': {'type': 'boolean', 'description': 'discard an existing work spec'}},
          required=['like', 'name'])
def start(a):
    w = _work(a['name'])
    p = os.path.join(w, 'spec.json')
    resumed = os.path.isfile(p) and not a.get('fresh')
    if resumed:
        spec = json.load(open(p))
    else:
        spec = _lib(K.template_spec, a['like'], a['name'])
        os.makedirs(w, exist_ok=True)
        with open(p, 'w') as fh:
            json.dump(spec, fh, indent=2)
    return {'spec': short(p), 'resumed': resumed, 'like': spec.get('like'), **_status(spec, True),
            'next': 'ask the user every ASK item in one batch; confirm / change the assumed values; then '
                    'spec(name, set={...}) until ready'}


# ── spec ───────────────────────────────────────────────────────────────────
@srv.tool('spec', 'Set fields of the work spec (dotted paths, JSON values: {"hierarchy": {...}, "paths.workarea": '
          '"/abs"}) and/or show sections; returns the re-check (ASK / INVALID).',
          {'name': NAME, 'set': {'type': 'object', 'description': 'dotted path -> JSON value'},
           'show': {'type': 'array', 'items': {'type': 'string'}, 'description': 'top-level sections to return'},
           'assumed': {'type': 'boolean', 'description': 'include the assumed values'}}, required=['name'])
def spec_tool(a):
    p, spec = _load(a['name'])
    changed = []
    for k, v in (a.get('set') or {}).items():
        if k.split('.')[0] in ('like', 'name', '_assumed', '_help'):
            raise ToolError(f'{k}: fixed by start (start again with fresh=true to change the reference / name)')
        _set_path(spec, k, v)
        changed.append(k)
    if changed:
        with open(p, 'w') as fh:
            json.dump(spec, fh, indent=2)
    out = {'changed': changed, **_status(spec, bool(a.get('assumed')))}
    for s in a.get('show') or []:
        out[f'show.{s}'] = spec.get(s, '(no such section)')
    if out['ready']:
        out['next'] = 'generate(name)'
    return out


# ── generate ───────────────────────────────────────────────────────────────
@srv.tool('generate', 'Render the project into the staging tree (work dir, not the repo): files by place, the '
          'project config diff vs the reference, and NOTEs (inputs still to supply).',
          {'name': NAME, 'diff_lines': {'type': 'integer', 'description': 'config diff lines shown (default 40)'}},
          required=['name'])
def generate(a):
    p, spec = _load(a['name'])
    st = _status(spec)
    if not st['ready']:
        return {'status': 'spec not ready', **st}
    stage = os.path.join(_work(a['name']), 'stage')
    if os.path.isdir(stage):
        shutil.rmtree(stage)          # server-owned scratch; regenerated from the spec
    g = _lib(K.generate_stage, spec, p, stage)
    groups = {}
    for rel in g['files']:
        d, f = os.path.split(rel)
        groups.setdefault(d, []).append(f)
    places = {d: (fs if len(fs) <= 6 else fs[:4] + [f'… +{len(fs) - 4}']) for d, fs in groups.items()}
    ref, new = spec['like'], spec['name']
    rf = K.proj_files(ref)['global']
    nf = os.path.join(stage, os.path.relpath(K.proj_files(new)['global'], ROOT))
    diff = [l.rstrip('\n') for l in difflib.unified_diff(open(rf).readlines(), open(nf).readlines(),
                                                          f'{ref}_config.tcl', f'{new}_config.tcl', n=0)
            if not l.startswith(('---', '+++', '@@'))]
    n = int(a.get('diff_lines') or 40)
    grouped = {}
    for note in g['notes']:
        b = note.split(' ', 1)[0]
        key = re.sub(r'(?<![A-Za-z0-9])' + re.escape(b) + r'(?![A-Za-z0-9])', '<b>', note)
        grouped.setdefault(key, []).append(b)
    notes = [f"{k}  [<b> = {', '.join(v)}]" if len(v) > 1 else k.replace('<b>', v[0]) for k, v in grouped.items()]
    h, secs = srv.store({'files': g['files'], 'config_diff': diff, 'notes': g['notes']}, ['files', 'config_diff', 'notes'])
    return {'staged': len(g['files']), 'stage': short(stage), 'places': places,
            'config_diff': [l[:160] for l in diff[:n]], 'config_diff_lines': len(diff),
            'notes': notes[:20], 'more_notes': max(0, len(notes) - 20), 'warnings': g['warnings'],
            'handle': h, 'sections': secs,
            'next': 'show the user the files, the diff and every NOTE; apply(name) only on their explicit yes'}


# ── apply ──────────────────────────────────────────────────────────────────
@srv.tool('apply', 'Create the project from the staging tree: repo configs, workarea user configs, dirs, registry '
          'entry, MMMC view definition, project library tag. New files only; preview first; needs confirm.',
          dict({'name': NAME}, **CONFIRM_SCHEMA), required=['name'])
def apply(a):
    stage = os.path.join(_work(a['name']), 'stage')
    if not os.path.isfile(os.path.join(stage, 'STAGE.json')):
        raise ToolError('nothing staged — generate(name) first')
    st, targets, clash, registered = _lib(K.apply_plan, stage)
    if clash or registered:
        return {'status': 'REFUSED — nothing done', 'would_overwrite': [short(c) for c in clash][:20],
                'already_registered': registered}
    where = {}
    for t in targets.values():
        k = 'repo' if t.startswith(ROOT + os.sep) else st['workarea']
        where[k] = where.get(k, 0) + 1
    view = {'project': st['project'], 'files': where, 'mkdirs': [d for d in st['mkdirs'] if not os.path.isdir(d)],
            'registry': f"master_projects.json projects.{st['project']} (chip lead {st['registry_entry'].get('chip_lead')})",
            'then': ['cbflow flow mmmc-manager generate-view-def --style flow (mmmc_view_definition.tcl)'] +
                    ([f"cbflow flow library-manager project-tag create --tag {st['library']['project_tag']} "
                      f"--base {st['library']['base_tag']}"] if st['library'].get('project_tag') else []),
            'undo': 'every path in <stage>/APPLIED.json'}
    pv = confirm_or_preview(a, view)
    if pv:
        return pv
    log = []
    made = _lib(K.apply_stage, stage, log.append)
    return {'status': 'APPLIED', 'made': len(made), 'record': short(os.path.join(stage, 'APPLIED.json')),
            'log': log, 'next': f"validate(project={st['project']})"}


# ── validate ───────────────────────────────────────────────────────────────
@srv.tool('validate', 'Can runs launch? Configs source, project info, mmmc-manager validate, library-manager check '
          '(read-only); smoke=true adds a test-mode SYNTH run on a leaf block (creates a run: needs confirm).',
          dict({'project': {'type': 'string'}, 'smoke': {'type': 'boolean'},
                'smoke_block': {'type': 'string'}, 'keep_smoke': {'type': 'boolean'}}, **CONFIRM_SCHEMA),
          required=['project'])
def validate(a):
    p = a['project']
    if not os.path.isfile(K.proj_files(p)['global']):
        raise ToolError(f'project {p}: no global project config')
    out = {'project': p}
    if a.get('smoke'):
        wa, blk, ucs = _lib(K.smoke_plan, p, a.get('smoke_block'))
        if not ucs:
            out['smoke'] = f'FAIL — no {short(os.path.join(wa, blk or "_"))}/uc_SYNTH*.tcl'
        else:
            pv = confirm_or_preview(a, {'smoke': f'test-mode SYNTH of {blk} from {os.path.basename(ucs[0])} '
                                                 '(xterm / LSF off, run_name kickoff_smoke): workspace create + run all',
                                        'cleanup': 'kept' if a.get('keep_smoke') else 'run dir + RACE DB removed after'})
            if pv:
                return pv
    log = []
    res = _lib(K.validate_static, p, log.append)
    if a.get('smoke') and 'smoke' not in out:
        res += _lib(K.validate_smoke, p, a.get('smoke_block'), bool(a.get('keep_smoke')), log.append)
    out['checks'] = [f"{'PASS' if ok else 'FAIL'} {n}" + (f' — {d[:200]}' if d else '') for n, ok, d in res]
    out['passed'] = f"{sum(1 for r in res if r[1])}/{len(res)}"
    if not a.get('smoke'):
        out['smoke'] = 'not run (smoke=true runs a test-mode SYNTH; needs the user\'s yes)'
    return out


if __name__ == '__main__':
    srv.serve()
