"""Report readers of the timing-analysis skill (read-only).

Target discovery (STA / PNR run or release), per-scenario QoR, path-group
tables, SDC clocks, PNR clock_skew / check_timing, and a column-aware parser of
OpenSTA `report_checks -format full_clock_expanded` paths (optional Fanout / Cap
/ Slew columns, propagated or ideal clocks, macro / port start- and endpoints).

Shared readers are imported, not copied:
  timing-eco/scripts/timing_summary.py  read_tcl_sets, QOR_RE, GROUP_RE, cell_parts
  mmmc-manager/scripts/mmmc_qor.py       parse_metrics (metrics.rpt / checklist_metrics.rpt)
"""
import glob
import os
import re
import statistics
import sys

sys.dont_write_bytecode = True          # read-only: no __pycache__ in the shared skill dirs
_HERE = os.path.dirname(os.path.abspath(__file__))
_SKILLS = os.path.dirname(os.path.dirname(_HERE))
for _p in (os.path.join(_SKILLS, 'timing-eco', 'scripts'), os.path.join(_SKILLS, 'mmmc-manager', 'scripts')):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from timing_summary import GROUP_RE, QOR_RE, cell_parts, read_tcl_sets  # noqa: E402
from mmmc_qor import parse_metrics  # noqa: E402

GROUPS = ('R2R', 'I2R', 'R2O', 'I2O', 'CG', 'MEM_IN', 'MEM_OUT')
IO_GROUPS = ('I2R', 'R2O', 'I2O')
PNR_STAGES = ('place', 'cts', 'cts_opt', 'route', 'pro', 'signoff')      # trend order
PNR_DEFAULT_ORDER = ('signoff', 'pro', 'route', 'cts_opt', 'cts', 'place')
POST_CTS = {'cts', 'cts_opt', 'route', 'pro', 'signoff'}


# ── numbers ──────────────────────────────────────────────────────────────────
def r3(v):
    """float rounded to 3 decimals; None stays None."""
    if v is None:
        return None
    try:
        return round(float(v), 3)
    except (TypeError, ValueError):
        return None


def num(v):
    """float of a report token; 'N/A' / '-' / '' -> None."""
    try:
        f = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return f


def inum(v):
    f = num(v)
    return None if f is None else int(round(f))


# ── target discovery ─────────────────────────────────────────────────────────
def _node_sort(n):
    m = re.search(r'(\d+)$', n)
    return (int(m.group(1)) if m else 0, n)


def _pnr_nodes(work_pnr):
    """{stage type: latest node dir name} of nodes with a checklist_metrics.rpt."""
    by = {}
    for p in glob.glob(os.path.join(work_pnr, '*', 'reports', 'checklist_metrics.rpt')):
        node = os.path.basename(os.path.dirname(os.path.dirname(p)))
        st = re.sub(r'\d+$', '', node)
        if st in PNR_STAGES:
            by.setdefault(st, []).append(node)
    return {st: sorted(ns, key=_node_sort)[-1] for st, ns in by.items()}


def _release_parts(t):
    """(phase, design, flow, tag) of <base>/<phase>/<block>/<FLOW>/<tag> or .../<FLOW>/.versions/<tag>/v<n>."""
    parts = t.rstrip('/').split(os.sep)
    if len(parts) >= 6 and parts[-3] == '.versions':
        return parts[-6], parts[-5], parts[-4], parts[-2]
    if len(parts) >= 4:
        return parts[-4], parts[-3], parts[-2], parts[-1]
    return None, None, None, parts[-1] if parts else None


def _norm_stage(stage):
    return re.sub(r'\d+$', '', stage) if stage else stage


def _split_node_target(target, stage):
    """<run>:<node> and <run>/work/<FLOW>/<node> -> (<run>, node); else (target, stage)."""
    s = str(target)
    if ':' in s and not os.path.isdir(s):
        run, _, node = s.rpartition(':')
        if os.path.isdir(os.path.expanduser(run)) and node:
            return run, stage or node
    t = os.path.abspath(os.path.expanduser(s)).rstrip(os.sep)
    parts = t.split(os.sep)
    if len(parts) >= 4 and parts[-3] == 'work' and parts[-2] in ('PNR', 'STA'):
        return os.sep.join(parts[:-3]), stage or parts[-1]
    return s, stage


