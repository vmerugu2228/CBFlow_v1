#!/usr/bin/env python3
"""Feedthrough proposals for one full-chip candidate (read-only; proposals only).

    fce_feedthrough.py <fce_inputs.json> <connectivity.json> <plan.json> [--candidate C]
                       [--ft-ratio R] [--layer L] [-o feedthroughs.json]

A connection between two blocks whose straight (L-shaped) route crosses a third
block C is routed either AROUND C through the channels (fce_plan's grid route;
no block changes) or THROUGH C as a feedthrough (an in / out port pair on C and a
wire — with repeaters — across it; C's ports change). Both are timed
(fce_timing). The choice:
  feedthrough  no channel route exists, or the channel route fails timing and the
               feedthrough meets it, or the detour adds more than R x the direct
               length (--ft-ratio, default the plan's) and the feedthrough meets timing
  channel      otherwise (preferred: no block's ports change)
  move / pipeline  neither meets timing: move the blocks (l_max) or register the bus
A proposal names C, the port pair (<port>_ft_in / <port>_ft_out, bits), where they
sit on C (sides + offsets in C's coordinates), the length inside C and its
repeaters. Changing C's ports is an RTL / netlist change of C's own design-local
inputs (inputs/<proj>/<C>/<phase>/), never IP-pool or released data — the user
approves every one.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fce_timing  # noqa: E402
import fce_plan  # noqa: E402


def _cross(rect, p, corner, q):
    """Entry / exit points of the L route p -> corner -> q on rect, with the length inside it."""
    pts, inside = [], 0.0
    for a, b in ((p, corner), (corner, q)):
        if not fce_plan.seg_hits(a, b, rect):
            continue
        if a[1] == b[1]:                                 # horizontal
            x0, x1 = max(min(a[0], b[0]), rect[0]), min(max(a[0], b[0]), rect[2])
            seg = [(x0, a[1]), (x1, a[1])] if a[0] <= b[0] else [(x1, a[1]), (x0, a[1])]
        else:
            y0, y1 = max(min(a[1], b[1]), rect[1]), min(max(a[1], b[1]), rect[3])
            seg = [(a[0], y0), (a[0], y1)] if a[1] <= b[1] else [(a[0], y1), (a[0], y0)]
        inside += abs(seg[1][0] - seg[0][0]) + abs(seg[1][1] - seg[0][1])
        pts += seg
    if not pts:
        return None
    return pts[0], pts[-1], inside


def _local(rect, pt):
    d = {'left': abs(pt[0] - rect[0]), 'right': abs(rect[2] - pt[0]), 'bottom': abs(pt[1] - rect[1]),
         'top': abs(rect[3] - pt[1])}
    side = min(d, key=d.get)
    off = (pt[1] - rect[1]) if side in ('left', 'right') else (pt[0] - rect[0])
    return side, round(off, 1)


def propose(inp, conn, cand, ft_ratio, layer=None):
    rects = {k: [v['x'], v['y'], v['x'] + v['w'], v['y'] + v['h']] for k, v in cand['placement'].items()}
    buses = {b['id']: b for b in conn['buses']}
    base = {r['bus']: (r['length_um'] if r['length_um'] is not None else r['direct_um']) for r in cand['routes']}
    vs = fce_timing.views(inp, layer)
    out = []
    for r in cand['routes']:
        if not r.get('crossing'):
            continue
        b = buses[r['bus']]
        chan = dict(base)
        chan[r['bus']] = r['length_um'] if r['length_um'] is not None else None
        ft = dict(base)
        ft[r['bus']] = r['direct_um']
        tc = fce_timing.evaluate(inp, conn, {k: v for k, v in chan.items() if v is not None}, vs).get(r['bus']) \
            if chan[r['bus']] is not None else None
        tf = fce_timing.evaluate(inp, conn, ft, vs).get(r['bus'])
        ok = lambda t: t is not None and t.get('verdict') in ('ok', 'ok (slew limit hit: more repeaters)', 'untimed')  # noqa: E731
        ratio = (r['length_um'] - r['direct_um']) / max(r['direct_um'], 1.0) if r['length_um'] is not None else None
        if r['length_um'] is None:
            choice, why = 'feedthrough', 'no channel route around the blocks in the way'
        elif not ok(tc) and ok(tf):
            choice, why = 'feedthrough', 'the channel route fails timing, the feedthrough meets it'
        elif ratio is not None and ratio > ft_ratio and ok(tf):
            choice, why = 'feedthrough', f'the detour adds {ratio:.0%} of the direct length (> {ft_ratio:.0%})'
        elif ok(tc):
            choice, why = 'channel', 'the channel route meets timing; no block changes'
        else:
            choice, why = 'move / pipeline', 'neither route meets timing: ' + ((tf or {}).get('fix') or 'move the blocks')
        p = {'bus': r['bus'], 'from': f'{b["src"]}.{b["src_port"]}', 'to': f'{b["dst"]}.{b["dst_port"]}',
             'bits': b['bits'], 'through': r['crossing'], 'direct_um': r['direct_um'], 'channel_um': r['length_um'],
             'choice': choice, 'why': why,
             'timing': {'channel': {k: (tc or {}).get(k) for k in ('slack', 'delay', 'n', 'verdict')},
                        'feedthrough': {k: (tf or {}).get(k) for k in ('slack', 'delay', 'n', 'verdict')}}}
        if choice == 'feedthrough':
            pa, pb, corner = r['pa'], r['pb'], r['l_corner']
            ports = []
            for c in r['crossing']:
                x = _cross(rects[c], tuple(pa), tuple(corner), tuple(pb))
                if not x:
                    continue
                ent, ext, inside = x
                si, oi = _local(rects[c], ent)
                so, oo = _local(rects[c], ext)
                rep = vs[0].route(inside) if vs else {'n': None}
                ports.append({'block': c, 'in_port': f'{b["src_port"]}_ft_in', 'out_port': f'{b["src_port"]}_ft_out',
                              'bits': b['bits'], 'in_at': f'{si}:{oi}', 'out_at': f'{so}:{oo}',
                              'inside_um': round(inside, 1), 'repeaters_inside': rep['n'],
                              'advice': (f'{rep["n"]} repeater(s) inside {c} along the feedthrough (its floorplan keeps a '
                                         'buffer strip / route channel between the two ports)' if rep['n'] else
                                         f'a plain wire across {c} (no repeater needed)') +
                                        ('; if it still fails: a registered feedthrough (+1 cycle) in ' + c
                                         if not ok(tf) else '')})
            p['ports'] = ports
            p['change'] = ('adds ports to ' + ', '.join(x['block'] for x in ports) + ' in their design-local RTL / netlist '
                           '(inputs/<proj>/<block>/<phase>/) — needs the user\'s approval; never in ip_pool/ or a release')
        out.append(p)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('inputs')
    ap.add_argument('connectivity')
    ap.add_argument('plan')
    ap.add_argument('--candidate')
    ap.add_argument('--ft-ratio', type=float, help='default: the plan\'s ft_ratio')
    ap.add_argument('--layer')
    ap.add_argument('-o', '--output')
    a = ap.parse_args()
    try:
        inp, conn, plan = (json.load(open(x)) for x in (a.inputs, a.connectivity, a.plan))
        name = a.candidate or plan['recommended']
        cand = next((c for c in plan['candidates'] if c['name'] == name), None)
        if not cand:
            raise ValueError(f'fce_feedthrough: no candidate {name}')
        doc = {'candidate': name, 'proposals': propose(inp, conn, cand, a.ft_ratio if a.ft_ratio is not None
                                                       else plan['ft_ratio'], a.layer)}
    except (ValueError, OSError) as e:
        sys.exit(str(e))
    s = json.dumps(doc, indent=1)
    if a.output:
        open(a.output, 'w').write(s + '\n')
    else:
        print(s)


if __name__ == '__main__':
    main()
