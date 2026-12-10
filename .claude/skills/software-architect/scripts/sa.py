#!/usr/bin/env python3
"""software-architect helper: how to host the CBflow application itself (on-prem or AWS).

    sa.py inventory [--no-du] [--json]
        what the application needs from a host, detected from the repo / this host:
        services (ports, bind, TLS, auth), MCP servers, SMTP, X11 / GUI, compute
        container + LSF tiers, storage sizes (du), DB placement, deps, risks;
        every fact with file:line evidence.
    sa.py measure [--root DIR ...] [--json]
        *.rusage (GNU time -v, written by cbflow-oss) of the project workareas,
        per flow x stage: peak RSS / wall / CPU% (p50 / p90 / max) + LSF request ratio.
    sa.py size --users N --projects P --concurrent-runs R [--gui-users G]
               [--target onprem|aws] [--ha] [--region R] [--lsf yes|no]
               [--storage-growth-gb-per-month X] [--email yes|no] [--commercial-eda yes|no]
               [--no-scan] [--json]
        the deterministic sizing model -> instance plan (role, count, vCPU / RAM /
        disk, AWS type or on-prem class, ports, reasoning per line).
    sa.py report --out FILE.md [size options] [--force]
        markdown architecture doc (topology, roles, ports / security groups, storage,
        DB placement, risks) written to FILE.md.

Source labels on every number: [measured] (rusage / du / docker), [repo:<file:line>],
[input], [model:<key>] (global/config/hosting/v1.0.0/hosting_model.json, owner-
editable). Prices are never included. Read-only except `report` writing --out;
never provisions anything and never runs a cloud CLI.
"""
import argparse
import glob
import json
import math
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('CBFLOW_ROOT') or os.path.realpath(os.path.join(HERE, '..', '..', '..', '..'))
MODEL = os.path.join(ROOT, 'global', 'config', 'hosting', 'v1.0.0', 'hosting_model.json')
REGISTRY = os.path.join(ROOT, 'global', 'config', 'flow', 'v1.0.0', 'flow_registry.tcl')
LSF_CFG = os.path.join(ROOT, 'PD', 'config', 'flow', 'v1.0.0', 'lsf_config.tcl')
OSS_LAUNCH = os.path.join(ROOT, 'global', 'config', 'flow', 'v1.0.0', 'oss_launch_config.tcl')
CBFLOW_OSS = os.path.join(ROOT, 'global', 'bin', 'cbflow-oss')
DISCS = ('PD', 'DFT', 'DV', 'RTL', 'AD', 'AL')
GB = 1024.0 ** 3


# ── small helpers ──────────────────────────────────────────────────────────
def rel(p):
    r = os.path.relpath(p, ROOT)
    return p if r.startswith('..') else r


def load_model(path=None):
    p = path or MODEL
    if not os.path.isfile(p):
        raise SystemExit(f'sizing model missing: {p}')
    return json.load(open(p))


def find_line(path, regex, flags=0):
    """(match, 'file:line') of the first line matching regex, else (None, None)."""
    try:
        with open(path, errors='replace') as f:
            for i, line in enumerate(f, 1):
                m = re.search(regex, line, flags)
                if m:
                    return m, f'{rel(path)}:{i}'
    except OSError:
        pass
    return None, None


def tcl_get(path, key):
    """(value, 'file:line') of the first `set <key> <value>` in a Tcl file."""
    m, ev = find_line(path, r'set\s+' + re.escape(key) + r'\s+(?:"([^"]*)"|\{([^}]*)\}|([^\s}]+))')
    if not m:
        return None, None
    v = next(g for g in m.groups() if g is not None)
    return v, ev


def tcl_int(path, key):
    v, ev = tcl_get(path, key)
    try:
        return int(v), ev
    except (TypeError, ValueError):
        return None, ev


def pct(vals, p):
    """Nearest-rank percentile (deterministic)."""
    if not vals:
        return None
    s = sorted(vals)
    k = max(0, min(len(s) - 1, int(math.ceil(p / 100.0 * len(s))) - 1))
    return s[k]


def du_gb(path, timeout=120):
    """Size of a directory in GB (du -sk), or None."""
    if not path or not os.path.exists(path):
        return None
    try:
        p = subprocess.run(['du', '-sk', path], capture_output=True, text=True, timeout=timeout)
        return round(int(p.stdout.split()[0]) * 1024 / GB, 2)
    except (subprocess.SubprocessError, ValueError, IndexError, OSError):
        return None


def r1(x):
    return None if x is None else round(x, 1)


# ── projects (PD overlays) ─────────────────────────────────────────────────
def projects():
    """Registered projects from PD/config/project/*/v1.0.0/*_pd_config.tcl."""
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, 'PD', 'config', 'project', '*', 'v1.0.0', '*_pd_config.tcl'))):
        name = f.split(os.sep)[-3]
        e = {'project': name, 'overlay': rel(f)}
        for k, key in (('workarea', 'project(workarea_path)'), ('release', 'project(release,path)'),
                       ('race', 'project(race,db_path)'), ('lib_root', 'project(lib_root)'),
                       ('lib_tag_root', 'project(lib_tag_root)')):
            v, ev = tcl_get(f, key)
            if v:
                e[k] = os.path.expanduser(v)
                e[k + '_ev'] = ev
        out.append(e)
    return out


# ── measure ────────────────────────────────────────────────────────────────
def _wall_s(s):
    parts = [float(x) for x in s.strip().split(':')]
    t = 0.0
    for x in parts:
        t = t * 60 + x
    return t


def parse_rusage(path):
    """GNU time -v output -> dict (rss_gb, wall_h, cpu_pct, exit, tool) or None."""
    try:
        with open(path, errors='replace') as f:
            txt = f.read()
    except OSError:
        return None
    m = re.search(r'Maximum resident set size \(kbytes\):\s*(\d+)', txt)
    w = re.search(r'Elapsed \(wall clock\) time \([^)]*\):\s*([\d:.]+)', txt)
    if not m or not w:
        return None
    c = re.search(r'Percent of CPU this job got:\s*(\d+)%', txt)
    x = re.search(r'Exit status:\s*(-?\d+)', txt)
    cmd = re.search(r'Command being timed:\s*"([^"\s]*)', txt)
    return {'rss_gb': int(m.group(1)) * 1024 / GB, 'wall_h': _wall_s(w.group(1)) / 3600.0,
            'cpu_pct': int(c.group(1)) if c else None, 'exit': int(x.group(1)) if x else None,
            'tool': os.path.basename(cmd.group(1)) if cmd else None}


def _lsf_tiers():
    tiers = {}
    for t in ('XS', 'S', 'M', 'L', 'XL', 'ultra'):
        v, ev = tcl_get(LSF_CFG, f'lsf(queue_types,{t},memory)')
        c, _ = tcl_get(LSF_CFG, f'lsf(queue_types,{t},cpu)')
        if v:
            mm = re.match(r'(\d+(?:\.\d+)?)\s*GB', v, re.I)
            tiers[t] = {'memory_gb': float(mm.group(1)) if mm else None, 'cpu': int(c) if c and c.isdigit() else None,
                        'ev': ev}
    return tiers