def locate(target, stage=None):
    """Context of a target: kind, dirs and metadata. ValueError when nothing is recognised.
    Also accepts <run>:<node> and <run>/work/<PNR|STA>/<node> (the node picks the stage)."""
    target, stage = _split_node_target(target, stage)
    t = os.path.abspath(os.path.expanduser(str(target)))
    if not os.path.isdir(t):
        raise ValueError(f'timing-analysis: {target}: not a directory')
    ctx = {'dir': t, 'warnings': []}
    uc = read_tcl_sets(os.path.join(t, 'setup', 'user_config.tcl'))
    ri = read_tcl_sets(os.path.join(t, 'setup', 'resolved_inputs.tcl'))
    sta_scen = sorted(glob.glob(os.path.join(t, 'work', 'STA', '*', '*', 'reports', 'qor.tcl')) +
                      glob.glob(os.path.join(t, 'work', 'STA', '*', '*', 'reports', 'setup.rpt')))
    work_pnr = os.path.join(t, 'work', 'PNR')
    if sta_scen:
        nodes = sorted({p.split(os.sep)[-4] for p in sta_scen}, key=_node_sort)
        node = stage if stage in nodes else ('timing1' if 'timing1' in nodes else nodes[0])
        if stage and stage not in nodes:
            raise ValueError(f'timing-analysis: STA node {stage} not found (have: {" ".join(nodes)})')
        scen = {}
        for p in sta_scen:
            if p.split(os.sep)[-4] == node:
                d = os.path.dirname(p)
                scen[os.path.basename(os.path.dirname(d))] = d
        ctx.update(kind='sta_run', flow='STA', stage=node, scen_dirs=dict(sorted(scen.items())),
                   design=uc.get('flow(design_name)') or None, phase=uc.get('project(phase)') or None,
                   release_tag=uc.get('sta(input,release_tag)') or None,
                   sdc=_sdc_from_inputs(ri, 'sta'),
                   summary=os.path.join(t, 'work', 'STA', 'merge_reports1', 'outputs', 'sta_summary.rpt'))
        return ctx
    if os.path.isdir(work_pnr):
        nodes = _pnr_nodes(work_pnr)
        if not nodes:
            raise ValueError(f'timing-analysis: {target}: no work/PNR/<stage>/reports/checklist_metrics.rpt')
        exact = stage and re.search(r'\d+$', stage) and \
            os.path.isfile(os.path.join(work_pnr, stage, 'reports', 'checklist_metrics.rpt'))
        st = _norm_stage(stage) if exact else _pick_stage(nodes, stage)
        node = stage if exact else nodes[st]
        if exact and st not in PNR_STAGES:
            raise ValueError(f'timing-analysis: {stage} is not a timing stage ({" ".join(PNR_STAGES)})')
        ctx.update(kind='pnr_run', flow='PNR', stage=st, node=node, nodes=nodes,
                   reports=os.path.join(work_pnr, node, 'reports'),
                   metrics_file=os.path.join(work_pnr, node, 'reports', 'checklist_metrics.rpt'),
                   design=uc.get('flow(design_name)') or None, phase=uc.get('project(phase)') or None,
                   release_tag=uc.get('project(release,tag)') or None,
                   sdc=_sdc_from_inputs(ri, 'pnr'))
        return ctx
    rel_sta = sorted(glob.glob(os.path.join(t, 'reports', 'sta', '*', 'setup.rpt')))
    phase, design, flow, tag = _release_parts(t)
    sdc = _sdc_in_release(t, design)
    if rel_sta or (flow == 'STA' and os.path.isfile(os.path.join(t, 'metrics.rpt'))):
        scen = {os.path.basename(os.path.dirname(p)): os.path.dirname(p) for p in rel_sta}
        ctx.update(kind='sta_release', flow='STA', stage=None, scen_dirs=scen, design=design, phase=phase,
                   release_tag=tag, sdc=sdc, metrics_file=os.path.join(t, 'metrics.rpt'),
                   summary=os.path.join(t, 'reports', 'sta', 'sta_summary.rpt'))
        return ctx
    mfile = os.path.join(t, 'metrics.rpt')
    if os.path.isfile(mfile):
        mt = parse_metrics(mfile)
        avail = {s: s for s in mt if s and s != '-' and s in PNR_STAGES and mt[s]['scenarios']}
        if not avail:
            raise ValueError(f'timing-analysis: {target}: metrics.rpt has no PNR stage with scenario data')
        st = _pick_stage(avail, stage)
        rep = sorted(glob.glob(os.path.join(t, 'reports', f'{st}[0-9]*')), key=_node_sort)
        ctx.update(kind='pnr_release', flow=flow or 'PNR', stage=st, node=os.path.basename(rep[-1]) if rep else None,
                   nodes=avail, reports=rep[-1] if rep else None, metrics_file=mfile, metrics=mt,
                   design=design, phase=phase, release_tag=tag, sdc=sdc)
        return ctx
    raise ValueError(f'timing-analysis: {target}: not an STA / PNR run or release '
                     '(expected work/STA/<node>/<scenario>/reports/, work/PNR/<stage>/reports/, '
                     'reports/sta/<scenario>/ or metrics.rpt)')


