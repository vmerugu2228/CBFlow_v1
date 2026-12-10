"""CBflow run helpers for the spec2rtl / reverse-engineering / flow-diagram MCP servers.

Plan, launch (background chain) and read CBflow runs of a block's workarea —
the run rule: every tool run is a CBflow run (uc_*.tcl + workspace create /
retrace + run all). Nothing here launches a tool except `launch`, which the
servers call only after confirm.
"""
import glob
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
CB = os.path.join(ROOT, 'bin', 'cbflow')
for _p in (os.path.join(ROOT, 'global', 'utils', 'commands'),):
    if _p not in sys.path:
        sys.path.insert(0, _p)

ORDER = ['RTL_SPEC', 'RTL_LINT', 'RTL_CDC', 'RTL_RDC', 'UPF_CHECK', 'SYNTH', 'TB_SETUP',
         'M1_EXEC', 'M2_EXEC', 'M3_EXEC', 'M4_EXEC', 'GLS_FUNC']


class RunError(Exception):
    pass


# ── config / paths ──────────────────────────────────────────────────────────
_PCFG = {}


def project_cfg(project):
    """project(workarea_path / release,path / lib_config_tag / technology / lib_tag_root)."""
    if project in _PCFG:
        return _PCFG[project]
    g = os.path.join(ROOT, 'global', 'config', 'project', project, 'v1.0.0', f'{project}_config.tcl')
    if not os.path.isfile(g):
        raise RunError(f'project {project}: no {os.path.relpath(g, ROOT)}')
    files = [g] + sorted(glob.glob(os.path.join(ROOT, '*', 'config', 'project', project, 'v1.0.0',
                                                f'{project}_*_config.tcl')))
    script = ('foreach f {%s} { catch { source $f } }\n' % ' '.join('{%s}' % f for f in files) +
              'foreach k {technology lib_tag_root lib_config_tag workarea_path release,path top_module} {\n'
              '  puts "$k\\t[expr {[info exists project($k)] ? $project($k) : ""}]" }\n')
    r = subprocess.run(['tclsh'], input=script, capture_output=True, text=True, timeout=60)
    _PCFG[project] = dict(l.split('\t', 1) for l in r.stdout.splitlines() if '\t' in l)
    return _PCFG[project]


def spec_paths(spec):
    """inputs/<proj>/<block>/<phase>/spec/<x>.spec.yaml -> the block's paths."""
    spec = os.path.realpath(spec)
    m = re.search(r'/inputs/([^/]+)/([^/]+)/([^/]+)/spec/', spec)
    if not m:
        raise RunError(f'{spec}: not under inputs/<proj>/<block>/<phase>/spec/')
    proj, block, phase = m.groups()
    I = spec[:m.end() - len('spec/')].rstrip('/')
    wa_root = project_cfg(proj).get('workarea_path') or os.path.join(ROOT, 'workarea')
    WA = os.path.join(wa_root, block)
    return {'project': proj, 'block': block, 'phase': phase, 'I': I, 'spec': spec, 'WA': WA,
            'lib_tag': project_cfg(proj).get('lib_config_tag', '')}


def lib_config(proj, tag):
    """the library tag's lib_config.tcl (base or project tag) or ''."""
    cfg = project_cfg(proj)
    root = cfg.get('lib_tag_root', '')
    if not (root and tag):
        return ''
    hits = glob.glob(os.path.join(root, '*', tag, 'lib_config.tcl')) + \
        glob.glob(os.path.join(root, '*', 'projects', proj, tag, 'lib_config.tcl'))
    return hits[0] if hits else ''


def tcl_sets(path, text=None):
    """{key: value} of the simple `set k v` lines of a user config (or of `text`)."""
    out = {}
    if text is None and not os.path.isfile(path):
        return out
    for ln in (text.splitlines() if text is not None else open(path, errors='replace')):
        m = re.match(r'\s*set\s+(\S+)\s+(?:"([^"]*)"|\{([^}]*)\}?|(\S+))', ln)
        if m:
            out[m.group(1)] = next((g for g in m.groups()[1:] if g is not None), '')
    return out


