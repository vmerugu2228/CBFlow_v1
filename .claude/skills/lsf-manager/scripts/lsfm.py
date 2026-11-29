#!/usr/bin/env python3
"""lsf-manager helper: compute used vs allocated per job, efficiency stats, right-sizing.

    lsfm.py jobs      (--project P | --all) [--block B] [--flow F] [--since YYYY-MM-DD] [--json]
    lsfm.py stats     (--project P | --all) [--since D] [--by project|block|flow|stage|user]
    lsfm.py recommend --project P [--block B] [--flow F] [--since D] [--json]
    lsfm.py apply     --project P --block B --flow F [--stage S ...] --reason "…" [--apply]

Per job (one tool run): requested memory / CPU — resolved exactly as
launch_utils.tcl sizes bsub (lsf(block,<b>,<stage>,memory|cpu) > lsf(block,<b>,
<stage>,queue) / lsf(block,<b>,queue) > lsf(flow_mapping,<FLOW>,<stage>) >
lsf(default_queue_type), tiers lsf(queue_types,<T>,memory|cpu)), from the
discipline's lsf_config.tcl + the project overlays + the run's user config —
and measured peak memory, CPU and wall time:
  local / container runs: <tool log>.rusage (cbflow-oss, GNU time -v)
  LSF runs:               lsf_details of the run's RACE DB (bjobs / bacct)
Efficiency: memory = sum(peak x wall) / sum(requested x wall) (GB-hours),
CPU = sum(cpu) / sum(wall x slots); waste = requested - peak GB-hours; failed =
compute of jobs that exited non-zero. Recommendation per block x flow x stage:
peak over flow(lsf,lookback_days) x flow(lsf,sizing_margin), with at least
flow(lsf,sizing_min_samples) successful runs; the smallest tier that fits and
the exact memory. apply writes lsf(block,<b>,<stage>,memory) into the
project's PD overlay through config-manager (owner gate, backup, syntax check,
revert) — dry run unless --apply.
"""
import argparse
import collections
import datetime
import glob
import json
import math
import os
import re
import sqlite3
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))
REGISTRY = os.path.join(ROOT, 'global', 'config', 'flow', 'v1.0.0', 'flow_registry.tcl')
CFGM = os.path.join(ROOT, '.claude', 'skills', 'config-manager', 'scripts', 'cfgm.py')


def die(msg):
    print(f'lsfm: {msg}', file=sys.stderr)
    sys.exit(1)


def tcl(script):
    r = subprocess.run(['tclsh'], input=script, capture_output=True, text=True)
    if r.returncode:
        die(r.stderr.strip()[-500:])
    return r.stdout


def policy():
    out = tcl(f'source {{{REGISTRY}}}\nforeach k {{sizing_margin sizing_min_samples lookback_days}} '
              f'{{ if {{![info exists flow(lsf,$k)]}} {{ puts stderr "flow(lsf,$k) not set"; exit 1 }}; puts "$k $flow(lsf,$k)" }}\n'
              'foreach f [array names flow discipline,*] { puts "disc [lindex [split $f ,] 1] $flow($f)" }\n')
    pol, disc = {}, {}
    for ln in out.splitlines():
        p = ln.split()
        if p[0] == 'disc':
            disc[p[1]] = p[2]
        else:
            pol[p[0]] = float(p[1])
    return pol, disc


def projects():
    return list(json.load(open(os.path.join(ROOT, 'global', 'config', 'master_projects.json')))['projects'])


def project_files(p):
    g = os.path.join(ROOT, 'global', 'config', 'project', p, 'v1.0.0', f'{p}_config.tcl')
    return [f for f in [g] + sorted(glob.glob(os.path.join(ROOT, '*', 'config', 'project', p, 'v1.0.0', f'{p}_*_config.tcl')))
            if os.path.isfile(f)]


def workarea(p):
    files = ' '.join('{%s}' % f for f in project_files(p))
    out = tcl(f'foreach f {{{files}}} {{ catch {{ source $f }} }}\n'
              'puts [expr {[info exists project(workarea_path)] ? $project(workarea_path) : ""}]\n')
    return out.strip()