def measure(roots=None):
    """Aggregate every <workarea>/<block>/<run>/work/<FLOW>/<node>[/<scenario>]/run/*.rusage
    (STA timing nodes keep one run dir per scenario)."""
    ev_roots = []
    if roots is None:
        roots = []
        for p in projects():
            if p.get('workarea') and p['workarea'] not in roots:
                roots.append(p['workarea'])
                ev_roots.append(f"{p['workarea']} ({p['workarea_ev']})")
    else:
        ev_roots = list(roots)
    files = []
    for r in roots:
        if os.path.isdir(r):
            files += glob.glob(os.path.join(r, '*', '*', 'work', '*', '*', 'run', '*.rusage'))
            files += glob.glob(os.path.join(r, '*', '*', 'work', '*', '*', '*', 'run', '*.rusage'))
    files = sorted(set(files))
    groups = {}
    for f in files:
        d = parse_rusage(f)
        if not d:
            continue
        parts = f.split(os.sep)
        w = parts.index('work', len(parts) - 6)
        flow, node = parts[w + 1], parts[w + 2]
        stage = re.sub(r'\d+$', '', node) or node
        g = groups.setdefault((flow, stage), {'rows': [], 'worst': None})
        g['rows'].append(d)
        if g['worst'] is None or d['rss_gb'] > g['worst'][0]:
            g['worst'] = (d['rss_gb'], f, d['wall_h'])
    tiers = _lsf_tiers()
    default_tier, dt_ev = tcl_get(LSF_CFG, 'lsf(default_queue_type)')
    stages, ratios = [], []
    for (flow, stage), g in sorted(groups.items()):
        rs = [x['rss_gb'] for x in g['rows']]
        ws = [x['wall_h'] for x in g['rows']]
        cs = [x['cpu_pct'] for x in g['rows'] if x['cpu_pct'] is not None]
        tier, tev = tcl_get(LSF_CFG, f'lsf(flow_mapping,{flow},{stage})')
        tier_src = tev
        if not tier:
            tier, tier_src = default_tier, dt_ev
        req = (tiers.get(tier) or {}).get('memory_gb')
        mx = max(rs)
        row = {'flow': flow, 'stage': stage, 'n': len(rs),
               'failed': sum(1 for x in g['rows'] if x['exit'] not in (0, None)),
               'tools': sorted({x['tool'] for x in g['rows'] if x['tool']}),
               'rss_gb': [r1(pct(rs, 50)), r1(pct(rs, 90)), round(mx, 2)],
               'wall_h': [round(pct(ws, 50), 2), round(pct(ws, 90), 2), round(max(ws), 2)],
               'cpu_pct': [pct(cs, 50), pct(cs, 90), max(cs) if cs else None],
               'lsf_tier': tier, 'lsf_tier_src': tier_src, 'lsf_req_gb': req,
               'req_over_peak': round(req / mx, 1) if req and mx >= 0.5 else None,
               'worst': rel(g['worst'][1])}
        if row['req_over_peak'] and tev:            # explicit mapping only
            ratios.append(row['req_over_peak'])
        stages.append(row)
    top = sorted(stages, key=lambda s: -s['rss_gb'][2])
    return {'roots': ev_roots, 'files': len(files), 'stages': stages,
            'top_peaks': [f"{s['flow']}/{s['stage']} {s['rss_gb'][2]} GB, {s['wall_h'][2]} h, "
                          f"CPU max {s['cpu_pct'][2]}%" for s in top[:10]],
            'lsf_over_request': {'median_req_over_peak': pct(ratios, 50), 'min_req_over_peak': min(ratios),
                                 'stages_compared': len(ratios),
                                 'note': 'requested tier memory (lsf_config.tcl flow_mapping, stages >= 0.5 GB '
                                         'peak) / measured max RSS'} if ratios else None,
            'tiers': {k: {'memory_gb': v['memory_gb'], 'cpu': v['cpu'], 'src': v['ev']} for k, v in tiers.items()}}


def job_demand(meas, model):
    """Per-run job demand from the measured stage peaks: the top
    parallel_jobs_per_run distinct stage maxima (memory) and their max CPU."""
    k = int(model['compute']['parallel_jobs_per_run'])
    st = sorted((meas or {}).get('stages') or [], key=lambda s: -s['rss_gb'][2])
    if not st:
        fb = model['compute']
        return {'source': 'model', 'jobs': [{'stage': '(no rusage measured)', 'mem_gb': fb['fallback_job_peak_gb'],
                                            'vcpu': fb['fallback_job_vcpu'], 'wall_h': None}] * k}
    jobs = []
    for s in st[:k]:
        cpu = s['cpu_pct'][2] or 100
        jobs.append({'stage': f"{s['flow']}/{s['stage']}", 'mem_gb': s['rss_gb'][2],
                     'vcpu': max(1, int(math.ceil(cpu / 100.0))), 'wall_h': s['wall_h'][2]})
    return {'source': 'measured', 'jobs': jobs}


# ── inventory ──────────────────────────────────────────────────────────────
def _band_overlaps(bands):
    out = []
    names = sorted(bands)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            lo, hi = max(bands[a][0], bands[b][0]), min(bands[a][1], bands[b][1])
            if lo <= hi:
                out.append({'a': a, 'b': b, 'range': [lo, hi]})
    return out


def uid_collision_prob(n, width):
    """P(at least two of n users share uid % width) (birthday bound, uniform uids)."""
    p = 1.0
    for i in range(min(n, width + 1)):
        p *= max(0.0, 1 - i / float(width))
    return round(1 - p, 3)


def port_bands(model=None):
    """Every port band the application uses, from flow_registry.tcl (+ the v2 / v3 offsets)."""
    bands, ev = {}, {}
    w, wev = tcl_int(REGISTRY, 'flow(dashboard,port_width)')
    pw, pwev = tcl_int(REGISTRY, 'flow(dashboard,project_port_width)')
    for d in DISCS:
        b, bev = tcl_int(REGISTRY, f'flow(dashboard,port_base,{d})')
        if b is not None and w:
            bands[f'run_dash_user_{d}'] = [b, b + w - 1]
            ev[f'run_dash_user_{d}'] = [bev, wev]
        b, bev = tcl_int(REGISTRY, f'flow(dashboard,project_port_base,{d})')
        if b is not None and pw:
            bands[f'run_dash_project_{d}'] = [b, b + pw - 1]
            ev[f'run_dash_project_{d}'] = [bev, pwev]
    sb, sbev = tcl_int(REGISTRY, 'flow(smartgrid,port_base)')
    sp, spev = tcl_int(REGISTRY, 'flow(smartgrid,port_span)')
    if sb is not None and sp:
        bands['smartgrid_classic'] = [sb, sb + sp - 1]
        ev['smartgrid_classic'] = [sbev, spev]
        for name, mult, f in (('smartgrid_v2', 1, 'v2'), ('smartgrid_v3', 2, 'v3')):
            src = os.path.join(ROOT, 'global', 'utils', 'project_dashboard', f, 'server.py')
            m, fev = find_line(src, r"deterministic_port\(project\)\s*\+\s*(?:(\d+)\s*\*\s*)?int\(dash_config\.smartgrid\('port_span'\)\)")
            if m:
                mult = int(m.group(1) or 1)
            bands[name] = [sb + mult * sp, sb + (mult + 1) * sp - 1]
            ev[name] = [fev or rel(src), sbev, spev]
    lo, loev = tcl_int(REGISTRY, 'flow(dashboard,run_port_min)')
    hi, hiev = tcl_int(REGISTRY, 'flow(dashboard,run_port_max)')
    if lo and hi:
        bands['run_gui_foreground'] = [lo, hi]
        ev['run_gui_foreground'] = [loev, hiev]
    lo, loev = tcl_int(REGISTRY, 'flow(dashboard,app_port_min)')
    hi, hiev = tcl_int(REGISTRY, 'flow(dashboard,app_port_max)')
    if lo and hi:
        bands['flow_dashboard_app'] = [lo, hi]
        ev['flow_dashboard_app'] = [loev, hiev]
    cohost = {}
    if model:
        P = model['ports']
        cohost = {'cohost_flexlm': list(P['flexlm']), 'cohost_dcv': [P['dcv'], P['dcv']],
                  'cohost_linux_ephemeral': list(P['linux_ephemeral'])}
    return bands, ev, cohost


