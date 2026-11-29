#!/usr/bin/env python3
"""lsf-manager helper: compute used vs allocated per job, efficiency stats, right-sizing.

    lsfm.py jobs      (--project P | --all) [--block B] [--flow F] [--since YYYY-MM-DD] [--json]
    lsfm.py stats     (--project P | --all) [--since D] [--by project|block|flow|stage|user]
    lsfm.py recommend --project P [--block B] [--flow F] [--since D] [--json]
    lsfm.py apply     --project P --block B --flow F [--stage S ...] --reason "…" [--apply]
    lsfm.py monitor   [--project P | --all | --mine] [--json]   RUNNING jobs: ORPHAN / STALLED / IDLE / OVERRUN
    lsfm.py sessions  [--all | --mine] [--json]                open GUIs / tool shells / xterms / LSF -Is: ABANDONED?
    lsfm.py watch     [--project P | --all | --mine]           findings only; exit 1 when any (cron / loop)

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
    set r [expr {{[info exists lsf(queue_types,$q,runtime_limit)] ? $lsf(queue_types,$q,runtime_limit) : "-"}}]
    if {{[info exists lsf(block,$d,$s,memory)]}} {{ set m $lsf(block,$d,$s,memory) }}
    if {{[info exists lsf(block,$d,$s,cpu)]}} {{ set c $lsf(block,$d,$s,cpu) }}
    if {{[info exists lsf(block,$d,$s,runtime)]}} {{ set r $lsf(block,$d,$s,runtime) }}
    puts "$s $q $m $c $r"
}}
''')
    res = {}
    for ln in out.splitlines():
        s, q, m, c, r = ln.split()
        hrs = None
        if r != '-':
            hh, _, mm = r.partition(':')
            hrs = float(hh) + (float(mm) / 60 if mm else 0)
        res[s] = (q, gb(m) if m != '-' else None, int(c) if c.isdigit() else 1, hrs)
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
        tier, mem, cpu, _lim = req.get(r['stage'], ('-', None, 1, None))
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


# ── live monitoring: stuck runs and open interactive sessions ───────────────
def monitor_policy():
    out = tcl(f'source {{{REGISTRY}}}\nforeach k {{log_stall_min cpu_idle_pct cpu_sample_sec runtime_factor session_idle_hours}} '
              f'{{ if {{![info exists flow(monitor,$k)]}} {{ puts stderr "flow(monitor,$k) not set ({REGISTRY})"; exit 1 }}; '
              f'puts "$k $flow(monitor,$k)" }}\n')
    return {k: float(v) for k, v in (ln.split() for ln in out.splitlines())}


def me():
    sys.path.insert(0, os.path.join(ROOT, 'global', 'utils'))
    from core import access
    return access.whoami(), access


def scope_projects(a):
    """(projects, owner filter) — engineers see their own jobs; --project needs read
    access on it; --all needs cad_admin."""
    user, access = me()
    if getattr(a, 'all', False):
        if 'cad_admin' not in access.roles_of(user):
            die('--all (company-wide) is for cad_admin; use --project <p> or --mine')
        return projects(), None
    if getattr(a, 'project', None):
        ok, why = access.can('read', a.project, user=user)
        if not ok:
            die(f'no read access to {a.project}: {why}')
        return [a.project], None
    return projects(), user


def all_runs(projs):
    for p in projs:
        wa = workarea(p)
        if not wa or not os.path.isdir(wa):
            continue
        for envf in glob.glob(os.path.join(wa, '*', '*_run_*', '.run.cbflow.env')):
            run = os.path.dirname(envf)
            e = env_of(run)
            if e.get('CBFLOW_PROJECT_NAME') == p:
                yield p, run, e


def run_db(run):
    try:
        return open(os.path.join(run, '.race_db_pointer')).read().strip()
    except OSError:
        return ''


def ps_snapshot():
    """{pid: (ppid, cpu seconds)} of every host process (+ start epochs in PS_START)."""
    r = subprocess.run(['ps', '-A', '-o', 'pid=,ppid=,time=,lstart='], capture_output=True, text=True)
    snap = {}
    for ln in r.stdout.splitlines():
        p = ln.split()
        if len(p) < 3:
            continue
        try:
            PS_START[int(p[0])] = datetime.datetime.strptime(' '.join(p[3:8]), '%a %b %d %H:%M:%S %Y').timestamp()
        except ValueError:
            pass
        secs = 0.0
        tm = p[2]
        days, _, tm = tm.rpartition('-')
        for part in tm.split(':'):
            secs = secs * 60 + float(part)
        snap[int(p[0])] = (int(p[1]), secs + (int(days) * 86400 if days else 0))
    return snap


PS_START = {}
PROC_CMDS = []


def pid_is_job(pid, start_iso):
    """The pid is alive AND started no later than the job (a reused pid is not the job)."""
    if pid not in PS_START:
        return False
    try:
        js = datetime.datetime.fromisoformat(start_iso).timestamp()
    except ValueError:
        return True
    return PS_START[pid] <= js + 60


def tree_cpu(snap, pid):
    kids = collections.defaultdict(list)
    for p, (pp, _) in snap.items():
        kids[pp].append(p)
    tot, todo = 0.0, [pid]
    while todo:
        x = todo.pop()
        if x in snap:
            tot += snap[x][1]
        todo += kids.get(x, [])
    return tot


def containers():
    """[{id, labels, image, created, status, cpu, mem}] of running containers."""
    r = subprocess.run(['docker', 'ps', '--no-trunc', '--format', '{{json .}}'], capture_output=True, text=True)
    out = []
    if r.returncode:
        return out
    st = subprocess.run(['docker', 'stats', '--no-stream', '--format', '{{.ID}} {{.CPUPerc}} {{.MemUsage}}'],
                        capture_output=True, text=True)
    cpu = {}
    for ln in st.stdout.splitlines():
        p = ln.split(None, 2)
        if len(p) >= 2:
            cpu[p[0][:12]] = (float(p[1].rstrip('%') or 0), p[2] if len(p) > 2 else '')
    for ln in r.stdout.splitlines():
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        labels = dict(kv.split('=', 1) for kv in (d.get('Labels') or '').split(',') if '=' in kv)
        c, m = cpu.get(d['ID'][:12], (None, ''))
        out.append({'id': d['ID'][:12], 'labels': labels, 'image': d.get('Image', ''), 'created': d.get('CreatedAt', ''),
                    'running_for': d.get('RunningFor', ''), 'cpu': c, 'mem': m})
    return out


def started_epoch(c):
    s = c['labels'].get('cbflow.started') or ''
    for fmt, val in (('%Y-%m-%dT%H:%M:%SZ', s), ('%Y-%m-%d %H:%M:%S %z', ' '.join(c['created'].split()[:3]))):
        try:
            dt = datetime.datetime.strptime(val, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            return dt.timestamp()
        except ValueError:
            continue
    return None


def bjobs(fields, ids=None, all_users=False):
    import shutil
    if not shutil.which('bjobs'):
        return []
    cmd = ['bjobs', '-o', fields, '-json'] + (['-u', 'all'] if all_users else []) + [str(i) for i in (ids or [])]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    return parse_bjobs_records(r.stdout)


def parse_bjobs_records(text):
    try:
        return json.loads(text).get('RECORDS') or []
    except (ValueError, AttributeError):
        return []


def tree_mtime(path, limit=4000):
    newest, n = 0.0, 0
    for dp, _, fns in os.walk(path):
        for fn in fns:
            try:
                newest = max(newest, os.path.getmtime(os.path.join(dp, fn)))
            except OSError:
                pass
            n += 1
            if n > limit:
                return newest
    return newest


def stage_medians(runs_of_block):
    """{(stage, job): median runtime_sec} of DONE jobs over the block x flow's runs."""
    vals = collections.defaultdict(list)
    for run in runs_of_block:
        db = run_db(run)
        if not db:
            continue
        try:
            con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
            for st, jn, rt in con.execute("SELECT stage, job_name, runtime_sec FROM jobs WHERE status='DONE' AND runtime_sec > 0"):
                vals[(st, jn)].append(rt)
        except sqlite3.Error:
            pass
    return {k: sorted(v)[len(v) // 2] for k, v in vals.items() if v}


def monitor_rows(a):
    import socket
    pol = monitor_policy()
    _, disc_of = policy()
    projs, owner_only = scope_projects(a)
    host = socket.gethostname()
    now = datetime.datetime.now().timestamp()
    runs = list(all_runs(projs))
    by_block = collections.defaultdict(list)
    for p, run, e in runs:
        by_block[(p, e.get('CBFLOW_DESIGN_NAME', ''), e.get('CBFLOW_FLOW_TYPE', ''))].append(run)
    jobs = []
    for p, run, e in runs:
        if owner_only and owner(run) != owner_only:
            continue
        db = run_db(run)
        if not db:
            continue
        try:
            con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
            rows = con.execute("SELECT job_name, stage, pid, hostname, lsf_job_id, start_time FROM jobs WHERE status='RUNNING'").fetchall()
        except sqlite3.Error:
            continue
        for jn, st, pid, hn, lid, start in rows:
            jobs.append({'project': p, 'run': run, 'env': e, 'job': jn, 'node': st, 'pid': pid, 'host': hn or '',
                         'lsf': lid or '', 'start': start or ''})
    if not jobs:
        return [], pol
    ctrs = containers()
    snap0 = ps_snapshot()
    PROC_CMDS[:] = subprocess.run(['ps', '-A', '-o', 'command='], capture_output=True, text=True).stdout.splitlines()
    lsf0 = {r['JOBID']: r for r in bjobs('jobid stat cpu_used run_time', [j['lsf'] for j in jobs if j['lsf']])} \
        if any(j['lsf'] for j in jobs) else {}
    import time
    time.sleep(pol['cpu_sample_sec'])
    snap1 = ps_snapshot()
    lsf1 = {r['JOBID']: r for r in bjobs('jobid stat cpu_used run_time', [j['lsf'] for j in jobs if j['lsf']])} \
        if lsf0 else {}
    out = []
    medians = {}
    for j in jobs:
        e = j['env']
        flow, block = e.get('CBFLOW_FLOW_TYPE', ''), e.get('CBFLOW_DESIGN_NAME', '')
        key = (j['project'], block, flow)
        if key not in medians:
            medians[key] = stage_medians(by_block[key])
        node_dir = os.path.join(j['run'], 'work', flow, j['node'])
        log_idle_min = (now - tree_mtime(node_dir)) / 60 if os.path.isdir(node_dir) else None
        try:
            age_s = now - datetime.datetime.fromisoformat(j['start']).timestamp()
        except ValueError:
            age_s = None
        ctr = [c for c in ctrs if c['labels'].get('cbflow.run') == j['run'] and c['labels'].get('cbflow.node') in (j['node'], '')]
        alive, cpu = None, None
        if j['lsf']:
            r1 = lsf1.get(str(j['lsf'])) or {}
            alive = r1.get('STAT') in ('RUN', 'PEND', 'PSUSP', 'USUSP', 'SSUSP')
            try:
                d_cpu = float(str(r1.get('CPU_USED', '0')).split()[0]) - float(str((lsf0.get(str(j['lsf'])) or {}).get('CPU_USED', '0')).split()[0])
                cpu = 100 * d_cpu / pol['cpu_sample_sec']
            except ValueError:
                cpu = None
        elif j['host'] in ('', host):
            # a process of this run: its launch wrapper / xterm (<run>::<node>) / the
            # docker client mounting the run dir carry the run path or name; the
            # engine fills pid late, so a pid is only extra proof (and must predate the job)
            rname = os.path.basename(j['run'])
            alive = bool(ctr) or any(j['run'] in c or f'{rname}::' in c for c in PROC_CMDS) or \
                (bool(j['pid']) and pid_is_job(j['pid'], j['start']))
            cpu = (100 * (tree_cpu(snap1, j['pid']) - tree_cpu(snap0, j['pid'])) / pol['cpu_sample_sec']) if j['pid'] else None
            ccpu = [c['cpu'] for c in ctr if c['cpu'] is not None]
            if ccpu:
                cpu = max(cpu or 0, max(ccpu))
        med = medians[key].get((j['node'], j['job']))
        req = requested(j['run'], j['project'], disc_of.get(flow, 'PD'), flow, block, [re.sub(r'\d+$', '', j['node'])])
        lim_h = next(iter(req.values()))[3] if req else None
        states, hint = [], ''
        if alive is False:
            states.append('ORPHAN')
            hint = f'process gone but RACE says RUNNING: cd {j["run"]} && cbflow run status; then cbflow run retrace --from {j["node"]}'
        if alive is None and j['host'] not in ('', host):
            states.append('REMOTE?')
            hint = hint or f'running on {j["host"]} — check there'
        if log_idle_min is not None and log_idle_min >= pol['log_stall_min']:
            states.append('STALLED')
        if cpu is not None and alive and cpu < pol['cpu_idle_pct']:
            states.append('IDLE')
        if age_s is not None and ((med and age_s > pol['runtime_factor'] * med) or (lim_h and age_s > lim_h * 3600)):
            states.append('OVERRUN')
        if ('STALLED' in states or 'IDLE' in states) and not hint:
            tri = subprocess.run([sys.executable, os.path.join(ROOT, 'global', 'utils', 'commands', 'log_triage.py'),
                                  '--run', j['run'], '--node', j['node'], '--max-lines', '6'], capture_output=True, text=True)
            first = next((l.strip() for l in tri.stdout.splitlines() if l.startswith('> ')), '')
            hint = f'first error: {first[2:][:120]}' if first else f'log idle {log_idle_min:.0f} min, no error yet — look at the node log'
        if 'OVERRUN' in states and not hint:
            hint = f'runtime {age_s / 3600:.1f} h vs median {(med or 0) / 3600:.1f} h / limit {lim_h or "-"} h'
        out.append({'state': '+'.join(states) or 'OK', 'project': j['project'], 'run': os.path.basename(j['run']),
                    'node': j['job'], 'user': owner(j['run']), 'age_h': round(age_s / 3600, 2) if age_s else None,
                    'log_idle_min': round(log_idle_min, 1) if log_idle_min is not None else None,
                    'cpu_pct': round(cpu, 1) if cpu is not None else None, 'hint': hint})
    rank = lambda r: (r['state'] == 'OK', 'ORPHAN' not in r['state'], 'STALLED' not in r['state'])
    return sorted(out, key=rank), pol


def session_rows(a):
    pol = monitor_policy()
    user, access = me()
    see_all = getattr(a, 'all', False)
    if see_all and 'cad_admin' not in access.roles_of(user):
        die('--all sessions is for cad_admin')
    now = datetime.datetime.now(datetime.timezone.utc).timestamp()
    rows = []
    image_repo = 'iic-osic-tools'
    for c in containers():
        kind = c['labels'].get('cbflow.kind')
        if not kind and image_repo not in c['image']:
            continue                                   # not a CBflow container
        if kind == 'batch':
            continue                                   # tool runs belong to the run monitor
        who = c['labels'].get('cbflow.user', '?')
        if not see_all and who not in (user, '?'):
            continue
        t0 = started_epoch(c)
        age_h = (now - t0) / 3600 if t0 else None
        idle = c['cpu'] is not None and c['cpu'] < pol['cpu_idle_pct']
        state = ('UNKNOWN (no labels — started before the monitor, or not by cbflow-oss)' if not kind else
                 'ABANDONED?' if age_h is not None and age_h >= pol['session_idle_hours'] and idle else 'OPEN')
        rows.append({'state': state, 'kind': kind or '?', 'user': who, 'tool': c['labels'].get('cbflow.tool', ''),
                     'run': os.path.basename(c['labels'].get('cbflow.run', '') or ''), 'age_h': round(age_h, 2) if age_h else None,
                     'cpu_pct': c['cpu'], 'mem': c['mem'], 'close': f'docker stop {c["id"]}'})
    # xterm windows of jobs that ended (title "<run>::<node>")
    r = subprocess.run(['ps', '-A', '-o', 'pid=,etime=,user=,command='], capture_output=True, text=True)
    runs_by_name = {os.path.basename(run): run for _, run, _ in all_runs(projects())}
    for ln in r.stdout.splitlines():
        m = re.match(r'\s*(\d+)\s+(\S+)\s+(\S+)\s+(.*\bxterm\b.*)', ln)
        if not m:
            continue
        mt = re.search(r'-T\s+"?([^\s"]+)::([^\s"]+)', m.group(4))
        if not mt or (not see_all and m.group(3) != user):
            continue
        run = runs_by_name.get(mt.group(1))
        st = ''
        if run and run_db(run):
            try:
                con = sqlite3.connect(f'file:{run_db(run)}?mode=ro', uri=True)
                st = (con.execute("SELECT status FROM jobs WHERE stage=? ORDER BY id DESC LIMIT 1", (mt.group(2),)).fetchone() or [''])[0]
            except sqlite3.Error:
                pass
        if st and st != 'RUNNING':
            rows.append({'state': f'LEFT OPEN (job {st})', 'kind': 'xterm', 'user': m.group(3), 'tool': '', 'run': mt.group(1),
                         'age_h': None, 'cpu_pct': None, 'mem': '', 'close': f'kill {m.group(1)}'})
    # LSF interactive / leftover cbflow jobs
    for rec in bjobs('jobid user stat run_time cpu_used job_name', all_users=see_all):
        if not str(rec.get('JOB_NAME', '')).startswith('cbflow_') or rec.get('STAT') != 'RUN':
            continue
        try:
            rt = float(str(rec.get('RUN_TIME', '0')).split()[0]); cu = float(str(rec.get('CPU_USED', '0')).split()[0])
        except ValueError:
            rt = cu = 0
        idle = rt > 0 and 100 * cu / rt < pol['cpu_idle_pct']
        rows.append({'state': 'ABANDONED?' if rt / 3600 >= pol['session_idle_hours'] and idle else 'OPEN', 'kind': 'lsf',
                     'user': rec.get('USER', ''), 'tool': rec.get('JOB_NAME', ''), 'run': '', 'age_h': round(rt / 3600, 2),
                     'cpu_pct': round(100 * cu / rt, 1) if rt else None, 'mem': '', 'close': f'bkill {rec.get("JOBID")}'})
    rows.sort(key=lambda r: (not r['state'].startswith(('ABANDONED', 'LEFT', 'UNKNOWN')), -(r['age_h'] or 0)))
    return rows, pol


def print_monitor(rows, pol, only_findings=False):
    show = [r for r in rows if r['state'] != 'OK'] if only_findings else rows
    if not show:
        if not only_findings:
            print('no RUNNING jobs in scope')
        return
    print(f'running jobs (stall >= {pol["log_stall_min"]:.0f} min log idle, idle < {pol["cpu_idle_pct"]:g}% CPU over '
          f'{pol["cpu_sample_sec"]:.0f} s, overrun > {pol["runtime_factor"]:g}x median):')
    print(f'{"state":16s} {"project":9s} {"run":34s} {"node":24s} {"user":9s} {"age h":>6s} {"log idle":>8s} {"cpu %":>6s}  next step')
    for r in show:
        print(f'{r["state"]:16s} {r["project"]:9s} {r["run"][:34]:34s} {r["node"][:24]:24s} {r["user"][:9]:9s} '
              f'{(r["age_h"] if r["age_h"] is not None else 0):6.2f} {(r["log_idle_min"] if r["log_idle_min"] is not None else 0):8.1f} '
              f'{(r["cpu_pct"] if r["cpu_pct"] is not None else 0):6.1f}  {r["hint"]}')


def print_sessions(rows, pol, only_findings=False):
    show = [r for r in rows if r['state'] != 'OPEN'] if only_findings else rows
    if not show:
        if not only_findings:
            print('no interactive sessions open')
        return
    print(f'interactive sessions (abandoned? = open >= {pol["session_idle_hours"]:g} h and < {pol["cpu_idle_pct"]:g}% CPU):')
    print(f'{"state":20s} {"kind":12s} {"user":9s} {"tool":10s} {"run":30s} {"age h":>6s} {"cpu %":>6s}  close (ask first)')
    for r in show:
        print(f'{r["state"][:20]:20s} {r["kind"]:12s} {r["user"][:9]:9s} {r["tool"][:10]:10s} {r["run"][:30]:30s} '
              f'{(r["age_h"] if r["age_h"] is not None else 0):6.2f} {(r["cpu_pct"] if r["cpu_pct"] is not None else 0):6.1f}  {r["close"]}')


def cmd_monitor(a):
    rows, pol = monitor_rows(a)
    if a.json:
        print(json.dumps(rows, indent=1))
    else:
        print_monitor(rows, pol)
    return 0


def cmd_sessions(a):
    rows, pol = session_rows(a)
    if a.json:
        print(json.dumps(rows, indent=1))
    else:
        print_sessions(rows, pol)
    return 0


def cmd_watch(a):
    mrows, pol = monitor_rows(a)
    srows, _ = session_rows(a)
    bad_m = [r for r in mrows if r['state'] != 'OK']
    bad_s = [r for r in srows if r['state'] != 'OPEN']
    print_monitor(mrows, pol, only_findings=True)
    print_sessions(srows, pol, only_findings=True)
    if not bad_m and not bad_s:
        print(f'ok — {len(mrows)} running job(s), {len(srows)} open session(s), nothing stuck or abandoned')
        return 0
    return 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in ('monitor', 'sessions', 'watch'):
        p = sub.add_parser(name)
        g = p.add_mutually_exclusive_group()
        g.add_argument('--project')
        g.add_argument('--all', action='store_true')
        g.add_argument('--mine', action='store_true', help='only your own runs / sessions (the default)')
        p.add_argument('--json', action='store_true')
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
    return {'jobs': cmd_jobs, 'stats': cmd_stats, 'recommend': cmd_recommend, 'apply': cmd_apply,
            'monitor': cmd_monitor, 'sessions': cmd_sessions, 'watch': cmd_watch}[a.cmd](a)


if __name__ == '__main__':
    sys.exit(main())
