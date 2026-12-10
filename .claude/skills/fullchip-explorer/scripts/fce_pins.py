#!/usr/bin/env python3
"""Pin assignment from communication for one full-chip candidate (read-only).

    fce_pins.py <fce_inputs.json> <connectivity.json> <plan.json> [--candidate C] [--write <work dir>] [-o pins.json]

For every child block of the candidate and for the top's IO:
  side      each port group (bus) goes on the side its route leaves the block
            (fce_plan: the side facing the partner block, or the die edge for IO)
  order     groups on one side are ordered by where their partner sits along that
            side (projection of the route end), so buses do not cross
  span      bits x 2 tracks of the pin layer of that side (fp(oss,pins,hor_layer)
            for left / right, fp(oss,pins,ver_layer) for top / bottom), centred on
            the partner, pushed apart where they would overlap (order kept)
  value     fp(oss,pins,constraints) {{<side>:<from>-<to> <glob>} ...} in the
            block's own coordinates (child die origin; the top's die for IO).
            Bus globs are <port>?[0-9]* (matches <port>[n]); a glob that would also
            match another port of the block falls back to one <port>?<n>? per bit
A port with routes to several partners goes where its heaviest route leaves.
The diff against the child's present LEF pin sides says which children need a
re-pin (their FP: the floorplan skill). --write: <dir>/pins_<block>_<cand>.tcl
(the fp(oss,pins,constraints) value) per child and pins_top_<cand>.tcl.
"""
import argparse
import fnmatch
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fce_connect  # noqa: E402


def _pitch(inp, layer):
    for l in inp['tech']['routing_layers']:
        if l['layer'] == layer and l.get('pitch_um'):
            return l['pitch_um']
    raise ValueError(f'fce_pins: no track pitch for pin layer {layer} (tech routing layers)')


def _glob(port, names, nbits):
    """Glob(s) selecting exactly one port's bits among the block's pin names."""
    if nbits <= 1 and port in names:
        return [port]
    g = f'{port}?[0-9]*'
    mine = [n for n in names if re.sub(r'\[\d+\]$', '', n) == port]
    hit = [n for n in names if fnmatch.fnmatchcase(n, g)]
    if not names or set(hit) == set(mine):
        return [g] if nbits > 1 or not names else [port]
    idx = [re.search(r'\[(\d+)\]$', n).group(1) for n in sorted(mine)]
    return [f'{port}?{i}?' for i in idx]


def spread(items, lo, hi):
    """items: [(pos, span)] sorted by pos -> integer [(a, b)] inside [lo, hi], non-overlapping, order kept."""
    out, end = [], int(math.ceil(lo))
    for pos, span in items:
        w = max(int(math.ceil(span)), 1)
        a = max(int(round(pos - span / 2)), end)
        out.append([a, a + w])
        end = a + w
    runs, start = [], 0                              # centre each run of touching spans on its partners
    for i in range(1, len(out) + 1):
        if i == len(out) or out[i][0] > out[i - 1][1]:
            runs.append((start, i))
            start = i
    prev_end = int(math.ceil(lo))
    for k, (i, j) in enumerate(runs):
        want = sum(items[t][0] for t in range(i, j)) / (j - i)
        sh = int(round(want - (out[i][0] + out[j - 1][1]) / 2.0))
        nxt = runs[k + 1][0] if k + 1 < len(runs) else None
        sh = max(sh, prev_end - out[i][0])
        sh = min(sh, (out[nxt][0] if nxt is not None else int(math.floor(hi))) - out[j - 1][1]) if sh > 0 else sh
        for t in range(i, j):
            out[t][0] += sh
            out[t][1] += sh
        prev_end = out[j - 1][1]
    lim = int(math.floor(hi))
    for iv in reversed(out):                         # push back from the far end, keep the order
        if iv[1] > lim:
            sh = iv[1] - lim
            iv[0] -= sh
            iv[1] -= sh
        lim = iv[0]
    return [(a, b) for a, b in out]