def ucs(WA, phase, flows=None):
    """user configs of the block for a phase: [{uc, flow, run_name, tag, run_dir, exists}]."""
    out = []
    for p in sorted(glob.glob(os.path.join(WA, 'uc_*.tcl'))):
        s = tcl_sets(p)
        fl = s.get('flow(type)', '')
        if s.get('project(phase)') != phase or (flows and fl not in flows):
            continue
        rd = run_dir(WA, s)
        out.append({'uc': os.path.basename(p), 'flow': fl, 'run_name': s.get('flow(run_name)', ''),
                    'tag': s.get('project(release,tag)', ''), 'run_dir': os.path.basename(rd),
                    'exists': os.path.isdir(rd)})
    out.sort(key=lambda u: (ORDER.index(u['flow']) if u['flow'] in ORDER else 99, u['uc']))
    return out


def run_dir(WA, sets):
    return os.path.join(WA, f"{sets.get('project(phase)', '')}_run_{sets.get('flow(type)', '')}_"
                            f"{sets.get('flow(design_name)', '')}_{sets.get('flow(run_name)', '')}")


# ── status / results ────────────────────────────────────────────────────────
def status(rd):
    """[(node, STATE)] in run order (from `cbflow run status`)."""
    if not os.path.isdir(rd):
        return []
    r = subprocess.run([CB, 'run', 'status'], cwd=rd, capture_output=True, text=True, timeout=300)
    return [(m.group(2), m.group(1).strip()) for m in
            re.finditer(r'\[(DONE|FAIL|RUN ?|RDY ?|BYP ?|INV ?|PEND|WAIT|SKIP)\s*\]\s+(\S+)', r.stdout + r.stderr)]


def _csv_counts(p):
    import csv
    c = {}
    try:
        for row in csv.DictReader(open(p, errors='replace')):
            k = f"{row.get('severity', '?')}/{row.get('status', '?')}"
            c[k] = c.get(k, 0) + 1
    except (OSError, csv.Error):
        pass
    return c


def node_results(rd, nodes=None, first_error=True):
    """per node: state, `Status :` / verdict lines of its reports, violation counts, first error."""
    import log_triage
    st = status(rd)
    flow = next(iter(os.listdir(os.path.join(rd, 'work'))), '') if os.path.isdir(os.path.join(rd, 'work')) else ''
    out = []
    for node, state in st:
        if nodes and node not in nodes:
            continue
        d = {'node': node, 'state': state}
        rep = os.path.join(rd, 'work', flow, node, 'reports')
        verd = []
        for f in sorted(glob.glob(os.path.join(rep, '*.rpt'))):
            for ln in open(f, errors='replace'):
                if re.match(r'\s*(Status|Verdict|Result|Mismatches|Errors|Warnings)\s*:|\s*Chip area|\s*Number of cells\s*:?\s*\d', ln):
                    verd.append(f'{os.path.basename(f)}: {" ".join(ln.split())}')
        if verd:
            d['reports'] = verd[:6]
        vf = os.path.join(rep, 'violations_final.csv')
        if os.path.isfile(vf):
            d['violations'] = _csv_counts(vf)
        if state == 'FAIL' and first_error:
            for lg in log_triage.run_logs(rd, node):
                ls, bad = log_triage.triage(lg, 3, 6, 18, False)
                if bad:
                    d['first_error'] = [x[:200] for x in ls]
                    break
        out.append(d)
    return out


# ── launch ──────────────────────────────────────────────────────────────────
def plan(WA, steps):
    """steps = [[{uc, from?}, ...], ...] (groups in order; a group's runs in parallel)
    -> [{uc, run_dir, action, cmd}] per run (retrace when the run dir exists)."""
    out = []
    for gi, grp in enumerate(steps):
        for s in grp:
            ucp = os.path.join(WA, s['uc'])
            sets = tcl_sets(ucp, s.get('content'))
            if not sets:
                raise RunError(f'{s["uc"]}: no such user config in {WA}')
            rd = run_dir(WA, sets)
            if os.path.isdir(rd):
                frm = s.get('from') or next((n for n, _ in status(rd)), '')
                if not frm:
                    raise RunError(f'{os.path.basename(rd)}: cannot read its first stage')
                act, cmd = 'retrace', f'cd {os.path.basename(rd)} && cbflow run retrace --from {frm} && cbflow run all'
            else:
                frm, act = '', 'create'
                cmd = f'cbflow workspace create --config {s["uc"]} && cd <run dir> && cbflow run all'
            out.append({'group': gi + 1, 'uc': s['uc'], 'run_dir': os.path.basename(rd),
                        'action': act, 'from': frm, 'cmd': cmd})
    return out