def env_of(run):
    e = {}
    try:
        for ln in open(os.path.join(run, '.run.cbflow.env'), errors='replace'):
            m = re.match(r'export (\w+)="?(.*?)"?\s*$', ln)
            if m:
                e[m.group(1)] = m.group(2)
    except OSError:
        pass
    return e


def gb(v):
    m = re.match(r'\s*([\d.]+)\s*([KMGT]?)B?', str(v), re.I)
    if not m:
        return None
    return float(m.group(1)) * {'K': 1 / 1048576, 'M': 1 / 1024, 'G': 1, 'T': 1024, '': 1}[m.group(2).upper()]


def requested(run, project, disc, flow, block, stages):
    """{stage: (tier, mem_gb, cpu)} as launch_utils.tcl would size bsub."""
    lsfc = os.path.join(ROOT, disc, 'config', 'flow', 'v1.0.0', 'lsf_config.tcl')
    files = ' '.join('{%s}' % f for f in [lsfc] + project_files(project) + [os.path.join(run, 'setup', 'user_config.tcl')])
    st = ' '.join(stages)
    out = tcl(f'''foreach f {{{files}}} {{ if {{[file exists $f]}} {{ catch {{ source $f }} }} }}
set d {{{block}}}
foreach s {{{st}}} {{
    if {{[info exists lsf(block,$d,$s,queue)]}} {{ set q $lsf(block,$d,$s,queue)
    }} elseif {{[info exists lsf(block,$d,queue)]}} {{ set q $lsf(block,$d,queue)
    }} elseif {{[info exists lsf(flow_mapping,{flow},$s)]}} {{ set q $lsf(flow_mapping,{flow},$s)
    }} elseif {{[info exists lsf(default_queue_type)]}} {{ set q $lsf(default_queue_type)
    }} else {{ set q - }}
    set m [expr {{[info exists lsf(queue_types,$q,memory)] ? $lsf(queue_types,$q,memory) : "-"}}]
    set c [expr {{[info exists lsf(queue_types,$q,cpu)] ? $lsf(queue_types,$q,cpu) : 1}}]
    if {{[info exists lsf(block,$d,$s,memory)]}} {{ set m $lsf(block,$d,$s,memory) }}
    if {{[info exists lsf(block,$d,$s,cpu)]}} {{ set c $lsf(block,$d,$s,cpu) }}
    puts "$s $q $m $c"
}}
''')
    res = {}
    for ln in out.splitlines():
        s, q, m, c = ln.split()
        res[s] = (q, gb(m) if m != '-' else None, int(c) if c.isdigit() else 1)
    return res


def parse_rusage(path):
    t = open(path, errors='replace').read()
    g = lambda rx: (re.search(rx, t) or [None, None])[1]
    el = g(r'Elapsed \(wall clock\) time \(h:mm:ss or m:ss\):\s*(\S+)')
    wall = 0.0
    if el:
        for part in el.split(':'):
            wall = wall * 60 + float(part)
    return {'peak_gb': int(g(r'Maximum resident set size \(kbytes\):\s*(\d+)') or 0) / 1048576,
            'cpu_s': float(g(r'User time \(seconds\):\s*([\d.]+)') or 0) + float(g(r'System time \(seconds\):\s*([\d.]+)') or 0),
            'wall_s': wall, 'exit': int(g(r'Exit status:\s*(\d+)') or 0),
            'date': datetime.datetime.fromtimestamp(os.path.getmtime(path)).strftime('%Y-%m-%d')}


def owner(path):
    try:
        import pwd
        return pwd.getpwuid(os.stat(path).st_uid).pw_name
    except (KeyError, OSError):
        return '?'


