#!/usr/bin/env python3
"""Render a pipeline / flow diagram page (HTML + inline SVG, light and dark) from a JSON
description, for publishing as an artifact.

    diagram.py <spec.json> -o <page.html>
    diagram.py --example > spec.json          # the SR-E1 P1 example to start from

Spec (every list optional except stages):
  title, subtitle               page name (2-4 words) and one line under it
  meta: {label: value}          title-block lines (project, corner, date ...)
  stages: [{name, lines[]}]     left to right; registers drawn between them (regs: false to omit)
  reg_labels: {"<i>": text}     label under the register after stage i
  loops: [{from, to, label}]    feedback over the top (from stage -> to stage), e.g. redirects
  blocks: [{name, lines[], under: [i, j], row: 1|2}]
                                boxes under stages i..j (row 2 = a second row below)
  links: [{stage, block, dir: "down"|"up"}]   vertical arrows stage <-> block
  markers: [{n, stage | block | loop}]        numbered change markers on an item
  changes: [{n, before, after}] the table the markers point to
  rounds: [{step, wns, tns}]    slack per round (ns), bar length from |wns|
  notes: [text], cost: text, steps: [{title, text}]
"""
import argparse
import html
import json
import sys

EXAMPLE = {
    "title": "SR-E1 P1 timing fixes",
    "subtitle": "Five-stage RV32IMAC pipeline with the P1 register cuts",
    "meta": {"project": "opensky_risc · opensky_risc_top", "corner": "ss 1.60 V 100 °C · 20 ns",
             "sheet": "P0 → P1 RTL"},
    "stages": [
        {"name": "IF", "lines": ["fetch_addr / PC", "ITCM p1 / AHB req"]},
        {"name": "BUF", "lines": ["3 entries", "no flow-through"]},
        {"name": "ID", "lines": ["aligner · RVC · decode", "regfile read", "JAL / branch target"]},
        {"name": "EX", "lines": ["forward · ALU (sr_add)", "branch cmp · data PMP", "mul carry-save"]},
        {"name": "MEM", "lines": ["load align · store", "AHB · AMO", "product sum"]},
        {"name": "WB", "lines": ["regfile write", "CSR · trap"]}],
    "reg_labels": {"2": "ex_*", "3": "mem_*", "4": "wb_*"},
    "loops": [{"from": 5, "to": 0, "label": "redirect → redir_q → fetch next cycle"}],
    "blocks": [{"name": "ITCM", "lines": ["dout after falling edge"], "under": [0, 1]},
               {"name": "sr_bus", "lines": ["fetch mux: ROM / XIP / DM"], "under": [2, 3]},
               {"name": "DTCM", "lines": ["EX addr, MEM data"], "under": [4, 4]},
               {"name": "PLIC", "lines": ["tree + registered claim"], "under": [2, 2], "row": 2},
               {"name": "QSPI XIP", "lines": ["registered line match"], "under": [3, 3], "row": 2}],
    "links": [{"stage": 0, "block": 0}, {"stage": 3, "block": 1}, {"stage": 4, "block": 2, "dir": "up"}],
    "markers": [{"n": 1, "block": 3}, {"n": 2, "block": 1}, {"n": 3, "loop": 0}, {"n": 4, "stage": 1},
                {"n": 10, "stage": 3}, {"n": 11, "stage": 3}, {"n": 14, "block": 4}],
    "changes": [{"n": 1, "before": "serial PLIC priority scan", "after": "tree, registered claim"},
                {"n": 2, "before": "APB data in fetch mux", "after": "executable slaves only"},
                {"n": 3, "before": "redirect → fetch, same cycle", "after": "registered redirect"},
                {"n": 4, "before": "SRAM output → decode", "after": "decode from buffer"},
                {"n": 10, "before": "ripple-carry adders", "after": "kept Kogge-Stone"},
                {"n": 11, "before": "multiply CPA in EX", "after": "carry-save, add in MEM"},
                {"n": 14, "before": "XIP tag compare → ready", "after": "registered match"}],
    "rounds": [{"step": "P0 placed", "wns": -68.08, "tns": -37746},
               {"step": "P1 analysis", "wns": -6.77, "tns": -2527}],
    "cost": "Redirect bubbles ID 1 → 3, EX 2 → 4, WB 4 → 6.",
    "steps": [{"title": "Analyse", "text": "rtl-timing run"}, {"title": "Cut", "text": "RTL change"},
              {"title": "Regress", "text": "tests"}, {"title": "Re-analyse", "text": "compare rounds"}],
}