def _pick_stage(avail, stage):
    if stage:
        st = _norm_stage(stage)
        if st not in avail:
            raise ValueError(f'timing-analysis: stage {stage} not found (have: {" ".join(sorted(avail))})')
        return st
    for s in PNR_DEFAULT_ORDER:
        if s in avail:
            return s
    raise ValueError('timing-analysis: no PNR stage with data')


def _sdc_from_inputs(ri, flow):
    for k in (f'{flow}(input,sdc)', f'{flow}(input,sdc,func)'):
        if ri.get(k):
            return ri[k]
    for k, v in ri.items():
        if k.startswith(f'{flow}(input,sdc') and v:
            return v
    return None


def _sdc_in_release(t, design):
    d = os.path.join(t, 'sdc')
    if design and os.path.isfile(os.path.join(d, f'{design}.sdc')):
        return os.path.join(d, f'{design}.sdc')
    c = sorted(glob.glob(os.path.join(d, '*.sdc')))
    return c[0] if c else None


# ── SDC clocks ───────────────────────────────────────────────────────────────
def sdc_clocks(path):
    """{clock: {period, uncertainty}} from create_clock / set_clock_uncertainty (generated clocks skipped)."""
    out = {}
    if not path or not os.path.isfile(path):
        return out
    with open(path, errors='replace') as f:
        text = f.read().replace('\\\n', ' ')
    for ln in text.splitlines():
        ln = ln.strip()
        if ln.startswith('create_clock'):
            per = re.search(r'-period\s+([\d.]+)', ln)
            name = re.search(r'-name\s+\{?([^\s}]+)\}?', ln)
            if not name:
                name = re.search(r'get_ports\s+\{?([^\s}\]]+)', ln)
            if per and name:
                out.setdefault(name.group(1), {})['period'] = float(per.group(1))
        elif ln.startswith('set_clock_uncertainty'):
            if '-hold' in ln:
                continue
            v = re.search(r'set_clock_uncertainty\s+(?:-setup\s+)?([\d.]+)', ln)
            c = re.search(r'get_clocks\s+\{?([^\s}\]]+)', ln)
            if v:
                names = [c.group(1)] if c else list(out)
                for n in names:
                    out.setdefault(n, {})['uncertainty'] = float(v.group(1))
    return out


# ── QoR readers ──────────────────────────────────────────────────────────────
def read_qor(path):
    """{key: str} of a qor.tcl (STA scenario or <stage>_qor.tcl)."""
    q = {}
    if path and os.path.isfile(path):
        with open(path, errors='replace') as f:
            for ln in f:
                m = QOR_RE.match(ln)
                if m:
                    q[m.group(1)] = m.group(2)
    return q


def qor_groups(q):
    """{setup|hold: {G: {wns,tns,nvp}}} + ungrouped endpoint counts from qor(path_groups)."""
    out, ungrouped = {}, {}
    for m in GROUP_RE.finditer(q.get('path_groups', '')):
        chk, g, k, v = m.group(1).lower(), m.group(2), m.group(3).lower(), m.group(4).strip()
        out.setdefault(chk, {}).setdefault(g, {})[k] = num(v)
    for m in re.finditer(r'\{(Setup|Hold) ungrouped endpoints : (\d+)\}', q.get('path_groups', '')):
        ungrouped[m.group(1).lower()] = int(m.group(2))
    return out, ungrouped


def metrics_groups(raw):
    """per-scenario metrics section -> ({setup|hold: {G: {wns,tns,nvp}}}, ungrouped)."""
    out, ungrouped = {}, {}
    for k, v in raw.items():
        m = re.match(r'^(Setup|Hold) (\S+) (WNS|TNS|NVP)$', k)
        if m:
            out.setdefault(m.group(1).lower(), {}).setdefault(m.group(2), {})[m.group(3).lower()] = num(v)
            continue
        m = re.match(r'^(Setup|Hold) ungrouped endpoints$', k)
        if m and inum(v) is not None:
            ungrouped[m.group(1).lower()] = inum(v)
    return out, ungrouped


