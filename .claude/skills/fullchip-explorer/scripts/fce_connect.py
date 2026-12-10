#!/usr/bin/env python3
"""Top-level connectivity of a CBflow chip top for the full-chip explorer (read-only).

    fce_connect.py <fce_inputs.json> [--sta <STA reports dir>] [--timing-weight W] [-o connectivity.json]

From the top's SYNTH release netlist (one module, child blocks as instances):
  buses     every block-to-block and block-to-IO connection grouped by port bus
            (src instance.port -> dst instance.port, bits); top-level glue cells
            (reset synchronizers, tie cells, assigns) are traced through (via_glue)
  clocks    nets of the SDC clock ports (CTS distributes them: not placement weights)
  matrix    bits per node pair (undirected), the placement weights
  timing    with STA reports (<STA release>/reports/sta/<view>/setup.rpt, newest
            STA release of the top by default): worst setup slack per directed node
            pair (start / end instance or IO port) -> per-bus criticality
Weight per bus: w = bits x (1 + W x crit), crit = clamp(1 - slack / period, 0, 1)
(0 without a report), W = --timing-weight (the planner's knob, default 4).
"""
import argparse
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fce_lib  # noqa: E402

_ID = r'(?:\\\S+|[A-Za-z_][\w$]*)'


def _strip_comments(t):
    t = re.sub(r'/\*.*?\*/', ' ', t, flags=re.S)
    return re.sub(r'//[^\n]*', '', t)


def _norm(name):
    """Escaped identifier '\\ai_rdata[3] ' and bit select 'host_rdata[3]' -> 'ai_rdata[3]'."""
    return name.strip().lstrip('\\').strip()


def _split_top(s, sep=','):
    out, d, cur = [], 0, ''
    i = 0
    while i < len(s):
        c = s[i]
        if c == '\\':                       # escaped identifier: up to whitespace
            j = i
            while j < len(s) and not s[j].isspace():
                j += 1
            cur += s[i:j]
            i = j
            continue
        if c in '({':
            d += 1
        elif c in ')}':
            d -= 1
        if c == sep and d == 0:
            out.append(cur)
            cur = ''
        else:
            cur += c
        i += 1
    if cur.strip():
        out.append(cur)
    return out


def expand(expr, vectors):
    """A connection expression -> list of bit nets (MSB first); constants -> None entries."""
    e = expr.strip()
    if not e:
        return []
    if e.startswith('{') and e.endswith('}'):
        inner = e[1:-1].strip()
        m = re.match(r'^(\d+)\s*\{(.*)\}$', inner, re.S)      # replication {n{x}}
        if m:
            return expand('{' + m.group(2) + '}', vectors) * int(m.group(1))
        out = []
        for part in _split_top(inner):
            out += expand(part, vectors)
        return out
    m = re.match(r"^(\d*)'[sS]?([bBhHdDoO])([0-9a-fA-FxXzZ_]+)$", e)
    if m:
        return [None] * int(m.group(1) or 1)
    if e.startswith('\\'):
        return [_norm(e)]
    m = re.match(r'^([A-Za-z_][\w$]*)\s*\[\s*(\d+)\s*:\s*(\d+)\s*\]$', e)
    if m:
        a, b = int(m.group(2)), int(m.group(3))
        rng = range(a, b - 1, -1) if a >= b else range(a, b + 1)
        return [f'{m.group(1)}[{i}]' for i in rng]
    m = re.match(r'^([A-Za-z_][\w$]*)\s*\[\s*(\d+)\s*\]$', e)
    if m:
        return [f'{m.group(1)}[{m.group(2)}]']
    if re.match(r'^[A-Za-z_][\w$]*$', e):
        if e in vectors:
            a, b = vectors[e]
            rng = range(a, b - 1, -1) if a >= b else range(a, b + 1)
            return [f'{e}[{i}]' for i in rng]
        return [e]
    return [_norm(e)]