def run_jobs(run, disc_of):
    e = env_of(run)
    flow, project, block = e.get('CBFLOW_FLOW_TYPE', ''), e.get('CBFLOW_PROJECT_NAME', ''), e.get('CBFLOW_DESIGN_NAME', '')
    if not flow or not project:
        return []
    disc = disc_of.get(flow, 'PD')
    base = os.path.join(run, 'work', flow)
    raw = []
    for rf in glob.glob(os.path.join(base, '**', '*.rusage'), recursive=True):
        node = os.path.relpath(rf, base).split(os.sep)[0]
        raw.append(dict(parse_rusage(rf), node=node, stage=re.sub(r'\d+$', '', node), source='local', job=os.path.basename(rf)[:-7]))
    ptr = os.path.join(run, '.race_db_pointer')
    if os.path.isfile(ptr):
        try:
            db = open(ptr).read().strip()
            con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
            for jn, mem, cpu, wall, rmem, rcpu, ex, end in con.execute(
                    'SELECT l.job_name, l.actual_mem_peak_mb, l.actual_cpu_time_sec, l.actual_walltime_sec, l.requested_mem_mb, '
                    'l.requested_cpu, l.exit_code, l.end_time FROM lsf_details l WHERE l.actual_mem_peak_mb IS NOT NULL'):
                stage = (con.execute('SELECT stage FROM jobs WHERE job_name=?', (jn,)).fetchone() or [jn])[0]
                raw.append({'node': stage, 'stage': re.sub(r'\d+$', '', stage), 'source': 'lsf', 'job': jn,
                            'peak_gb': (mem or 0) / 1024, 'cpu_s': cpu or 0, 'wall_s': wall or 0, 'exit': ex or 0,
                            'date': (end or '')[:10], 'req_mem_lsf': (rmem or 0) / 1024 or None, 'req_cpu_lsf': rcpu})
        except (OSError, sqlite3.Error):
            pass
    if not raw:
        return []
    req = requested(run, project, disc, flow, block, sorted({r['stage'] for r in raw}))
    user = owner(run)
    out = []
    for r in raw:
        tier, mem, cpu = req.get(r['stage'], ('-', None, 1))
        out.append({'project': project, 'block': block, 'flow': flow, 'phase': e.get('CBFLOW_PROJECT_PHASE', ''),
                    'run': os.path.basename(run), 'user': user, 'tier': tier,
                    'req_gb': r.pop('req_mem_lsf', None) or mem, 'req_cpu': r.pop('req_cpu_lsf', None) or cpu, **r})
    return out


def collect(a):
    pol, disc_of = policy()
    projs = projects() if a.all else [a.project]
    since = a.since or ''
    jobs = []
    for p in projs:
        wa = workarea(p)
        if not wa or not os.path.isdir(wa):
            continue
        for envf in glob.glob(os.path.join(wa, '*', '*_run_*', '.run.cbflow.env')):
            run = os.path.dirname(envf)
            for j in run_jobs(run, disc_of):
                if j['project'] != p or (a.block and j['block'] != a.block) or (getattr(a, 'flow', None) and j['flow'] != a.flow):
                    continue
                if since and j['date'] < since:
                    continue
                jobs.append(j)
    return jobs, pol


def agg(rows):
    w = sum(r['wall_s'] for r in rows) / 3600
    req_gbh = sum((r['req_gb'] or 0) * r['wall_s'] for r in rows) / 3600
    used_gbh = sum(r['peak_gb'] * r['wall_s'] for r in rows) / 3600
    slot_h = sum(r['wall_s'] * (r['req_cpu'] or 1) for r in rows) / 3600
    cpu_h = sum(r['cpu_s'] for r in rows) / 3600
    failed = sum((r['req_gb'] or 0) * r['wall_s'] for r in rows if r['exit']) / 3600
    return {'jobs': len(rows), 'wall_h': w, 'req_gbh': req_gbh, 'used_gbh': used_gbh,
            'mem_eff': used_gbh / req_gbh if req_gbh else None, 'waste_gbh': req_gbh - used_gbh,
            'cpu_eff': cpu_h / slot_h if slot_h else None, 'failed_gbh': failed}


def pct(v):
    return '   -  ' if v is None else f'{100 * v:5.1f}%'


def cmd_jobs(a):
    jobs, _ = collect(a)
    if a.json:
        print(json.dumps(jobs, indent=1))
        return 0
    print(f'{"project":10s} {"block":12s} {"flow":6s} {"stage":10s} {"src":5s} {"tier":4s} {"req GB":>7s} {"peak GB":>8s} '
          f'{"use":>6s} {"cpu s":>8s} {"wall s":>8s} {"exit":>4s} run')
    for j in sorted(jobs, key=lambda j: (j['project'], j['block'], j['flow'], j['stage'], j['date'])):
        use = j['peak_gb'] / j['req_gb'] if j['req_gb'] else None
        print(f'{j["project"]:10s} {j["block"]:12s} {j["flow"]:6s} {j["stage"]:10s} {j["source"]:5s} {j["tier"]:4s} '
              f'{(j["req_gb"] or 0):7.1f} {j["peak_gb"]:8.3f} {pct(use)} {j["cpu_s"]:8.0f} {j["wall_s"]:8.0f} {j["exit"]:4d} {j["run"]}')
    print(f'{len(jobs)} job(s)')
    return 0


