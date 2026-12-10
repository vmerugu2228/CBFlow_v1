#!/usr/bin/env python3
"""config-manager helper (config-manager skill): find, explain and edit CBflow configs
with ownership and safety checks.

    cfgm.py files   --project P [--disc PD DFT DV RTL global] [--flow F]
    cfgm.py where   --project P --key 'pnr(oss,place,density)' [--disc ...] [--flow F]
    cfgm.py grep    --project P --text <regex> [--disc ...]
    cfgm.py show    --project P --key K --flow F [--tool T]       effective value + who set it
    cfgm.py owners  --project P                                    owner per scope, may I edit?
    cfgm.py set     --file <config.tcl> --key K --value V --reason TEXT [--project P] [--apply]
    cfgm.py history --project P [--file F]

Scopes (who may --apply):
  project-global  global/config/project/<p>/**            chip lead
  project-<DISC>  <DISC>/config/project/<p>/**            PD / DFT: backend owner, RTL: frontend owner,
                                                          DV: verification owner (unset / NA -> chip lead)
  framework / tech / exit / registry                      affects every project: allowed only with
                                                          --framework (the user's explicit go-ahead)
  run             <run>/setup/*.tcl                       the run owner (RACE run_info owner)
Owners may be overridden per project in master_projects.json: "config_owners":
{"global": [logins], "PD": [...], ...}. Restricted variables
(PD/config/flow/v1.0.0/edit_restricted_config.tcl) are refused unless --restricted.
--apply: backup <dir>/backup/<file>.<YYYYmmdd-HHMMSS>.bak, rewrite the one statement,
Tcl-source the file (and, for project configs, the whole project cascade), append
<dir>/backup/CHANGELOG.jsonl; on a failed check the backup is restored.
"""
import argparse
import datetime
import fnmatch
import getpass
import glob
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))
def _registry_disciplines():
    """flow(disciplines) of global/config/flow/v1.0.0/flow_registry.tcl"""
    reg = os.path.join(ROOT, 'global', 'config', 'flow', 'v1.0.0', 'flow_registry.tcl')
    m = re.search(r'^set flow\(disciplines\)\s+\{([^}]*)\}', open(reg).read(), re.M)
    if not m:
        sys.exit(f'ERROR: flow(disciplines) not set in {reg}')
    return tuple(m.group(1).split())


DISCS = _registry_disciplines()
# master_projects flow_owners field that owns each discipline's project configs
OWNER_FIELD = {'PD': 'backend', 'DFT': 'backend', 'RTL': 'frontend', 'DV': 'verification',
               'AD': 'analog', 'AL': 'analog'}


def die(msg):
    """Library errors raise ValueError; main() prints `ERROR: <msg>` and exits 1."""
    raise ValueError(msg)


def registry():
    return json.load(open(os.path.join(ROOT, 'global', 'config', 'master_projects.json')))


def tcl(script):
    return subprocess.run(['tclsh'], input=script, capture_output=True, text=True)


def project_tech(p):
    g = os.path.join(ROOT, 'global', 'config', 'project', p, 'v1.0.0', f'{p}_config.tcl')
    if not os.path.exists(g):
        die(f'project {p}: no {g}')
    m = re.search(r'set\s+project\(technology\)\s+"?([^"\s]+)', open(g).read())
    return m.group(1) if m else ''


def flow_disc(flow):
    t = open(os.path.join(ROOT, 'global', 'config', 'flow', 'v1.0.0', 'flow_registry.tcl')).read()
    m = re.search(rf'set\s+flow\(discipline,{re.escape(flow)}\)\s+"?(\w+)', t)
    return m.group(1) if m else ''


