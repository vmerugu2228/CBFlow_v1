#!/usr/bin/env python3
"""Block diagrams of a CBflow block (RTL_SPEC gen_collateral -> SPEC_EXIT images/).

    block_diagram.py --spec <spec.json> --out <dir> [--diagram <block>.diagram.yaml]

Writes <dir>/diagram_<figure>.svg — black and white, datasheet style: boxes, buses as
hollow double lines with filled arrowheads, control / interrupts bold dashed, signals
thin, every line labelled. SmartGrid shows release images/ files (IMAGE_DIAGRAM).

--diagram (default: <spec dir>/<block>.diagram.yaml next to the spec YAML, when it
exists) describes the figures; without one, figure "symbol" is drawn from the spec:
the block with its ports grouped by interface prefix (inputs left, outputs right).

Diagram YAML (data only):
  figures:
    - name: soc                 # -> diagram_soc.svg
      title: SoC block diagram  # caption under the drawing
      size: [950, 970]          # SVG width, height
      items:                    # drawn in order
        - {box: [x, y, w, h], title: "Core", lines: ["RV32IMAC"], thick: false, dashed: false, size: 15}
        - {bus: [[x, y], [x, y], ...], start: false, end: true}      # hollow double line
        - {sig: [[x, y], ...], start: false, end: true, bold: false}  # signal / solid control
        - {ctl: [[x, y], ...], start: false, end: true}               # bold dashed control
        - {label: [x, y], text: "data bus", anchor: start, size: 11.5, bold: true}
        - {line: [x1, y1, x2, y2], width: 3}                          # e.g. chip boundary
        - {reg: [x, y, w, h]}                                         # pipeline register
        - {marker: [x, y], n: 3}                                      # numbered callout
"""
import argparse
import json
import math
import os
import re
import sys
from xml.sax.saxutils import escape as E


class Svg:
    def __init__(self, w, h, caption=''):
        self.w, self.h, self.caption = w, h, caption
        self.out = []

    def e(self, s):
        self.out.append(s)

    def head(self, x, y, ang, size, half):
        bx, by = x - size * math.cos(ang), y - size * math.sin(ang)
        px, py = -math.sin(ang) * half, math.cos(ang) * half
        self.e(f'<path d="M{x:.1f},{y:.1f} L{bx + px:.1f},{by + py:.1f} L{bx - px:.1f},{by - py:.1f} Z" fill="#000"/>')

    @staticmethod
    def ang(p, q):
        return math.atan2(q[1] - p[1], q[0] - p[0])

    @staticmethod
    def trim(pts, start, end, d):
        pts = [list(map(float, p)) for p in pts]
        if start:
            a = Svg.ang(pts[1], pts[0]); pts[0][0] -= d * math.cos(a); pts[0][1] -= d * math.sin(a)
        if end:
            a = Svg.ang(pts[-2], pts[-1]); pts[-1][0] -= d * math.cos(a); pts[-1][1] -= d * math.sin(a)
        return pts

    @staticmethod
    def poly(pts):
        return 'M' + ' L'.join(f'{x:.1f},{y:.1f}' for x, y in pts)

    def bus(self, pts, start=False, end=True):
        o = self.trim(pts, start, end, 10)
        self.e(f'<path d="{self.poly(o)}" fill="none" stroke="#000" stroke-width="5.2"/>')
        self.e(f'<path d="{self.poly(o)}" fill="none" stroke="#fff" stroke-width="2.6"/>')
        if start:
            self.head(*pts[0], self.ang(pts[1], pts[0]), 13, 8)
        if end:
            self.head(*pts[-1], self.ang(pts[-2], pts[-1]), 13, 8)

    def sig(self, pts, start=False, end=True, bold=False):
        o = self.trim(pts, start, end, 9)
        self.e(f'<path d="{self.poly(o)}" fill="none" stroke="{"#000" if bold else "#555"}" '
               f'stroke-width="{2.4 if bold else 1.1}"/>')
        if start:
            self.head(*pts[0], self.ang(pts[1], pts[0]), 10 if bold else 9, 5 if bold else 4)
        if end:
            self.head(*pts[-1], self.ang(pts[-2], pts[-1]), 10 if bold else 9, 5 if bold else 4)

    def ctl(self, pts, start=False, end=True):
        o = self.trim(pts, start, end, 9)
        self.e(f'<path d="{self.poly(o)}" fill="none" stroke="#000" stroke-width="2.4" stroke-dasharray="9 5"/>')
        if start:
            self.head(*pts[0], self.ang(pts[1], pts[0]), 11, 6)
        if end:
            self.head(*pts[-1], self.ang(pts[-2], pts[-1]), 11, 6)

    def box(self, x, y, w, h, title='', lines=(), thick=False, dashed=False, size=15):
        da = ' stroke-dasharray="7 4"' if dashed else ''
        self.e(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#fff" stroke="#000" '
               f'stroke-width="{2.6 if thick else 1.6}"{da}/>')
        tl = [t for t in str(title).split('\n') if t] if title else []
        n = len(tl) + len(lines)
        y0 = y + h / 2 - (n - 1) * 9
        for i, t in enumerate(tl):
            self.e(f'<text x="{x + w / 2}" y="{y0 + i * 18}" text-anchor="middle" dominant-baseline="central" '
                   f'font-weight="700" font-size="{size}">{E(t)}</text>')
        for j, t in enumerate(lines):
            self.e(f'<text x="{x + w / 2}" y="{y0 + (len(tl) + j) * 18}" text-anchor="middle" '
                   f'dominant-baseline="central" font-size="11.5">{E(str(t))}</text>')

    def label(self, x, y, text, anchor='start', size=11.5, bold=True):
        self.e(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
               f'font-weight="{700 if bold else 400}">{E(str(text))}</text>')

    def line(self, x1, y1, x2, y2, width=3):
        self.e(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#000" stroke-width="{width}"/>')

    def reg(self, x, y, w, h):
        self.e(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#fff" stroke="#000" stroke-width="1.6"/>')
        self.e(f'<path d="M{x},{y + h - 12} L{x + w},{y + h - 6} L{x},{y + h}" fill="none" stroke="#000" stroke-width="1"/>')

    def marker(self, x, y, n):
        self.e(f'<circle cx="{x}" cy="{y}" r="10" fill="#fff" stroke="#000" stroke-width="1.4"/>'
               f'<text x="{x}" y="{y}" text-anchor="middle" dominant-baseline="central" font-size="11" '
               f'font-weight="700">{E(str(n))}</text>')

    def text(self):
        cap = 34 if self.caption else 0
        body = '\n'.join(self.out)
        c = (f'<text x="{self.w / 2}" y="{self.h + 22}" text-anchor="middle" font-size="13" font-weight="700">'
             f'{E(self.caption)}</text>') if self.caption else ''
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h + cap}" '
                f'width="{self.w}" height="{self.h + cap}" font-family="Helvetica, Arial, sans-serif">\n'
                f'<rect x="0" y="0" width="{self.w}" height="{self.h + cap}" fill="#fff"/>\n{body}\n{c}\n</svg>\n')


