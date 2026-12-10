#!/usr/bin/env python3
"""Partition / placement candidates of a chip top's child blocks in its FIXED die.

    fce_plan.py <fce_inputs.json> <connectivity.json> [-n 4] [--grid 120] [--channel-usage 0.5]
                [--aspects 0.5,1,2] [--ft-ratio 0.5] [--layer met2] [--write <work dir>] [-o plan.json]

Children are hard macros of the top (DL2 children: R0, y on the rail pitch; others
R0 / MX / MY / R180). Sizes: the LEF (hardened child, fixed) or, for a child
without one (or one the user allowed to resize), the core its utilization needs
(fce_inputs required_core_um2) at --aspects, plus its core margin.
Candidates follow the macro rules: blocks at the core edges (edge strip = the
halo), bands of aligned blocks (rows along the bottom / top edge or columns along
the left / right edge, no stagger), spacing only where routes need it (gap = halo,
widened to the channel the routes through it need at --channel-usage of the
routing tracks), the rest of the core = one logic region for the top's glue.
Families x block orders (all orders up to 6 blocks, connectivity-greedy orders
beyond) x band variants (packed to one end, split to both ends); a quick
weighted-wirelength screen keeps the best, which are then routed on a coarse
grid (BFS around the blocks: route length, pin sides, channel load, detours /
feedthrough needs) and timed (fce_timing: repeated wire delay vs the budget).
Rank: rules PASS, then timing failures, channel overflow, weighted wirelength
(sum of bus weight x route length; weight from fce_connect).
--write: <dir>/macro_placement_<cand>.tcl (place_macro lines, -exact) per candidate.
"""
import argparse
import collections
import itertools
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fce_timing  # noqa: E402

SIDES = ('left', 'right', 'bottom', 'top')


# ── geometry ───────────────────────────────────────────────────────────────
def gap_xy(a, b):
    """(dx, dy) separation of two rects (0 where the projections overlap)."""
    return max(0.0, b[0] - a[2], a[0] - b[2]), max(0.0, b[1] - a[3], a[1] - b[3])