def read_netlist(path, module):
    """{'ports': {name: {'dir','bits','msb','lsb'}}, 'insts': [{'master','name','conns':{pin:[nets]}}],
    'assigns': [(lhs_bits, rhs_bits)]} of one module of a structural Verilog netlist."""
    if not os.path.isfile(path):
        raise ValueError(f'fce_connect: no netlist {path}')
    t = _strip_comments(fce_lib.read(path))
    m = re.search(r'\bmodule\s+%s\b(.*?)\bendmodule\b' % re.escape(module), t, re.S)
    if not m:
        raise ValueError(f'fce_connect: module {module} not in {path}')
    body = m.group(1)
    hdr_end = body.find(';')
    stmts = body[hdr_end + 1:].split(';')
    ports, vectors, insts, assigns = {}, {}, [], []
    for st in stmts:
        s = st.strip()
        if not s:
            continue
        d = re.match(r'^(input|output|inout|wire|reg)\b\s*(?:\[\s*(\d+)\s*:\s*(\d+)\s*\])?\s*(.*)$', s, re.S)
        if d:
            names = [n.strip() for n in d.group(4).split(',') if n.strip()]
            for n in names:
                if d.group(2) is not None and not n.startswith('\\'):
                    vectors[n] = (int(d.group(2)), int(d.group(3)))
                if d.group(1) in ('input', 'output', 'inout'):
                    msb, lsb = (int(d.group(2)), int(d.group(3))) if d.group(2) is not None else (None, None)
                    ports[n] = {'dir': d.group(1), 'bits': abs(msb - lsb) + 1 if msb is not None else 1,
                                'msb': msb, 'lsb': lsb}
            continue
        a = re.match(r'^assign\s+(.*?)\s*=\s*(.*)$', s, re.S)
        if a:
            assigns.append((expand(a.group(1), vectors), expand(a.group(2), vectors)))
            continue
        im = re.match(r'^(%s)\s+(?:#\s*\(.*?\)\s*)?(%s)\s*\((.*)\)\s*$' % (_ID, _ID), s, re.S)
        if im:
            conns = {}
            for c in _split_top(im.group(3)):
                cm = re.match(r'^\s*\.\s*(%s)\s*\((.*)\)\s*$' % _ID, c, re.S)
                if cm:
                    conns[_norm(cm.group(1))] = cm.group(2)
            insts.append({'master': _norm(im.group(1)), 'name': _norm(im.group(2)), 'conns': conns})
    for i in insts:
        i['conns'] = {p: expand(e, vectors) for p, e in i['conns'].items()}
    return {'ports': ports, 'insts': insts, 'assigns': assigns}


def _base(n):
    return re.sub(r'\[\d+\]$', '', n)


class _UF(object):
    def __init__(self):
        self.p = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        self.p[self.find(a)] = self.find(b)