def draw(fig):
    w, h = fig.get('size', [900, 700])
    s = Svg(w, h, fig.get('title', ''))
    for it in fig.get('items', []):
        if 'box' in it:
            s.box(*it['box'], it.get('title', ''), it.get('lines', []), it.get('thick', False),
                  it.get('dashed', False), it.get('size', 15))
        elif 'bus' in it:
            s.bus(it['bus'], it.get('start', False), it.get('end', True))
        elif 'sig' in it:
            s.sig(it['sig'], it.get('start', False), it.get('end', True), it.get('bold', False))
        elif 'ctl' in it:
            s.ctl(it['ctl'], it.get('start', False), it.get('end', True))
        elif 'label' in it:
            s.label(*it['label'], it.get('text', ''), it.get('anchor', 'start'), it.get('size', 11.5),
                    it.get('bold', True))
        elif 'line' in it:
            s.line(*it['line'], it.get('width', 3))
        elif 'reg' in it:
            s.reg(*it['reg'])
        elif 'marker' in it:
            s.marker(*it['marker'], it.get('n', ''))
        else:
            sys.exit(f'block_diagram: unknown item {it}')
    return s.text()


def symbol(spec):
    """The block as a symbol: ports grouped by interface prefix, inputs left, outputs right."""
    ports = spec.get('ports', [])
    groups = {}
    for p in ports:
        g = p['name'].split('_')[0] if '_' in p['name'] else p['name']
        groups.setdefault(g, []).append(p)
    left = [(g, [p for p in ps if p['dir'] == 'in']) for g, ps in groups.items()]
    right = [(g, [p for p in ps if p['dir'] != 'in']) for g, ps in groups.items()]
    left = [(g, ps) for g, ps in left if ps]
    right = [(g, ps) for g, ps in right if ps]
    rows = lambda side: sum(len(ps) for _, ps in side) * 18 + len(side) * 10
    bh = max(rows(left), rows(right), 120) + 40
    bx, bw = 300, 240
    W, H = bx * 2 + bw, bh + 40
    s = Svg(W, H, f'{spec.get("block", "")} — block symbol (from the spec ports)')
    s.box(bx, 20, bw, bh, spec.get('block', ''), [spec.get('description', '')[:40]] if spec.get('description') else [], size=17)

    def side(items, x_out, x_in, anchor_x, anchor):
        y = 50
        for g, ps in items:
            for p in ps:
                wdt = p.get('width', 1)
                name = p['name'] + (f'[{wdt - 1}:0]' if wdt > 1 else '')
                pts = [(x_out, y), (x_in, y)] if anchor == 'end' else [(x_in, y), (x_out, y)]
                (s.bus if wdt > 1 else s.sig)(pts)
                s.label(anchor_x, y - 4, name, anchor, 11, False)
                y += 18
            y += 10
    side(left, 40, bx, bx - 8, 'end')
    side(right, W - 40, bx + bw, bx + bw + 8, 'start')
    return s.text()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--spec', required=True, help='spec.json (RTL_SPEC spec_check output)')
    ap.add_argument('--out', required=True)
    ap.add_argument('--diagram', help='diagram YAML (default: <spec dir>/<block>.diagram.yaml)')
    a = ap.parse_args()
    spec = json.load(open(a.spec))
    os.makedirs(a.out, exist_ok=True)
    dfile = a.diagram
    if not dfile and spec.get('_spec_file'):
        cand = os.path.join(os.path.dirname(spec['_spec_file']), f'{spec.get("block", "")}.diagram.yaml')
        dfile = cand if os.path.isfile(cand) else ''
    written = []
    if dfile:
        import yaml
        d = yaml.safe_load(open(dfile)) or {}
        figs = d.get('figures') or []
        if not figs:
            sys.exit(f'block_diagram: {dfile} has no figures')
        for f in figs:
            name = re.sub(r'[^A-Za-z0-9_]', '_', str(f.get('name', 'figure')))
            p = os.path.join(a.out, f'diagram_{name}.svg')
            open(p, 'w').write(draw(f))
            written.append(p)
    p = os.path.join(a.out, 'diagram_symbol.svg')
    open(p, 'w').write(symbol(spec))
    written.append(p)
    print(f'block_diagram: {"from " + dfile if dfile else "no diagram file: symbol only"}')
    for p in written:
        print(f'  {p}')


if __name__ == '__main__':
    main()
