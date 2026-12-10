#!/usr/bin/env python3
"""Liberty / SDC readers for the full-chip explorer (stdlib only, read-only).

    fce_lib.py cell <lib> <cell>            the cell's pins, capacitances and arcs (summary)
    fce_lib.py block <lib>                  a block timing model: per port bus launch /
                                            setup / combinational arcs (summary)
    fce_lib.py sdc <sdc>                    clocks, uncertainty, input / output delays

Liberty: a small generic group parser (groups, simple and complex attributes),
lu_table_template resolution, units (time -> ns, capacitance -> pF), 1-D / 2-D
table lookup with linear interpolation (and linear extrapolation outside the
index, as STA tools do). The standard-cell library is large: only its header
(units, templates, thresholds) and the requested cell are parsed.
SDC: create_clock, set_clock_uncertainty, set_input_delay / set_output_delay on
[all_inputs] / [all_outputs] / [get_ports {...}] / [delete_from_list ...].
Nothing here has a default value: a missing unit / table / clock is an error.
"""
import argparse
import fnmatch
import json
import math
import re
import sys

_TOK = re.compile(r'/\*.*?\*/|\\\r?\n|"(?:[^"\\]|\\.)*"|[(){}:;,]|[^\s(){}:;,"]+', re.S)


def read(path):
    with open(path, errors='replace') as f:
        return f.read()


def _tokens(text):
    for m in _TOK.finditer(text):
        t = m.group(0)
        if t.startswith('/*') or t.startswith('\\'):
            continue
        yield t


def _unq(t):
    return t[1:-1] if len(t) >= 2 and t[0] == '"' and t[-1] == '"' else t


def parse(text):
    """Liberty text -> {'type','args','attrs','groups'} (root = the library group)."""
    toks = list(_tokens(text))
    pos = [0]

    def group(gtype, args):
        g = {'type': gtype, 'args': args, 'attrs': {}, 'groups': []}
        while pos[0] < len(toks):
            t = toks[pos[0]]
            if t == '}':
                pos[0] += 1
                return g
            if t == ';':
                pos[0] += 1
                continue
            name = t
            pos[0] += 1
            nxt = toks[pos[0]] if pos[0] < len(toks) else ''
            if nxt == ':':                                   # simple attribute
                pos[0] += 1
                vals = []
                while pos[0] < len(toks) and toks[pos[0]] not in (';', '}'):
                    vals.append(_unq(toks[pos[0]]))
                    pos[0] += 1
                g['attrs'][name] = ' '.join(vals)
            elif nxt == '(':                                 # group or complex attribute
                pos[0] += 1
                args_ = []
                while pos[0] < len(toks) and toks[pos[0]] != ')':
                    if toks[pos[0]] != ',':
                        args_.append(_unq(toks[pos[0]]))
                    pos[0] += 1
                pos[0] += 1
                if pos[0] < len(toks) and toks[pos[0]] == '{':
                    pos[0] += 1
                    g['groups'].append(group(name, args_))
                else:
                    g['attrs'][name] = args_
            # else: stray token, skip
        return g

    root = group('root', [])
    libs = [x for x in root['groups'] if x['type'] == 'library']
    if not libs:
        raise ValueError('fce_lib: no library group')
    return libs[0]


def _floats(s):
    if isinstance(s, list):
        s = ','.join(s)
    return [float(v) for v in re.split(r'[,\s]+', s.strip()) if v]


def units(lib):
    """(ns per lib time unit, pF per lib cap unit)."""
    tu = lib['attrs'].get('time_unit')
    cu = lib['attrs'].get('capacitive_load_unit')
    if not tu or not cu:
        raise ValueError('fce_lib: library has no time_unit / capacitive_load_unit')
    m = re.match(r'([\d.]+)\s*(ps|ns|us)', tu)
    if not m:
        raise ValueError(f'fce_lib: time_unit {tu!r} not understood')
    t = float(m.group(1)) * {'ps': 1e-3, 'ns': 1.0, 'us': 1e3}[m.group(2)]
    c = float(cu[0]) * {'ff': 1e-3, 'pf': 1.0, 'nf': 1e3}[cu[1].lower()]
    return t, c