def path_group_table(path):
    """{(view, check, group): endpoints or None} of a <x>_path_groups.rpt / timing_path_groups.rpt."""
    out = {}
    if not path or not os.path.isfile(path):
        return out
    rx = re.compile(r'^(\S+)\s+(Setup|Hold)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(.+?)\s*$')
    with open(path, errors='replace') as f:
        for ln in f:
            m = rx.match(ln)
            if m and not m.group(3).startswith('('):
                out[(m.group(1), m.group(2).lower(), m.group(3))] = inum(m.group(7).split()[0]) \
                    if m.group(7).split()[0].isdigit() else 0
    return out


def kv_report(path):
    """'Key : value' lines of a checklist-style report (check_timing.rpt, report_clock_qor.rpt)."""
    out = {}
    if not path or not os.path.isfile(path):
        return out
    with open(path, errors='replace') as f:
        for ln in f:
            if ln.startswith('#') or ':' not in ln:
                continue
            k, _, v = ln.partition(':')
            out[k.strip()] = v.strip()
    return out


def clock_skew_rpt(path):
    """{clock: {source_latency, target_latency, uncertainty, crpr, setup_skew}} of clock_skew.rpt."""
    out, cur = {}, None
    if not path or not os.path.isfile(path):
        return out
    with open(path, errors='replace') as f:
        for ln in f:
            m = re.match(r'^Clock (\S+)', ln)
            if m:
                cur = out.setdefault(m.group(1), {})
                continue
            m = re.match(r'^\s*(-?\d+\.\d+)\s+(source latency|target latency|clock uncertainty|CRPR|setup skew|hold skew)', ln)
            if m and cur is not None:
                cur[m.group(2).replace(' ', '_').lower()] = float(m.group(1))
    return out


def drv_head(path, max_lines=60):
    """worst pin per DRV section from the head of a drv.rpt (huge reports are not read in full)."""
    out = {}
    if not path or not os.path.isfile(path):
        return out
    sec = None
    with open(path, errors='replace') as f:
        for i, ln in enumerate(f):
            if i >= max_lines:
                break
            low = ln.strip().lower()
            if low.startswith(('max slew', 'max transition')):
                sec = 'max_tran'
            elif low.startswith('max capacitance'):
                sec = 'max_cap'
            elif low.startswith('max fanout'):
                sec = 'max_fanout'
            elif sec and '(violated)' in low and sec not in out:
                p = ln.split()
                out[sec] = {'pin': p[0], 'limit': num(p[1]), 'value': num(p[2]), 'slack': num(p[3])}
    return out


# ── path parser ──────────────────────────────────────────────────────────────
_NUM = re.compile(r'^-?\d+(?:\.\d+)?(?:e-?\d+)?$')
_REPEATER_CELL = re.compile(r'(^|__)(clk)?buf_|(^|__)dlygate|(^|__)dlymetal|(^|__)clkdlybuf')
_REPEATER_INST = re.compile(r'^(wire|max_cap|max_length|fanout|split|rebuffer|repeater|load_slew|buffer)\d*', re.I)


def is_macro(cell):
    """A non-standard cell (SRAM / hard macro / child block): std cells carry the <lib>__<cell> form."""
    return bool(cell) and cell not in ('in', 'out') and '__' not in cell


def _tokens(line):
    return [(m.group(0), m.start(), m.end()) for m in re.finditer(r'\S+', line)]


def _columns(header):
    return {tok: end for tok, _s, end in _tokens(header) if tok in ('Fanout', 'Cap', 'Slew', 'Delay', 'Time')}


def _split_line(line, cols):
    """({column: value}, edge, description) of one path line."""
    toks = _tokens(line)
    vals, i = {}, 0
    while i < len(toks) and _NUM.match(toks[i][0]):
        end = toks[i][2]
        col = min(cols, key=lambda c: abs(cols[c] - end)) if cols else None
        vals[col] = float(toks[i][0])
        i += 1
    if not cols and vals:   # no header: the last two numbers are Delay / Time
        nums = [float(t[0]) for t in toks[:i]]
        vals = {'Time': nums[-1]} if len(nums) == 1 else {'Delay': nums[-2], 'Time': nums[-1]}
    edge = None
    if i < len(toks) and toks[i][0] in ('^', 'v'):
        edge = toks[i][0]
        i += 1
    desc = line[toks[i][1]:].strip() if i < len(toks) else ''
    return vals, edge, desc