def build(nl, children, child_dirs, glue_dirs, clock_ports):
    """Buses between child instances / IO ports, glue traced. children = {inst: master};
    child_dirs = {master: {port_base: 'input'|'output'|'inout'}}; glue_dirs = {master: {pin: dir}}."""
    uf = _UF()
    for lhs, rhs in nl['assigns']:
        for a, b in zip(lhs, rhs):
            if a and b:
                uf.union(a, b)
    nets = {}

    def net(n):
        return nets.setdefault(uf.find(n), {'drv': [], 'ld': []})

    for p, info in nl['ports'].items():
        bits = [p] if info['msb'] is None else expand(p, {p: (info['msb'], info['lsb'])})
        for b in bits:
            (net(b)['drv'] if info['dir'] == 'input' else net(b)['ld']).append(('IO:' + p, p))
    glue_in = {}
    unknown = set()
    for i in nl['insts']:
        if i['name'] in children:
            node, dirs = i['name'], child_dirs.get(children[i['name']], {})
        else:
            node, dirs = 'glue:' + i['name'], glue_dirs.get(i['master'], {})
        for pin, bits in i['conns'].items():
            d = dirs.get(pin) or dirs.get(_base(pin))
            if d is None:
                unknown.add(f'{i["master"]}.{pin}')
                continue
            for b in bits:
                if b is None:
                    continue
                ent = (node, pin)
                if d == 'output':
                    net(b)['drv'].append(ent)
                else:
                    net(b)['ld'].append(ent)
                    if node.startswith('glue:'):
                        glue_in.setdefault(node, []).append(uf.find(b))
    drv_of = {k: v['drv'] for k, v in nets.items()}
    clock_nets = {uf.find(c) for c in clock_ports}

    def sources(nk, depth=0, seen=None):
        """Non-glue drivers of a net, through glue cells (their input nets)."""
        seen = seen if seen is not None else set()
        if nk in seen or depth > 6:
            return []
        seen.add(nk)
        out = []
        for node, pin in drv_of.get(nk, []):
            if node.startswith('glue:'):
                for inn in glue_in.get(node, []):
                    if inn in clock_nets:           # a glue flop's clock pin is not a data source
                        continue
                    out += [(n, p, True) for n, p, _g in sources(inn, depth + 1, seen)]
            else:
                out.append((node, pin, False))
        return out

    buses, clocks = {}, {}
    for nk, n in nets.items():
        srcs = sources(nk)
        is_clk = nk in clock_nets or any(s[0] == 'IO:' + c and not s[2] for s in srcs for c in clock_ports)
        for node, pin in n['ld']:
            if node.startswith('glue:'):
                continue
            for snode, spin, via in srcs:
                if snode == node:
                    continue
                if is_clk:
                    clocks.setdefault(snode, set()).add(node)
                    continue
                key = (snode, _base(spin), node, _base(pin))
                b = buses.setdefault(key, {'src': snode, 'src_port': _base(spin), 'dst': node, 'dst_port': _base(pin),
                                           'bits': 0, 'via_glue': False})
                b['bits'] += 1
                b['via_glue'] = b['via_glue'] or via
    return list(buses.values()), {k: sorted(v) for k, v in clocks.items()}, sorted(unknown)


# ── STA reports ────────────────────────────────────────────────────────────
_PATH = re.compile(r'^Startpoint:\s+(\S+)(.*?)^Endpoint:\s+(\S+).*?(-?[\d.]+)\s+slack\s+\((MET|VIOLATED)\)', re.S | re.M)


def sta_paths(paths_dir):
    """[(start, end, slack, view)] of every setup path report under an STA reports dir."""
    out = []
    files = sorted(glob.glob(os.path.join(paths_dir, '*', 'setup.rpt')) +
                   glob.glob(os.path.join(paths_dir, '*', 'timing_setup_*.rpt')))
    for f in files:
        view = os.path.basename(os.path.dirname(f))
        t = fce_lib.read(f)
        for m in _PATH.finditer(t):
            out.append((m.group(1), m.group(3), float(m.group(4)), view))
    return out


def node_of(name, child_insts, ports):
    """A path start / end -> its node: child instance, IO:<port>, or 'top' (top glue)."""
    first = name.split('/', 1)[0]
    if '/' in name and first in child_insts:
        return first
    b = _base(name)
    if b in ports:
        return 'IO:' + b
    return 'top'


def criticality(paths, child_insts, ports):
    """{'A->B': {'slack', 'paths', 'view'}} worst setup slack per directed node pair (cross-node only)."""
    pairs = {}
    for s, e, slack, view in paths:
        a, b = node_of(s, child_insts, ports), node_of(e, child_insts, ports)
        if a == b:
            continue
        k = f'{a}->{b}'
        p = pairs.setdefault(k, {'slack': slack, 'paths': 0, 'view': view})
        p['paths'] += 1
        if slack < p['slack']:
            p['slack'], p['view'] = slack, view
    return pairs


def bus_slacks(buses, pairs):
    """Worst path slack per bus: a node pair's paths go to its direct buses, else to both buses
    of every 2-hop chain a -> B -> c through a pass-through block B."""
    out = {}
    by = {}
    for b in buses:
        by.setdefault((b['src'], b['dst']), []).append(b)
    for k, p in pairs.items():
        a, c = k.split('->', 1)
        hit = list(by.get((a, c), []))
        if not hit:
            for (s, d), bl in by.items():
                if s == a and not d.startswith('IO:'):
                    hit += bl + by.get((d, c), []) if by.get((d, c)) else []
        for b in hit:
            out[b['id']] = min(out.get(b['id'], p['slack']), p['slack'])
    return out