def inventory(do_du=True, model=None):
    model = model or load_model()
    facts, risks = [], []

    def fact(fid, text, *evs):
        facts.append({'id': fid, 'fact': text, 'evidence': [e for e in evs if e]})

    def risk(rid, sev, text, *evs):
        risks.append({'id': rid, 'sev': sev, 'risk': text, 'evidence': [e for e in evs if e]})

    # ── services ──
    services = []
    daemons = [('run dashboard daemon', 'global/utils/dashboard/daemon.py'),
               ('run dashboard (per run)', 'global/utils/dashboard/race_dashboard.py'),
               ('flow dashboard app', 'global/utils/dashboard/app.py'),
               ('SmartGrid classic', 'global/utils/project_dashboard/daemon.py'),
               ('SmartGrid v2', 'global/utils/project_dashboard/v2/server.py'),
               ('SmartGrid v3', 'global/utils/project_dashboard/v3/server.py')]
    bands, bev, cohost = port_bands(model)
    for name, f in daemons:
        p = os.path.join(ROOT, f)
        m, ev = find_line(p, r'http\.server\.(?:Threading)?HTTPServer|socketserver\.ThreadingMixIn')
        a, aev = find_line(p, r'import auth\b|Sign-in required|login_required|check_password')
        t, tev = find_line(p, r'tls[_-]cert|ssl\.', re.I)
        b, bev2 = find_line(p, r"(?:bind(?:_addr)?\s*(?::\s*str\s*)?=\s*|--bind', default=)'([\d.]+)'")
        services.append({'service': name, 'impl': 'stdlib http.server' if m else 'unknown', 'impl_ev': ev,
                         'auth': bool(a), 'auth_ev': aev, 'tls': bool(t), 'tls_ev': tev,
                         'bind_default': b.group(1) if b else None, 'bind_ev': bev2})
    sgb, sgbev = tcl_get(REGISTRY, 'flow(smartgrid,bind_addr)')
    fact('SVC-HTTP', 'every web service is a Python stdlib http.server daemon started per user (x project x '
         'discipline); no WSGI server, no reverse proxy in the repo', *[s['impl_ev'] for s in services])
    fact('SVC-BIND', f'SmartGrid bind default {sgb}; v3 refuses a non-loopback bind without TLS unless --insecure-lan',
         sgbev, find_line(os.path.join(ROOT, 'global/utils/project_dashboard/v3/server.py'), r'def check_bind')[1])
    noauth = [s['service'] for s in services if not s['auth']]
    if noauth:
        risk('SEC-NOAUTH', 'high', f'no authentication found in: {", ".join(noauth)} — a per-user daemon acts with '
             'its owner\'s rights for anyone who reaches its port (other local users can reach loopback on a shared '
             'host); only SmartGrid v3 signs users in', *[s['impl_ev'] for s in services if not s['auth']])
    fact('SVC-BANDS', 'port bands: ' + '; '.join(f'{k} {v[0]}-{v[1]}' for k, v in sorted(bands.items())),
         *sorted({e for v in bev.values() for e in v if e}))
    for o in _band_overlaps(bands):
        risk('PORT-OVERLAP', 'medium', f"port bands overlap on one host: {o['a']} and {o['b']} share "
             f"{o['range'][0]}-{o['range'][1]}", *(bev.get(o['a'], []) + bev.get(o['b'], [])))
    for k, v in sorted(cohost.items()):
        for b, r in sorted(bands.items()):
            lo, hi = max(v[0], r[0]), min(v[1], r[1])
            if lo <= hi:
                risk('PORT-COHOST', 'medium', f'{k.replace("cohost_", "")} ({v[0]}-{v[1]}) overlaps {b} on a shared '
                     f'host ({lo}-{hi}) — keep them on different hosts or move the band', *bev.get(b, []),
                     f'{rel(MODEL)}:ports')
    w, wev = tcl_int(REGISTRY, 'flow(dashboard,port_width)')
    if w:
        risk('PORT-UID', 'medium', f'run-dashboard user daemons use port_base + uid % {w}: two users whose uids differ '
             f'by a multiple of {w} collide on a shared host (10 users: {uid_collision_prob(10, w):.0%}, 25 users: '
             f'{uid_collision_prob(25, w):.0%} chance of a collision with uniform uids)', wev)

    # ── MCP ──
    mj = os.path.join(ROOT, '.mcp.json')
    mcp = {}
    try:
        mcp = json.load(open(mj)).get('mcpServers', {})
    except (OSError, ValueError):
        pass
    stdio = [k for k, v in mcp.items() if 'command' in v and 'url' not in v]
    fact('MCP', f'{len(mcp)} MCP servers in .mcp.json, {len(stdio)} stdio (subprocesses of each Claude Code '
         'session, no ports): count them per interactive user on the remote-desktop hosts', rel(mj))

    # ── SMTP ──
    smtp_users = []
    for d in ('global', 'PD', 'DFT', 'DV', 'RTL', 'AD', 'AL'):
        for f in sorted(glob.glob(os.path.join(ROOT, d, '**', '*.py'), recursive=True)):
            if '__pycache__' in f or os.sep + 'tests' + os.sep in f:
                continue
            m, ev = find_line(f, r'^\s*import smtplib|^\s*from smtplib')
            if m:
                smtp_users.append(ev)
    em = os.path.join(ROOT, 'PD', 'utils', 'commands', 'email_cmd.py')
    envs = []
    for var in ('CBFLOW_SMTP_SERVER', 'CBFLOW_SMTP_PORT', 'CBFLOW_SMTP_TLS', 'CBFLOW_SMTP_AUTH'):
        m, ev = find_line(em, re.escape(var))
        if m:
            envs.append(ev)
    v3mail = [f for f in glob.glob(os.path.join(ROOT, 'global', 'utils', 'project_dashboard', 'v3', '*.py'))
              if find_line(f, r'smtplib')[0]]
    fact('SMTP', f'SMTP is used only by {", ".join(smtp_users) or "nothing"} (cbflow run email, env CBFLOW_SMTP_*); '
         f'SmartGrid v3 {"sends mail" if v3mail else "sends no mail (invites are one-time links)"} '
         '→ a mail relay is optional', *(smtp_users + envs))

    # ── GUI / X11 ──
    ux, uxev = tcl_get(REGISTRY, 'flow(use_xterm)')
    lu = os.path.join(ROOT, 'global', 'utils', 'utilities', 'v1.0.0', 'launch_utils.tcl')
    _, dev = find_line(lu, r'DISPLAY')
    vnc = []
    for d in ('global/bin', 'global/utils', 'PD/bin', 'PD/utils'):
        for f in glob.glob(os.path.join(ROOT, d, '**', '*'), recursive=True):
            if os.path.isfile(f) and not f.endswith(('.pyc', '.json', '.md')) and '__pycache__' not in f:
                m, ev = find_line(f, r'vncserver|TurboVNC|x11vnc|\bdcv\b|nice-dcv', re.I)
                if m:
                    vnc.append(ev)
    _, gev = find_line(CBFLOW_OSS, r'xhost')
    fact('GUI', f'flow(use_xterm) defaults to {ux}: every tool run opens an xterm and needs $DISPLAY; tool GUIs '
         f'(cbflow-oss gui) run in docker on the X display; remote-desktop support in the repo: '
         f'{", ".join(vnc) if vnc else "none"} → remote-desktop hosts (VNC / TurboVNC / NICE DCV) for GUI users',
         uxev, dev, gev)

    # ── compute ──
    img, iev = find_line(CBFLOW_OSS, r'DEFAULT_IMAGE="([^"]+)"')
    image = img.group(1) if img else None
    size_gb, size_src = None, None
    if image and shutil.which('docker'):
        try:
            p = subprocess.run(['docker', 'image', 'inspect', '--format', '{{.Size}}', image],
                               capture_output=True, text=True, timeout=15)
            if p.returncode == 0 and p.stdout.strip().isdigit():
                size_gb, size_src = round(int(p.stdout.strip()) / 1e9, 1), 'measured (docker image inspect)'
        except (subprocess.SubprocessError, OSError):
            pass
    if size_gb is None:
        size_gb, size_src = model['container']['image_size_gb'], 'model:container.image_size_gb'
    _, uev = find_line(CBFLOW_OSS, r'-u "\$\(id -u\):\$\(id -g\)"')
    _, mev = find_line(CBFLOW_OSS, r'-v "\$m:\$m"')
    memlim, _ = find_line(CBFLOW_OSS, r'--memory|--cpus|-m [0-9]')
    fact('CONTAINER', f'tools run in docker image {image.split("@")[0] if image else "?"} ({size_gb} GB, {size_src}); '
         'docker on every exec node, run as the caller\'s uid:gid, every mount at the SAME absolute path',
         iev, uev, mev)
    if not memlim:
        risk('CONT-NOLIMIT', 'medium', 'cbflow-oss passes no --memory / --cpus to docker: one job can take the whole '
             'node (OOM-kills its neighbours) — size nodes from measured peaks and cap with LSF or cgroups', iev)
    risk('CONT-DOCKER', 'high', 'every user who runs tools is in the docker group (≈ root on that host): keep exec '
         'nodes single-purpose, or use rootless docker / podman (CBFLOW_OSS_ENGINE)',
         find_line(CBFLOW_OSS, r'CBFLOW_OSS_ENGINE')[1])
    risk('UID-SAME', 'high', 'docker -u $(id -u):$(id -g) and same-path mounts need the SAME uid / gid and the SAME '
         'absolute paths on every host (central LDAP / SSSD / IAM-mapped POSIX ids)', uev, mev)
    tiers = _lsf_tiers()
    ul, ulev = tcl_get(REGISTRY, 'flow(use_lsf)')
    fact('LSF', f'flow(use_lsf) defaults to {ul}; LSF tiers ' +
         ', '.join(f'{k} {v["memory_gb"]:g} GB / {v["cpu"]} cpu' for k, v in tiers.items() if v['memory_gb']),
         ulev, *[v['ev'] for v in tiers.values()])
    mpj, mpev = tcl_get(REGISTRY, 'flow(max_parallel_jobs)')
    fact('PARALLEL', f'flow(max_parallel_jobs) = {mpj} (0 = unlimited local parallel jobs per run)', mpev)

    # ── storage ──
    projs = projects()
    tools_dir, tdev = tcl_get(OSS_LAUNCH, 'lsf(oss,tools_dir)')
    if tools_dir:
        tools_dir = tools_dir.replace('$::env(HOME)', os.path.expanduser('~'))
    pm, pdev = find_line(CBFLOW_OSS, r'PDK_ROOT_HOST="\$\{CBFLOW_OSS_PDK_ROOT:-([^}]+)\}"')
    pdk_root = pm.group(1).replace('$HOME', os.path.expanduser('~')) if pm else None
    storage, seen = [], {}
    per_wa = {}
    for p in projs:
        for k in ('workarea', 'release', 'race', 'lib_tag_root'):
            v = p.get(k)
            if not v:
                continue
            if v not in seen:
                seen[v] = {'path': v, 'kind': k, 'projects': [], 'evidence': p[k + '_ev'],
                           'exists': os.path.isdir(v), 'gb': du_gb(v) if do_du else None}
                storage.append(seen[v])
            seen[v]['projects'].append(p['project'])
        if p.get('workarea'):
            per_wa.setdefault(p['workarea'], []).append(p)
    for k, v, ev in (('pdks', pdk_root, pdev), ('tools', tools_dir, tdev)):
        if v and v not in seen:
            seen[v] = {'path': v, 'kind': k, 'projects': ['*'], 'evidence': ev, 'exists': os.path.isdir(v),
                       'gb': du_gb(v) if do_du else None}
            storage.append(seen[v])
    code = [os.path.join(ROOT, d) for d in ('global', 'PD', 'DFT', 'DV', 'RTL', 'AD', 'AL', 'bin', '.claude',
                                            'ip_pool') if os.path.isdir(os.path.join(ROOT, d))]
    code_gb = round(sum(du_gb(d) or 0 for d in code), 2) if do_du else None
    storage.append({'path': ROOT, 'kind': 'cbflow_code', 'projects': ['*'], 'evidence': 'CBFLOW_ROOT',
                    'exists': True, 'gb': code_gb, 'note': 'install tree without workarea / releases'})
    # per-project measured size: dedicated workareas only (workarea + release, race excluded)
    proj_sizes = []
    for wa, ps in sorted(per_wa.items()):
        if len(ps) != 1 or not do_du:
            continue
        p = ps[0]
        tot = sum((seen.get(p.get(k)) or {}).get('gb') or 0 for k in ('workarea', 'release'))
        if tot:
            proj_sizes.append({'project': p['project'], 'gb': round(tot, 1),
                               'workarea_gb': (seen.get(p.get('workarea')) or {}).get('gb'),
                               'evidence': p['workarea_ev']})
    abs_home = [p['overlay'] for p in projs if any(str(p.get(k, '')).startswith(('/Users/', '/home/'))
                                                     for k in ('workarea', 'release', 'race', 'lib_root'))]
    if abs_home:
        risk('PATH-ABS', 'high', f'{len(abs_home)} project overlays hardcode absolute paths under a personal home '
             '(/Users/… or /home/…): the shared file system must present them at the same path on every host, or '
             'the overlays need site paths before hosting', *abs_home[:6])

    # ── DB placement ──
    dbpy = os.path.join(ROOT, 'global', 'utils', 'core', 'db.py')
    _, walev = find_line(dbpy, r'journal_mode=WAL')
    _, nfsev = find_line(dbpy, r'NFS')
    idb, idbev = tcl_get(REGISTRY, 'flow(identity,db)')
    _, modev = find_line(os.path.join(ROOT, 'global', 'utils', 'core', 'identity_db.py'), r'0o600')
    fact('DB', 'all state is SQLite (WAL): RACE DB per run + process DB per project under project(race,db_path); '
         f'identity DB {idb} (0700 / 0600, CBFLOW_IDENTITY_DB overrides)', walev, idbev, modev)
    risk('DB-NFS', 'high', 'SQLite WAL silently falls back / corrupts on NFS / Lustre / SMB: every project(race,db_path) '
         'and the identity DB must sit on LOCAL disk of ONE host, and the RACE engines + dashboards that write / read '
         'them must run on that host (pin each project to one service host)', nfsev, walev,
         *[p['race_ev'] for p in projs if p.get('race_ev')][:3])
    risk('DB-IDENTITY', 'high', f'the identity DB defaults to one user\'s home ({idb}, mode 0600): multi-user hosting '
         'needs it at a service location (CBFLOW_IDENTITY_DB on the service host\'s local disk, owned by a service '
         'account) and never on an NFS home', idbev, modev)

    # ── deps ──
    deps = {}
    for b in ('python3', 'tclsh', 'docker', 'podman', 'xterm', 'bsub', 'du', 'git'):
        deps[b] = shutil.which(b) or None
    fact('DEPS', 'host needs: python3 (stdlib only), tclsh, docker (or podman), xterm + X11 for use_xterm, git; '
         'bsub when flow(use_lsf) true. On this host: ' + ', '.join(f'{k} {"yes" if v else "NO"}'
                                                                   for k, v in deps.items()), uxev, ulev)
    return {'model': rel(MODEL), 'services': services, 'port_bands': bands, 'port_band_evidence': bev,
            'mcp_servers': len(mcp), 'mcp_stdio': len(stdio), 'smtp_users': smtp_users, 'smtp_env': envs,
            'use_xterm_default': ux, 'remote_desktop_in_repo': vnc, 'container_image': image,
            'container_image_gb': size_gb, 'container_image_src': size_src,
            'lsf_tiers': {k: {'memory_gb': v['memory_gb'], 'cpu': v['cpu'], 'src': v['ev']} for k, v in tiers.items()},
            'storage': storage, 'project_sizes': proj_sizes, 'projects': [p['project'] for p in projs],
            'deps': deps, 'facts': facts, 'risks': risks}


