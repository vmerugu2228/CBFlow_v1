#!/usr/bin/env python3
"""cbflow-cmd-manager — MCP server of the cmd-manager skill (stdio).

Coarse tools over scripts/cmdm.py (audit_rows / node listing / lint_file /
plan_new / plan_retire) and flow-manager's copy-on-write gate
(flowm.plan_edit); results stay small, the full audit behind a handle
(`detail`). Command files and handlers are framework code: every write
(scaffold, edit, retire) and the test launch need confirm + reason.

  audit     MISS / orphan / lint per flow x tool, ranked (open-source + default tools first), lint grouped
  list      one flow / tool: stage -> node type -> handler / command file present
  lint      bootstrap / naming / brace problems of command files or handlers
  scaffold  (confirm) a new stage's handler + command file from a sibling node type
  edit      (confirm) one exact replacement in a command file — versioning gate first, backup, lint after
  retire    (confirm) move a node type's handler + command file to .retired/<ts>/ (reversible)
  test      (confirm) `cbflow test --static | --e2e --flows F` in the background; with log: its summary
"""
import argparse
import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(HERE)
ROOT = os.path.realpath(os.path.join(SK, '..', '..', '..'))
sys.path[:0] = [os.path.join(ROOT, 'global', 'utils', 'mcp'), os.path.join(SK, 'scripts'),
                os.path.join(ROOT, '.claude', 'skills', 'flow-manager', 'scripts')]
for _k in ('FLOW_CONFIG_VERSION', 'UTILITIES_VERSION', 'TECH_CONFIG_VERSION', 'PROJECT_CONFIG_VERSION'):
    os.environ.setdefault(_k, 'v1.0.0')     # what the cbflow launcher exports

from skill_mcp import SkillServer, ToolError, contained, short, confirm_or_preview, CONFIRM_SCHEMA  # noqa: E402
import cmdm as C  # noqa: E402

srv = SkillServer('cbflow-cmd-manager')
CB = os.path.join(ROOT, 'bin', 'cbflow')
FLOW_TOOL = {'flow': {'type': 'string'}, 'tool': {'type': 'string'}}
CMDS_RX = re.compile(r'^(%s)/cmds/' % '|'.join(map(re.escape, C.DISCS)))


def _quiet(fn, *a):
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rv = fn(*a)
    except SystemExit as e:
        raise ToolError((err.getvalue().strip() or out.getvalue().strip() or f'exit {e.code}')[-800:])
    return rv, out.getvalue()


def _cmds_file(path):
    p = contained(path)
    if not CMDS_RX.match(os.path.relpath(p, ROOT)) or not p.endswith('.tcl'):
        raise ToolError(f'{short(p)} is not a command file / handler under <DISC>/cmds/')
    return p


def _default_tools():
    """{(FLOW, tool)} named in any project's project(default_tools) (global config or discipline overlays)."""
    import glob
    out = set()
    for cf in glob.glob(os.path.join(ROOT, '*', 'config', 'project', '*', 'v1.0.0', '*.tcl')):
        m = re.search(r'project\(default_tools\)\s+\{(.*?)\}', open(cf, errors='replace').read(), re.S)
        if m:
            w = m.group(1).split()
            out |= set(zip(w[0::2], w[1::2]))
    return out


# ── audit ──────────────────────────────────────────────────────────────────
@srv.tool('audit', 'Command-file audit per flow x tool: node types without handler / command file (MISS), orphan '
          'handlers, lint grouped by problem; ranked open-source / default tools first, with suggest lines.',
          {'disc': {'type': 'array', 'items': {'type': 'string'}}, 'flow': {'type': 'string'}, 'tool': {'type': 'string'}})