def slew_factor(lib):
    """ln((1-lower)/(1-upper)): an RC step's slew = this x its time constant (the lib's slew thresholds)."""
    a = lib['attrs']
    lo, hi = a.get('slew_lower_threshold_pct_rise'), a.get('slew_upper_threshold_pct_rise')
    if lo is None or hi is None:
        raise ValueError('fce_lib: library has no slew_lower/upper_threshold_pct_rise')
    return math.log((1 - float(lo) / 100) / (1 - float(hi) / 100))


def templates(lib):
    out = {}
    for g in lib['groups']:
        if g['type'] in ('lu_table_template', 'power_lut_template') and g['args']:
            out[g['args'][0]] = g['attrs']
    return out


def table(g, tmpl, tu, cu):
    """A timing table group -> {'vars': [...], 'idx': [[...], ...], 'values': [[...]]} in ns / pF."""
    t = tmpl.get(g['args'][0] if g['args'] else 'scalar', {}) if g['args'] else {}
    vars_, idx = [], []
    for k in ('1', '2'):
        v = t.get('variable_' + k)
        i = g['attrs'].get('index_' + k) or t.get('index_' + k)
        if v is None and i is None:
            break
        if v is None or i is None:
            raise ValueError(f'fce_lib: table {g["type"]}({g["args"]}) index_{k} / variable_{k} incomplete')
        vars_.append(v)
        scale = cu if 'capacitance' in v else tu if 'transition' in v else 1.0
        idx.append([x * scale for x in _floats(i)])
    raw = g['attrs'].get('values')
    if raw is None:
        raise ValueError(f'fce_lib: table {g["type"]} has no values')
    rows = [[x * tu for x in _floats(r)] for r in (raw if isinstance(raw, list) else [raw])]
    return {'vars': vars_, 'idx': idx, 'values': rows}


def _interp(xs, ys, x):
    if len(xs) == 1:
        return ys[0]
    i = 0
    while i < len(xs) - 2 and x > xs[i + 1]:
        i += 1
    x0, x1 = xs[i], xs[i + 1]
    return ys[i] + (ys[i + 1] - ys[i]) * (x - x0) / (x1 - x0) if x1 != x0 else ys[i]


def lookup(tb, slew, load):
    """Value of a table at (input transition ns, output load pF)."""
    if not tb['vars']:
        return max(max(r) for r in tb['values'])
    arg = {}
    for v in tb['vars']:
        arg[v] = load if 'capacitance' in v else slew if 'transition' in v else None
        if arg[v] is None:          # e.g. related_pin_transition for constraints: take the worst
            arg[v] = None
    if len(tb['vars']) == 1:
        x = arg[tb['vars'][0]]
        vals = tb['values'][0] if len(tb['values']) == 1 else [r[0] for r in tb['values']]
        return max(vals) if x is None else _interp(tb['idx'][0], vals, x)
    x1, x2 = arg[tb['vars'][0]], arg[tb['vars'][1]]
    if x1 is None or x2 is None:
        return max(max(r) for r in tb['values'])
    col = [_interp(tb['idx'][1], row, x2) for row in tb['values']]
    return _interp(tb['idx'][0], col, x1)


def _pins(g):
    """Pin groups of a cell, bus pins included."""
    for s in g['groups']:
        if s['type'] == 'pin':
            yield s
        elif s['type'] == 'bus':
            for p in s['groups']:
                if p['type'] == 'pin':
                    yield p


def _arc(tg, tmpl, tu, cu):
    a = {'related': tg['attrs'].get('related_pin', ''), 'type': tg['attrs'].get('timing_type', 'combinational')}
    for s in tg['groups']:
        if s['type'] in ('cell_rise', 'cell_fall', 'rise_transition', 'fall_transition', 'rise_constraint',
                         'fall_constraint'):
            a[s['type']] = table(s, tmpl, tu, cu)
    return a


def arc_eval(arc, slew, load):
    """(delay, output slew) of a delay arc = the worse of rise / fall."""
    d = [lookup(arc[k], slew, load) for k in ('cell_rise', 'cell_fall') if k in arc]
    s = [lookup(arc[k], slew, load) for k in ('rise_transition', 'fall_transition') if k in arc]
    if not d:
        raise ValueError('fce_lib: arc without cell_rise / cell_fall')
    return max(d), (max(s) if s else slew)