def cascade(p, discs=None, flow=None, tool=None):
    """Config files in cascade order (project -> overlays -> tech -> registry ->
    flow config -> node config (+ tool overlay) -> mmmc), limited to discs."""
    discs = set(discs or DISCS + ('global',))
    if flow:
        discs |= {flow_disc(flow), 'global'}
    v = 'v1.0.0'
    out = []
    g = os.path.join(ROOT, 'global', 'config', 'project', p, v)
    if 'global' in discs:
        out.append(os.path.join(g, f'{p}_config.tcl'))
    for d in DISCS:
        if d in discs:
            out.append(os.path.join(ROOT, d, 'config', 'project', p, v, f'{p}_{d.lower()}_config.tcl'))
    tech = project_tech(p)
    out.append(os.path.join(ROOT, 'global', 'config', 'tech', tech, v, 'tech_config.tcl'))
    out.append(os.path.join(ROOT, 'global', 'config', 'flow', v, 'flow_registry.tcl'))
    for d in DISCS:
        if d in discs:
            out.append(os.path.join(ROOT, d, 'config', 'flow', v, 'flow_config.tcl'))
            nc = os.path.join(ROOT, d, 'config', 'flow', v, 'node_configs')
            if flow:
                out.append(os.path.join(nc, f'{flow}_config.tcl'))
                if tool:
                    out.append(os.path.join(nc, f'{flow}_{tool}_config.tcl'))
            else:
                out += sorted(glob.glob(os.path.join(nc, '*.tcl')))
            if d == 'PD':
                out += sorted(f for f in glob.glob(os.path.join(ROOT, d, 'config', 'flow', v, '*.tcl'))
                              if not f.endswith('flow_config.tcl'))
    if 'global' in discs:
        out += [os.path.join(g, 'mmmc_config.tcl'), os.path.join(g, 'mmmc_node_scenarios.tcl')]
        out += sorted(glob.glob(os.path.join(ROOT, 'global', 'config', 'exit', v, '*.tcl')))
    return [f for f in out if os.path.exists(f)]


def scope_of(path, project=None):
    rp = os.path.relpath(os.path.realpath(path), ROOT)
    parts = rp.split(os.sep)
    if rp.startswith('..'):
        if os.path.exists(os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(path))), '.run.cbflow.tcl')) \
                or '/setup/' in path:
            return 'run', None
        return 'external', None
    if parts[:3] == ['global', 'config', 'project']:
        return 'project-global', parts[3]
    if len(parts) > 3 and parts[0] in DISCS and parts[1:3] == ['config', 'project']:
        return f'project-{parts[0]}', parts[3]
    if parts[:3] == ['global', 'config', 'tech']:
        return 'tech', None
    if parts[:3] == ['global', 'config', 'exit']:
        return 'exit', None
    if parts[:3] == ['global', 'config', 'flow'] or parts[:2] == ['global', 'config']:
        return 'registry', None
    if parts[0] in DISCS and parts[1] == 'config':
        return 'framework', None
    if '/setup/' in rp:
        return 'run', None
    return 'other', None


def owners(p):
    e = registry().get('projects', {}).get(p)
    if e is None:
        die(f'project {p} not in master_projects.json')
    lead = e.get('chip_lead', '')
    co = e.get('config_owners', {})
    out = {'global': co.get('global') or [lead]}
    for d in DISCS:
        o = e.get('flow_owners', {}).get(OWNER_FIELD[d], '')
        out[d] = co.get(d) or ([o] if o and o not in ('NA', 'Not specified') else []) + ([lead] if lead else [])
    out['_lead'] = lead
    return out


def may_edit(scope, project, user):
    if scope.startswith('project-'):
        o = owners(project)
        key = 'global' if scope == 'project-global' else scope.split('-', 1)[1]
        allowed = o[key] + ([o['_lead']] if o['_lead'] else [])
        return user in allowed, f'{scope} of {project}: owners {", ".join(sorted(set(allowed))) or "none"}'
    return True, scope


def find_sets(path, key_pat):
    """[(line, var, value text)] of `set <var> ...` and of the keys inside
    `array set <arr> { key value ... }` blocks, whose var matches key_pat (glob)."""
    out = []
    arr = None
    for i, line in enumerate(open(path, errors='replace'), 1):
        if arr:
            if re.match(r'\s*\}', line):
                arr = None
                continue
            m = re.match(r'\s*([^#\s]\S*)\s+(.*?)\s*$', line)
            if m and fnmatch.fnmatchcase(f'{arr}({m.group(1)})', key_pat):
                out.append((i, f'{arr}({m.group(1)})', m.group(2)))
            continue
        m = re.match(r'\s*array\s+set\s+(\w+)\s+\{\s*$', line)
        if m:
            arr = m.group(1)
            continue
        m = re.match(r'\s*set\s+(\S+)\s+(.*)$', line)
        if m and fnmatch.fnmatchcase(m.group(1), key_pat):
            out.append((i, m.group(1), m.group(2).strip()))
    return out


def restricted(var):
    p = os.path.join(ROOT, 'PD', 'config', 'flow', 'v1.0.0', 'edit_restricted_config.tcl')
    if not os.path.exists(p):
        return False
    pats = re.findall(r'"([^"]+)"', open(p).read())
    return any(fnmatch.fnmatchcase(var, x) for x in pats)