def launch(WA, workdir, label, planned, reason):
    """write <workdir>/runs_<label>.sh and start it in the background -> state."""
    os.makedirs(workdir, exist_ok=True)
    sh, log = os.path.join(workdir, f'runs_{label}.sh'), os.path.join(workdir, f'runs_{label}.log')
    body = ['#!/bin/bash', f'# {label}: {reason}', f'cd "{WA}"', 'run_one() {  # uc from',
            '  local uc=$1 frm=$2 rd', '  echo "== $uc"',
            f'  if [ -n "$frm" ]; then rd=$3; ( cd "$rd" && "{CB}" run retrace --from "$frm" ) || {{ echo "FAILED $uc retrace"; return 1; }}',
            f'  else "{CB}" workspace create --config "$uc" || {{ echo "FAILED $uc create"; return 1; }}; rd=$3; fi',
            '  echo "RUN_DIR $uc $rd"',
            f'  ( cd "$rd" && "{CB}" run all ) && echo "DONE $uc" || {{ echo "FAILED $uc"; return 1; }}', '}', 'rc=0']
    for g in sorted({p['group'] for p in planned}):
        for p in [x for x in planned if x['group'] == g]:
            rd = p['run_dir']
            body.append(f'run_one "{p["uc"]}" "{p["from"]}" "{rd}" &')
        body += ['for j in $(jobs -p); do wait $j || rc=1; done',
                 f'[ $rc = 0 ] || {{ echo "CHAIN_FAILED group {g}"; exit 1; }}']
    body.append('echo CHAIN_DONE')
    open(sh, 'w').write('\n'.join(body) + '\n')
    os.chmod(sh, 0o755)
    p = subprocess.Popen(['bash', sh], stdout=open(log, 'w'), stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, start_new_session=True, cwd=WA)
    st = {'label': label, 'pid': p.pid, 'log': log, 'script': sh, 'started': time.strftime('%Y-%m-%d %H:%M:%S'),
          'runs': planned, 'reason': reason, 'WA': WA}
    json.dump(st, open(os.path.join(workdir, f'runs_{label}.json'), 'w'), indent=1)
    return st


def chain_state(workdir, label=None):
    """the newest (or named) launched chain: progress + per-run results."""
    fs = sorted(glob.glob(os.path.join(workdir, 'runs_*.json')), key=os.path.getmtime)
    if label:
        fs = [f for f in fs if os.path.basename(f) == f'runs_{label}.json']
    if not fs:
        return None
    st = json.load(open(fs[-1]))
    log = open(st['log'], errors='replace').read() if os.path.isfile(st['log']) else ''
    alive = True
    try:
        os.kill(st['pid'], 0)
    except OSError:
        alive = False
    done = 'CHAIN_DONE' in log
    failed = 'CHAIN_FAILED' in log or (not alive and not done)
    runs = []
    for r in st['runs']:
        rd = re.search(rf'RUN_DIR {re.escape(r["uc"])} (\S+)', log)
        name = rd.group(1) if rd else r['run_dir']
        state = 'DONE' if f'DONE {r["uc"]}' in log else 'FAILED' if f'FAILED {r["uc"]}' in log else \
            ('RUNNING' if alive else 'NOT STARTED')
        runs.append({'uc': r['uc'], 'run_dir': name, 'state': state})
    return {'label': st['label'], 'started': st['started'], 'running': alive and not done,
            'verdict': 'DONE' if done else 'FAILED' if failed else 'RUNNING', 'runs': runs,
            'log_tail': log.strip().splitlines()[-4:], 'WA': st['WA']}