_PIN = re.compile(r'^(\S+)\s+\(([^)]+)\)$')
_CLKEDGE = re.compile(r'^clock (\S+) \((rise|fall) edge\)')


def parse_path_block(block, scenario, check):
    lines = block.splitlines()
    p = {'slack': None, 'scenario': scenario, 'group': None, 'check': check, 'startpoint': None,
         'endpoint': None, 'launch_clock': None, 'capture_clock': None, 'required': None, 'arrival': None,
         'data_delay': None, 'clock_skew': None, 'levels': 0, 'stages': [], 'dominant': None}
    start_desc = end_desc = ''
    body = 0
    cols = {}
    for i, ln in enumerate(lines):
        if ln.startswith('Startpoint:'):
            p['startpoint'] = ln.split()[1]
            start_desc = ln
            m = re.search(r'clocked by (\S+?)\)', ln)
            p['launch_clock'] = m.group(1) if m else None
        elif ln.startswith('Endpoint:'):
            p['endpoint'] = ln.split()[1]
            end_desc = ln
            m = re.search(r'(?:clocked by|edge clock) (\S+?)\)', ln)
            p['capture_clock'] = m.group(1) if m else None
        elif ln.startswith('Path Group:'):
            p['group'] = ln.split(':', 1)[1].strip()
        elif ln.startswith('Corner:') and not scenario:
            p['scenario'] = ln.split(':', 1)[1].strip()
        elif 'Delay' in ln and 'Time' in ln and 'Description' in ln:
            cols = _columns(ln)
            body = i + 1
            break
    start_is_port = '(input port' in start_desc
    end_is_port = '(output port' in end_desc
    phase = 'launch'
    launch_edge = cap_edge = None
    launch_lat = cap_lat = None
    t0 = None
    started = False
    data_lines = []
    unc_seen = False
    setup_time = None
    ideal = False
    end_cell = None
    for ln in lines[body:]:
        if not ln.strip() or ln.startswith('---'):
            continue
        vals, edge, desc = _split_line(ln, cols)
        d, tm = vals.get('Delay'), vals.get('Time')
        if desc.startswith('slack'):
            p['slack'] = tm if tm is not None else d
            break
        if phase == 'launch':
            m = _CLKEDGE.match(desc)
            if m:
                launch_edge = tm
                p['_launch_edge'] = (m.group(2), tm)
                continue
            if desc.startswith('clock network delay'):
                ideal = ideal or '(ideal)' in desc
                if d is not None:
                    launch_lat = d
                continue
            if desc.startswith('input external delay'):
                if tm is not None and d is not None and launch_edge is not None:
                    launch_lat = (tm - d) - launch_edge
                continue
            if desc == 'data arrival time':
                p['arrival'] = tm
                phase = 'capture'
                continue
            pm = _PIN.match(desc)
            if not pm:
                continue
            pinpath, cell = pm.group(1), pm.group(2)
            inst, _, pin = pinpath.rpartition('/')
            if not started:
                if start_is_port and pinpath == p['startpoint']:
                    started, t0 = True, tm
                elif not start_is_port and inst == p['startpoint']:
                    started, t0 = True, tm
                    if launch_edge is not None and tm is not None:
                        launch_lat = tm - launch_edge
                continue
            data_lines.append((inst, pin, cell, d, tm, vals.get('Fanout')))
        else:
            m = _CLKEDGE.match(desc)
            if m:
                cap_edge = tm
                p['_capture_edge'] = (m.group(2), tm)
                continue
            if desc.startswith('clock network delay'):
                ideal = ideal or '(ideal)' in desc
                if d is not None:
                    cap_lat = d
                continue
            if desc.startswith('clock uncertainty'):
                unc_seen = True
                continue
            if desc.startswith(('library setup time', 'library hold time', 'library recovery time',
                                'library removal time')):
                setup_time = d
                continue
            if desc == 'data required time':
                if p['required'] is None:
                    p['required'] = tm
                continue
            pm = _PIN.match(desc)
            if pm and not unc_seen and cap_edge is not None and tm is not None:
                inst = pm.group(1).rpartition('/')[0]
                if inst == p['endpoint']:
                    cap_lat = tm - cap_edge
    # the last data line is the endpoint pin (net delay into it) — not a stage
    if data_lines:
        last = data_lines[-1]
        if (end_is_port and last[0] == '' and last[1] == p['endpoint']) or last[0] == p['endpoint']:
            end_cell = last[2]
            data_lines = data_lines[:-1]
    for inst, pin, cell, d, tm, fo in data_lines:
        if inst == '':          # port line
            continue
        st = {'inst': inst, 'pin': pin, 'cell': cell, 'delay': r3(d)}
        if fo is not None:
            st['fanout'] = int(fo)
        p['stages'].append(st)
    p['levels'] = sum(1 for s in p['stages'] if s['inst'] != p['startpoint'])
    if p['arrival'] is not None and t0 is not None:
        p['data_delay'] = p['arrival'] - t0
    if launch_lat is not None and cap_lat is not None:
        p['clock_skew'] = cap_lat - launch_lat
    p['launch_latency'] = r3(launch_lat)
    p['capture_latency'] = r3(cap_lat)
    p['ideal_clock'] = ideal
    p['dominant'] = dominant(p, setup_time if is_macro(end_cell) else None)
    for k in ('slack', 'required', 'arrival', 'data_delay', 'clock_skew'):
        p[k] = r3(p[k])
    le, ce = p.pop('_launch_edge', None), p.pop('_capture_edge', None)
    p['edge_period'] = None       # capture - launch edge, same clock, same edge sense, setup = one period
    if check == 'setup' and le and ce and le[0] == ce[0] and None not in (le[1], ce[1]) and \
            p['launch_clock'] and p['launch_clock'] == p['capture_clock'] and ce[1] > le[1]:
        p['edge_period'] = r3(ce[1] - le[1])
    return p


