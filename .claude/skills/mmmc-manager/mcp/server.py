#!/usr/bin/env python3
"""cbflow-mmmc-manager — MCP server of the mmmc-manager skill (stdio).

Coarse tools over the skill's scripts (mmmc_inventory / mmmc_qor /
mmmc_recommend) and `cbflow flow mmmc-manager` (read-only subcommands);
results stay small, the big parts behind a handle (`detail`). Launching a
validation STA run needs confirm + reason. Config-writing mmmc-manager
subcommands (set-node, add-*, remove-*, generate*) are never run here — the
tools return them as text for the user.

  inventory     what the project declares + what the library tag can time; ERROR / WARN / INFO checks
  analyze       QoR across scenarios of STA / PNR runs / releases + the recommended sets,
                validation candidates and PROPOSAL snippets (inventory included)
  cli           read-only `cbflow flow mmmc-manager show|validate|list-views|list-scenarios`
  validate_run  (confirm) a new STA run on the same release with the proposed scenarios,
                release node bypassed, in the background
  status        a validation run's node states; first error of a failed scenario
  rerun         (confirm) force one scenario of a run and `run all`, in the background
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(HERE)
ROOT = os.path.realpath(os.path.join(SK, '..', '..', '..'))
sys.path[:0] = [os.path.join(ROOT, 'global', 'utils', 'mcp'), os.path.join(SK, 'scripts')]

from skill_mcp import SkillServer, ToolError, contained, short, confirm_or_preview, CONFIRM_SCHEMA  # noqa: E402
import mmmc_inventory as MI  # noqa: E402
import mmmc_qor as MQ  # noqa: E402
import mmmc_recommend as MR  # noqa: E402
import log_triage  # noqa: E402

srv = SkillServer('cbflow-mmmc-manager')
CB = os.path.join(ROOT, 'bin', 'cbflow')
ANSI = re.compile(r'\x1b\[[0-9;]*m')
READ_ONLY_CLI = ('show', 'validate', 'list-views', 'list-scenarios')


# ── helpers ────────────────────────────────────────────────────────────────
def _uc(run):
    return MI.tcl_sets(os.path.join(run, 'setup', 'user_config.tcl'))


def _project_of(run):
    p = _uc(run).get('project(name)')
    if not p:
        raise ToolError(f'{short(run)}: no project(name) in setup/user_config.tcl — pass project')
    return p


def _inv(project, run=None, design=None, lib_tag=None):
    try:
        return MI.inventory(project, design, run, lib_tag)
    except ValueError as e:
        raise ToolError(str(e))


def _checks(doc):
    out = {}
    for c in doc['checks']:
        out.setdefault(c['level'], []).append(f"{c['check']}: {c['msg'][:220]}")
    return out


def _nodes(doc):
    """Per-node assignments, identical ones grouped (fewer tokens)."""
    grp = {}
    for n, r in sorted(doc['nodes'].items()):
        k = f"setup {{{' '.join(r['setup'])}}} hold {{{' '.join(r['hold'])}}}"
        grp.setdefault(k, []).append(n)
    return {' '.join(ns): k for k, ns in grp.items()}


def _run_status(run_dir):
    """{node: STATUS} from `cbflow run status`."""
    r = subprocess.run([CB, 'run', 'status'], cwd=run_dir, capture_output=True, text=True, timeout=300)
    out = {}
    for m in re.finditer(r'\[(DONE|FAIL|RUN |RUN|RDY |RDY|BYP |BYP|INV |INV|PEND|WAIT)\s*\]\s+(\S+)', r.stdout + r.stderr):
        out[m.group(2)] = m.group(1).strip()
    return out


def _launch(workdir, name, lines):
    """A bash chain in the background (log next to it); returns (pid, log)."""
    os.makedirs(workdir, exist_ok=True)
    sh, log = os.path.join(workdir, name + '.sh'), os.path.join(workdir, name + '.log')
    open(sh, 'w').write('\n'.join(['#!/bin/bash', 'set -o pipefail'] + lines + ['echo CHAIN_DONE']) + '\n')
    os.chmod(sh, 0o755)
    p = subprocess.Popen(['bash', sh], stdout=open(log, 'w'), stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, start_new_session=True)
    return p.pid, log


# ── inventory ──────────────────────────────────────────────────────────────
@srv.tool('inventory', 'What a project declares (PVT, RC, modes, scenario sets, per-node setup / hold) and what '
          'the library tag can time, with ERROR / WARN / INFO checks. Give a run, or project + design (+ lib_tag).',
          {'run': {'type': 'string', 'description': 'STA / PNR run dir (its tag + overrides)'},
           'project': {'type': 'string', 'description': 'default: the run\'s project(name)'},
           'design': {'type': 'string'}, 'lib_tag': {'type': 'string'}})
def inventory(a):
    run = contained(a['run']) if a.get('run') else None
    project = a.get('project') or (_project_of(run) if run else None)
    if not project:
        raise ToolError('give run or project')
    doc = _inv(project, run, a.get('design'), a.get('lib_tag'))
    h, secs = srv.store({'views': doc['views'], 'nodes': doc['nodes'], 'checks': doc['checks'],
                         'tag_blocks': doc['tag']['blocks'], 'sets': doc['sets']},
                        ['views', 'nodes', 'checks', 'tag_blocks', 'sets'])
    return {'project': project, 'design': doc['design'], 'tech': doc['tech'], 'lib_tag': doc['lib_tag'],
            'pvt': [f"{p['corner']} {p['voltage']} {p['temperature']}" for p in doc['pvt']],
            'rc_corners': sorted(doc['rc_corners']), 'modes': doc['modes'], 'views': len(doc['views']),
            'sets': {k: v if len(v) <= 8 else f'{len(v)} views (detail views)' for k, v in doc['sets'].items()},
            'nodes': _nodes(doc),
            'tag_lib_sets': doc['tag']['stdcell_lib_sets'], 'memory_libs': doc['tag']['macro_libs'].get('memory', []),
            'children': {b: {'lib_sets': v['lib_sets'], 'spef': v['spef_corners']} for b, v in doc['tag']['blocks'].items()
                         if b in ((doc.get('hierarchy') or {}).get('children') or [])},
            'hierarchy': doc.get('hierarchy'),
            'run_overrides': (doc['run'] or {}).get('overrides', []),
            'checks': _checks(doc), 'handle': h, 'sections': secs}


# ── analyze ────────────────────────────────────────────────────────────────
def _groups(tab):
    """Per path group: worst setup / hold scenario and WNS."""
    out = {}
    for g in MQ.GROUPS:
        for c in ('setup', 'hold'):
            vals = {s: r[f'{c}_{g}_wns'] for s, r in tab['rows'].items() if r.get(f'{c}_{g}_wns') is not None}
            if vals:
                s = min(vals, key=vals.get)
                out.setdefault(g, {})[c] = f'{vals[s]:.3f} {s}'
    return out


@srv.tool('analyze', 'QoR across scenarios of STA / PNR runs or releases (WNS/TNS/NVP, path groups, DRV, power), '
          'dominant / redundant views, gaps, and the recommended PNR / signoff / power sets, validation candidates '
          'and PROPOSAL snippets.',
          {'targets': {'type': 'array', 'items': {'type': 'string'},
                       'description': 'STA / PNR run dirs or release dirs; the first is the design under analysis'},
           'history': {'type': 'array', 'items': {'type': 'string'},
                       'description': 'older runs / releases of the block (RC-sensitivity evidence only)'},
           'project': {'type': 'string', 'description': 'default: the first target run\'s project(name)'},
           'lib_tag': {'type': 'string'},
           'stage': {'type': 'string', 'description': 'PNR stage (default latest of signoff pro route cts_opt cts place)'},
           'near': {'type': 'number', 'description': 'also optimize views within this many ns of the worst (0.10)'},
           'tol': {'type': 'number'}, 'margin': {'type': 'number'}},
          required=['targets'])
def analyze(a):
    targets = [contained(t) for t in a['targets']]
    history = [contained(t) for t in a.get('history') or []]
    first = targets[0]
    is_run = os.path.isfile(os.path.join(first, 'setup', 'user_config.tcl'))
    project = a.get('project') or (_project_of(first) if is_run else None)
    if not project:
        raise ToolError('the first target is a release — pass project (and lib_tag)')
    inv = _inv(project, first if is_run else None, None if is_run else first.rstrip('/').split(os.sep)[-3],
               a.get('lib_tag'))
    tol, margin = float(a.get('tol') or 0.005), float(a.get('margin') or 0.2)
    try:
        tabs = MQ.qor(targets, a.get('stage'), inv, tol, margin)
        htabs = MQ.qor(history, a.get('stage'), None, tol, margin) if history else []
    except ValueError as e:
        raise ToolError(str(e))
    use = MR.select([tabs], inv.get('design'))
    if not use:
        raise ToolError(f"no QoR table for design {inv.get('design')} in {short(first)}")
    rec, lines = MR.recommend(use, MR.select([htabs], inv.get('design')), inv, float(a.get('near') or 0.10))
    cut = next((i for i, ln in enumerate(lines) if ln.lstrip().startswith('# ---- PROPOSAL')), len(lines))
    tables = [{'source': f"{t['flow']} {t['kind']} {short(t['dir'])} stage={t['stage'] or '-'}",
               'table': [ln for ln in MQ.table_lines(t)[1:] if not ln.startswith('---')], 'path_groups': _groups(t)} for t in use]
    h, secs = srv.store({'tables': tabs + htabs, 'recommendation': rec, 'report': lines, 'inventory': inv},
                        ['tables', 'report'])
    return {'design': inv.get('design'), 'lib_tag': inv.get('lib_tag'),
            'inventory_checks': {k: len(v) for k, v in _checks(inv).items()},
            'inventory_errors': _checks(inv).get('ERROR', [])[:8],
            'tables': tables,
            'recommend': {'pnr_setup': rec['pnr']['setup'], 'pnr_hold': rec['pnr']['hold'],
                          'sta_signoff': rec['sta_signoff'], 'power': rec['power'],
                          'redundant_for_pnr': rec['redundant_for_pnr'], 'rc_spread_ns': rec['rc_spread_ns'],
                          'library_models': rec['library_models'],
                          'validate': [f"{c['view']}: {c['reason']}" + ('' if c['runnable'] else f" BLOCKED: {c['blocker']}")
                                       for c in rec['validate']]},
            'proposal': lines[cut:], 'handle': h, 'sections': secs,
            'next': 'PROPOSAL is text for the user; validate_run(sta_run, setup, hold) only after approval'}


# ── cli ────────────────────────────────────────────────────────────────────
@srv.tool('cli', 'Read-only `cbflow flow mmmc-manager` subcommand: show | validate | list-views | list-scenarios '
          '(with set). Config-writing subcommands are the user\'s.',
          {'command': {'type': 'string', 'enum': list(READ_ONLY_CLI)}, 'project': {'type': 'string'},
           'set': {'type': 'string', 'description': 'scenario set for list-scenarios (signoff, setup, hold, power …)'}},
          required=['command', 'project'])
def cli(a):
    if a['command'] not in READ_ONLY_CLI:
        raise ToolError(f'only {READ_ONLY_CLI} — the rest rewrite configs (user commands)')
    pc = os.path.join(ROOT, 'global', 'config', 'project', a['project'], 'v1.0.0', f"{a['project']}_config.tcl")
    tech = MI.tcl_sets(pc).get('project(technology)')
    if not tech:
        raise ToolError(f'no project(technology) in {short(pc)}')
    cmd = [CB, 'flow', 'mmmc-manager', a['command'], '--project', a['project'], '--tech', tech]
    if a['command'] == 'list-scenarios':
        cmd += ['--set', a.get('set') or 'signoff']
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=300)
    txt = ANSI.sub('', r.stdout + r.stderr)
    lines = [ln.rstrip() for ln in txt.splitlines() if ln.strip() and not re.match(r'\s*[╔╚║═]', ln)]
    return {'command': ' '.join(cmd[1:]), 'rc': r.returncode, 'output': lines}


# ── validate_run ───────────────────────────────────────────────────────────
@srv.tool('validate_run', 'New STA run on the same release as sta_run with the given setup / hold scenarios '
          '(release node bypassed), launched in the background. Without confirm: the preview (user config + commands).',
          dict({'sta_run': {'type': 'string', 'description': 'the STA run to copy (its release + settings)'},
                'setup': {'type': 'array', 'items': {'type': 'string'}},
                'hold': {'type': 'array', 'items': {'type': 'string'}},
                'n': {'type': 'integer', 'description': 'validation number (uc_STA_<phase>_mmmc<n>.tcl; default next free)'}},
               **CONFIRM_SCHEMA), required=['sta_run', 'setup', 'hold'])
def validate_run(a):
    sta = contained(a['sta_run'])
    ucf = os.path.join(sta, 'setup', 'user_config.tcl')
    if not os.path.isfile(ucf):
        raise ToolError(f'{short(sta)} is not a run dir')
    uc = MI.tcl_sets(ucf)
    if uc.get('flow(type)') != 'STA':
        raise ToolError(f"{short(sta)} is a {uc.get('flow(type)')} run — copy an STA run")
    blockdir, phase, design = os.path.dirname(sta), uc.get('project(phase)', ''), uc.get('flow(design_name)', '')
    inv = _inv(_project_of(sta), sta)
    bad = [v for v in a['setup'] + a['hold'] if v not in inv['views']]
    if bad:
        raise ToolError(f'not analysis views: {bad} (add them with mmmc-manager add-pvt / add-rc first — user)')
    n = a.get('n')
    if not n:
        n = 1
        while os.path.exists(os.path.join(blockdir, f'uc_STA_{phase}_mmmc{n}.tcl')):
            n += 1
    name = f'uc_STA_{phase}_mmmc{n}.tcl'
    rname = f"{uc.get('flow(run_name)', 'sta')}_mmmc{n}"
    rundir = f'{phase}_run_STA_{design}_{rname}'
    if os.path.exists(os.path.join(blockdir, rundir)) or os.path.exists(os.path.join(blockdir, name)):
        raise ToolError(f'{name} / {rundir} already exist — pick another n')
    body = [ln for ln in open(ucf).read().splitlines()
            if not re.match(r'\s*set\s+(flow\(run_name\)|sta\(mmmc,(setup|hold)_scenarios\))\s', ln)]
    body += [f'# mmmc-manager validation {n} (from {os.path.basename(sta)})',
             f'set flow(run_name)             "{rname}"',
             f'set sta(mmmc,setup_scenarios) "{" ".join(a["setup"])}"',
             f'set sta(mmmc,hold_scenarios)  "{" ".join(a["hold"])}"']
    cmds = [f'cd {short(blockdir)}', f'cbflow workspace create --config {name}', f'cd {rundir}',
            'cbflow run bypass --stages release_data1   # never publish an exploration run', 'cbflow run all']
    pv = confirm_or_preview(a, {'user_config': {name: '\n'.join(body[-4:])}, 'copied_from': short(ucf),
                                'commands': cmds, 'run_dir': short(os.path.join(blockdir, rundir))})
    if pv:
        return pv
    open(os.path.join(blockdir, name), 'w').write('\n'.join(body) + '\n')
    pid, log = _launch(os.path.join(blockdir, 'mmmc', str(n)), 'validate', [
        f'cd "{blockdir}"', f'"{CB}" workspace create --config {name} || exit 1', f'cd "{rundir}" || exit 1',
        f'echo "RUN_DIR {rundir}"', f'"{CB}" run bypass --stages release_data1 || exit 1',
        f'"{CB}" run all || echo FAILED'])
    return {'status': 'started', 'pid': pid, 'log': short(log), 'run': short(os.path.join(blockdir, rundir)),
            'next': 'status(run) until done, then analyze([run], history=[sta_run])'}


# ── status ─────────────────────────────────────────────────────────────────
@srv.tool('status', 'Node states of a (validation) STA run and the first log error of failed scenarios.',
          {'run': {'type': 'string'}}, required=['run'])
def status(a):
    run = contained(a['run'])
    sts = _run_status(run)
    if not sts:
        raise ToolError(f'no node status for {short(run)} (not created yet? see the validate log)')
    cnt = {}
    for v in sts.values():
        cnt[v] = cnt.get(v, 0) + 1
    out = {'run': short(run), 'counts': cnt,
           'running': [k for k, v in sts.items() if v == 'RUN'],
           'done': not any(v in ('RUN', 'RDY', 'PEND', 'WAIT') for v in sts.values())}
    bad = [k for k, v in sts.items() if v == 'FAIL']
    if bad:
        out['failed'] = bad
        for node in bad[:2]:
            for lg in log_triage.run_logs(run, node):
                lines, err = log_triage.triage(lg, 4, 8, 30, False)
                if err:
                    out.setdefault('first_error', {})[node] = '\n'.join(lines)[-1500:]
                    break
        out['hint'] = 'missing lib set / child model / SPEF errors match the inventory ERRORs'
    return out


# ── rerun ──────────────────────────────────────────────────────────────────
@srv.tool('rerun', 'Force one scenario of a run (`run force --stages <node>:<scenario>`) and `run all`, in the '
          'background. Changes that run (and its release if not bypassed). Without confirm: the preview.',
          dict({'run': {'type': 'string'}, 'scenario': {'type': 'string'},
                'node': {'type': 'string', 'description': 'timing node (default timing1)'}}, **CONFIRM_SCHEMA),
          required=['run', 'scenario'])
def rerun(a):
    run = contained(a['run'])
    node = a.get('node') or 'timing1'
    if not os.path.isdir(os.path.join(run, 'work', 'STA', node, a['scenario'])):
        raise ToolError(f"no scenario {a['scenario']} under work/STA/{node}")
    cmds = [f"cbflow run force --stages {node}:{a['scenario']}", 'cbflow run all']
    pv = confirm_or_preview(a, {'run': short(run), 'commands': cmds,
                                'note': 'changes this run; its release too unless release_data1 is bypassed'})
    if pv:
        return pv
    pid, log = _launch(os.path.join(run, 'logs'), f"mmmc_rerun_{a['scenario']}", [
        f'cd "{run}"', f'"{CB}" run force --stages {node}:{a["scenario"]} || exit 1', f'"{CB}" run all || echo FAILED'])
    return {'status': 'started', 'pid': pid, 'log': short(log), 'next': 'status(run)'}


if __name__ == '__main__':
    srv.serve()