def audit(a):
    rows = C.audit_rows(a.get('disc'), a.get('flow'), a.get('tool'))
    dft = _default_tools()

    def rank(r):
        return (r['vendor'] != 'opensource', (r['flow'], r['tool']) not in dft, r['flow'], r['tool'])
    miss, orph, lint = [], [], {}
    for r in sorted(rows, key=rank):
        gaps = r['missing_handler'] + r['missing_cmd']
        if gaps:
            miss.append({'pair': f"{r['flow']} {r['vendor']}/{r['tool']}", 'ok': len(r['ok']),
                         **({'missing_handler': r['missing_handler']} if r['missing_handler'] else {}),
                         **({'missing_command': r['missing_cmd']} if r['missing_cmd'] else {}),
                         'tier': 'open-source' if r['vendor'] == 'opensource' else 'default tool' if (r['flow'], r['tool']) in dft else 'scaffold-only',
                         'suggest': [f"scaffold(flow={r['flow']}, tool={r['tool']}, stage={nt})" for nt in gaps][:4]})
        if r['orphans']:
            orph.append(f"{r['flow']} {r['vendor']}/{r['tool']}: {' '.join(r['orphans'])}")
        for ln in r['lint']:
            f, _, p = ln.partition(': ')
            k = re.sub(r'"[^"]*"', '"…"', re.sub(r'\(.*', '', p)).strip()
            g = lint.setdefault(k, {'count': 0, 'examples': []})
            g['count'] += 1
            if len(g['examples']) < 3:
                g['examples'].append(f'{f}: {p}'[:200])
    h, secs = srv.store({'rows': rows, 'lint': [x for r in rows for x in r['lint']]}, ['rows', 'lint'])
    return {'pairs': len(rows), 'clean': sum(1 for r in rows if not r['lint'] and not r['missing_handler'] + r['missing_cmd']),
            'with_missing': len(miss), 'missing': miss, 'orphans': orph,
            'lint_groups': dict(sorted(lint.items(), key=lambda kv: -kv[1]['count'])),
            'handle': h, 'sections': secs,
            'note': 'a MISS stage fails any run of that flow / tool; a new stage also needs its node config '
                    '(config-manager, framework config: user\'s yes)'}


# ── list ───────────────────────────────────────────────────────────────────
@srv.tool('list', 'One flow / tool: every stage -> node type -> handler / command file present, and the cmds dir.',
          FLOW_TOOL, required=['flow', 'tool'])
def list_(a):
    try:
        disc, vendor, version, cfg = C.tool_of(a['flow'], a['tool'])
    except ValueError as e:
        raise ToolError(str(e))
    d = C.cmd_dir(disc, a['flow'], vendor, a['tool'], version)
    out = {}
    for s, nt in C.node_types(disc, a['flow'], cfg).items():
        h = os.path.exists(os.path.join(d, f'{nt}_subnode_handler.tcl'))
        c = os.path.exists(os.path.join(d, f'{nt}_{a["tool"]}.tcl'))
        out[s] = f"{nt}: handler {'yes' if h else 'NO'}, command {'-' if nt == 'inputs' else 'yes' if c else 'NO'}"
    return {'dir': short(d), 'vendor': vendor, 'version': version, 'node_config': short(cfg), 'stages': out}



# ── lint ───────────────────────────────────────────────────────────────────
@srv.tool('lint', 'Lint command files / handlers: braces, the 14-line bootstrap, FLOW_TYPE / STAGE_NAME vs path, '
          'flow_exec_all, handler_common / handler_dispatch, cmd_file exists.',
          {'files': {'type': 'array', 'items': {'type': 'string'}}}, required=['files'])
def lint(a):
    out = {}
    for f in a['files'][:40]:
        p = _cmds_file(f)
        out[short(p)] = C.lint_file(p) or 'clean'
    return {'files': out}


# ── scaffold ───────────────────────────────────────────────────────────────
@srv.tool('scaffold', 'New stage: handler copied from a sibling node type (stage substituted) + command file with '
          'the bootstrap and a flow_proc skeleton. Without confirm: the preview (files, notes, handler).',
          dict(FLOW_TOOL, stage={'type': 'string', 'description': 'node type, e.g. place, timing, drc'},
               from_stage={'type': 'string', 'description': 'sibling node type to copy (default: first)'},
               **CONFIRM_SCHEMA), required=['flow', 'tool', 'stage'])