def dominant(p, macro_lib_time=None):
    """'macro' | 'fanout' | 'clock' | 'wire' | 'cell' — what makes up the path's delay."""
    D = p.get('data_delay')
    stages = p['stages']
    if D is None:
        D = sum(s['delay'] or 0 for s in stages)
    if not D or D <= 0:
        return 'cell'
    delays = [s['delay'] or 0.0 for s in stages]
    macro_d = sum(s['delay'] or 0 for s in stages if is_macro(s['cell']))
    if macro_lib_time and p['check'] == 'setup':
        macro_d += abs(macro_lib_time)
    if macro_d >= 0.3 * D:
        return 'macro'
    std = [s for s in stages if not is_macro(s['cell'])]
    if std:
        big = max(std, key=lambda s: s['delay'] or 0)
        bd = big['delay'] or 0
        if big.get('fanout') is not None:
            if big['fanout'] >= 16 and bd >= 0.25 * D:
                return 'fanout'
        elif len(delays) >= 3 and bd >= 0.3 * D and bd >= 5 * statistics.median(delays):
            return 'fanout'
    sk = p.get('clock_skew')
    if sk is not None:
        adverse = -sk if p['check'] == 'setup' else sk
        if adverse > 0 and adverse >= (0.3 * D if p['check'] == 'setup' else 0.5 * D):
            return 'clock'
    rep = sum(s['delay'] or 0 for s in stages
              if _REPEATER_CELL.search(cell_parts(s['cell'])[0] + '_') or _REPEATER_INST.match(s['inst']))
    if rep >= 0.4 * D:
        return 'wire'
    return 'cell'


def parse_paths(path, scenario, check, limit=None):
    """Paths of a full_clock_expanded report (scenario None: from each path's Corner: line)."""
    out = []
    if not path or not os.path.isfile(path):
        return out
    with open(path, errors='replace') as f:
        text = f.read()
    for block in re.split(r'\n(?=Startpoint:)', text):
        if not block.startswith('Startpoint:'):
            continue
        p = parse_path_block(block, scenario, check)
        if p['slack'] is not None:
            out.append(p)
            if limit and len(out) >= limit:
                break
    return out


# ── scenario logs (STA) ─────────────────────────────────────────────────────
_LOG_KEEP = re.compile(r'CBFlow_WARNING|has no liberty cell|unconstrained|no clock|not clocked|'
                       r'generated clock|unannotated', re.I)


def scan_log(path, max_bytes=2_000_000):
    """Constraint-relevant warning lines of a tool log (bounded read)."""
    out = []
    if not path or not os.path.isfile(path):
        return out
    with open(path, errors='replace') as f:
        text = f.read(max_bytes)
    for ln in text.splitlines():
        if _LOG_KEEP.search(ln) and 'not found:' not in ln:
            s = re.sub(r'^\W*\[?CBFlow_WARNING\]?\s*', '', ln.strip())
            if s not in out:
                out.append(s)
    return out[:20]
