#!/usr/bin/env python3
"""Floorplan rule check of a finished FP run (open-source flow).

    fp_check.py <FP run dir> --inputs <fp_inputs.json> [--floorplan-node N] [--powerplan-node N] [-o out.json]

Reads one candidate's floorplan DEF (the powerplan node's powerplan.def, else the
floorplan node's floorplan.def; for the trunk also export_data1 final.def), the
fp(oss,*) keys that node resolved (setup/user_config.tcl, then the override files
its generated config.tcl applies: override_config.tcl / .<stage> / .<branch> /
.<node> — a candidate branch's floorplan values) and the macro sizes / pin sides
from fp_inputs.json. Default nodes floorplan1 / powerplan1 (the trunk). Checks:
  macros   inside the core; x on the site grid and y on the row grid from the
           core origin; DL2 children's y on the rail pitch; no overlaps;
           facing-macro channel >= fp(oss,fp,macro_channel); macro pins face
           the logic (pin side after orientation points into the core, not at
           the die edge); only R0 / R180 / MX / MY
  blockages each fp(oss,macro,blockage_sides) side has a placement blockage
           touching the macro
  areas    (raster) no free rows in macro channels / junctions / macro-to-edge strips,
           none behind a macro as seen from the logic, no islands
  pins     every signal pin placed on the die edge; pins of each
           fp(oss,pins,constraints) group on that group's side
  reports  the flow's own check_floorplan_rules.rpt (violations : 0) and
           report_design.rpt Min Macro Channel Width
Exit 0 = all pass, 2 = violations (listed).
"""
import argparse
import fnmatch
import glob
import json
import os
import re
import sys

import numpy as np

SET_RE = re.compile(r'^\s*set\s+(\S+)\s+(?:"([^"]*)"|\{(.*)\}|(\S+))')


def tcl_sets(path):
    out = {}
    if os.path.isfile(path):
        with open(path, errors='replace') as f:
            for ln in f:
                m = SET_RE.match(ln)
                if m:
                    out[m.group(1)] = next(g for g in m.groups()[1:] if g is not None)
    return out


def tcl_list(s):
    out, i, n = [], 0, len(s)
    while i < n:
        while i < n and s[i].isspace():
            i += 1
        if i >= n:
            break
        if s[i] == '{':
            d, j = 1, i + 1
            while j < n and d:
                d += {'{': 1, '}': -1}.get(s[j], 0)
                j += 1
            out.append(s[i + 1:j - 1]); i = j
        else:
            j = i
            while j < n and not s[j].isspace():
                j += 1
            out.append(s[i:j]); i = j
    return out


def read_def(path):
    d = {'dbu': 1000.0, 'die': None, 'comps': {}, 'pins': {}, 'blockages': [], 'rows': []}
    with open(path, errors='replace') as f:
        t = f.read()
    m = re.search(r'UNITS DISTANCE MICRONS (\d+)', t)
    if m:
        d['dbu'] = float(m.group(1))
    u = d['dbu']
    m = re.search(r'DIEAREA\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)', t)
    if m:
        d['die'] = [int(v) / u for v in m.groups()]
    d['row_spans'] = []
    for r in re.finditer(r'^ROW\s+\S+\s+\S+\s+(-?\d+)\s+(-?\d+)\s+\S+(?:\s+DO\s+(\d+)\s+BY\s+\d+\s+STEP\s+(\d+))?', t, re.M):
        d['rows'].append((int(r.group(1)) / u, int(r.group(2)) / u))
        n, st = int(r.group(3) or 1), int(r.group(4) or 0)
        d['row_spans'].append((int(r.group(1)) / u, int(r.group(2)) / u, (int(r.group(1)) + n * st) / u))
    comp = t.split('COMPONENTS', 1)[1].split('END COMPONENTS', 1)[0] if 'COMPONENTS' in t else ''
    for c in re.finditer(r'-\s+(\S+)\s+(\S+)[^;]*?(PLACED|FIXED)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+(\S+)', comp):
        d['comps'][c.group(1).lstrip('\\')] = {'master': c.group(2), 'x': int(c.group(4)) / u, 'y': int(c.group(5)) / u,
                                                'orient': c.group(6)}
    pins = t.split('\nPINS', 1)[1].split('END PINS', 1)[0] if '\nPINS' in t else ''
    for p in re.finditer(r'-\s+(\S+)\s+\+\s+NET.*?;', pins, re.S):
        body = p.group(0)
        if re.search(r'USE\s+(POWER|GROUND)', body):
            continue
        m = re.search(r'(PLACED|FIXED)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)', body)
        d['pins'][p.group(1)] = (int(m.group(2)) / u, int(m.group(3)) / u) if m else None
    blk = t.split('BLOCKAGES', 1)[1].split('END BLOCKAGES', 1)[0] if 'BLOCKAGES' in t else ''
    d['blk_type'] = []
    for b in re.finditer(r'-\s+PLACEMENT([^;]*?)RECT\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)', blk, re.S):
        d['blockages'].append([int(v) / u for v in b.groups()[1:]])
        d['blk_type'].append('soft' if 'SOFT' in b.group(1) else 'partial' if 'PARTIAL' in b.group(1) else 'hard')
    return d