def constraint(arc, slew):
    v = [lookup(arc[k], slew, None) for k in ('rise_constraint', 'fall_constraint') if k in arc]
    if not v:
        raise ValueError('fce_lib: constraint arc without rise/fall_constraint')
    return max(v)


def _cell_text(text, cell):
    m = re.search(r'\bcell\s*\(\s*"?%s"?\s*\)\s*\{' % re.escape(cell), text)
    if not m:
        return None
    d, i = 1, m.end()
    while d and i < len(text):
        c = text[i]
        if c == '{':
            d += 1
        elif c == '}':
            d -= 1
        i += 1
    return text[m.start():i]


def std_cell(path, cell):
    """A standard cell from a (large) library: {'cell','pins':{name:{dir,cap}},'arcs':{out:[arcs]},'slew_factor'}."""
    text = read(path)
    first = re.search(r'\bcell\s*\(', text)
    head = text[:first.start()] if first else text
    ct = _cell_text(text, cell)
    if ct is None:
        raise ValueError(f'fce_lib: cell {cell} not in {path}')
    lib = parse(head + '\n' + ct + '\n}')
    tu, cu = units(lib)
    tmpl = templates(lib)
    cg = next(g for g in lib['groups'] if g['type'] == 'cell')
    out = {'cell': cell, 'lib': path, 'pins': {}, 'arcs': {}, 'slew_factor': slew_factor(lib)}
    for p in _pins(cg):
        name = p['args'][0]
        cap = p['attrs'].get('capacitance')
        out['pins'][name] = {'dir': p['attrs'].get('direction', ''), 'cap': float(cap) * cu if cap else None}
        arcs = [_arc(t, tmpl, tu, cu) for t in p['groups'] if t['type'] == 'timing']
        if arcs:
            out['arcs'][name] = arcs
    return out


def cell_dirs(path, cells):
    """{cell: {pin: direction}} for a few cells of a (large) library (top-level glue cells)."""
    text = read(path)
    out = {}
    for c in cells:
        ct = _cell_text(text, c)
        if ct is None:
            continue
        out[c] = {m.group(1): m.group(2) for m in re.finditer(
            r'\bpin\s*\(\s*"?([^"\s)]+)"?\s*\)\s*\{[^{}]*?direction\s*:\s*"?(\w+)', ct, re.S)}
    return out


def _base(pin):
    return re.sub(r'\[\d+\]$', '', pin)


def block_model(path):
    """A block timing model (OpenSTA write_timing_model): per port bus (base name)
    {'dir', 'bits', 'cap' (max pF), 'launch': [arcs clk->out], 'setup': ns (max),
     'comb': {in_bus: [arcs]}} plus 'clocks' (pins with setup / launch arcs as related pin)."""
    lib = parse(read(path))
    tu, cu = units(lib)
    tmpl = templates(lib)
    cells = [g for g in lib['groups'] if g['type'] == 'cell']
    if not cells:
        raise ValueError(f'fce_lib: no cell in {path}')
    cg = cells[0]
    ports, clocks = {}, set()
    for p in _pins(cg):
        name = p['args'][0]
        b = ports.setdefault(_base(name), {'dir': p['attrs'].get('direction', ''), 'bits': 0, 'cap': 0.0,
                                           'launch': [], 'setup': None, 'comb': {}})
        b['bits'] += 1
        cap = p['attrs'].get('capacitance')
        if cap:
            b['cap'] = max(b['cap'], float(cap) * cu)
        for t in p['groups']:
            if t['type'] != 'timing':
                continue
            a = _arc(t, tmpl, tu, cu)
            if a['type'] in ('rising_edge', 'falling_edge'):
                b['launch'].append(a)
                clocks.add(a['related'])
            elif a['type'] in ('setup_rising', 'setup_falling'):
                v = constraint(a, None)
                b['setup'] = v if b['setup'] is None else max(b['setup'], v)
                clocks.add(a['related'])
            elif a['type'] == 'combinational':
                b['comb'].setdefault(_base(a['related']), []).append(a)
    return {'cell': cg['args'][0], 'lib': path, 'ports': ports, 'clocks': sorted(clocks)}