def assign(inp, conn, cand):
    """{'blocks': {inst: {...}}, 'top': {...}} for one candidate."""
    rects = {k: [v['x'], v['y'], v['x'] + v['w'], v['y'] + v['h']] for k, v in cand['placement'].items()}
    buses = {b['id']: b for b in conn['buses']}
    hp = 2 * _pitch(inp, inp['tech']['pin_layers']['h'])
    vp = 2 * _pitch(inp, inp['tech']['pin_layers']['v'])
    kids = {c['inst']: c for c in inp['children']}
    ports = {}                                      # (owner, port) -> {side: weight, pts, bits, partners}
    for r in cand['routes']:
        b = buses[r['bus']]
        for owner, port, other in ((b['src'], b['src_port'], b['dst']), (b['dst'], b['dst_port'], b['src'])):
            e = r['ends'].get(owner)
            if not e or not e['side']:
                continue
            key = ('TOP' if owner.startswith('IO:') else owner, port)
            p = ports.setdefault(key, {'side': {}, 'pts': {}, 'bits': 0, 'partners': set()})
            p['side'][e['side']] = p['side'].get(e['side'], 0) + b['weight']
            p['pts'].setdefault(e['side'], []).append((e['pt'], b['weight']))
            p['bits'] = max(p['bits'], b['bits'])
            p['partners'].add(other)
    nl_ports = {}
    if os.path.isfile(inp['netlist']):
        nl_ports = fce_connect.read_netlist(inp['netlist'], inp['top'])['ports']
    out = {'blocks': {}, 'top': None}
    owners = sorted({k[0] for k in ports})
    for owner in owners:
        if owner == 'TOP':
            r = inp['die']
            names = []
            for pn, pi in nl_ports.items():
                names += [pn] if pi['msb'] is None else [f'{pn}[{i}]' for i in range(min(pi['msb'], pi['lsb']),
                                                                                    max(pi['msb'], pi['lsb']) + 1)]
        else:
            r = rects[owner]
            names = kids[owner].get('port_names') or []
        sides = {}
        for (o, port), p in ports.items():
            if o != owner:
                continue
            side = max(p['side'], key=p['side'].get)
            pts = p['pts'][side]
            wsum = sum(w for _, w in pts) or 1.0
            px = sum(pt[0] * w for pt, w in pts) / wsum
            py = sum(pt[1] * w for pt, w in pts) / wsum
            along = (py - r[1]) if side in ('left', 'right') else (px - r[0])
            pitch = hp if side in ('left', 'right') else vp
            sides.setdefault(side, []).append({'port': port, 'pos': along, 'bits': p['bits'], 'span': p['bits'] * pitch,
                                               'partners': sorted(p['partners'])})
        groups, warn = [], []
        for side, items in sides.items():
            items.sort(key=lambda x: (x['pos'], x['port']))
            length = (r[3] - r[1]) if side in ('left', 'right') else (r[2] - r[0])
            lo, hi = 0.0, length
            if owner == 'TOP':                          # IO pins stay off the die corners (core span of the edge)
                lo = (inp['core'][1] - r[1]) if side in ('left', 'right') else (inp['core'][0] - r[0])
                hi = length - lo
            need = sum(max(math.ceil(x['span']), 1) for x in items)
            if need > hi - lo:
                warn.append(f'{side}: {need:.0f} um of pins on a {hi - lo:.0f} um side — use a second side')
            for x, (a, b) in zip(items, spread([(x['pos'], x['span']) for x in items], lo, hi)):
                if a < lo - 1e-6:
                    warn.append(f'{x["port"]}: does not fit on {side}')
                x['region'] = f'{side}:{a}-{b}'
                x['globs'] = _glob(x['port'], names, x['bits'])
                groups.append(x)
        value = '{' + ' '.join('{%s %s}' % (g['region'], ' '.join(g['globs'])) for g in groups) + '}'
        ent = {'groups': [{k: g[k] for k in ('port', 'bits', 'region', 'partners')} for g in groups],
               'value': value, 'warnings': warn}
        if owner == 'TOP':
            ent['unconstrained'] = sorted(set(nl_ports) - {p for (o, p) in ports if o == 'TOP'})
            out['top'] = ent
        else:
            cur = kids[owner].get('lef_port_sides') or {}
            ent['master'] = kids[owner]['master']
            ent['repin'] = sorted(f'{g["port"]}: {cur[g["port"]]} -> {g["region"].split(":")[0]}'
                                  for g in groups if g['port'] in cur and cur[g['port']] != g['region'].split(':')[0])
            ent['needs_repin'] = bool(ent['repin'])
            out['blocks'][owner] = ent
    return out


def write(doc, work, cand_name):
    files = {}
    for inst, e in doc['blocks'].items():
        f = os.path.join(work, f'pins_{e["master"]}_{cand_name}.tcl')
        open(f, 'w').write(e['value'] + '\n')
        files[inst] = f
    if doc['top']:
        f = os.path.join(work, f'pins_top_{cand_name}.tcl')
        open(f, 'w').write(doc['top']['value'] + '\n')
        files['TOP'] = f
    return files


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('inputs')
    ap.add_argument('connectivity')
    ap.add_argument('plan')
    ap.add_argument('--candidate', help='default: the recommended one')
    ap.add_argument('--write', help='work dir for the pins_*.tcl files')
    ap.add_argument('-o', '--output')
    a = ap.parse_args()
    try:
        inp, conn, plan = (json.load(open(x)) for x in (a.inputs, a.connectivity, a.plan))
        name = a.candidate or plan['recommended']
        cand = next((c for c in plan['candidates'] if c['name'] == name), None)
        if not cand:
            raise ValueError(f'fce_pins: no candidate {name}')
        doc = assign(inp, conn, cand)
        doc['candidate'] = name
        if a.write:
            doc['files'] = write(doc, a.write, name)
    except (ValueError, OSError) as e:
        sys.exit(str(e))
    s = json.dumps(doc, indent=1)
    if a.output:
        open(a.output, 'w').write(s + '\n')
    else:
        print(s)


if __name__ == '__main__':
    main()