def scaffold(a):
    try:
        p = C.plan_new(a['flow'], a['tool'], a['stage'], a.get('from_stage'))
    except ValueError as e:
        raise ToolError(e.args[0] + ('' if len(e.args) < 2 or not e.args[1] else ' | ' + ' '.join(e.args[1])))
    files = {short(f): t for f, t in p['files'].items()}
    hnd = next(t for f, t in p['files'].items() if f.endswith('_subnode_handler.tcl'))
    m = re.search(r'set cmd_file "([^"]+)"', hnd)
    warn = []
    if m and not m.group(1).endswith(f"/{a['stage']}_{a['tool']}.tcl"):
        warn.append(f"the copied handler's cmd_file still names {os.path.basename(m.group(1))} (cmdm substitutes "
                    f"the stage only as a whole word) — after scaffolding, edit(handler, old=that name, "
                    f"new={a['stage']}_{a['tool']}.tcl) or the stage runs the sibling's command file")
    pv = confirm_or_preview(a, {'files': {f: f'{len(t.splitlines())} lines' for f, t in files.items()},
                                'from': p['from'], 'notes': p['notes'] + warn,
                                'handler': [ln for ln in hnd.splitlines() if ln.strip() and not ln.lstrip().startswith('#')][:30],
                                'then': 'fill the flow_procs after the sibling stages of the same tool; lint; '
                                        'test(flows=[FLOW]) (test mode)',
                                'framework': 'command files are framework code used by every project'})
    if pv:
        return pv
    ns = argparse.Namespace(flow=a['flow'], tool=a['tool'], stage=a['stage'], from_stage=a.get('from_stage'),
                            apply=True, framework=True)
    rc, out = _quiet(C.cmd_new, ns)
    return {'rc': rc, 'output': out.strip().splitlines()[-8:], 'written': list(files), 'warnings': warn,
            'next': 'node config stage (config-manager) if NOTE said so; fill flow_procs; edit / lint / test'}


# ── edit ───────────────────────────────────────────────────────────────────
@srv.tool('edit', 'Replace one exact text in a command file / handler. Versioning gate first (flow-manager: in place, '
          'or a new version needed); backup; lint after. Without confirm: the preview.',
          dict({'file': {'type': 'string'}, 'old': {'type': 'string', 'description': 'exact text, must occur once'},
                'new': {'type': 'string'}}, **CONFIRM_SCHEMA), required=['file', 'old', 'new'])
def edit(a):
    p = _cmds_file(a['file'])
    try:
        sys.dont_write_bytecode = True      # flow-manager's dir stays untouched
        import flowm
        plan = flowm.plan_edit(None, p)
    except ValueError as e:
        raise ToolError(f'versioning gate: {e}')
    if plan['action'] not in ('in_place_unreleased', 'in_place_freeze_off'):
        raise ToolError(f"{plan['component']} {plan['top']} is {'frozen' if plan['locked'] else 'released'} — editing needs "
                        f"a new version first: flow-manager `flowm.py edit --file {short(p)} --apply` (user's yes), "
                        'then edit the copy, cut a release and pin the projects')
    tgt = plan['target']
    if not os.path.isfile(tgt):
        raise ToolError(f'target {short(tgt)} missing')
    txt = open(tgt).read()
    n = txt.count(a['old'])
    if n != 1:
        raise ToolError(f"old text occurs {n} times in {short(tgt)} (must be exactly once)")
    if re.search(r'^\s*(set run_dir|source "\$run_dir/\.run|set (FLOW_TYPE|STAGE_NAME|NODE_NAME)|setup_dirs)', a['old'], re.M):
        raise ToolError('the 14-line bootstrap stays untouched')
    before = C.lint_file(tgt)
    pv = confirm_or_preview(a, {'file': short(tgt), 'note': '' if tgt == p else f'edits the newest version, not {short(p)}',
                                'versioning': plan['action'], 'replace': a['old'][:600], 'with': a['new'][:600],
                                'lint_now': before or 'clean',
                                'per_project': 'a per-project / per-block change belongs in a flow_proc_prepend / '
                                               'append hook (PD/config/setup/), not the shared file'})
    if pv:
        return pv
    bak = tgt + time.strftime('.bak.%Y%m%d-%H%M%S')
    shutil.copy2(tgt, bak)
    open(tgt, 'w').write(txt.replace(a['old'], a['new'], 1))
    after = C.lint_file(tgt)
    new_probs = [x for x in after if x not in before]
    return {'edited': short(tgt), 'backup': short(bak), 'lint': after or 'clean', 'new_lint_problems': new_probs,
            'next': 'test(static=true) and test(flows=[FLOW]) — on the user\'s yes; revert = copy the backup back'}


