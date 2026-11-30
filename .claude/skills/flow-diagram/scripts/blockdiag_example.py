#!/usr/bin/env python3
"""SR-E1 (opensky_risc_top) block diagrams, black and white, datasheet style.
Writes sr_e1_block_diagram.html next to this script:
  Figure 1  SoC: off-chip devices left of the chip boundary, buses as hollow double
            lines, control / interrupts bold dashed, signals thin
  Figure 2  core pipeline with the P1 timing cuts (numbers = the table)
"""
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = []


def emit(s):
    OUT.append(s)


def arrow_head(x, y, ang, size=11, w=6):
    """filled triangle with its tip at (x, y) pointing along ang (radians)"""
    bx, by = x - size * math.cos(ang), y - size * math.sin(ang)
    px, py = -math.sin(ang) * w, math.cos(ang) * w
    emit(f'<path d="M{x:.1f},{y:.1f} L{bx + px:.1f},{by + py:.1f} L{bx - px:.1f},{by - py:.1f} Z" fill="#000"/>')


def seg_ang(p, q):
    return math.atan2(q[1] - p[1], q[0] - p[0])


def trim(pts, start, end, d):
    pts = [list(p) for p in pts]
    if start:
        a = seg_ang(pts[1], pts[0]); pts[0][0] -= d * math.cos(a); pts[0][1] -= d * math.sin(a)
    if end:
        a = seg_ang(pts[-2], pts[-1]); pts[-1][0] -= d * math.cos(a); pts[-1][1] -= d * math.sin(a)
    return pts


def poly(pts):
    return 'M' + ' L'.join(f'{x:.1f},{y:.1f}' for x, y in pts)


def bus(pts, start=False, end=True):
    """hollow double line (bus) with filled arrowheads"""
    o = trim(pts, start, end, 10)
    emit(f'<path d="{poly(o)}" fill="none" stroke="#000" stroke-width="5.2" stroke-linejoin="miter"/>')
    emit(f'<path d="{poly(o)}" fill="none" stroke="#fff" stroke-width="2.6" stroke-linejoin="miter"/>')
    if start:
        arrow_head(*pts[0], seg_ang(pts[1], pts[0]), 13, 8)
    if end:
        arrow_head(*pts[-1], seg_ang(pts[-2], pts[-1]), 13, 8)


def sig(pts, start=False, end=True, bold=False):
    """single signal line; bold = control"""
    w = 2.4 if bold else 1.1
    c = '#000' if bold else '#555'
    o = trim(pts, start, end, 9)
    emit(f'<path d="{poly(o)}" fill="none" stroke="{c}" stroke-width="{w}"/>')
    if start:
        arrow_head(*pts[0], seg_ang(pts[1], pts[0]), 10 if bold else 9, 5 if bold else 4)
    if end:
        arrow_head(*pts[-1], seg_ang(pts[-2], pts[-1]), 10 if bold else 9, 5 if bold else 4)


def ctl(pts, start=False, end=True):
    """control / interrupt: bold dashed"""
    o = trim(pts, start, end, 9)
    emit(f'<path d="{poly(o)}" fill="none" stroke="#000" stroke-width="2.4" stroke-dasharray="9 5"/>')
    if start:
        arrow_head(*pts[0], seg_ang(pts[1], pts[0]), 11, 6)
    if end:
        arrow_head(*pts[-1], seg_ang(pts[-2], pts[-1]), 11, 6)