CSS = """
:root{--bg:#ffffff;--panel:#ffffff;--ink:#000000;--muted:#444444;--line:#000000;--stage:#ffffff;--stagefg:#000000;--reg:#000000;--cut:#000000;--cutbg:#ffffff;--bus:#000000;--ok:#000000;--bad:#000000;--display:Helvetica,Arial,sans-serif;--body:Helvetica,Arial,sans-serif;--mono:"Courier New",ui-monospace,monospace;color-scheme:light}


body{background:var(--bg);color:var(--ink);font-family:var(--body);font-size:15px;line-height:1.55}
.wrap{max-width:1120px;margin:0 auto;padding-block:28px 48px;padding-left:max(16px,env(safe-area-inset-left,0px));
padding-right:max(16px,env(safe-area-inset-right,0px));display:grid;gap:24px}
header{display:flex;flex-wrap:wrap;justify-content:space-between;gap:12px 24px;align-items:end;border-bottom:2px solid var(--ink);padding-bottom:12px}
h1{font-family:var(--display);font-size:2.1rem;line-height:1.1;margin:0;text-wrap:balance}
.sub{color:var(--muted);margin:4px 0 0}
.tb{font-family:var(--mono);font-size:.78rem;color:var(--muted);display:grid;grid-template-columns:auto auto;gap:2px 14px}
.tb b{color:var(--ink);font-weight:500}
h2{font-family:var(--display);font-size:1.2rem;margin:0 0 10px;letter-spacing:.02em;text-transform:uppercase}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:0;padding:18px;min-width:0}
.scroll{overflow-x:auto}
.cols{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,1fr);gap:24px}
@media (max-width:820px){.cols{grid-template-columns:minmax(0,1fr)}}
table{border-collapse:collapse;width:100%;font-size:.86rem}
th,td{text-align:left;padding:7px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-family:var(--mono);font-weight:500;font-size:.74rem;letter-spacing:.06em;text-transform:uppercase;color:var(--muted)}
td.n{font-family:var(--mono);color:var(--cut);font-weight:500}
td.num{font-family:var(--mono);font-variant-numeric:tabular-nums;white-space:nowrap}
.bar{height:8px;border-radius:0;background:var(--bad);display:inline-block;vertical-align:middle}
.flow{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;counter-reset:s}
.step{border:1px solid var(--line);border-radius:0;padding:10px 12px}
.step b{display:block;font-size:.86rem}.step small{color:var(--muted);font-size:.78rem;display:block;margin-top:3px}
.step::before{counter-increment:s;content:counter(s);font-family:var(--mono);font-size:.7rem;color:var(--cut)}
p.note{color:var(--muted);font-size:.85rem;margin:8px 0 0;max-width:70ch}
.legend{display:flex;flex-wrap:wrap;gap:8px 20px;font-size:.82rem;color:var(--muted);margin-top:10px}
.legend span{display:inline-flex;align-items:center;gap:6px}.sw{width:14px;height:10px;display:inline-block;border-radius:0}
"""

E = html.escape