# ── retire ─────────────────────────────────────────────────────────────────
@srv.tool('retire', 'Move a node type\'s handler + command file to <dir>/.retired/<ts>/ (reversible). Refused while a '
          'stage still uses it. Without confirm: the preview.',
          dict(FLOW_TOOL, stage={'type': 'string'}, **CONFIRM_SCHEMA), required=['flow', 'tool', 'stage'])
def retire(a):
    try:
        p = C.plan_retire(a['flow'], a['tool'], a['stage'], False)
    except ValueError as e:
        raise ToolError(str(e).replace(', or --force', ' (config-manager, user\'s yes)'))
    pv = confirm_or_preview(a, {'move': [short(f) for f in p['files']], 'to': short(p['dst']) + '/',
                                'revert': 'move the files back'})
    if pv:
        return pv
    ns = argparse.Namespace(flow=a['flow'], tool=a['tool'], stage=a['stage'], force=False, apply=True, framework=True)
    rc, out = _quiet(C.cmd_retire, ns)
    return {'rc': rc, 'output': out.strip().splitlines()}


# ── test ───────────────────────────────────────────────────────────────────
@srv.tool('test', 'Start `cbflow test --static` or `--e2e --flows F` (test mode) in the background (confirm), or, '
          'with log, summarize a started test: progress, FAIL lines, the final verdict.',
          dict({'static': {'type': 'boolean'}, 'flows': {'type': 'array', 'items': {'type': 'string'}},
                'log': {'type': 'string', 'description': 'a log returned by an earlier call: summarize it'}},
               **CONFIRM_SCHEMA))
def test(a):
    if a.get('log'):
        lg = contained(a['log'])
        lines = open(lg, errors='replace').read().splitlines()
        bad = [ln.strip()[:200] for ln in lines if re.search(r'\bFAIL|ERROR|Traceback', ln)]
        return {'log': short(lg), 'lines': len(lines), 'done': any('TEST_DONE' in ln for ln in lines[-3:]),
                'failures': bad[:20], 'more_failures': max(0, len(bad) - 20),
                'tail': [ln.rstrip()[:200] for ln in lines[-12:]]}
    if a.get('static'):
        args = ['test', '--static']
    elif a.get('flows'):
        args = ['test', '--e2e', '--flows', ','.join(a['flows'])]
    else:
        raise ToolError('static=true or flows=[…]')
    pv = confirm_or_preview(a, {'command': 'cbflow ' + ' '.join(args), 'note': 'test-mode fixtures (dummy outputs); '
                                'a real run on a small block is a separate CBflow run'})
    if pv:
        return pv
    d = os.path.join(ROOT, '.mcp_cache', 'cbflow-cmd-manager', 'tests')
    os.makedirs(d, exist_ok=True)
    lg = os.path.join(d, time.strftime('test_%Y%m%d-%H%M%S.log'))
    p = subprocess.Popen(['bash', '-c', f'"{CB}" {" ".join(args)}; echo "TEST_DONE rc=$?"'], cwd=ROOT,
                         stdout=open(lg, 'w'), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
    return {'status': 'started', 'pid': p.pid, 'log': short(lg), 'next': 'test(log=…) until TEST_DONE'}


if __name__ == '__main__':
    srv.serve()