def cmd_stats(a):
    jobs, _ = collect(a)
    if not jobs:
        print('no measured jobs (local runs record <log>.rusage from now on; LSF runs fill lsf_details)')
        return 0
    groups = collections.defaultdict(list)
    for j in jobs:
        groups[j[a.by]].append(j)
    tot = agg(jobs)
    scope = 'company (all projects)' if a.all else f'project {a.project}'
    print(f'Compute efficiency — {scope}{" since " + a.since if a.since else ""}: {tot["jobs"]} jobs, {tot["wall_h"]:.1f} wall-h')
    print(f'  memory: requested {tot["req_gbh"]:.1f} GB-h, used {tot["used_gbh"]:.1f} GB-h -> efficiency {pct(tot["mem_eff"])}, '
          f'waste {tot["waste_gbh"]:.1f} GB-h')
    print(f'  CPU: efficiency {pct(tot["cpu_eff"])}   failed jobs: {tot["failed_gbh"]:.1f} GB-h')
    print(f'\n{a.by:14s} {"jobs":>5s} {"wall h":>7s} {"req GB-h":>9s} {"used GB-h":>9s} {"mem eff":>7s} {"cpu eff":>7s} {"waste GB-h":>10s}')
    for k, rows in sorted(groups.items(), key=lambda kv: -agg(kv[1])['waste_gbh']):
        s = agg(rows)
        print(f'{str(k)[:14]:14s} {s["jobs"]:5d} {s["wall_h"]:7.2f} {s["req_gbh"]:9.1f} {s["used_gbh"]:9.2f} {pct(s["mem_eff"]):>7s} '
              f'{pct(s["cpu_eff"]):>7s} {s["waste_gbh"]:10.1f}')
    return 0


def tiers(project, disc):
    lsfc = os.path.join(ROOT, disc, 'config', 'flow', 'v1.0.0', 'lsf_config.tcl')
    out = tcl(f'source {{{lsfc}}}\nforeach k [lsort [array names lsf queue_types,*,memory]] {{ puts "[lindex [split $k ,] 1] $lsf($k)" }}\n')
    return sorted(((t, gb(m)) for t, m in (ln.split() for ln in out.splitlines())), key=lambda x: x[1])


def recommendations(a):
    jobs, pol = collect(a)
    _, disc_of = policy()
    look = (datetime.date.today() - datetime.timedelta(days=int(pol['lookback_days']))).isoformat()
    groups = collections.defaultdict(list)
    for j in jobs:
        if j['exit'] == 0 and j['date'] >= look:
            groups[(j['block'], j['flow'], j['stage'])].append(j)
    recs = []
    for (blk, flow, stage), rows in sorted(groups.items()):
        runs = {r['run'] for r in rows}
        peak = max(r['peak_gb'] for r in rows)
        req = rows[-1]['req_gb']
        need = peak * pol['sizing_margin']
        tl = tiers(a.project, disc_of.get(flow, 'PD'))
        tier = next((t for t, m in tl if m >= need), tl[-1][0] if tl else '-')
        mem = max(1, math.ceil(need))
        wall_h = sum(r['wall_s'] for r in rows) / 3600 / max(1, len(runs))
        rec = {'block': blk, 'flow': flow, 'stage': stage, 'runs': len(runs), 'peak_gb': round(peak, 3),
               'requested_gb': req, 'recommend_gb': mem, 'recommend_tier': tier, 'current_tier': rows[-1]['tier'],
               'saving_gbh_per_run': round(((req or 0) - mem) * wall_h, 2)}
        if len(runs) < pol['sizing_min_samples']:
            rec['action'] = f'wait: {len(runs)} run(s) < flow(lsf,sizing_min_samples) {int(pol["sizing_min_samples"])}'
        elif req and peak > req * 0.9:
            rec['action'] = f'INCREASE: peak {peak:.2f} GB is near / over the {req:.0f} GB request (OOM / swap risk)'
        elif req and mem < req:
            rec['action'] = f'reduce {req:.0f} -> {mem} GB'
        else:
            rec['action'] = 'keep'
        recs.append(rec)
    return recs, pol