def orient_side(side, o):
    """Side a LEF pin side ends up on after the DEF orientation."""
    flip = {'R0': {}, 'MX': {'top': 'bottom', 'bottom': 'top'}, 'MY': {'left': 'right', 'right': 'left'},
            'R180': {'top': 'bottom', 'bottom': 'top', 'left': 'right', 'right': 'left'}}
    return flip.get(o, {}).get(side, side)


def _dilate(m, r):
    """binary dilation by a (2r+1) square (shifts; m bool 2-D)"""
    out = m.copy()
    for ax in (0, 1):
        acc = out.copy()
        for k in range(1, r + 1):
            sh = np.roll(out, k, axis=ax); sh2 = np.roll(out, -k, axis=ax)
            if ax == 0:
                sh[:k, :] = False; sh2[-k:, :] = False
            else:
                sh[:, :k] = False; sh2[:, -k:] = False
            acc |= sh | sh2
        out = acc
    return out


def _components(m):
    """4-connected components of a bool grid: label array, sizes"""
    lab = np.zeros(m.shape, dtype=np.int32)
    sizes = [0]
    ny, nx = m.shape
    cur = 0
    for y0, x0 in zip(*np.nonzero(m)):
        if lab[y0, x0]:
            continue
        cur += 1; n = 0
        st = [(y0, x0)]; lab[y0, x0] = cur
        while st:
            y, x = st.pop(); n += 1
            for yy, xx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if 0 <= yy < ny and 0 <= xx < nx and m[yy, xx] and not lab[yy, xx]:
                    lab[yy, xx] = cur; st.append((yy, xx))
        sizes.append(n)
    return lab, sizes