# ── library (importable; the MCP server calls these) ───────────────────────
def files_list(project, discs=None, flow=None, tool=None):
    """[{'scope', 'file'}] of the cascade, in order."""
    return [{'scope': scope_of(f, project)[0], 'file': os.path.relpath(f, ROOT)}
            for f in cascade(project, discs, flow, tool)]


def where_hits(project, key, discs=None, flow=None, tool=None):
    """Every setter of `key` (glob) in cascade order; the last of each var is effective."""
    hits = []
    for f in cascade(project, discs, flow, tool):
        for ln, var, val in find_sets(f, key):
            hits.append((f, ln, var, val))
    last = {}
    for f, ln, var, val in hits:
        last[var] = (f, ln)
    return [{'scope': scope_of(f)[0], 'file': os.path.relpath(f, ROOT), 'line': ln, 'var': var, 'value': val,
             'effective': last[var] == (f, ln)} for f, ln, var, val in hits]


def grep_hits(project, text, discs=None, flow=None, tool=None):
    rx = re.compile(text)
    out = []
    for f in cascade(project, discs, flow, tool):
        for i, line in enumerate(open(f, errors='replace'), 1):
            if rx.search(line):
                out.append({'file': os.path.relpath(f, ROOT), 'line': i, 'text': line.rstrip()})
    return out


def show_rows(project, key, flow, tool=None):
    """Source the cascade as a run does; [(file, value)] each time the value changed, and the file count."""
    files = cascade(project, None, flow, tool)
    arr, _, idx = key.partition('(')
    idx = idx.rstrip(')')
    script = ['set __last ""', 'set __hist {}']
    for f in files:
        script.append(f'catch {{ source {{{f}}} }}')
        script.append(f'if {{[info exists {arr}({idx})]}} {{ set __v ${arr}({idx}); '
                      f'if {{$__v ne $__last}} {{ lappend __hist [list {{{os.path.relpath(f, ROOT)}}} $__v]; set __last $__v }} }}')
    script.append('foreach h $__hist { puts "[lindex $h 0]\\t[lindex $h 1]" }')
    # as a run: flow(type) set (flow configs exit without it); an `exit` in a
    # config becomes an error the per-file catch reports instead of ending the trace
    pre = (f'array set project {{}}\narray set flow {{}}\nset flow(type) {flow}\n'
           f'set flow(design_name) {{}}\nrename exit __exit\nproc exit {{args}} {{ error "exit $args" }}\n')
    r = tcl(pre + '\n'.join(script) + '\n')
    return [l.split('\t', 1) for l in r.stdout.splitlines() if '\t' in l], len(files)


def owners_table(project, me=None):
    me = me or getpass.getuser()
    o = owners(project)
    rows = []
    for k in ('global',) + DISCS:
        scope = 'project-global' if k == 'global' else f'project-{k}'
        ok, _ = may_edit(scope, project, me)
        rows.append({'scope': scope, 'owners': sorted(set(o[k])), 'may_edit': ok})
    return {'project': project, 'chip_lead': o['_lead'], 'me': me, 'scopes': rows}


def plan_set(file, key, value, reason=None, project=None, add=False, framework=False, restricted_ok=False):
    """The edit `set` would make and every gate it fails (nothing written)."""
    path = os.path.abspath(file)
    if not os.path.isfile(path):
        die(f'{path}: no such file')
    scope, proj = scope_of(path)
    project = project or proj
    me = getpass.getuser()
    text = open(path).read()
    new, old = replace_stmt(text, key, value)
    if new is None:
        if not add:
            die(f'{key} is not set in {os.path.relpath(path, ROOT)} (use --add to append it)')
        new, old = text.rstrip('\n') + f'\nset {key} {value}\n', '(unset)'
    problems = []
    if scope.startswith('project-'):
        ok, why = may_edit(scope, project, me)
        if not ok:
            problems.append(f'{me} may not edit {why}')
    if scope in ('framework', 'tech', 'exit', 'registry') and not framework:
        problems.append(f'{scope} config affects every project — needs --framework (the user\'s explicit go-ahead)')
    if scope == 'run':
        ow = owner_of_run(path)
        if ow and ow != me:
            problems.append(f'run owned by {ow}')
    if restricted(key) and not restricted_ok:
        problems.append(f'{key} is edit-restricted (edit_restricted_config.tcl) — needs --restricted')
    if not reason:
        problems.append('--reason is required')
    return {'path': path, 'file': os.path.relpath(path, ROOT), 'scope': scope, 'project': project, 'user': me,
            'key': key, 'old': old, 'new': value, 'reason': reason, 'problems': problems, 'text': new}