def cmd_recommend(a):
    recs, pol = recommendations(a)
    if a.json:
        print(json.dumps(recs, indent=1))
        return 0
    if not recs:
        print('no successful measured jobs in the look-back window')
        return 0
    print(f'sizing: peak over {int(pol["lookback_days"])} days x {pol["sizing_margin"]} margin, >= '
          f'{int(pol["sizing_min_samples"])} runs (flow(lsf,*))')
    print(f'{"block":12s} {"flow":6s} {"stage":10s} {"runs":>4s} {"peak GB":>8s} {"req GB":>7s} {"rec GB":>6s} {"tier":>9s} '
          f'{"save GB-h/run":>13s} action')
    for r in recs:
        print(f'{r["block"]:12s} {r["flow"]:6s} {r["stage"]:10s} {r["runs"]:4d} {r["peak_gb"]:8.3f} {(r["requested_gb"] or 0):7.1f} '
              f'{r["recommend_gb"]:6d} {r["current_tier"] + "->" + r["recommend_tier"]:>9s} {r["saving_gbh_per_run"]:13.2f} {r["action"]}')
    return 0


def cmd_apply(a):
    recs, _ = recommendations(a)
    recs = [r for r in recs if r['block'] == a.block and r['flow'] == a.flow and (not a.stage or r['stage'] in a.stage)
            and r['action'].startswith(('reduce', 'INCREASE'))]
    if not recs:
        print('nothing to apply (no reduce / increase recommendation for that block / flow / stage)')
        return 0
    overlay = next((f for f in project_files(a.project) if f.endswith(f'{a.project}_pd_config.tcl')), '')
    if not overlay:
        die(f'no PD overlay for {a.project} (PD/config/project/{a.project}/v1.0.0/{a.project}_pd_config.tcl)')
    rc = 0
    for r in recs:
        key = f'lsf(block,{a.block},{r["stage"]},memory)'
        val = f'"{r["recommend_gb"]}GB"'
        why = f'{a.reason} — lsf-manager: peak {r["peak_gb"]} GB over {r["runs"]} runs, {r["action"]}'
        print(f'{"apply" if a.apply else "plan"}: {key} = {val}   ({r["action"]})')
        if a.apply:
            p = subprocess.run([CFGM, 'set', '--file', overlay, '--key', key, '--value', val, '--reason', why, '--add', '--apply'],
                               capture_output=True, text=True)
            print((p.stdout + p.stderr).strip().splitlines()[-1] if (p.stdout + p.stderr).strip() else '')
            rc |= p.returncode
    if not a.apply:
        print(f'dry run — --apply writes these into {os.path.relpath(overlay, ROOT)} via config-manager (owner gate, backup, check)')
    return rc


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in ('jobs', 'stats', 'recommend', 'apply'):
        p = sub.add_parser(name)
        g = p.add_mutually_exclusive_group(required=True)
        g.add_argument('--project')
        if name in ('jobs', 'stats'):
            g.add_argument('--all', action='store_true')
        p.add_argument('--block', required=name == 'apply')
        p.add_argument('--flow', required=name == 'apply')
        p.add_argument('--since')
        if name == 'stats':
            p.add_argument('--by', default='flow', choices=('project', 'block', 'flow', 'stage', 'user'))
        if name in ('jobs', 'recommend'):
            p.add_argument('--json', action='store_true')
        if name == 'apply':
            p.add_argument('--stage', nargs='+')
            p.add_argument('--reason', required=True)
            p.add_argument('--apply', action='store_true')
    a = ap.parse_args()
    if not hasattr(a, 'all'):
        a.all = False
    return {'jobs': cmd_jobs, 'stats': cmd_stats, 'recommend': cmd_recommend, 'apply': cmd_apply}[a.cmd](a)


if __name__ == '__main__':
    sys.exit(main())