def box(x, y, w, h, title, lines=(), thick=False, dashed=False, size=15):
    sw = 2.6 if thick else 1.6
    da = ' stroke-dasharray="7 4"' if dashed else ''
    emit(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#fff" stroke="#000" stroke-width="{sw}"{da}/>')
    tl = title.split('\n')
    n = len(tl) + len(lines)
    y0 = y + h / 2 - (n - 1) * 9
    for i, t in enumerate(tl):
        emit(f'<text x="{x + w / 2}" y="{y0 + i * 18}" text-anchor="middle" dominant-baseline="central" '
             f'font-weight="700" font-size="{size}">{t}</text>')
    for j, t in enumerate(lines):
        emit(f'<text x="{x + w / 2}" y="{y0 + (len(tl) + j) * 18}" text-anchor="middle" dominant-baseline="central" '
             f'font-size="11.5">{t}</text>')


def lab(x, y, t, anchor='start', size=11.5, bold=True):
    emit(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" font-weight="{700 if bold else 400}">{t}</text>')


def marker(x, y, n):
    emit(f'<circle cx="{x}" cy="{y}" r="10" fill="#fff" stroke="#000" stroke-width="1.4"/>'
         f'<text x="{x}" y="{y}" text-anchor="middle" dominant-baseline="central" font-size="11" font-weight="700">{n}</text>')


# ------------------------------------------------------------------ Figure 1: SoC
def figure1():
    emit('<svg viewBox="0 0 950 970" width="950" height="970" role="img" aria-label="SR-E1 SoC block diagram">')
    # off chip
    box(10, 20, 190, 130, 'Host', ['Caravel / Wishbone'], thick=True, size=18)
    box(10, 190, 190, 110, 'QSPI NOR\nFlash', thick=True, size=17)
    box(10, 340, 190, 90, 'JTAG Probe', thick=True, size=17)
    box(10, 480, 190, 280, 'Serial / GPIO\nPads', ['UART · SPI · I2C · GPIO'], thick=True, size=17)
    box(10, 820, 190, 80, 'Clock / Reset\nPads', thick=True, size=15)
    emit('<line x1="232" y1="5" x2="232" y2="965" stroke="#000" stroke-width="3"/>')
    lab(240, 958, 'chip boundary', size=10.5, bold=False)
    # on chip, left column
    box(280, 35, 140, 100, 'Wishbone\nSlave', ['control · ITCM loader'])
    box(280, 190, 140, 110, 'QSPI\nController', ['XIP read port'])
    box(280, 340, 140, 90, 'JTAG TAP\n+ DTM', ['tck domain'])
    box(280, 480, 140, 280, 'APB\nPeripherals', ['UART', 'SPI', 'I2C', 'GPIO', 'Timer', 'Watchdog'])
    box(280, 820, 140, 80, 'Reset &amp;\nClock Control')
    # middle
    box(480, 170, 120, 490, 'AHB-Lite\nSystem Bus', ['sr_bus', 'data &gt; debug &gt; fetch'])
    box(480, 700, 120, 70, 'AHB → APB\nBridge', size=14)
    box(440, 830, 120, 60, 'CLINT', ['msip · mtime'])
    box(580, 830, 120, 60, 'PLIC', ['16 sources'])
    # right
    box(660, 20, 220, 90, 'Debug Module', ['RISC-V debug 0.13.2'], dashed=True)
    box(660, 150, 220, 240, 'SR-E1 Core', ['RV32IMAC · M / U', '5-stage pipeline', '8-region PMP · CSRs', '(Figure 2)'], size=18)
    box(660, 430, 220, 60, 'ITCM', ['8 × 1 KB SRAM'])
    box(660, 520, 220, 60, 'DTCM', ['8 × 1 KB SRAM'])
    box(660, 610, 220, 50, 'Boot ROM', ['4 KB'])

    # host <-> wishbone
    bus([(200, 62), (280, 62)], start=True); lab(212, 55, 'data bus')
    sig([(200, 90), (280, 90)]); lab(212, 84, 'address')
    sig([(200, 118), (280, 118)], bold=True); lab(212, 112, 'control')
    # wishbone -> ITCM loader, wishbone -> core reset
    bus([(420, 55), (640, 55), (640, 475), (660, 475)]); lab(430, 49, 'loader (core held in reset)')
    ctl([(420, 122), (650, 122), (650, 175), (660, 175)]); lab(430, 116, 'core reset / boot')
    # flash <-> qspi
    sig([(280, 212), (200, 212)]); lab(212, 206, 'sck')
    sig([(280, 238), (200, 238)]); lab(212, 232, 'csn')
    bus([(200, 274), (280, 274)], start=True); lab(212, 267, 'io[3:0]')
    bus([(420, 246), (480, 246)], start=True); lab(424, 240, 'XIP', size=10.5)
    # jtag <-> dtm, DMI to debug module
    sig([(200, 368), (280, 368)]); lab(208, 362, 'tck tms tdi')
    sig([(280, 408), (200, 408)]); lab(212, 402, 'tdo')
    ctl([(420, 352), (455, 352), (455, 150), (618, 150), (618, 85), (660, 85)], start=True)
    lab(464, 144, 'DMI (tck → clk)')
    # debug module <-> core, SBA
    ctl([(770, 110), (770, 150)], start=True); lab(778, 135, 'halt · resume · regs')
    bus([(660, 36), (585, 36), (585, 170)], start=True); lab(594, 30, 'SBA')
    # bus <-> core / memories
    bus([(600, 225), (660, 225)], start=True); lab(604, 219, 'fetch', size=10.5)
    bus([(600, 300), (660, 300)], start=True); lab(604, 294, 'data', size=10.5)
    bus([(600, 448), (660, 448)], start=True)
    bus([(600, 550), (660, 550)], start=True)
    bus([(600, 635), (660, 635)])
    # bridge
    bus([(540, 660), (540, 700)], start=True)
    bus([(420, 735), (480, 735)], start=True); lab(426, 729, 'APB', size=10.5)
    bus([(500, 770), (500, 830)], start=True)
    bus([(590, 770), (590, 830)], start=True)
    # pads <-> peripherals
    sig([(200, 510), (280, 510)], start=True); lab(212, 504, 'uart tx / rx')
    sig([(200, 560), (280, 560)], start=True); lab(212, 554, 'spi')
    sig([(200, 610), (280, 610)], start=True); lab(212, 604, 'i2c scl / sda')
    bus([(200, 668), (280, 668)], start=True); lab(212, 661, 'gpio[15:0]')
    sig([(200, 722), (280, 722)]); lab(212, 716, 'ext_irq')
    # interrupts
    ctl([(350, 760), (350, 800), (640, 800), (640, 830)]); lab(360, 794, 'irq[16:1]')
    ctl([(700, 860), (925, 860), (925, 330), (880, 330)]); lab(888, 324, 'meip', size=10.5)
    ctl([(500, 890), (500, 935), (905, 935), (905, 362), (880, 362)]); lab(888, 376, 'msip · mtip', 'start', 10.5)
    # clock / reset
    sig([(200, 845), (280, 845)]); lab(212, 839, 'clk')
    sig([(200, 870), (280, 870)]); lab(212, 864, 'rst_n')
    sig([(200, 893), (280, 893)]); lab(212, 887, 'boot_sel')
    sig([(420, 860), (450, 860)], bold=True); lab(424, 852, 'clk · sys_rst', size=10)
    emit('</svg>')


# ------------------------------------------------------------------ Figure 2: pipeline
def figure2():
    emit('<svg viewBox="0 0 1080 430" width="1080" height="430" role="img" aria-label="SR-E1 core pipeline with P1 timing cuts">')
    stages = [('IF', ['fetch address', 'ITCM / AHB request']),
              ('Prefetch\nBuffer', ['3 entries']),
              ('ID', ['align · RVC · decode', 'regfile read', 'JAL / branch target']),
              ('EX', ['forward · ALU', 'branch compare', 'data PMP · multiply']),
              ('MEM', ['load align · store', 'AHB · AMO', 'product sum']),
              ('WB', ['regfile write', 'CSR · trap'])]
    x, w, g = 20, 140, 36
    xs = []
    for i, (t, ls) in enumerate(stages):
        xs.append(x)
        box(x, 110, w, 150, t, ls, size=16)
        if i < len(stages) - 1:
            rx = x + w + g / 2 - 5
            emit(f'<rect x="{rx}" y="118" width="10" height="134" fill="#fff" stroke="#000" stroke-width="1.6"/>')
            emit(f'<path d="M{rx},240 L{rx + 10},246 L{rx},252" fill="none" stroke="#000" stroke-width="1"/>')
            sig([(x + w, 185), (rx, 185)], bold=True)
            sig([(rx + 10, 185), (x + w + g, 185)], bold=True)
        x += w + g
    # redirect register and loop
    rx0 = xs[2] + 40
    box(rx0, 20, 150, 40, 'redir_q', size=13)
    ctl([(xs[5] + 70, 110), (xs[5] + 70, 40), (rx0 + 150, 40)]); lab(xs[3] + 30, 34, 'WB / EX redirect')
    ctl([(xs[3] + 70, 110), (xs[3] + 70, 70), (rx0 + 120, 70), (rx0 + 120, 60)])
    ctl([(xs[2] + 70, 110), (xs[2] + 70, 82), (rx0 + 30, 82), (rx0 + 30, 60)])
    ctl([(rx0, 40), (xs[0] + 70, 40), (xs[0] + 70, 110)]); lab(xs[0] + 80, 34, 'next cycle')
    # memories
    box(xs[0], 320, 316, 60, 'ITCM', ['data after the falling clock edge'])
    box(xs[2], 320, 316, 60, 'System Bus', ['fetch mux: ROM · XIP · debug'])
    box(xs[4], 320, 316, 60, 'DTCM', ['EX address · MEM data'])
    bus([(xs[0] + 70, 260), (xs[0] + 70, 320)])
    bus([(xs[0] + 250, 320), (xs[0] + 250, 260)])
    bus([(xs[3] + 70, 260), (xs[3] + 70, 320)])
    bus([(xs[4] + 70, 260), (xs[4] + 70, 320)], start=True)
    lab(xs[0] + 80, 300, 'address', size=10.5); lab(xs[0] + 260, 300, 'data', size=10.5)
    # P1 cuts (numbers = table)
    for n, (mx, my) in {3: (rx0 - 14, 40), 4: (xs[1] + 70, 236), 5: (xs[2] + w + 18, 98), 6: (xs[5] + 118, 236),
                        7: (xs[4] + 118, 236), 8: (xs[3] + 118, 236), 9: (xs[3] + 100, 300), 10: (xs[3] + 22, 236),
                        11: (xs[3] + 50, 236), 12: (xs[3] + 80, 236), 13: (xs[4] + 88, 236)}.items():
        marker(mx, my, n)
    emit('</svg>')


CHANGES = [
    (1, 'PLIC claim: 16-step serial priority scan (23 ns)', 'compare tree, claim candidate registered'),
    (2, 'peripheral / PLIC read data in the fetch response mux', 'fetch mux covers ROM, XIP, debug only'),
    (3, 'redirect → fetch address → bus in the same cycle', 'redirect registered (+1 bubble)'),
    (4, 'SRAM output (falling edge) → align → decode', 'ID reads the prefetch buffer (+1 bubble)'),
    (5, 'EX branch compare holds the ID → EX enables', 'wrong-path entry squashed next cycle'),
    (6, 'CSR read forwarded into ALU / address', 'no CSR forwarding, one-cycle stall'),
    (7, 'CSR legality in WB → flush → MEM', 'checked in MEM, registered into WB'),
    (8, 'data PMP in MEM → completion → stage enables', 'data PMP in EX, registered'),
    (9, 'MEM completion → fast read → TCM address', 'fast read independent of MEM ready'),
    (10, 'adders mapped as ripple carry (12.6 ns)', 'Kogge-Stone, kept prefix levels (3.9 ns)'),
    (11, 'multiply with carry-propagate add in EX', 'carry-save in EX, add in MEM'),
    (12, 'divider normalise behind the forwarding mux', 'operand-prep cycle (+1 per divide)'),
    (13, 'HPM event → 64-bit counter', 'events registered'),
    (14, 'XIP tag compare → hreadyout → core', 'line match registered in the address phase'),
]


def page():
    emit('<title>SR-E1 Block Diagram</title>')
    emit('<meta name="claude:viewport-fit-sides" content="cover">')
    emit('''<style>
:root{--bg:#fff;--ink:#000;--muted:#333;color-scheme:light}
body{background:var(--bg);color:var(--ink);font-family:Helvetica,Arial,sans-serif;font-size:14px;line-height:1.45}
.wrap{max-width:1100px;margin:0 auto;padding-block:24px 40px;padding-left:max(16px,env(safe-area-inset-left,0px));
padding-right:max(16px,env(safe-area-inset-right,0px));display:grid;gap:26px}
header{border-bottom:2px solid #000;padding-bottom:10px;display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px 24px;align-items:end}
h1{font-size:1.6rem;margin:0}
.meta{font-family:"Courier New",monospace;font-size:.8rem}
figure{margin:0}
figcaption{font-weight:700;margin-top:6px;font-size:.92rem}
.scroll{overflow-x:auto;border:1px solid #000;padding:8px}
svg text{font-family:Helvetica,Arial,sans-serif;fill:#000}
table{border-collapse:collapse;width:100%;font-size:.86rem}
th,td{border:1px solid #000;padding:5px 8px;text-align:left;vertical-align:top}
th{font-weight:700}
td.n{text-align:center;font-weight:700;width:2.2em}
.legend{display:flex;flex-wrap:wrap;gap:6px 22px;font-size:.82rem;margin-top:8px;align-items:center}
.legend svg{vertical-align:middle}
p{margin:6px 0 0;max-width:80ch}
</style>''')
    emit('<div class="wrap"><header><h1>SR-E1 Block Diagram</h1>'
         '<div class="meta">opensky_risc · opensky_risc_top · P1 RTL · sky130</div></header>')
    emit('<figure><div class="scroll">')
    figure1()
    emit('</div><figcaption>Figure 1. SoC block diagram (opensky_risc_top).</figcaption>')
    emit('<div class="legend">'
         '<span><svg width="54" height="14"><path d="M2,7 H40" stroke="#000" stroke-width="5.2"/><path d="M2,7 H40" stroke="#fff" stroke-width="2.6"/>'
         '<path d="M52,7 L40,1 L40,13 Z"/></svg> bus</span>'
         '<span><svg width="54" height="14"><path d="M2,7 H42" stroke="#000" stroke-width="2.4" stroke-dasharray="9 5"/><path d="M52,7 L42,2 L42,12 Z"/></svg> control / interrupt</span>'
         '<span><svg width="54" height="14"><path d="M2,7 H44" stroke="#555" stroke-width="1.1"/><path d="M52,7 L44,3 L44,11 Z"/></svg> signal</span>'
         '<span><svg width="54" height="14"><path d="M2,7 H44" stroke="#000" stroke-width="2.4"/><path d="M52,7 L44,2 L44,12 Z"/></svg> control (solid)</span>'
         '</div></figure>')
    emit('<figure><div class="scroll">')
    figure2()
    emit('</div><figcaption>Figure 2. Core pipeline; numbered circles mark the P1 timing changes (Table 1).</figcaption></figure>')
    rows = ''.join(f'<tr><td class="n">{n}</td><td>{a}</td><td>{b}</td></tr>' for n, a, b in CHANGES)
    emit(f'<section><table><caption style="text-align:left;font-weight:700;margin-bottom:6px">Table 1. P1 timing changes</caption>'
         f'<thead><tr><th>#</th><th>P0 critical path</th><th>P1 change</th></tr></thead><tbody>{rows}</tbody></table>'
         '<p>Slow corner ss 1.60 V 100 °C, 20 ns clock. P0 placed WNS −68.08 ns; P1 analysis (no wires) −6.8 ns, remaining paths on '
         'high-fanout nets that placement buffers. Cost: redirect bubbles ID 1 → 3, EX 2 → 4, WB 4 → 6; interrupt latency 4 → 6 cycles '
         '(target ≤ 6).</p></section>')
    emit('</div>')


if __name__ == '__main__':
    page()
    out = os.path.join(HERE, 'sr_e1_block_diagram.html')
    open(out, 'w').write('\n'.join(OUT))
    print(out)