def apply_set(plan):
    """Write a plan with no problems: backup, rewrite, source check(s) (revert on failure), change log."""
    if plan['problems']:
        die('refused: ' + '; '.join(plan['problems']))
    path, project = plan['path'], plan['project']
    bdir = os.path.join(os.path.dirname(path), 'backup')
    os.makedirs(bdir, exist_ok=True)
    ts = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    bak = os.path.join(bdir, f'{os.path.basename(path)}.{ts}.bak')
    shutil.copy2(path, bak)
    with open(path, 'w') as fh:
        fh.write(plan['text'])
    # checks: the file sources; a project config: the project cascade sources
    r = tcl(f'array set project {{}}\narray set tech {{}}\narray set flow {{}}\n'
            f'if {{[catch {{source {{{path}}}}} e]}} {{ puts stderr $e; exit 1 }}\n')
    err = r.stderr.strip() if r.returncode else ''
    if not err and project:
        files = cascade(project)[:3]
        r = tcl('\n'.join(f'if {{[catch {{source {{{f}}}}} e]}} {{ puts stderr "{os.path.basename(f)}: $e"; exit 1 }}'
                          for f in files) + '\n')
        err = r.stderr.strip() if r.returncode else ''
    if err:
        shutil.copy2(bak, path)
        die(f'check failed, change reverted: {err[:300]}')
    with open(os.path.join(bdir, 'CHANGELOG.jsonl'), 'a') as fh:
        fh.write(json.dumps({'at': ts, 'user': plan['user'], 'file': plan['file'], 'key': plan['key'],
                             'old': plan['old'], 'new': plan['new'], 'reason': plan['reason'],
                             'backup': os.path.basename(bak)}) + '\n')
    return {'backup': os.path.relpath(bak, ROOT), 'log': os.path.relpath(bdir, ROOT) + '/CHANGELOG.jsonl'}


def history_rows(project, file=None):
    """config-manager change-log rows, oldest first (rows of other writers that
    carry `ts` / `change` instead of `at` / old -> new are normalized)."""
    logs = glob.glob(os.path.join(ROOT, '*', 'config', 'project', project, 'v1.0.0', 'backup', 'CHANGELOG.jsonl')) + \
        glob.glob(os.path.join(ROOT, '*', 'config', '**', 'backup', 'CHANGELOG.jsonl'), recursive=True)
    rows = []
    for lp in sorted(set(logs)):
        for l in open(lp):
            try:
                r = json.loads(l)
            except ValueError:
                continue
            if file and file not in r.get('file', ''):
                continue
            if 'at' not in r:
                r['at'] = re.sub(r'[-:]', '', str(r.get('ts', ''))).replace('T', '-').rstrip('Z')
                r.setdefault('old', '')
                r.setdefault('new', r.get('change', ''))
                r.setdefault('reason', '')
            rows.append(r)
    return sorted(rows, key=lambda r: r['at'])


# ── commands (CLI) ─────────────────────────────────────────────────────────
def cmd_files(a):
    for r in files_list(a.project, a.disc, a.flow, a.tool):
        print(f'{r["scope"]:16s} {r["file"]}')
    return 0


def cmd_where(a):
    hits = where_hits(a.project, a.key, a.disc, a.flow, a.tool)
    if not hits:
        print(f'{a.key}: not set in the {", ".join(a.disc or ["all"])} cascade of {a.project}'
              + (f' ({a.flow})' if a.flow else ''))
        return 1
    print(f'{a.key} — in cascade order (the last setter wins unless guarded by info exists):')
    for h in hits:
        mark = '  <- effective' if h['effective'] else ''
        print(f'  {h["scope"]:15s} {h["file"]}:{h["line"]}  {h["var"]} = {h["value"][:90]}{mark}')
    return 0


def cmd_grep(a):
    hits = grep_hits(a.project, a.text, a.disc, a.flow, a.tool)
    for h in hits:
        print(f'{h["file"]}:{h["line"]}: {h["text"][:140]}')
    print(f'{len(hits)} match(es)')
    return 0 if hits else 1


def cmd_show(a):
    rows, nfiles = show_rows(a.project, a.key, a.flow, a.tool)
    if not rows:
        print(f'{a.key}: not set for {a.project} {a.flow} (cascade of {nfiles} files)')
        return 1
    print(f'{a.key} for {a.project} {a.flow}' + (f' ({a.tool})' if a.tool else '') + ':')
    for f, v in rows:
        print(f'  {f:70s} {v[:80]}')
    print(f'effective: {rows[-1][1]}   (set last by {rows[-1][0]}; run user_config / overrides may still change it)')
    return 0