def mcp_count():
    try:
        return len(json.load(open(os.path.join(ROOT, '.mcp.json'))).get('mcpServers', {}))
    except (OSError, ValueError):
        return 0


# ── sizing ─────────────────────────────────────────────────────────────────
def pick(catalog, families, vcpu, ram, max_vcpu=None):
    """Smallest catalog entry (vcpu, ram, family order) with >= vcpu and >= ram."""
    fam = {f: i for i, f in enumerate(families)} if families else None
    c = [x for x in catalog if (fam is None or x.get('family') in fam) and x['vcpu'] >= vcpu and x['ram_gb'] >= ram
         and (max_vcpu is None or x['vcpu'] <= max_vcpu)]
    if not c:
        return None
    return min(c, key=lambda x: (x['vcpu'], x['ram_gb'], fam[x['family']] if fam else 0, x['type']))


def pick_compute(catalog, families, total_mem, total_vcpu, min_node_mem, min_node_vcpu, model, single=False):
    """Node type + count minimizing total vCPU, then node count, then RAM, then name
    (single=True: only one node may carry everything)."""
    fam = {f: i for i, f in enumerate(families)} if families else None
    usable = model['margins']['host_ram_usable']
    osr = model['os_reserve_gb']
    best = None
    for x in catalog:
        if fam is not None and x.get('family') not in fam:
            continue
        if x['vcpu'] < max(min_node_vcpu, model['compute']['min_node_vcpu']) or x['vcpu'] > model['compute']['max_node_vcpu']:
            continue
        um = x['ram_gb'] * usable - osr
        if um < min_node_mem:
            continue
        n = max(1, int(math.ceil(total_mem / um)), int(math.ceil(total_vcpu / float(x['vcpu']))))
        if single and n > 1:
            continue
        key = (n * x['vcpu'], n, x['ram_gb'], fam[x['family']] if fam else 0, x['type'])
        if best is None or key < best[0]:
            best = (key, x, n, round(um, 1))
    return (best[1], best[2], best[3]) if best else (None, 0, 0)


def _cat(model, target):
    return model['aws_catalog'] if target == 'aws' else model['onprem_classes']


def _fams(model, role, target):
    return model[role].get('aws_families') if target == 'aws' else None