def weigh(buses, pairs, period, tw):
    for i, b in enumerate(buses):
        b.setdefault('id', f'b{i}')
    sl = bus_slacks(buses, pairs)
    for b in buses:
        if b['id'] in sl and period:
            crit = min(max(1.0 - sl[b['id']] / period, 0.0), 1.0)
            b['slack'] = sl[b['id']]
        else:
            crit = 0.0
        b['crit'] = round(crit, 3)
        b['weight'] = round(b['bits'] * (1 + tw * crit), 2)
    return buses


def matrix(buses):
    m = {}
    for b in buses:
        k = '|'.join(sorted((b['src'], b['dst'])))
        e = m.setdefault(k, {'bits': 0, 'weight': 0.0})
        e['bits'] += b['bits']
        e['weight'] = round(e['weight'] + b['weight'], 2)
    return m


def connect(inp, sta_dir=None, tw=4.0):
    """The connectivity document of a fce_inputs document."""
    top = inp['top']
    nl = read_netlist(inp['netlist'], top)
    children = {c['inst']: c['master'] for c in inp['children']}
    child_dirs = {c['master']: c.get('port_dirs') or {} for c in inp['children']}
    glue_masters = sorted({i['master'] for i in nl['insts'] if i['name'] not in children})
    glue_dirs = fce_lib.cell_dirs(inp['stdcell_lib'], glue_masters) if glue_masters else {}
    clock_ports = sorted({p for c in inp['sdc']['clocks'].values() for p in c['ports']})
    buses, clocks, unknown = build(nl, children, child_dirs, glue_dirs, clock_ports)
    period = inp['sdc'].get('period')
    sta_dir = sta_dir or inp.get('sta_reports')
    pairs, npaths = {}, 0
    if sta_dir and os.path.isdir(sta_dir):
        ps = sta_paths(sta_dir)
        npaths = len(ps)
        pairs = criticality(ps, set(children), set(nl['ports']))
    buses.sort(key=lambda b: (-b['bits'], b['src'], b['dst'], b['src_port']))
    for i, b in enumerate(buses):
        b['id'] = f'b{i}'
    weigh(buses, pairs, period, tw)
    doc = {'top': top, 'netlist': inp['netlist'], 'period_ns': period, 'timing_weight': tw,
           'nodes': sorted(set(children) | {f'IO:{p}' for p in nl['ports']}),
           'buses': buses, 'clocks': clocks, 'matrix': matrix(buses),
           'sta': {'dir': sta_dir if sta_dir and os.path.isdir(sta_dir) else None, 'paths': npaths,
                   'pairs': pairs},
           'unknown_pins': unknown[:50]}
    if unknown:
        doc['note'] = f'{len(unknown)} instance pins without a direction (no lib / LEF data): not traced'
    return doc


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('inputs', help='fce_inputs.json (fce_inputs.py)')
    ap.add_argument('--sta', help='STA reports dir (<release>/reports/sta); default the inputs\' newest STA release')
    ap.add_argument('--timing-weight', type=float, default=4.0, help='W in w = bits x (1 + W x crit)')
    ap.add_argument('-o', '--output')
    a = ap.parse_args()
    try:
        doc = connect(json.load(open(a.inputs)), a.sta, a.timing_weight)
    except (ValueError, OSError) as e:
        sys.exit(str(e))
    s = json.dumps(doc, indent=1)
    if a.output:
        open(a.output, 'w').write(s + '\n')
    else:
        print(s)
    print(f'fce_connect: {len(doc["buses"])} buses, {sum(b["bits"] for b in doc["buses"])} bits, '
          f'{len(doc["sta"]["pairs"])} timed node pairs', file=sys.stderr)


if __name__ == '__main__':
    main()