def svg(spec):
    st = spec['stages']
    n = len(st)
    regs = spec.get('regs', True)
    gap = 36 if regs else 24
    sw, sh, x0 = 150, 140, 20
    W = x0 * 2 + n * sw + (n - 1) * gap
    loops = spec.get('loops', [])
    top = 30 + 26 * len(loops)
    blocks = spec.get('blocks', [])
    rows = max([b.get('row', 1) for b in blocks] or [0])
    by = top + sh + 70
    H = by + rows * 80 + 20
    sx = lambda i: x0 + i * (sw + gap)
    out = [f'<svg viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="{E(spec.get("title", "diagram"))}">',
           '<defs>'] + [f'<marker id="a{k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
                        f'<path d="M0,0 L10,5 L0,10 z" fill="var(--{c})"/></marker>' for k, c in (('i', 'ink'), ('c', 'cut'), ('b', 'bus'))] + ['</defs>']
    pos = {}
    for i, s in enumerate(st):
        x = sx(i)
        out.append(f'<rect x="{x}" y="{top}" width="{sw}" height="{sh}" rx="5" fill="var(--stage)" stroke="var(--line)"/>')
        out.append(f'<text x="{x + 12}" y="{top + 28}" fill="var(--stagefg)" font-family="var(--display)" font-weight="700" font-size="20">{E(s["name"])}</text>')
        for k, ln in enumerate(s.get('lines', [])[:5]):
            out.append(f'<text x="{x + 12}" y="{top + 50 + 16 * k}" fill="var(--muted)" font-size="11.5">{E(ln)}</text>')
        pos[('stage', i)] = (x, top, sw, sh)
        if i < n - 1:
            rx = x + sw + gap / 2 - 4
            if regs:
                out.append(f'<rect x="{rx}" y="{top + 6}" width="8" height="{sh - 12}" rx="1" fill="var(--reg)"/>')
                lab = spec.get('reg_labels', {}).get(str(i))
                if lab:
                    out.append(f'<text x="{rx - 6}" y="{top + sh + 14}" fill="var(--muted)" font-family="var(--mono)" font-size="10">{E(lab)}</text>')
            out.append(f'<path d="M{x + sw} {top + sh / 2} H{rx - 2}" stroke="var(--ink)" stroke-width="1.6" fill="none" marker-end="url(#ai)"/>')
    for k, lp in enumerate(loops):
        y = 22 + 26 * k
        xa = sx(lp['from']) + sw / 2
        xb = sx(lp['to']) + sw / 2
        out.append(f'<path d="M{xa} {top} V{y} H{xb} V{top - 4}" stroke="var(--cut)" stroke-width="1.8" fill="none" stroke-dasharray="6 4" marker-end="url(#ac)"/>')
        out.append(f'<text x="{min(xa, xb) + 12}" y="{y - 5}" fill="var(--cut)" font-size="11.5">{E(lp.get("label", ""))}</text>')
        pos[('loop', k)] = (min(xa, xb), y - 8, abs(xa - xb), 16)
    for k, b in enumerate(blocks):
        i, j = b.get('under', [0, 0])
        x = sx(i)
        w = sx(j) + sw - x
        y = by + (b.get('row', 1) - 1) * 80
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="58" rx="5" fill="var(--panel)" stroke="var(--bus)"/>')
        out.append(f'<text x="{x + 12}" y="{y + 22}" fill="var(--bus)" font-size="12" font-weight="600">{E(b["name"])}</text>')
        for m, ln in enumerate(b.get('lines', [])[:2]):
            out.append(f'<text x="{x + 12}" y="{y + 39 + 14 * m}" fill="var(--muted)" font-size="11.5">{E(ln)}</text>')
        pos[('block', k)] = (x, y, w, 58)
    for ln in spec.get('links', []):
        sxp, syp, sww, shh = pos[('stage', ln['stage'])]
        bx, byy, bw, bh = pos[('block', ln['block'])]
        x = max(sxp, bx) + min(sww, bw) / 2
        if ln.get('dir') == 'up':
            out.append(f'<path d="M{x} {byy} V{syp + shh + 4}" stroke="var(--bus)" stroke-width="1.6" fill="none" marker-end="url(#ab)"/>')
        else:
            out.append(f'<path d="M{x} {syp + shh} V{byy - 4}" stroke="var(--bus)" stroke-width="1.6" fill="none" marker-end="url(#ab)"/>')
    slot = {}
    for mk in spec.get('markers', []):
        key = next((k, mk[k]) for k in ('stage', 'block', 'loop') if k in mk)
        x, y, w, h = pos[key]
        s = slot.get(key, 0)
        slot[key] = s + 1
        cx = x + w - 16 - 26 * s
        cy = y + h - 14 if key[0] != 'loop' else y + h / 2
        out.append(f'<g><circle cx="{cx}" cy="{cy}" r="11" fill="var(--cutbg)" stroke="var(--cut)" stroke-width="1.5"/>'
                   f'<text x="{cx}" y="{cy}" fill="var(--cut)" font-family="var(--mono)" font-size="11" font-weight="500" '
                   f'text-anchor="middle" dominant-baseline="central">{E(str(mk["n"]))}</text></g>')
    out.append('</svg>')
    return '\n'.join(out)