def size_plan(inp, model, meas=None, inv=None):
    """Pure, deterministic sizing: inputs + model + measurements -> plan dict."""
    M, mg, P = model, model['margins'], model['ports']
    U, PR, R = int(inp['users']), int(inp['projects']), int(inp['concurrent_runs'])
    target = inp.get('target') or 'onprem'
    G = inp.get('gui_users')
    ha = bool(inp.get('ha'))
    lsf = (inp.get('lsf') or 'no') == 'yes'
    growth = inp.get('storage_growth_gb_per_month')
    email = inp.get('email') or 'unknown'
    ceda = (inp.get('commercial_eda') or 'no') == 'yes'
    cat = _cat(M, target)
    assumed = []
    if G is None:
        G = U
        assumed.append({'input': 'gui_users', 'value': U, 'why': 'flow(use_xterm) defaults to true (every run opens '
                        'xterms) → assumed every user needs a desktop', 'ask': 'How many users need GUI / xterm '
                        'sessions at the same time?'})
    for k, v, q in (('target', 'onprem' if not inp.get('target') else None, 'On-prem servers or AWS?'),
                    ('lsf', 'no' if not inp.get('lsf') else None, 'Will you run IBM LSF (bsub) for the compute '
                     'nodes? (repo default flow(use_lsf) false)'),
                    ('storage_growth_gb_per_month', 0 if growth is None else None,
                     'Expected storage growth (GB / month) across projects?'),
                    ('email', 'unknown' if email == 'unknown' else None, 'Will you use `cbflow run email` '
                     '(needs an SMTP relay)?')):
        if v is not None:
            assumed.append({'input': k, 'value': v, 'ask': q})
    growth = float(growth or 0)
    plan, notes, risks = [], [], []

    def row(role, count, vcpu, ram, disk, inst, ports, why, optional=False):
        plan.append({'role': role, 'count': count, 'vcpu': vcpu, 'ram_gb': ram, 'disk_gb': disk,
                     'instance': inst, 'ports': ports, 'why': why, 'optional': optional})

    # compute demand
    jd = job_demand(meas, M)
    src = jd['source']
    jmem = [round(j['mem_gb'] * mg['job_mem'], 1) for j in jd['jobs']]
    jcpu = [int(math.ceil(j['vcpu'] * mg['job_cpu'])) for j in jd['jobs']]
    run_mem, run_cpu = round(sum(jmem), 1), sum(jcpu)
    tot_mem, tot_cpu = round(run_mem * R, 1), run_cpu * R
    lab = '[measured]' if src == 'measured' else '[model:compute.fallback_job_peak_gb]'
    jobs_txt = ' + '.join(f"{j['stage']} {j['mem_gb']:g} GB" for j in jd['jobs'])

    # service host
    S = M['service']
    dash = int(math.ceil(U * min(PR, S['projects_per_user']) * S['disciplines_per_user']))
    svc_mb = PR * S['smartgrid_mem_mb'] + dash * S['dashboard_daemon_mem_mb'] + R * S['engine_mem_mb_per_run'] + \
        S['proxy_mem_mb']
    svc_ram = max(S['min_ram_gb'], int(math.ceil(M['os_reserve_gb'] + svc_mb / 1024.0 / mg['host_ram_usable'])))
    svc_cpu = max(S['min_vcpu'], int(math.ceil(dash * S['dashboard_daemon_vcpu'] + R * S['engine_vcpu_per_run'])))
    race_gb = None
    if inv:
        race_gb = max([s['gb'] or 0 for s in inv.get('storage', []) if s['kind'] == 'race'] or [0])
    svc_disk = int(S['root_disk_gb'] + PR * S['db_disk_gb_per_project'])

    # remote desktop
    RD = M['remote_desktop']
    rd_type = pick(cat, _fams(M, 'remote_desktop', target), RD['host_vcpu'], RD['host_ram_gb'])
    rd_per = 0
    if rd_type:
        rd_per = max(1, min(int((rd_type['ram_gb'] * mg['host_ram_usable'] - M['os_reserve_gb']) // RD['session_mem_gb']),
                            int(rd_type['vcpu'] // RD['session_vcpu'])))
    rd_n = int(math.ceil(G / float(rd_per))) if G and rd_per else 0

    # storage
    proj_gb, proj_src = None, None
    if inv and inv.get('project_sizes'):
        b = max(inv['project_sizes'], key=lambda x: x['gb'])
        proj_gb, proj_src = b['gb'], f"[measured: {b['project']} workarea + releases, du]"
    if proj_gb is None:
        proj_gb, proj_src = M['storage']['fallback_project_gb'], '[model:storage.fallback_project_gb]'
    shared_gb, shared_parts = 0.0, []
    if inv:
        for s in inv.get('storage', []):
            if s['kind'] in ('pdks', 'tools', 'lib_tag_root', 'cbflow_code') and s.get('gb'):
                shared_gb += s['gb']
                shared_parts.append(f"{s['kind']} {s['gb']:g}")
    shared_gb = round(shared_gb, 1)
    hz = M['storage']['horizon_months']
    store_gb = int(math.ceil((PR * proj_gb + shared_gb) * mg['storage_headroom'] + growth * hz))
    image_gb = (inv or {}).get('container_image_gb') or M['container']['image_size_gb']
    image_src = '[measured]' if inv and str(inv.get('container_image_src', '')).startswith('measured') else \
        '[model:container.image_size_gb]'

    # single box?
    SB = M['single_box']
    rd_mem = G * RD['session_mem_gb']
    sb_mem = int(math.ceil((tot_mem + rd_mem + svc_mb / 1024.0) / mg['host_ram_usable'] + M['os_reserve_gb']))
    sb_cpu = int(math.ceil(tot_cpu + G * RD['session_vcpu'] + svc_cpu))
    reasons = []
    if U > SB['max_users']:
        reasons.append(f'users {U} > {SB["max_users"]} [model:single_box.max_users]')
    if R > SB['max_concurrent_runs']:
        reasons.append(f'concurrent runs {R} > {SB["max_concurrent_runs"]} [model:single_box.max_concurrent_runs]')
    if G > SB['max_gui_users']:
        reasons.append(f'GUI users {G} > {SB["max_gui_users"]} [model:single_box.max_gui_users]')
    if ha:
        reasons.append('--ha needs more than one host')
    if sb_cpu > SB['max_vcpu'] or sb_mem > SB['max_ram_gb']:
        reasons.append(f'needs {sb_cpu} vCPU / {sb_mem} GB > single-box limit {SB["max_vcpu"]} / {SB["max_ram_gb"]} '
                       '[model:single_box]')
    sb_type = pick(cat, SB.get('aws_families') if target == 'aws' else None, sb_cpu, sb_mem)
    if sb_type is None:
        reasons.append('no catalog entry is large enough')
    single = {'feasible': not reasons, 'why_not': reasons, 'vcpu': sb_cpu, 'ram_gb': sb_mem,
              'disk_gb': int(svc_disk + image_gb + store_gb),
              'instance': sb_type['type'] if sb_type else None,
              'note': 'one host: service + SQLite + engines + docker jobs + remote desktop + local disk exported over '
                      'NFS only if a second host is ever added'}

    if single['feasible']:
        row('single box (all roles)', 1, sb_cpu, sb_mem, single['disk_gb'], sb_type['type'],
            [P['https'], P['ssh'], P['dcv'] if target == 'aws' else f"{P['vnc_base']}+ (VNC over SSH)"],
            [f'{R} runs x {run_mem:g} GB ({jobs_txt}, x{mg["job_mem"]} [model:margins.job_mem]) {lab} = '
             f'{tot_mem:g} GB jobs',
             f'{G} desktop sessions x {RD["session_mem_gb"]} GB [model:remote_desktop.session_mem_gb]',
             f'service daemons {svc_mb} MB (SmartGrid v3 x {PR}, {dash} run-dashboard daemons, {R} engines)',
             f'/ {mg["host_ram_usable"]} usable + {M["os_reserve_gb"]} GB OS [model] → {sb_mem} GB, {sb_cpu} vCPU',
             f'disk: {svc_disk} GB OS+DB + image {image_gb:g} GB {image_src} + data {store_gb} GB'])
    else:
        # 1. service (web/app + run control + SQLite) — and, without LSF, the docker jobs too
        svc_why = [f'TLS reverse proxy (nginx / caddy) :443 → SmartGrid v3 x {PR} projects ({S["smartgrid_mem_mb"]} MB '
                   '[model:service.smartgrid_mem_mb]) with auth + TLS',
                   f'{dash} run-dashboard daemons = {U} users x min({PR}, {S["projects_per_user"]}) projects x '
                   f'{S["disciplines_per_user"]} disciplines [input x model:service] x '
                   f'{S["dashboard_daemon_mem_mb"]} MB',
                   f'{R} RACE engines x {S["engine_mem_mb_per_run"]} MB [model:service.engine_mem_mb_per_run] — users '
                   'launch `cbflow run` here (ssh from their desktop), so the RACE / process DBs stay local',
                   f'service part: {svc_mb} MB / {mg["host_ram_usable"]} + {M["os_reserve_gb"]} GB OS = {svc_ram} GB, '
                   f'{svc_cpu} vCPU',
                   f'disk {S["root_disk_gb"]} GB + {PR} x {S["db_disk_gb_per_project"]} GB SQLite on LOCAL disk '
                   f'[model:service]' + (f' (measured race areas today: max {race_gb:g} GB)' if race_gb else '')]
        job_why = [f'per run: {jobs_txt} {lab} (top {len(jmem)} stage peaks, '
                   f'[model:compute.parallel_jobs_per_run]={M["compute"]["parallel_jobs_per_run"]}) x {mg["job_mem"]} '
                   f'[model:margins.job_mem] = {run_mem:g} GB, {run_cpu} vCPU (CPU = '
                   + ('measured max CPU%' if src == 'measured' else '[model:compute.fallback_job_vcpu]') +
                   f' x {mg["job_cpu"]} [model:margins.job_cpu])',
                   f'{R} concurrent runs [input] → {tot_mem:g} GB, {tot_cpu} vCPU']
        min_node_mem = run_mem                       # a node holds at least one whole run
        scratch = M['container']['docker_scratch_gb_per_job']
        combined = None
        if not lsf:
            # no LSF: nothing in the repo dispatches a job to another host — the engine (and its DBs) and the
            # docker jobs must share a host, so try ONE run host carrying service + jobs
            cm = tot_mem + svc_mb / 1024.0
            ct1, cn1, cum1 = pick_compute(cat, _fams(M, 'compute', target), cm, tot_cpu + svc_cpu, min_node_mem,
                                          max(jcpu or [1]), M, single=True)
            if ct1 and cn1 == 1:
                combined = (ct1, cum1, round(cm, 1))
        ct = cum = None
        cn = 0
        if not combined:
            ct, cn, cum = pick_compute(cat, _fams(M, 'compute', target), tot_mem, tot_cpu, min_node_mem,
                                       run_cpu, M)
        if lsf and cn < M['lsf']['dedicated_master_min_nodes']:
            svc_cpu += M['lsf']['master_vcpu']
            svc_ram += M['lsf']['master_ram_gb']
            svc_why.append(f'+ LSF master {M["lsf"]["master_vcpu"]} vCPU / {M["lsf"]["master_ram_gb"]} GB '
                           f'[model:lsf.master_*] ({cn} exec nodes < {M["lsf"]["dedicated_master_min_nodes"]} '
                           '[model:lsf.dedicated_master_min_nodes]) → ' f'{svc_ram} GB, {svc_cpu} vCPU')
        if combined:
            ct1, cum1, cm = combined
            row('run host (web/app + run control + SQLite + docker jobs)', 1 + (1 if ha else 0), ct1['vcpu'],
                ct1['ram_gb'], int(svc_disk + image_gb + scratch * len(jmem) * R), ct1['type'],
                [P['https'], P['ssh']],
                svc_why + job_why +
                [f'no LSF [{"input" if inp.get("lsf") else "assumed"}]: the engine runs its docker jobs on the host '
                 'where `cbflow run` is launched, and the RACE / process DBs must be local to it → service + compute on '
                 f'ONE host: {cm:g} GB + {svc_cpu + tot_cpu} vCPU → {ct1["type"]} ({cum1:g} GB usable)',
                 f'disk: {svc_disk} GB OS+DB + image {image_gb:g} GB {image_src} + docker scratch {scratch} GB/job '
                 '[model:container.docker_scratch_gb_per_job]'] +
                ([f'--ha: +1 {S["ha_mode"]}'] if ha else []))
        else:
            st = pick(cat, _fams(M, 'service', target), svc_cpu, svc_ram)
            row('service host (web/app + run control + SQLite DBs)', 1 + (1 if ha else 0), svc_cpu, svc_ram, svc_disk,
                st['type'] if st else None, [P['https'], P['ssh']],
                svc_why + ([f'--ha: +1 {S["ha_mode"]}'] if ha else []))
        row('database', 0, None, None, None, 'on the ' + ('run' if combined else 'service') + ' host',
            None, ['no separate DB server: RACE / process / identity DBs are SQLite (WAL) and must be on that '
                   'host\'s local disk (EBS gp3 / local NVMe RAID), never on NFS / EFS',
                   'RDS / PostgreSQL is not supported by the code (global/utils/core/db.py)'])
        # 2. remote desktop
        if G:
            n = rd_n + (1 if ha else 0)
            row('remote desktop (VNC / DCV)', n, rd_type['vcpu'], rd_type['ram_gb'],
                int(RD['root_disk_gb'] + image_gb), rd_type['type'],
                [P['dcv'] if target == 'aws' else f"{P['vnc_base']}-{P['vnc_base'] + rd_per - 1} via SSH tunnel",
                 P['ssh']],
                [f'{G} GUI users{" [assumed]" if any(a["input"] == "gui_users" for a in assumed) else " [input]"} / '
                 f'{rd_per} sessions per host = {rd_n} host(s)',
                 f'{rd_per}/host = min(({rd_type["ram_gb"]} GB x {mg["host_ram_usable"]} - {M["os_reserve_gb"]}) / '
                 f'{RD["session_mem_gb"]} GB, {rd_type["vcpu"]} / {RD["session_vcpu"]} vCPU) '
                 '[model:remote_desktop.session_*]',
                 f'xterms (flow(use_xterm) true) + tool GUIs in docker (image {image_gb:g} GB {image_src}) + the '
                 f'Claude Code session with its {mcp_count()} stdio MCP servers (.mcp.json)',
                 RD['aws_product'] if target == 'aws' else RD['onprem_product']] +
                ([f'--ha: +1 host (n+1)'] if ha else []))
        # 3. compute (separate exec nodes)
        if not combined:
            if ct:
                row('compute / exec nodes' + (' (LSF)' if lsf else ' (docker, no LSF)'), cn + (1 if ha else 0),
                    ct['vcpu'], ct['ram_gb'],
                    int(M['compute']['root_disk_gb'] + image_gb + scratch * max(1, int(math.ceil(len(jmem) * R /
                                                                                                 float(cn))))),
                    ct['type'],
                    [P['ssh']] + ([P['lsf']['res'], P['lsf']['sbd'], P['lsf']['lim']] if lsf else []),
                    job_why +
                    [f'{ct["type"]}: {cum:g} GB usable ({ct["ram_gb"]} x {mg["host_ram_usable"]} - '
                     f'{M["os_reserve_gb"]}) → {cn} node(s) (fewest total vCPU that fits memory + CPU; a node holds at '
                     'least one whole run)',
                     f'disk: OS {M["compute"]["root_disk_gb"]} + image {image_gb:g} GB {image_src} + docker scratch '
                     f'{scratch} GB/job [model:container]'] +
                    ([f'--ha: +1 node (n+1)'] if ha else []))
                if not lsf:
                    risks.append({'id': 'NO-DISPATCH', 'sev': 'high',
                                  'risk': f'{cn} exec nodes without LSF: nothing in the repo sends a job to another '
                                          'host (cbflow-oss runs docker locally) — use LSF, or pin each project (its '
                                          'engines, race DB and run dashboards) to one exec node'})
            else:
                risks.append({'id': 'SIZE-NOFIT', 'sev': 'high', 'risk': f'no catalog node holds one job of '
                              f'{min_node_mem:g} GB'})
        if lsf:
            if cn >= M['lsf']['dedicated_master_min_nodes']:
                lt = pick(cat, _fams(M, 'service', target), M['lsf']['master_vcpu'], M['lsf']['master_ram_gb'])
                row('LSF master', 1 + (1 if ha else 0), lt['vcpu'], lt['ram_gb'], 50, lt['type'],
                    [P['lsf']['mbd'], P['lsf']['lim'], P['ssh']],
                    [f'{cn} exec nodes >= {M["lsf"]["dedicated_master_min_nodes"]} [model:lsf] → dedicated master',
                     M['lsf']['licence_note']])
            else:
                notes.append(f'LSF master co-located on the service host ({cn} exec nodes < '
                             f'{M["lsf"]["dedicated_master_min_nodes"]} [model:lsf.dedicated_master_min_nodes]); '
                             + M['lsf']['licence_note'])
        # 4. file server
        row('shared file storage (NFS)', 1, None, None, store_gb,
            M['storage']['aws_options'] if target == 'aws' else M['storage']['onprem_options'],
            P['nfs'],
            [f'{PR} projects [input] x {proj_gb:g} GB {proj_src} + shared {shared_gb:g} GB [measured du: '
             f'{", ".join(shared_parts) or "none"}]',
             f'x {mg["storage_headroom"]} [model:margins.storage_headroom] + {growth:g} GB/month '
             f'{"[input]" if inp.get("storage_growth_gb_per_month") is not None else "[assumed 0]"} x {hz} months '
             f'[model:storage.horizon_months] = {store_gb} GB',
             'workareas, releases, lib_tags, pdks, tools and CBFLOW_ROOT at IDENTICAL absolute paths on every host; '
             'race areas stay OFF it (service / run host local disk)'] +
            (['--ha: multi-AZ FSx / dual-controller NAS (one logical file system)'] if ha else []))
        # 5. bastion
        sv = M['small_vm']
        row('bastion / VPN', 1, sv['vcpu'], sv['ram_gb'], sv['disk_gb'],
            (pick(cat, ['t3'], sv['vcpu'], sv['ram_gb']) or {}).get('type') if target == 'aws' else
            (pick(cat, None, sv['vcpu'], sv['ram_gb']) or {}).get('type'),
            [P['ssh']] if target == 'aws' else [P['ssh'], 'VPN'],
            ['single ingress for SSH; everything else private' +
             ('; AWS SSM Session Manager / Client VPN can replace the instance (count 0)' if target == 'aws' else '')])
    # always-listed roles
    sv = M['small_vm']
    if target == 'aws':
        row('SMTP relay', 0, None, None, None, 'Amazon SES (SMTP endpoint)', P['smtp'][1:],
            ['only `cbflow run email` sends mail (CBFLOW_SMTP_SERVER / PORT / TLS / AUTH) [repo]; SmartGrid v3 sends '
             'none', f'email use: {email}'], optional=True)
    else:
        row('SMTP relay', 0 if email == 'no' else 1, sv['vcpu'], sv['ram_gb'], sv['disk_gb'],
            (pick(cat, None, sv['vcpu'], sv['ram_gb']) or {}).get('type') + ' (or the corporate relay)',
            P['smtp'], ['only `cbflow run email` sends mail [repo]; reuse the corporate relay when there is one',
                        f'email use: {email}'], optional=True)
    if ceda:
        row('licence server (FlexLM)', 3 if ha else 1, sv['vcpu'], sv['ram_gb'], sv['disk_gb'],
            (pick(cat, ['t3'] if target == 'aws' else None, sv['vcpu'], sv['ram_gb']) or {}).get('type'),
            [f"{P['flexlm'][0]}-{P['flexlm'][1]}", 'vendor daemon port'],
            ['commercial EDA (Synopsys / Cadence) licences; --ha → three-server quorum',
             'FlexLM 27000-27009 lies inside the SmartGrid classic band: never co-host with SmartGrid'])
    else:
        notes.append('no licence server: the open-source flow needs none (add --commercial-eda yes for Synopsys / '
                     'Cadence FlexLM)')
    if target == 'aws':
        row('backup', 0, None, None, int(math.ceil(store_gb * M['storage']['backup_retention_factor'])),
            'AWS Backup (EFS / FSx + EBS snapshots of the service host)', None,
            [f'{store_gb} GB x {M["storage"]["backup_retention_factor"]} [model:storage.backup_retention_factor]',
             'SQLite: snapshot the service host volume (or sqlite3 .backup) — identity DB keeps '
             'flow(identity,keep_backups) daily copies'])
    else:
        row('backup', 1, sv['vcpu'], 16, int(math.ceil(store_gb * M['storage']['backup_retention_factor'])),
            'backup server / NAS snapshot target', [P['ssh']],
            [f'{store_gb} GB x {M["storage"]["backup_retention_factor"]} [model:storage.backup_retention_factor]',
             'SQLite: sqlite3 .backup or volume snapshot of the service host, not a file copy of a live WAL DB'])
    # plan-level risks
    if inv:
        risks += inv.get('risks', [])
    if not single['feasible'] and U > 1:
        risks.append({'id': 'SHARED-HOST', 'sev': 'medium',
                      'risk': f'{U} users share the service host: run-dashboard uid % port_width collision chance '
                              f'{uid_collision_prob(U, 300):.0%}; daemons without auth reachable by every local user'})
    if src != 'measured':
        risks.append({'id': 'NO-MEASURE', 'sev': 'medium', 'risk': 'no *.rusage measured: compute sized from '
                      '[model:compute.fallback_job_peak_gb]; run a representative block first'})
    if meas and meas.get('lsf_over_request'):
        r = meas['lsf_over_request']
        notes.append(f"LSF tiers in lsf_config.tcl request {r['median_req_over_peak']}x the measured peak (median over "
                     f"{r['stages_compared']} stages) — right-size with the lsf-manager skill before buying LSF slots")
    totals = {'instances': sum(p['count'] for p in plan if p['vcpu']),
              'vcpu': sum(p['count'] * (p['vcpu'] or 0) for p in plan),
              'ram_gb': sum(p['count'] * (p['ram_gb'] or 0) for p in plan),
              'shared_storage_gb': store_gb}
    return {'inputs': {'users': U, 'projects': PR, 'concurrent_runs': R, 'gui_users': G, 'target': target,
                       'ha': ha, 'lsf': 'yes' if lsf else 'no', 'region': inp.get('region'),
                       'storage_growth_gb_per_month': growth, 'email': email,
                       'commercial_eda': 'yes' if ceda else 'no'},
            'assumed': assumed, 'job_demand': jd, 'single_box': single, 'plan': plan, 'totals': totals,
            'notes': notes, 'risks': risks, 'prices': M['prices'],
            'sources': '[measured] rusage / du / docker; [repo:file:line] config; [input] your answers; '
                       f'[model:key] {rel(MODEL)} (owner-editable)'}


# ── report ─────────────────────────────────────────────────────────────────
def render_report(plan, inv=None, meas=None):
    i = plan['inputs']
    L = [f"# CBflow hosting architecture — {i['target']}", '',
         f"Inputs: {i['users']} users, {i['projects']} projects, {i['concurrent_runs']} concurrent runs, "
         f"{i['gui_users']} GUI users, HA {'on' if i['ha'] else 'off'}, LSF {i['lsf']}"
         + (f", region {i['region']}" if i.get('region') else '') + '.', '',
         f"> {plan['prices']}", '', f"Sources: {plan['sources']}", '']
    if plan['assumed']:
        L += ['## Inputs still to confirm', ''] + [f"- **{a['input']}** = {a['value']} — {a['ask']}"
                                                   for a in plan['assumed']] + ['']
    L += ['## Topology', '', '```',
          'users ──VPN/SSH──> bastion ──> remote-desktop hosts (xterm, tool GUIs, Claude Code)',
          '                          │            │ ssh / cbflow run',
          '   browser ──HTTPS:443──> service host: reverse proxy → SmartGrid v3, run dashboards,',
          '                          │              RACE engines, SQLite DBs (local disk)',
          '                          │            │ bsub / docker',
          '                          └──────────> compute nodes (docker + tool image)',
          '   all hosts ──NFS──> shared file storage (workareas, releases, lib_tags, pdks, tools, CBFLOW_ROOT)',
          '```', '']
    if plan['single_box']['feasible']:
        L += ['**Single box fits** — all roles on one host.', '']
    else:
        L += ['Single box does not fit: ' + '; '.join(plan['single_box']['why_not']), '']
    L += ['## Instance plan', '', '| Role | Count | vCPU | RAM GB | Disk GB | Instance / class | Ports |',
          '|---|---|---|---|---|---|---|']
    for p in plan['plan']:
        ports = ', '.join(str(x) for x in (p['ports'] or [])) if not isinstance(p['ports'], int) else str(p['ports'])
        L.append(f"| {p['role']}{' (optional)' if p['optional'] else ''} | {p['count']} | {p['vcpu'] or '—'} | "
                 f"{p['ram_gb'] or '—'} | {p['disk_gb'] or '—'} | {p['instance'] or '—'} | {ports or '—'} |")
    t = plan['totals']
    L += ['', f"Totals: {t['instances']} instances, {t['vcpu']} vCPU, {t['ram_gb']} GB RAM, "
              f"{t['shared_storage_gb']} GB shared storage.", '', '## Reasoning per role', '']
    for p in plan['plan']:
        L.append(f"### {p['role']}")
        L += [f'- {w}' for w in p['why']] + ['']
    if plan['notes']:
        L += ['## Notes', ''] + [f'- {n}' for n in plan['notes']] + ['']
    L += ['## Network, ports and security groups', '',
          '- Ingress from users: VPN / bastion SSH (22) only; HTTPS 443 to the service host reverse proxy.',
          '- Dashboards bind 127.0.0.1 behind the proxy; never expose the daemon port bands.',
          '- Remote desktop: DCV 8443 (AWS) or VNC 5901+ through an SSH tunnel, from the VPN only.',
          '- NFS 2049 (+111) from the private subnet only; LSF ports between service / exec nodes only.',
          '- SMTP 587 egress to the relay / SES only.', '']
    if inv:
        L += ['### Port bands in use (flow_registry.tcl)', '', '| Band | Ports | Evidence |', '|---|---|---|']
        for k, v in sorted(inv['port_bands'].items()):
            L.append(f"| {k} | {v[0]}-{v[1]} | {', '.join(e for e in inv['port_band_evidence'].get(k, []) if e)} |")
        L += ['', '## Storage layout (measured)', '', '| Path | Kind | GB | Projects | Evidence |',
              '|---|---|---|---|---|']
        for s in inv['storage']:
            L.append(f"| {s['path']} | {s['kind']} | {s['gb'] if s['gb'] is not None else '—'} | "
                     f"{', '.join(s['projects'])} | {s['evidence']} |")
        L.append('')
    if meas and meas.get('top_peaks'):
        L += ['## Measured job peaks (*.rusage)', ''] + [f'- {x}' for x in meas['top_peaks']] + ['']
    L += ['## Database placement', '',
          '- SQLite (WAL) only: RACE DB per run, process DB per project (project(race,db_path)), identity DB.',
          '- All on the service host\'s LOCAL disk; engines and dashboards that use them run there.',
          '- No multi-host HA for SQLite: warm standby + volume snapshots / replication, manual failover.', '',
          '## Risks', '']
    for r in plan['risks']:
        ev = f" ({', '.join(r['evidence'])})" if r.get('evidence') else ''
        L.append(f"- **[{r['sev']}] {r['id']}** {r['risk']}{ev}")
    L.append('')
    return '\n'.join(L)


# ── CLI ────────────────────────────────────────────────────────────────────
def _size_inputs(a):
    return {'users': a.users, 'projects': a.projects, 'concurrent_runs': a.concurrent_runs,
            'gui_users': a.gui_users, 'target': a.target, 'ha': a.ha, 'lsf': a.lsf, 'region': a.region,
            'storage_growth_gb_per_month': a.storage_growth_gb_per_month, 'email': a.email,
            'commercial_eda': a.commercial_eda}


def build(inp, scan=True, model=None):
    model = model or load_model()
    inv = inventory(do_du=True, model=model) if scan else None
    meas = measure() if scan else None
    return size_plan(inp, model, meas, inv), inv, meas


def print_plan(plan):
    i = plan['inputs']
    print(f"Hosting plan ({i['target']}): {i['users']} users, {i['projects']} projects, {i['concurrent_runs']} runs, "
          f"{i['gui_users']} GUI, HA {'on' if i['ha'] else 'off'}, LSF {i['lsf']}")
    sb = plan['single_box']
    print(f"single box: {'FITS (' + str(sb['instance']) + ')' if sb['feasible'] else 'no — ' + '; '.join(sb['why_not'])}")
    print(f"{'role':52} {'n':>2} {'vCPU':>5} {'RAM':>5} {'disk':>6}  instance")
    for p in plan['plan']:
        print(f"{(p['role'] + (' (opt)' if p['optional'] else ''))[:52]:52} {p['count']:>2} {p['vcpu'] or '-':>5} "
              f"{p['ram_gb'] or '-':>5} {p['disk_gb'] or '-':>6}  {p['instance']}")
        for w in p['why']:
            print(f'      - {w}')
    t = plan['totals']
    print(f"totals: {t['instances']} instances, {t['vcpu']} vCPU, {t['ram_gb']} GB RAM, "
          f"{t['shared_storage_gb']} GB shared storage")
    for n in plan['notes']:
        print(f'note: {n}')
    for a in plan['assumed']:
        print(f"ASSUMED {a['input']}={a['value']} — ask: {a['ask']}")
    print(f"risks: {len(plan['risks'])} (" + ', '.join(sorted({r['id'] for r in plan['risks']})) + ')')
    print(plan['prices'])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('inventory')
    s.add_argument('--no-du', action='store_true')
    s.add_argument('--json', action='store_true')
    s = sub.add_parser('measure')
    s.add_argument('--root', action='append')
    s.add_argument('--json', action='store_true')
    for name in ('size', 'report'):
        s = sub.add_parser(name)
        s.add_argument('--users', type=int, required=True)
        s.add_argument('--projects', type=int, required=True)
        s.add_argument('--concurrent-runs', type=int, required=True)
        s.add_argument('--gui-users', type=int)
        s.add_argument('--target', choices=['onprem', 'aws'])
        s.add_argument('--ha', action='store_true')
        s.add_argument('--region')
        s.add_argument('--lsf', choices=['yes', 'no'])
        s.add_argument('--storage-growth-gb-per-month', type=float)
        s.add_argument('--email', choices=['yes', 'no'])
        s.add_argument('--commercial-eda', choices=['yes', 'no'])
        s.add_argument('--no-scan', action='store_true', help='skip inventory / measure (model fallbacks only)')
        if name == 'size':
            s.add_argument('--json', action='store_true')
        else:
            s.add_argument('--out', required=True)
            s.add_argument('--force', action='store_true')
    a = ap.parse_args(argv)
    if a.cmd == 'inventory':
        inv = inventory(do_du=not a.no_du)
        if a.json:
            print(json.dumps(inv, indent=1, default=str))
            return 0
        for f in inv['facts']:
            print(f"[{f['id']}] {f['fact']}\n      evidence: {', '.join(f['evidence'][:6])}")
        print('storage:')
        for s_ in inv['storage']:
            print(f"  {s_['kind']:12} {str(s_['gb']) + ' GB' if s_['gb'] is not None else '-':>10}  {s_['path']}  "
                  f"({s_['evidence']})")
        for p in inv['project_sizes']:
            print(f"  project {p['project']}: {p['gb']} GB (workarea {p['workarea_gb']} GB)")
        print('risks:')
        for r in inv['risks']:
            print(f"  [{r['sev']}] {r['id']}: {r['risk']}\n      evidence: {', '.join(r['evidence'][:4])}")
        return 0
    if a.cmd == 'measure':
        m = measure(a.root)
        if a.json:
            print(json.dumps(m, indent=1))
            return 0
        print(f"{m['files']} rusage files under {', '.join(m['roots'])}")
        print(f"{'flow/stage':28} {'n':>4} {'RSS GB p50/p90/max':>20} {'wall h p50/p90/max':>22} {'CPU% p50/p90/max':>18}"
              f"  LSF req")
        for s_ in m['stages']:
            print(f"{s_['flow'] + '/' + s_['stage']:28} {s_['n']:>4} {'/'.join(str(x) for x in s_['rss_gb']):>20} "
                  f"{'/'.join(str(x) for x in s_['wall_h']):>22} {'/'.join(str(x) for x in s_['cpu_pct']):>18}  "
                  f"{s_['lsf_tier']} {s_['lsf_req_gb']} GB" + (f" ({s_['req_over_peak']}x)" if s_['req_over_peak'] else ''))
        if m['lsf_over_request']:
            print(f"LSF over-request: median {m['lsf_over_request']['median_req_over_peak']}x over "
                  f"{m['lsf_over_request']['stages_compared']} stages")
        return 0
    inp = _size_inputs(a)
    plan, inv, meas = build(inp, scan=not a.no_scan)
    if a.cmd == 'size':
        if a.json:
            print(json.dumps(plan, indent=1))
        else:
            print_plan(plan)
        return 0
    out = os.path.abspath(a.out)
    if os.path.exists(out) and not a.force:
        print(f'{out} exists (use --force)', file=sys.stderr)
        return 1
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w') as f:
        f.write(render_report(plan, inv, meas))
    print(f'wrote {out}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