def area_checks(d, placed, core, rh, halo, chan, res=2.0, open_rects=()):
    """Raster checks of where standard cells can go (rows not under a placement blockage):
      channel   free rows inside the closing of (macros + outside the core) at macro_channel —
                gaps, junctions where gaps meet, strips between a macro and the core edge
      behind    free rows whose straight line to the main logic area crosses a macro (pockets
                beside / behind macros, at the edge)
      island    free-row regions not connected to the main logic area
    open_rects: channels opened for cells (fp(oss,macro,open_channels) stacked) — not reported.
    Returns (violations, info)."""
    viol, info = [], []
    x0c, y0c, x1c, y1c = core
    nx, ny = int((x1c - x0c) / res) + 1, int((y1c - y0c) / res) + 1
    gx = lambda x: int(round((x - x0c) / res)); gy = lambda y: int(round((y - y0c) / res))
    def fill(mask, r, v=True):
        a, b, c, e = max(gx(r[0]), 0), max(gy(r[1]), 0), min(gx(r[2]), nx), min(gy(r[3]), ny)
        if c > a and e > b:
            mask[b:e, a:c] = v
    M = np.zeros((ny, nx), bool)
    for _, _, _, bb in placed:
        fill(M, bb)
    R = np.zeros((ny, nx), bool)
    # row ends carry fixed endcaps (no cells): trim them so 1-2 site strips beside a macro halo
    # are not counted as free
    ec = 2.0
    for x, y, xe in d['row_spans']:
        if xe - x > 2 * ec:
            fill(R, (x + ec, y, xe - ec, y + rh))
    B = np.zeros((ny, nx), bool)
    for bb in d['blockages']:
        fill(B, bb)
    free = R & ~M & ~B
    O = np.zeros((ny, nx), bool)
    for bb in open_rects:
        fill(O, bb)
    um2 = res * res
    def report(kind, mask, minarea, text):
        lab, sizes = _components(mask)
        n = 0
        for k in sorted(range(1, len(sizes)), key=lambda k: -sizes[k]):
            if sizes[k] * um2 < minarea:
                continue
            ys, xs = np.nonzero(lab == k)
            box = (x0c + xs.min() * res, y0c + ys.min() * res, x0c + (xs.max() + 1) * res, y0c + (ys.max() + 1) * res)
            if n < 12:
                viol.append(f'{kind}: {text} — {sizes[k] * um2:,.0f} um^2 at x {box[0]:.0f}..{box[2]:.0f} y {box[1]:.0f}..{box[3]:.0f}')
            n += 1
        if n > 12:
            viol.append(f'{kind}: ... {n - 12} more')
        return n
    # channel: closing of macros + the outside of the core (pad), at macro_channel
    pad = int(chan / res) + 2
    Mp = np.pad(M, pad, constant_values=True)
    r = int(np.ceil(chan / 2 / res))
    C = ~_dilate(~_dilate(Mp, r), r)
    C = C[pad:-pad, pad:-pad] & ~M
    report('channel', free & C & ~O, 4 * rh * rh,
           'rows between macros / between a macro and the core edge with no placement blockage (logic channel)')
    # main logic area: free rows farther than macro_channel from every macro and the core edge
    far = free & ~_dilate(Mp, int(chan / res))[pad:-pad, pad:-pad]
    if far.sum() == 0:
        info.append('no free area farther than macro_channel from the macros (behind / island checks skipped)')
        return viol, info
    lab, sizes = _components(free)
    main = max(set(lab[far].tolist()) - {0}, key=lambda k: sizes[k])
    isl = free & (lab != main) & (lab != 0) & ~C & ~O
    report('island', isl, 50 * 50,
           'free rows cut off from the main logic area by macros / blockages')
    # behind: line from each free cell to the main area centroid crosses a macro
    ys, xs = np.nonzero(far & (lab == main))
    cy, cx = ys.mean(), xs.mean()
    step = max(1, int(5 / res))
    fy, fx = np.nonzero(free[::step, ::step]); fy *= step; fx *= step
    hit = np.zeros(len(fy), bool)
    for t in np.linspace(0.02, 0.98, 80):
        py = np.clip(np.round(fy + t * (cy - fy)).astype(int), 0, ny - 1)
        px = np.clip(np.round(fx + t * (cx - fx)).astype(int), 0, nx - 1)
        hit |= M[py, px]
    Bh = np.zeros((ny, nx), bool)
    Bh[fy[hit], fx[hit]] = True
    Bh = _dilate(Bh, step) & free & ~C & ~isl & ~O
    report('behind', Bh, 50 * 50, 'free rows behind a macro as seen from the logic (pocket at the edge / beside a macro)')
    info.append(f'free row area {free.sum() * um2 / 1e6:.3f} mm^2, main logic area {sizes[main] * um2 / 1e6:.3f} mm^2 '
                f'(centroid {x0c + cx * res:.0f}, {y0c + cy * res:.0f})')
    return viol, info


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('run')
    ap.add_argument('--inputs', required=True)
    ap.add_argument('--floorplan-node', default='floorplan1')
    ap.add_argument('--powerplan-node', default='powerplan1')
    ap.add_argument('-o', '--output')
    a = ap.parse_args()
    with open(a.inputs) as f:
        inp = json.load(f)
    try:
        doc = check(a.run, inp, a.floorplan_node, a.powerplan_node)
    except ValueError as e:
        sys.exit(str(e))
    viol, info = doc['violations'], doc['info']
    print(f"fp_check: {doc['verdict']} — {doc['macros']} macro(s), {doc['pins']} pins, {len(viol)} violation(s)", file=sys.stderr)
    for v in viol[:30]:
        print(f'  x {v}', file=sys.stderr)
    for i in info:
        print(f'  - {i}', file=sys.stderr)
    out = json.dumps(doc, indent=1)
    if a.output:
        with open(a.output, 'w') as f:
            f.write(out + '\n')
    else:
        print(out)
    sys.exit(0 if not viol else 2)