def page(spec):
    p = [f'<title>{E(spec.get("title", "Flow diagram"))}</title>',
         '<meta name="claude:viewport-fit-sides" content="cover">',
         '',
         f'<style>{CSS}</style>', '<div class="wrap"><header><div>',
         f'<h1>{E(spec.get("title", ""))}</h1>']
    if spec.get('subtitle'):
        p.append(f'<p class="sub">{E(spec["subtitle"])}</p>')
    p.append('</div><div class="tb">' + ''.join(f'<span>{E(k)}</span><b>{E(str(v))}</b>' for k, v in spec.get('meta', {}).items()) + '</div></header>')
    p.append(f'<section class="panel"><h2>Diagram</h2><div class="scroll">{svg(spec)}</div>'
             '<div class="legend"><span><i class="sw" style="background:var(--reg)"></i>register</span>'
             '<span><i class="sw" style="background:var(--cut)"></i>change (number = table row)</span>'
             '<span><i class="sw" style="background:var(--bus)"></i>bus / memory</span></div></section>')
    left, right = [], []
    if spec.get('changes'):
        rows = ''.join(f'<tr><td class="n">{E(str(c["n"]))}</td><td>{E(c.get("before", ""))}</td><td>{E(c.get("after", ""))}</td></tr>'
                       for c in spec['changes'])
        left.append(f'<section class="panel"><h2>Changes</h2><div class="scroll"><table><thead><tr><th>#</th><th>Before</th>'
                    f'<th>After</th></tr></thead><tbody>{rows}</tbody></table></div></section>')
    if spec.get('rounds') or spec.get('cost') or spec.get('notes'):
        s = ['<section class="panel">']
        if spec.get('rounds'):
            mx = max(abs(r['wns']) for r in spec['rounds']) or 1
            rows = ''.join(f'<tr><td>{E(r["step"])}</td><td class="num">{r["wns"]:.2f}</td><td class="num">{r.get("tns", 0):,.0f}</td>'
                           f'<td><i class="bar" style="width:{max(2, int(100 * abs(r["wns"]) / mx))}px"></i></td></tr>' for r in spec['rounds'])
            s.append(f'<h2>Worst slack by round</h2><div class="scroll"><table><thead><tr><th>Step</th><th>WNS</th><th>TNS</th>'
                     f'<th></th></tr></thead><tbody>{rows}</tbody></table></div>')
        for nt in spec.get('notes', []):
            s.append(f'<p class="note">{E(nt)}</p>')
        if spec.get('cost'):
            s.append(f'<h2 style="margin-top:16px">Cost</h2><p class="note" style="margin-top:0">{E(spec["cost"])}</p>')
        s.append('</section>')
        right.append(''.join(s))
    if left or right:
        p.append('<div class="cols">' + ''.join(left) + ''.join(right) + '</div>')
    if spec.get('steps'):
        p.append('<section class="panel"><h2>Steps</h2><div class="flow">' + ''.join(
            f'<div class="step"><b>{E(s["title"])}</b><small>{E(s.get("text", ""))}</small></div>' for s in spec['steps']) + '</div></section>')
    p.append('</div>')
    return '\n'.join(p)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('spec', nargs='?')
    ap.add_argument('-o', '--output')
    ap.add_argument('--example', action='store_true')
    a = ap.parse_args()
    if a.example:
        print(json.dumps(EXAMPLE, indent=1, ensure_ascii=False))
        return
    if not a.spec or not a.output:
        sys.exit('diagram.py <spec.json> -o <page.html>  (or --example)')
    spec = json.load(open(a.spec))
    if not spec.get('stages'):
        sys.exit('diagram.py: spec needs stages')
    open(a.output, 'w').write(page(spec))
    print(f'diagram.py: wrote {a.output}')


if __name__ == '__main__':
    main()