# ── SDC ────────────────────────────────────────────────────────────────────
def _ports_expr(expr, inputs, outputs):
    """Port names an SDC object expression selects (inputs / outputs = the design's port lists)."""
    expr = expr.strip()
    m = re.match(r'\[\s*delete_from_list\s+(\[.*?\])\s+(\[.*\])\s*\]$', expr)
    if m:
        keep = _ports_expr(m.group(1), inputs, outputs)
        drop = set(_ports_expr(m.group(2), inputs, outputs))
        return [p for p in keep if p not in drop]
    if re.match(r'\[\s*all_inputs\s*\]', expr):
        return list(inputs)
    if re.match(r'\[\s*all_outputs\s*\]', expr):
        return list(outputs)
    m = re.match(r'\[\s*get_ports\s+\{?([^}\]]*)\}?\s*\]', expr)
    if m:
        pats = m.group(1).split()
        return [p for p in list(inputs) + list(outputs) if any(fnmatch.fnmatchcase(p, x) for x in pats)]
    return []


def sdc(path, inputs=(), outputs=()):
    """{'clocks': {name: {'period', 'ports'}}, 'uncertainty': ns|None, 'input_delay': {port: ns},
    'output_delay': {port: ns}, 'false_from': [ports]} (inputs / outputs = port base names)."""
    out = {'sdc': path, 'clocks': {}, 'uncertainty': None, 'input_delay': {}, 'output_delay': {}, 'false_from': []}
    text = re.sub(r'\\\n', ' ', read(path))
    for ln in text.splitlines():
        ln = ln.split('#', 1)[0].strip() if not ln.strip().startswith('#') else ''
        if not ln:
            continue
        if ln.startswith('create_clock'):
            per = re.search(r'-period\s+([\d.]+)', ln)
            nm = re.search(r'-name\s+(\S+)', ln)
            pm = re.search(r'\[\s*get_ports\s+\{?([^}\]]*)\}?\s*\]', ln)
            ports = pm.group(1).split() if pm else []
            name = nm.group(1) if nm else (ports[0] if ports else 'clk')
            out['clocks'][name] = {'period': float(per.group(1)) if per else None, 'ports': ports}
        elif ln.startswith('set_clock_uncertainty'):
            m = re.match(r'set_clock_uncertainty\s+(?:-setup\s+)?([\d.]+)', ln)
            if m and '-hold' not in ln:
                out['uncertainty'] = max(out['uncertainty'] or 0.0, float(m.group(1)))
        elif ln.startswith(('set_input_delay', 'set_output_delay')):
            m = re.match(r'(set_input_delay|set_output_delay)\s+(-?[\d.]+)\s+(.*)$', ln)
            if not m or '-min' in m.group(3):
                continue
            rest = re.sub(r'-clock\s+\S+|-(max|add_delay|clock_fall|rise|fall)\b', '', m.group(3))
            ports = _ports_expr(rest.strip(), inputs, outputs)
            key = 'input_delay' if m.group(1) == 'set_input_delay' else 'output_delay'
            for p in ports:
                out[key][p] = float(m.group(2))
        elif ln.startswith('set_false_path'):
            m = re.search(r'-from\s+(\[[^\]]*\])', ln)
            if m:
                out['false_from'] += _ports_expr(m.group(1), inputs, outputs)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd')
    c = sub.add_parser('cell')
    c.add_argument('lib')
    c.add_argument('cell')
    b = sub.add_parser('block')
    b.add_argument('lib')
    s = sub.add_parser('sdc')
    s.add_argument('sdc')
    a = ap.parse_args()
    try:
        if a.cmd == 'cell':
            d = std_cell(a.lib, a.cell)
            print(json.dumps({'cell': d['cell'], 'pins': d['pins'], 'arcs': {k: len(v) for k, v in d['arcs'].items()},
                              'slew_factor': d['slew_factor']}, indent=1))
        elif a.cmd == 'block':
            d = block_model(a.lib)
            print(json.dumps({'cell': d['cell'], 'clocks': d['clocks'], 'ports': {
                k: {'dir': v['dir'], 'bits': v['bits'], 'launch': len(v['launch']), 'setup': v['setup'],
                    'comb_from': sorted(v['comb'])} for k, v in d['ports'].items()}}, indent=1))
        elif a.cmd == 'sdc':
            print(json.dumps(sdc(a.sdc), indent=1))
        else:
            ap.print_help()
    except (ValueError, OSError) as e:
        sys.exit(str(e))


if __name__ == '__main__':
    main()