def cmd_owners(a):
    t = owners_table(a.project)
    print(f'{a.project}: chip lead {t["chip_lead"] or "unset"}   (you: {t["me"]})')
    for r in t['scopes']:
        print(f'  {r["scope"]:16s} owners {", ".join(r["owners"]) or "-":30s} {"you may edit" if r["may_edit"] else "read-only for you"}')
    print('  framework / tech / exit / registry: every project — only with the user\'s explicit go-ahead (--framework)')
    return 0


def replace_stmt(text, var, value):
    m = re.search(r'^(\s*)set\s+' + re.escape(var) + r'(\s+)', text, re.M)
    if not m:
        return None, None
    i = m.end()
    if text[i] == '{':
        depth, j = 0, i
        while j < len(text):
            depth += {'{': 1, '}': -1}.get(text[j], 0)
            if depth == 0:
                break
            j += 1
        end = j + 1
    elif text[i] == '"':
        end = text.index('"', i + 1) + 1
    else:
        end = i + len(re.match(r'\S+', text[i:]).group(0))
    old = text[i:end]
    return text[:i] + value + text[end:], old


def cmd_set(a):
    p = plan_set(a.file, a.key, a.value, a.reason, a.project, a.add, a.framework, a.restricted)
    print(f'{p["file"]}  [{p["scope"]}{" " + p["project"] if p["project"] else ""}]')
    print(f'  {a.key}: {p["old"]}  ->  {a.value}')
    for p_ in p['problems']:
        print(f'  REFUSED: {p_}')
    if p['problems']:
        return 1
    if not a.apply:
        print('  dry run — re-run with --apply to write it')
        return 0
    r = apply_set(p)
    print(f'  applied; backup {r["backup"]}; logged in {r["log"]}')
    return 0


def owner_of_run(path):
    d = os.path.dirname(os.path.dirname(os.path.abspath(path)))
    ptr = os.path.join(d, '.race_db_pointer')
    if not os.path.exists(ptr):
        return ''
    try:
        import sqlite3
        db = open(ptr).read().strip()
        con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
        row = con.execute("SELECT value FROM run_info WHERE key='owner'").fetchone()
        con.close()
        return row[0] if row else ''
    except Exception:  # noqa: BLE001
        return ''


def cmd_history(a):
    rows = history_rows(a.project, a.file)
    for r in rows:
        print(f'{r["at"]} {r["user"]:10s} {r["file"]}  {r["key"]}: {r["old"]} -> {r["new"]}  "{r["reason"]}"')
    if not rows:
        print('no config-manager changes recorded')
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)

    def common(p, key=False):
        p.add_argument('--project', required=True)
        p.add_argument('--disc', nargs='*', choices=list(DISCS) + ['global'])
        p.add_argument('--flow')
        p.add_argument('--tool')
        if key:
            p.add_argument('--key', required=True, help="array(key), glob allowed in where: 'pnr(oss,*)'")
    common(sub.add_parser('files'))
    common(sub.add_parser('where'), key=True)
    p = sub.add_parser('grep')
    common(p)
    p.add_argument('--text', required=True)
    p = sub.add_parser('show')
    p.add_argument('--project', required=True)
    p.add_argument('--key', required=True)
    p.add_argument('--flow', required=True)
    p.add_argument('--tool')
    p = sub.add_parser('owners')
    p.add_argument('--project', required=True)
    p = sub.add_parser('set')
    p.add_argument('--file', required=True)
    p.add_argument('--key', required=True)
    p.add_argument('--value', required=True, help='Tcl value as written: "text", {list}, 0.25')
    p.add_argument('--reason')
    p.add_argument('--project')
    p.add_argument('--add', action='store_true', help='append when the key is not set in the file')
    p.add_argument('--framework', action='store_true', help='allow framework / tech / exit / registry files')
    p.add_argument('--restricted', action='store_true', help='allow an edit-restricted variable')
    p.add_argument('--apply', action='store_true')
    p = sub.add_parser('history')
    p.add_argument('--project', required=True)
    p.add_argument('--file')
    a = ap.parse_args()
    try:
        return {'files': cmd_files, 'where': cmd_where, 'grep': cmd_grep, 'show': cmd_show, 'owners': cmd_owners,
                'set': cmd_set, 'history': cmd_history}[a.cmd](a)
    except ValueError as e:
        print(f'ERROR: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