def overlaps(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def closest_points(a, b):
    """Closest points of two rects (on their boundaries)."""
    def axis(a0, a1, b0, b1):
        if a1 < b0:
            return a1, b0
        if b1 < a0:
            return a0, b1
        m = (max(a0, b0) + min(a1, b1)) / 2
        return m, m
    ax, bx = axis(a[0], a[2], b[0], b[2])
    ay, by = axis(a[1], a[3], b[1], b[3])
    return (ax, ay), (bx, by)


def seg_hits(p, q, r):
    """Does the axis-parallel segment p-q pass through the inside of rect r?"""
    x0, x1 = sorted((p[0], q[0]))
    y0, y1 = sorted((p[1], q[1]))
    return x0 < r[2] and r[0] < x1 + (1e-9 if x0 == x1 else 0) and y0 < r[3] and r[1] < y1 + (1e-9 if y0 == y1 else 0) \
        and not (x0 == x1 and (x0 <= r[0] or x0 >= r[2])) and not (y0 == y1 and (y0 <= r[1] or y0 >= r[3]))


def side_of(rect, pt):
    x, y = pt
    d = {'left': rect[0] - x, 'right': x - rect[2], 'bottom': rect[1] - y, 'top': y - rect[3]}
    return max(d, key=d.get)


def snap_up(v, base, step):
    return base + math.ceil((v - base) / step - 1e-9) * step if step else v


def snap_down(v, base, step):
    return base + math.floor((v - base) / step + 1e-9) * step if step else v


# ── blocks ─────────────────────────────────────────────────────────────────
def block_sizes(inp, aspect):
    """[{inst, master, w, h, dl2, sizing}] for one aspect choice (planned / resizable children)."""
    out = []
    for c in inp['children']:
        if not c.get('inst'):
            continue
        if c['sizing'] == 'fixed (LEF)':
            w, h = c['lef_size']
        elif c['sizing'] == 'fixed (uc die_area)':
            d = c['uc_die']
            w, h = d[2] - d[0], d[3] - d[1]
        else:
            a = c.get('required_core_um2')
            m = c.get('core_margin')
            if not a or m is None:
                raise ValueError(f'fce_plan: {c["master"]} has no LEF and no required area '
                                 '(fp(oss,fp,core_utilization) / SYNTH std area / core margin missing) — ask the user')
            w = math.sqrt(a / aspect) + 2 * m          # aspect = H / W of the core
            h = math.sqrt(a * aspect) + 2 * m
            t = inp['tech']
            w, h = snap_up(w, 0, t['site']), snap_up(h, 0, t['row'])
        for inst in (c['insts'] or [c['inst']]):
            out.append({'inst': inst, 'master': c['master'], 'w': w, 'h': h, 'dl2': c['dl2'], 'sizing': c['sizing']})
    return out


class Packer(object):
    def __init__(self, inp, gaps):
        self.core = inp['core']
        t = inp['tech']
        self.site, self.row, self.pitch = t['site'], t['row'], t['rail_pitch']
        self.halo = inp['halo']
        self.strip = inp['halo']                     # edge strip = the halo keep-out
        self.gaps = gaps                             # {frozenset(a, b): um} widened gaps

    def gap(self, a, b):
        return max(self.halo, self.gaps.get(frozenset((a, b)), 0.0))

    def y_at(self, b, y, up):
        if b['dl2'] and self.pitch:
            return (snap_up if up else snap_down)(y, 0.0, self.pitch)
        return (snap_up if up else snap_down)(y, self.core[1], self.row)

    def x_at(self, x, up):
        return (snap_up if up else snap_down)(x, self.core[0], self.site)

    def bands(self, order, blocks, horizontal):
        """Split an order into bands that fit the core length (rows if horizontal)."""
        lim = (self.core[2] - self.core[0]) if horizontal else (self.core[3] - self.core[1])
        bands, cur, used = [], [], 2 * self.strip
        for name in order:
            b = blocks[name]
            ln = b['w'] if horizontal else b['h']
            add = ln + (self.gap(cur[-1], name) if cur else 0.0)
            if cur and used + add > lim:
                bands.append(cur)
                cur, used = [], 2 * self.strip
                add = ln
            cur.append(name)
            used += add
        if cur:
            bands.append(cur)
        return bands

    def place(self, order, blocks, horizontal, variant):
        """{inst: rect} or None (does not fit). variant: ('start'|'end'|'split', k)."""
        c = self.core
        bands = self.bands(order, blocks, horizontal)
        rects = {}
        lo_extent = c[1] if horizontal else c[0]          # top of the band(s) stacked from the low edge
        for bi, band in enumerate(bands):
            edge = 'lo' if bi == 0 else 'hi' if bi == 1 else 'mid'   # bottom / left, top / right, interior
            kind, k = variant if bi == 0 else ('start', 0)
            if kind == 'split' and 0 < k < len(band):
                groups = [(band[:k], 'start'), (band[k:], 'end')]
            else:
                groups = [(band, 'end' if kind == 'end' else 'start')]
            mid_base = lo_extent + self.halo
            for grp, end in groups:
                ln = lambda n: blocks[n]['w'] if horizontal else blocks[n]['h']  # noqa: E731
                pos = (c[0] if horizontal else c[1]) + self.strip
                if end == 'end':
                    tot = sum(ln(n) for n in grp) + sum(self.gap(x, y) for x, y in zip(grp, grp[1:]))
                    pos = (c[2] if horizontal else c[3]) - self.strip - tot
                prev = None
                for name in grp:
                    b = blocks[name]
                    if prev is not None:
                        pos += self.gap(prev, name)
                    if horizontal:
                        x0 = self.x_at(pos, True)
                        y0 = self.y_at(b, c[1] + self.strip, True) if edge == 'lo' else \
                            self.y_at(b, c[3] - self.strip - b['h'], False) if edge == 'hi' else \
                            self.y_at(b, mid_base, True)
                        r = [x0, y0, x0 + b['w'], y0 + b['h']]
                        pos = r[2]
                    else:
                        y0 = self.y_at(b, pos, True)
                        x0 = self.x_at(c[0] + self.strip, True) if edge == 'lo' else \
                            self.x_at(c[2] - self.strip - b['w'], False) if edge == 'hi' else \
                            self.x_at(mid_base, True)
                        r = [x0, y0, x0 + b['w'], y0 + b['h']]
                        pos = r[3]
                    rects[name] = r
                    prev = name
            if edge != 'hi':
                lo_extent = max([rects[n][3] if horizontal else rects[n][2] for n in band] + [lo_extent])
        for n, r in rects.items():
            if r[0] < c[0] - 1e-6 or r[1] < c[1] - 1e-6 or r[2] > c[2] + 1e-6 or r[3] > c[3] + 1e-6:
                return None
        for a, b in itertools.combinations(rects, 2):
            dx, dy = gap_xy(rects[a], rects[b])
            if max(dx, dy) < self.halo - 1e-6:
                return None
        return rects


# ── routing grid ───────────────────────────────────────────────────────────
class Grid(object):
    def __init__(self, die, rects, n):
        self.x0, self.y0 = die[0], die[1]
        self.g = max(die[2] - die[0], die[3] - die[1]) / float(n)
        self.nx = max(int(math.ceil((die[2] - die[0]) / self.g)), 1)
        self.ny = max(int(math.ceil((die[3] - die[1]) / self.g)), 1)
        self.owner = {}
        for name, r in rects.items():
            i0, i1 = self.ix(r[0]), self.ix(r[2])
            j0, j1 = self.iy(r[1]), self.iy(r[3])
            marked = False
            for i in range(i0, i1 + 1):
                for j in range(j0, j1 + 1):
                    cx, cy = self.center(i, j)
                    if r[0] < cx < r[2] and r[1] < cy < r[3]:
                        self.owner[(i, j)] = name
                        marked = True
            if not marked:
                self.owner[(self.ix((r[0] + r[2]) / 2), self.iy((r[1] + r[3]) / 2))] = name

    def ix(self, x):
        return min(max(int((x - self.x0) / self.g), 0), self.nx - 1)

    def iy(self, y):
        return min(max(int((y - self.y0) / self.g), 0), self.ny - 1)

    def center(self, i, j):
        return self.x0 + (i + 0.5) * self.g, self.y0 + (j + 0.5) * self.g

    def free(self, c):
        return 0 <= c[0] < self.nx and 0 <= c[1] < self.ny and c not in self.owner

    def ring(self, name):
        out = set()
        for (i, j), o in self.owner.items():
            if o != name:
                continue
            for c in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                if self.free(c):
                    out.add(c)
        return out

    def edge_cells(self):
        out = set()
        for i in range(self.nx):
            out.update({(i, 0), (i, self.ny - 1)})
        for j in range(self.ny):
            out.update({(0, j), (self.nx - 1, j)})
        return {c for c in out if self.free(c)}

    def bfs(self, srcs, dsts):
        """Shortest 4-connected path over free cells: [cells] or None."""
        if not srcs or not dsts:
            return None
        prev = {c: None for c in srcs}
        q = collections.deque(srcs)
        while q:
            c = q.popleft()
            if c in dsts:
                path = [c]
                while prev[path[-1]] is not None:
                    path.append(prev[path[-1]])
                return path[::-1]
            i, j = c
            for n in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                if n not in prev and self.free(n):
                    prev[n] = c
                    q.append(n)
        return None


def _edge_point(die, pt):
    """The die-edge side nearest a point and the point projected on it."""
    d = {'left': pt[0] - die[0], 'right': die[2] - pt[0], 'bottom': pt[1] - die[1], 'top': die[3] - pt[1]}
    s = min(d, key=d.get)
    return s, ((die[0] if s == 'left' else die[2] if s == 'right' else pt[0]),
               (die[1] if s == 'bottom' else die[3] if s == 'top' else pt[1]))


def route(inp, conn, rects, grid_n):
    """Per bus: route length (around blocks), direct length, pin sides / points, crossing blocks."""
    die = inp['die']
    G = Grid(die, rects, grid_n)
    rings = {n: G.ring(n) for n in rects}
    edge = G.edge_cells()
    out = []
    for b in conn['buses']:
        s, d = b['src'], b['dst']
        sio, dio = s.startswith('IO:'), d.startswith('IO:')
        if sio and dio:
            continue
        if (not sio and s not in rects) or (not dio and d not in rects):
            continue                                        # top glue: traced through, not placed
        r = {'bus': b['id'], 'src': s, 'dst': d, 'bits': b['bits'], 'weight': b['weight']}
        if sio or dio:
            blk = d if sio else s
            path = G.bfs(rings[blk], edge)
            cp_blk = None
            if path:
                start = G.center(*path[0])
                end = G.center(*path[-1])
                side_b = side_of(rects[blk], start)
                io_side, _ = _edge_point(die, end)
                r['length_um'] = round((len(path) - 1) * G.g + G.g / 2, 1)
                rb = rects[blk]                        # IO groups centre on the block side; the IO pin faces it
                cp_blk = _proj(rb, side_b, ((rb[0] + rb[2]) / 2, (rb[1] + rb[3]) / 2))
                io_pt = (min(max(cp_blk[0], die[0]), die[2]) if io_side in ('bottom', 'top') else
                         (die[0] if io_side == 'left' else die[2]),
                         min(max(cp_blk[1], die[1]), die[3]) if io_side in ('left', 'right') else
                         (die[1] if io_side == 'bottom' else die[3]))
            else:
                side_b, io_side, io_pt, r['length_um'] = None, None, None, None
            r['direct_um'] = round(min(rects[blk][0] - die[0], die[2] - rects[blk][2], rects[blk][1] - die[1],
                                       die[3] - rects[blk][3]), 1)
            ends = {blk: (side_b, cp_blk), ('IO:' + (s[3:] if sio else d[3:])): (io_side, io_pt)}
        else:
            pa, pb = closest_points(rects[s], rects[d])
            r['direct_um'] = round(abs(pa[0] - pb[0]) + abs(pa[1] - pb[1]), 1)
            best = None                                     # blocks the straight (L-shaped) route crosses
            for corner in ((pb[0], pa[1]), (pa[0], pb[1])):
                hit = [n for n in rects if n not in (s, d) and
                       (seg_hits(pa, corner, rects[n]) or seg_hits(corner, pb, rects[n]))]
                if best is None or len(hit) < len(best[0]):
                    best = (hit, corner)
            r['crossing'] = best[0]
            r['l_corner'] = [round(v, 1) for v in best[1]]
            r['pa'], r['pb'] = [round(v, 1) for v in pa], [round(v, 1) for v in pb]
            if not best[0]:                                 # straight across: pins on the facing sides
                path = l_cells(G, pa, best[1], pb)
                r['length_um'] = r['direct_um']
                ends = {s: (_facing(rects[s], rects[d]), pa), d: (_facing(rects[d], rects[s]), pb)}
            else:                                           # around the blocks in the way (channels)
                path = G.bfs(rings[s], rings[d])
                if path:
                    st, en = G.center(*path[0]), G.center(*path[-1])
                    sa, sb = side_of(rects[s], st), side_of(rects[d], en)
                    r['length_um'] = round(max((len(path) - 1) * G.g, r['direct_um']), 1)
                    ends = {s: (sa, _proj(rects[s], sa, st)), d: (sb, _proj(rects[d], sb, en))}
                else:
                    r['length_um'] = None
                    ends = {s: (None, pa), d: (None, pb)}
            r['detour_um'] = round(r['length_um'] - r['direct_um'], 1) if r['length_um'] is not None else None
        r['ends'] = {k: {'side': v[0], 'pt': [round(x, 1) for x in v[1]] if v[1] else None} for k, v in ends.items()}
        r['path'] = path or []
        out.append(r)
    return out, G


def _facing(a, b):
    """The side of rect a that faces rect b."""
    dx, dy = gap_xy(a, b)
    if dx >= dy:
        return 'right' if b[0] >= a[2] else 'left'
    return 'top' if b[1] >= a[3] else 'bottom'


def l_cells(G, p, corner, q):
    """Grid cells along the L-shaped route p -> corner -> q."""
    out = []
    for a, b in ((p, corner), (corner, q)):
        i0, j0, i1, j1 = G.ix(a[0]), G.iy(a[1]), G.ix(b[0]), G.iy(b[1])
        if j0 == j1:
            step = 1 if i1 >= i0 else -1
            cells = [(i, j0) for i in range(i0, i1 + step, step)]
        else:
            step = 1 if j1 >= j0 else -1
            cells = [(i0, j) for j in range(j0, j1 + step, step)]
        for c in cells:
            if not out or out[-1] != c:
                out.append(c)
    return out


def _proj(rect, side, pt):
    x = min(max(pt[0], rect[0]), rect[2])
    y = min(max(pt[1], rect[1]), rect[3])
    if side == 'left':
        x = rect[0]
    elif side == 'right':
        x = rect[2]
    elif side == 'bottom':
        y = rect[1]
    elif side == 'top':
        y = rect[3]
    return (x, y)


def tracks_per_um(inp):
    """{'H': tracks/um, 'V': tracks/um} over the routing layers (tech routing_layers pitches)."""
    out = {'H': 0.0, 'V': 0.0}
    for l in inp['tech']['routing_layers']:
        if l.get('pitch_um') and l.get('dir') in out:
            out[l['dir']] += 1.0 / l['pitch_um']
    if not out['H'] or not out['V']:
        raise ValueError('fce_plan: no H / V routing layer pitches (tech routing layers / tracks file)')
    return out


def channel_load(routes, G, inp, usage):
    """Overflowing grid cells: bits per direction vs g x tracks/um x usage."""
    tpu = tracks_per_um(inp)
    cap = {k: G.g * v * usage for k, v in tpu.items()}
    load = collections.Counter()
    for r in routes:
        p = r.get('path') or []
        for a, b in zip(p, p[1:]):
            dirn = 'H' if a[1] == b[1] else 'V'
            load[(a, dirn)] += r['bits']
            load[(b, dirn)] += r['bits']
    over = [{'cell': list(G.center(*c)), 'dir': d, 'bits': n, 'cap': round(cap[d], 1)}
            for (c, d), n in load.items() if n / 2.0 > cap[d]]
    return over, cap


def widen_gaps(rects, routes, G, inp, usage, gaps):
    """Gaps between neighbouring blocks that the routes through them need wider (bits / (tracks/um x usage))."""
    tpu = tracks_per_um(inp)
    changed = False
    for a, b in itertools.combinations(rects, 2):
        ra, rb = rects[a], rects[b]
        dx, dy = gap_xy(ra, rb)
        if dx > 0 and dy == 0:              # side by side: a vertical channel
            lo, hi = min(ra[2], rb[2]), max(ra[0], rb[0])
            y0, y1 = max(ra[1], rb[1]), min(ra[3], rb[3])
            cells = {(i, j) for i in range(G.ix(lo), G.ix(hi) + 1) for j in range(G.iy(y0), G.iy(y1) + 1)}
            along, dirn = 'V', tpu['V']
        elif dy > 0 and dx == 0:            # stacked: a horizontal channel
            lo, hi = min(ra[3], rb[3]), max(ra[1], rb[1])
            x0, x1 = max(ra[0], rb[0]), min(ra[2], rb[2])
            cells = {(i, j) for j in range(G.iy(lo), G.iy(hi) + 1) for i in range(G.ix(x0), G.ix(x1) + 1)}
            along, dirn = 'H', tpu['H']
        else:
            continue
        bits = 0
        for r in routes:
            p = r.get('path') or []
            if any(c in cells and ((along == 'V' and a_[0] == c[0]) or (along == 'H' and a_[1] == c[1]))
                   for c, a_ in zip(p[1:], p)):
                bits += r['bits']
        need = bits / (dirn * usage)
        cur = max(dx, dy)
        if need > cur + 1e-6 and need > gaps.get(frozenset((a, b)), 0.0) + 1e-6:
            gaps[frozenset((a, b))] = math.ceil(need)
            changed = True
    return changed


# ── rules ──────────────────────────────────────────────────────────────────
def largest_free_rect(G):
    """Largest empty rectangle (um^2) on the grid (histogram method)."""
    h = [0] * G.nx
    best = 0
    for j in range(G.ny):
        for i in range(G.nx):
            h[i] = h[i] + 1 if G.free((i, j)) else 0
        st = []
        for i in range(G.nx + 1):
            cur = h[i] if i < G.nx else 0
            start = i
            while st and st[-1][1] >= cur:
                start, hh = st.pop()
                best = max(best, hh * (i - start))
            st.append((start, cur))
    return best * G.g * G.g


def _between(r, m, side):
    """Does rect m lie between rect r's side and the core edge on that side?"""
    if side in ('left', 'right'):
        if m[3] <= r[1] or m[1] >= r[3]:
            return False
        return m[2] <= r[0] if side == 'left' else m[0] >= r[2]
    if m[2] <= r[0] or m[0] >= r[2]:
        return False
    return m[3] <= r[1] if side == 'bottom' else m[1] >= r[3]


def rules(inp, rects, blocks, G):
    out = []
    c, halo, chan = inp['core'], inp['halo'], inp['macro_channel']
    t = inp['tech']
    for n, r in rects.items():
        b = blocks[n]
        if b['dl2'] and t['rail_pitch']:
            off = r[1] / t['rail_pitch'] - round(r[1] / t['rail_pitch'])
            if abs(off) > 1e-6:
                out.append(('FAIL', f'{n}: DL2 y {r[1]:g} not on the rail pitch {t["rail_pitch"]:g}'))
        dist = min(r[0] - c[0], c[2] - r[2], r[1] - c[1], c[3] - r[3])
        snap = max(t['site'], t['row'], t['rail_pitch'] or 0)
        if dist > inp['halo'] + snap + 1e-6:
            out.append(('WARN', f'{n}: {dist:.0f} um from the core edge (macros go to the die edge; interior band)'))
        for side, gap in (('left', r[0] - c[0]), ('right', c[2] - r[2]), ('bottom', r[1] - c[1]), ('top', c[3] - r[3])):
            blocked = any(m != n and _between(r, rects[m], side) for m in rects)
            if not blocked and inp['halo'] + snap + 1e-6 < gap < 4 * chan:
                out.append(('WARN', f'{n}: {gap:.0f} um pocket between its {side} side and the core edge '
                                    '(logic area beside a band at the edge — move it to the edge strip)'))
    for a, b in itertools.combinations(rects, 2):
        dx, dy = gap_xy(rects[a], rects[b])
        g = max(dx, dy)
        if (dx == 0 or dy == 0) and g > chan + 1e-6 and g < 4 * chan:
            out.append(('WARN', f'{a} / {b}: {g:.0f} um apart > macro_channel {chan:g} — a logic channel unless '
                                'fp(oss,fp,macro_channel) of this candidate covers it'))
    free = largest_free_rect(G)
    need = inp.get('top_logic_um2')
    if need is not None and free < need:
        out.append(('FAIL', f'top logic needs {need:.0f} um2, the largest free region is {free:.0f} um2'))
    for ch in inp['children']:
        if ch.get('achieved_util_pct') and ch.get('target_util_pct') and ch['sizing'] == 'fixed (LEF)' \
                and ch['achieved_util_pct'] > ch['target_util_pct'] + 0.05:
            out.append(('FAIL', f'{ch["master"]}: utilization {ch["achieved_util_pct"]} % in its LEF die > target '
                                f'{ch["target_util_pct"]} % (resize is the user\'s call)'))
    return out, round(free)


# ── candidates ─────────────────────────────────────────────────────────────
def _orders(names, weight):
    if len(names) <= 6:
        return list(itertools.permutations(names))
    out = []
    for start in names:                       # greedy chains by connection weight
        chain, left = [start], set(names) - {start}
        while left:
            nxt = max(left, key=lambda x: (weight.get(frozenset((chain[-1], x)), 0), x))
            chain.append(nxt)
            left.remove(nxt)
        out += [tuple(chain), tuple(chain[::-1])]
    return out


def quick_wl(rects, conn, die):
    tot = 0.0
    for b in conn['buses']:
        s, d = b['src'], b['dst']
        if s in rects and d in rects:
            dx, dy = gap_xy(rects[s], rects[d])
            tot += b['weight'] * (dx + dy)
        elif s in rects or d in rects:
            r = rects[s] if s in rects else rects[d]
            tot += b['weight'] * min(r[0] - die[0], die[2] - r[2], r[1] - die[1], die[3] - r[3])
    return tot


def plan(inp, conn, n=4, grid_n=120, usage=0.5, aspects=(1.0,), ft_ratio=0.5, layer=None, shortlist=12):
    if not inp.get('die') or not inp.get('core'):
        raise ValueError('fce_plan: no fixed die (fp(oss,fp,die_area) in the top uc) — ask the user, never pick one')
    for k in ('halo', 'macro_channel'):
        if inp.get(k) is None:
            raise ValueError(f'fce_plan: {k} not resolved (fce_inputs missing list)')
    weight = collections.Counter()
    for b in conn['buses']:
        weight[frozenset((b['src'], b['dst']))] += b['weight']
    planned = any(c['sizing'] != 'fixed (LEF)' and c['sizing'] != 'fixed (uc die_area)' for c in inp['children'])
    asp = list(aspects) if planned else [1.0]
    screen, seen = [], set()
    for ar in asp:
        bl = {b['inst']: b for b in block_sizes(inp, ar)}
        names = sorted(bl)
        if not names:
            raise ValueError('fce_plan: the top has no child blocks to place')
        pk = Packer(inp, {})
        for horizontal in (True, False):
            for order in _orders(names, weight):
                variants = [('start', 0), ('end', 0)] + [('split', k) for k in range(1, len(order))]
                for var in variants:
                    rects = pk.place(order, bl, horizontal, var)
                    if not rects:
                        continue
                    key = tuple(sorted((k, tuple(round(v, 2) for v in r)) for k, r in rects.items()))
                    if key in seen:
                        continue
                    seen.add(key)
                    screen.append((quick_wl(rects, conn, inp['die']), ar, horizontal, order, var, rects))
    if not screen:
        raise ValueError('fce_plan: no arrangement of the children fits the fixed die (sizes + halos + edge strips) '
                         '— tell the user the numbers (no resize without their permission)')
    screen.sort(key=lambda x: x[0])
    vs = fce_timing.views(inp, layer)
    cands = []
    todo = list(screen[:shortlist])
    cur = (inp.get('current_placement') or {}).get('insts') or {}
    if cur and set(cur) == set(bl):
        rects = {k: [v[0], v[1], v[0] + bl[k]['w'], v[1] + bl[k]['h']] for k, v in cur.items()}
        todo.append((quick_wl(rects, conn, inp['die']), 1.0, None, sorted(cur), ('current', 0), rects))
    for wl0, ar, horizontal, order, var, rects in todo:
        bl = {b['inst']: b for b in block_sizes(inp, ar)}
        gaps = {}
        pk = Packer(inp, gaps)
        for _ in range(3 if horizontal is not None else 0):   # widen gaps the routes need, re-pack
            routes, G = route(inp, conn, rects, grid_n)
            if not widen_gaps(rects, routes, G, inp, usage, gaps):
                break
            nr = pk.place(order, bl, horizontal, var)
            if not nr:
                break
            rects = nr
        routes, G = route(inp, conn, rects, grid_n)
        over, cap = channel_load(routes, G, inp, usage)
        lengths = {r['bus']: (r['length_um'] if r['length_um'] is not None else r['direct_um']) for r in routes}
        tm = fce_timing.evaluate(inp, conn, lengths, vs)
        fails = [k for k, v in tm.items() if v.get('verdict') == 'FAIL']
        slacks = [v['slack'] for v in tm.values() if v.get('slack') is not None]
        rl, free = rules(inp, rects, bl, G)
        wwl = sum(r['weight'] * (r['length_um'] if r['length_um'] is not None else 10 * r['direct_um']) for r in routes)
        detours = [r for r in routes if r.get('crossing') and (r['length_um'] is None or
                                                               r['detour_um'] > ft_ratio * max(r['direct_um'], G.g))]
        maxgap = max([max(gap_xy(rects[a], rects[b])) for a, b in itertools.combinations(rects, 2)
                      if min(gap_xy(rects[a], rects[b])) == 0] or [0.0])
        cands.append({
            'family': 'current' if horizontal is None else 'rows' if horizontal else 'columns', 'order': list(order),
            'variant': f'{var[0]}{var[1] or ""}',
            'aspect': ar, 'placement': {k: {'x': round(r[0], 3), 'y': round(r[1], 3), 'w': round(r[2] - r[0], 3),
                                            'h': round(r[3] - r[1], 3), 'orient': 'R0'} for k, r in rects.items()},
            'gaps': {'/'.join(sorted(k)): v for k, v in gaps.items()},
            'macro_channel': max(inp['macro_channel'], math.ceil(maxgap + 1)) if maxgap else inp['macro_channel'],
            'wwl': round(wwl), 'timing': {'fails': len(fails), 'worst_slack': min(slacks) if slacks else None,
                                          'timed': len(slacks), 'failing': fails},
            'overflow_cells': len(over), 'overflow': over[:10], 'channel_cap_bits': cap,
            'rules': [{'level': l, 'rule': m} for l, m in rl], 'free_logic_um2': free,
            'detours': [r['bus'] for r in detours], 'grid_um': round(G.g, 1),
            'routes': [{k: v for k, v in r.items() if k != 'path'} for r in routes],
            'timing_detail': tm})
    for c in cands:
        c['valid'] = not any(r['level'] == 'FAIL' for r in c['rules'])
        c['score'] = [0 if c['valid'] else 1, c['timing']['fails'], 1 if c['overflow_cells'] else 0,
                      len(c['detours']), sum(1 for r in c['rules'] if r['level'] == 'WARN'), c['wwl']]
    current = [c for c in cands if c['family'] == 'current']
    cands = sorted([c for c in cands if c['family'] != 'current'], key=lambda c: c['score'])[:n]
    for i, c in enumerate(cands):
        c['name'] = chr(ord('A') + i) if i < 26 else f'C{i}'
    for c in current:
        c['name'] = 'current'
        c['note'] = (inp['current_placement']['source'] + ' — evaluated for comparison, never recommended '
                     'over a better candidate')
    best = cands[0]
    cands += current
    return {'top': inp['top'], 'die': inp['die'], 'core': inp['core'], 'screened': len(screen),
            'routed': min(len(screen), shortlist), 'grid': grid_n, 'channel_usage': usage, 'ft_ratio': ft_ratio,
            'wire_layer': vs[0].layer if vs else None,
            'rank': 'rules PASS > timing failures > channel overflow > detours > rule warnings > weighted wirelength',
            'candidates': cands, 'recommended': best['name']}


def placement_lines(cand):
    return [f'place_macro -macro_name {k} -location {{{v["x"]:g} {v["y"]:g}}} -orientation {v["orient"]} -exact'
            for k, v in sorted(cand['placement'].items())]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('inputs')
    ap.add_argument('connectivity')
    ap.add_argument('-n', type=int, default=4, help='candidates kept')
    ap.add_argument('--grid', type=int, default=120, help='routing grid cells along the longer die side')
    ap.add_argument('--channel-usage', type=float, default=0.5, help='share of the routing tracks a channel may use')
    ap.add_argument('--aspects', default='0.5,1,2', help='H/W choices for children sized from utilization')
    ap.add_argument('--ft-ratio', type=float, default=0.5, help='detour / direct length above which a feedthrough is considered')
    ap.add_argument('--layer', help='wire RC layer (default tech(<stack>,wire_rc_signal_layer))')
    ap.add_argument('--write', help='work dir: write macro_placement_<cand>.tcl files there')
    ap.add_argument('-o', '--output')
    a = ap.parse_args()
    try:
        inp, conn = json.load(open(a.inputs)), json.load(open(a.connectivity))
        doc = plan(inp, conn, a.n, a.grid, a.channel_usage, [float(x) for x in a.aspects.split(',')], a.ft_ratio, a.layer)
    except (ValueError, OSError) as e:
        sys.exit(str(e))
    if a.write:
        for c in doc['candidates']:
            open(os.path.join(a.write, f'macro_placement_{c["name"]}.tcl'), 'w').write(
                f'# fullchip-explorer candidate {c["name"]} ({c["family"]} {c["variant"]})\n' +
                '\n'.join(placement_lines(c)) + '\n')
    s = json.dumps(doc, indent=1)
    if a.output:
        open(a.output, 'w').write(s + '\n')
    else:
        print(s)
    for c in doc['candidates']:
        print(f"fce_plan: {c['name']} {c['family']}/{c['variant']} order {c['order']} wwl {c['wwl']} "
              f"timing fails {c['timing']['fails']} worst {c['timing']['worst_slack']} overflow {c['overflow_cells']} "
              f"rules {[r['level'] for r in c['rules']]}", file=sys.stderr)


if __name__ == '__main__':
    main()