def check(run, inp, fpn='floorplan1', ppn='powerplan1'):
    """The rule-check document of one candidate (inp = the fp_inputs document)."""
    run = os.path.abspath(run)
    order = ((('export_data1', 'final.def'),) if fpn == 'floorplan1' else ()) + \
        ((ppn, 'powerplan.def'), (fpn, 'floorplan.def'))
    deff = next((p for p in [os.path.join(run, 'work', 'FP', n, 'outputs', f) for n, f in order]
                 if os.path.isfile(p)), '')
    if not deff:
        raise ValueError(f'fp_check: no floorplan DEF under {run}/work/FP/')
    d = read_def(deff)
    uc = tcl_sets(os.path.join(run, 'setup', 'user_config.tcl'))
    # the override files the floorplan node sourced, in cascade order (last writer wins)
    cfg = os.path.join(run, 'work', 'FP', fpn, 'run', 'config.tcl')
    if os.path.isfile(cfg):
        # generate_setup inlines each override file under "# override_config_<level> - CONFIG VARIABLES - <path>"
        for m in re.finditer(r'^#\s*override_config\S*\s+-\s+CONFIG VARIABLES\s+-\s+(\S+\.tcl)\s*$', open(cfg, errors='replace').read(), re.M):
            uc.update(tcl_sets(m.group(1).replace('$RUN_DIR', run).replace('${RUN_DIR}', run)))
    fpd = inp['fp_defaults']
    key = lambda k: uc.get(f'fp({k})', fpd.get(k, ''))
    t = inp['tech']
    sw, rh = t['site_width'], t['row_height']
    snap = max([l['pitch_um'] for l in t.get('routing_layers', []) if l['layer'] != 'met5'] or [0.4]) / 2 + 1e-3
    halo, chan = float(key('oss,macro,halo') or 10), float(key('oss,fp,macro_channel') or 60)
    die = d['die']
    xs = sorted({x for x, y in d['rows']}); ys = sorted({y for x, y in d['rows']})
    core = [min(xs), min(ys), die[2] - min(xs), max(ys) + rh] if d['rows'] else die
    viol, info = [], []
    macros = {m['master']: m for m in inp['macros'] if m.get('size')}
    placed = []
    for name, c in d['comps'].items():
        m = macros.get(c['master'])
        if not m:
            continue
        w, h = m['size']
        x0, y0, x1, y1 = c['x'], c['y'], c['x'] + w, c['y'] + h
        placed.append((name, m, c, [x0, y0, x1, y1]))
        if c['orient'] not in ('N', 'S', 'FN', 'FS', 'R0', 'R180', 'MX', 'MY'):
            viol.append(f'{name}: orientation {c["orient"]}')
        if x0 < core[0] - 1e-3 or y0 < core[1] - 1e-3 or x1 > core[2] + 1e-3 or y1 > core[3] + 1e-3:
            viol.append(f'{name}: outside the core {core}')
        # place_macro snaps macro pins onto routing tracks (up to half the pitch of the pins' layer:
        # 0.34 um on met3, 0.46 um on met4): those are the placer's, not the floorplan's
        dx = abs(round((x0 - core[0]) / sw) * sw - (x0 - core[0]))
        dy = abs(round((y0 - core[1]) / rh) * rh - (y0 - core[1]))
        if dx > snap:
            viol.append(f'{name}: x {x0} off the site grid ({sw})')
        elif dx > 1e-3:
            info.append(f'{name}: x {x0} placer track snap {dx:.3f} um')
        if dy > snap and not m.get('dl2'):
            viol.append(f'{name}: y {y0} off the row grid ({rh})')
        elif dy > 1e-3 and not m.get('dl2'):
            info.append(f'{name}: y {y0} placer track snap {dy:.3f} um')
        if m.get('dl2') and t.get('rail_pitch') and abs(round(y0 / t['rail_pitch']) * t['rail_pitch'] - y0) > 1e-3:
            viol.append(f'{name}: DL2 y {y0} not on the rail pitch {t["rail_pitch"]}')
        # pins face the logic: the side carrying most signal pins must not lie on the die edge
        if m.get('pin_sides'):
            o = {'N': 'R0', 'S': 'R180', 'FN': 'MY', 'FS': 'MX'}.get(c['orient'], c['orient'])
            side = orient_side(max(m['pin_sides'], key=m['pin_sides'].get), o)
            edge = {'left': x0 - core[0], 'right': core[2] - x1, 'bottom': y0 - core[1], 'top': core[3] - y1}[side]
            if edge < halo:
                viol.append(f'{name}: pins ({side}) face the core edge ({edge:.1f} um) — they must face the logic')
            else:
                info.append(f'{name}: pins face {side}, {edge:.1f} um of logic beyond')
    # fp(oss,macro,open_channels) stacked: channels between vertically stacked macros (x overlap,
    # gap <= macro_channel) are open for cells — the flow leaves them without a soft blockage
    open_rects = []
    if 'stacked' in tcl_list(key('oss,macro,open_channels')):
        for i in range(len(placed)):
            for j in range(i + 1, len(placed)):
                a_, b_ = placed[i][3], placed[j][3]
                ox0, ox1 = max(a_[0], b_[0]), min(a_[2], b_[2])
                lo, hi = (a_, b_) if a_[3] <= b_[1] else (b_, a_) if b_[3] <= a_[1] else (None, None)
                if ox1 > ox0 and lo and 0 < hi[1] - lo[3] <= chan:
                    r = (ox0, lo[3], ox1, hi[1])
                    # only facing neighbours: no third macro inside the channel
                    if not any(k not in (i, j) and pk[3][2] > r[0] and pk[3][0] < r[2] and pk[3][3] > r[1] and pk[3][1] < r[3]
                               for k, pk in enumerate(placed)):
                        open_rects.append(r)
        info.append(f'{len(open_rects)} stacked channel(s) open for cells (fp(oss,macro,open_channels) stacked)')
    for i in range(len(placed)):
        for j in range(i + 1, len(placed)):
            a_, b_ = placed[i][3], placed[j][3]
            gx = max(b_[0] - a_[2], a_[0] - b_[2]); gy = max(b_[1] - a_[3], a_[1] - b_[3])
            if gx < 0 and gy < 0:
                viol.append(f'{placed[i][0]} overlaps {placed[j][0]}')
            elif max(gx, gy) < chan and min(gx, gy) < 0:
                if 'edge' in tcl_list(key('oss,macro,blockage_sides')):
                    # user rule: gaps only as wide as the pins need, kept free of logic by a
                    # (soft) blockage — the gap must be covered by one
                    gap = ([a_[2], max(a_[1], b_[1]), b_[0], min(a_[3], b_[3])] if b_[0] >= a_[2] else
                           [b_[2], max(a_[1], b_[1]), a_[0], min(a_[3], b_[3])] if a_[0] >= b_[2] else
                           [max(a_[0], b_[0]), a_[3], min(a_[2], b_[2]), b_[1]] if b_[1] >= a_[3] else
                           [max(a_[0], b_[0]), b_[3], min(a_[2], b_[2]), a_[1]])
                    cx, cy = (gap[0] + gap[2]) / 2, (gap[1] + gap[3]) / 2
                    # a gap under 2 x halo has no rows left (tapcell's halo cut them): nothing to block
                    rows_in = any(x0r <= cx <= x1r and gap[1] - 1e-3 <= yr and yr + rh <= gap[3] + 1e-3
                                  if gap[3] - gap[1] < gap[2] - gap[0] else
                                  yr <= cy <= yr + rh and x0r < gap[2] and x1r > gap[0]
                                  for x0r, yr, x1r in d['row_spans'])
                    is_open = any(abs(o[0] - gap[0]) < 1 and abs(o[1] - gap[1]) < 1 and abs(o[2] - gap[2]) < 1 and abs(o[3] - gap[3]) < 1
                                  for o in open_rects)
                    if rows_in and not is_open and not any(b[0] - 1 <= cx <= b[2] + 1 and b[1] - 1 <= cy <= b[3] + 1 for b in d['blockages']):
                        viol.append(f'{placed[i][0]} / {placed[j][0]}: {max(gx, gy):.1f} um gap not blocked (logic channel)')
                    else:
                        info.append(f'{placed[i][0]} / {placed[j][0]}: {max(gx, gy):.1f} um route-only gap')
                else:
                    viol.append(f'{placed[i][0]} / {placed[j][0]}: channel {max(gx, gy):.1f} um < {chan}')
    sides = tcl_list(key('oss,macro,blockage_sides'))
    for name, m, c, bb in placed:
        if sides == ['edge']:
            # edge mode: every core edge within macro_channel of the macro is blocked
            near = [s for s, room in (('left', bb[0] - core[0]), ('right', core[2] - bb[2]),
                                      ('bottom', bb[1] - core[1]), ('top', core[3] - bb[3])) if 1 < room <= chan]
        else:
            near = sides
        for s in near:
            touch = [b for b in d['blockages'] if
                     (s == 'left' and abs(b[2] - bb[0]) <= halo + 3 and b[0] < bb[0]) or
                     (s == 'right' and abs(b[0] - bb[2]) <= halo + 3 and b[2] > bb[2]) or
                     (s == 'bottom' and abs(b[3] - bb[1]) <= halo + 3 and b[1] < bb[1]) or
                     (s == 'top' and abs(b[1] - bb[3]) <= halo + 3 and b[3] > bb[3])]
            room = {'left': bb[0] - core[0], 'right': core[2] - bb[2], 'bottom': bb[1] - core[1], 'top': core[3] - bb[3]}[s]
            # a strip without placement rows takes no cells: blocked by construction
            span = {'left': (bb[1], bb[3]), 'right': (bb[1], bb[3]), 'bottom': (core[1], bb[1]), 'top': (bb[3], core[3])}[s]
            xr = {'left': (core[0], bb[0]), 'right': (bb[2], core[2]), 'bottom': (bb[0], bb[2]), 'top': (bb[0], bb[2])}[s]
            rows_in = [1 for x, y, xe in d['row_spans'] if span[0] - 1e-3 <= y and y + rh <= span[1] + 1e-3
                       and x < xr[1] - 1e-3 and xe > xr[0] + 1e-3]
            if not touch and room > 1 and rows_in:
                viol.append(f'{name}: no placement blockage on its {s} side')
    if placed:
        av, ai = area_checks(d, placed, core, rh, halo, chan, open_rects=open_rects)
        viol += av; info += ai
    # pins
    groups = [(tcl_list(g)[0].split(':')[0], tcl_list(g)[1:]) for g in tcl_list(key('oss,pins,constraints'))]
    region = (key('oss,pins,region') or '').split(':')[0]
    edge_of = lambda x, y: min((('left', x - die[0]), ('right', die[2] - x), ('bottom', y - die[1]), ('top', die[3] - y)),
                                key=lambda e: e[1])
    for p, xy in d['pins'].items():
        if xy is None:
            viol.append(f'pin {p}: not placed'); continue
        side, dist = edge_of(*xy)
        if dist > 1.0:
            viol.append(f'pin {p}: not on the die edge ({dist:.2f} um)'); continue
        want = next((s for s, gl in groups if any(fnmatch.fnmatchcase(p, g) for g in gl)), region)
        if want and want != side:
            viol.append(f'pin {p}: on {side}, constraint wants {want}')
    # flow reports
    for rpt, pat, okv in (('check_floorplan_rules.rpt', r'Floorplan rule violations\s*:\s*(\d+)', '0'),):
        f = [x for n in (ppn, fpn) for x in glob.glob(os.path.join(run, 'work', 'FP', n, 'reports', rpt))]
        if f:
            m = re.search(pat, open(f[0]).read())
            if m and m.group(1) != okv:
                viol.append(f'{rpt}: {m.group(0)}')
    ch = [x for n in (ppn, fpn) for x in glob.glob(os.path.join(run, 'work', 'FP', n, 'reports', 'report_design.rpt'))]
    if ch:
        m = re.search(r'Min Macro Channel Width\s*:\s*(\S+)', open(ch[0]).read())
        if m:
            info.append(f'flow Min Macro Channel Width : {m.group(1)}')
    npins = len(d['pins'])
    if len(viol) > 40:
        viol = viol[:40] + [f'... {len(viol) - 40} more']
    doc = {'run': run, 'floorplan_node': fpn, 'powerplan_node': ppn, 'def': deff, 'die': die, 'core': core, 'macros': len(placed), 'pins': npins,
           'verdict': 'PASS' if not viol else 'FAIL', 'violations': viol, 'info': info}
    return doc


if __name__ == '__main__':
    main()
