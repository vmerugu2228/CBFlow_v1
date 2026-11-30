#!/usr/bin/env python3
"""Build CBflow_Agents_Readiness_SmartSoC.pptx on the SmartSoC master template:
one content slide — the CBflow AI agents, their capabilities and readiness.

Template: ~/Downloads/SmartSoC_Presentation_Template V3.0  (Jan 26).pptx
(same chrome and palette as build_micron_rfp_deck_smartsoc.py)
"""
import os

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt

TEMPLATE = os.path.expanduser('~/Downloads/SmartSoC_Presentation_Template V3.0  (Jan 26).pptx')
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'CBflow_Agents_Readiness_SmartSoC.pptx')

# SmartSoC brand palette (as build_micron_rfp_deck_smartsoc.py)
NAVY   = RGBColor(0x0B, 0x1F, 0x3A)
TEAL   = RGBColor(0x0E, 0xA5, 0xE9)
TEAL_D = RGBColor(0x02, 0x74, 0x90)
GREEN  = RGBColor(0x00, 0xA6, 0x4F)
INK    = RGBColor(0x0F, 0x14, 0x1B)
BODY   = RGBColor(0x33, 0x39, 0x46)
MUTED  = RGBColor(0x6B, 0x72, 0x80)
WHITE  = RGBColor(0xFF, 0xFF, 0xFF)
PANEL  = RGBColor(0xF4, 0xF6, 0xFB)
LINE   = RGBColor(0xD4, 0xDA, 0xE5)
BAND   = RGBColor(0xE0, 0xF2, 0xFE)
FONT   = 'Calibri'

AGENTS = [
    # area, agent, capability
    ('Spec & RTL', 'spec2rtl', 'Spec → micro-architecture → RTL; independent reference model and self-checking testbench; lint, synthesis, simulation and formal gates until clean'),
    ('Implementation', 'rtl2gds', 'Whole hierarchy bottom-up: synthesis → floorplan → place & route → signoff (STA / PV / LEC); strict signoff gates, exit releases, locks, library roll-up'),
    ('Implementation', 'floorplan', 'Die sizing, macro and pin placement, partitioning advice, congestion probe before committing an area'),
    ('Implementation', 'timing-eco', 'Minimal timing ECO change list, approval, signoff STA, no-regression gate'),
    ('Implementation', 'drc-fix', 'DRC classified by rule and hotspot, local repair through the ECO flow, re-check with PV'),
    ('Implementation', 'library-manager', 'Versioned library tags, view checks per category, netlist / RTL cell checks, block port compatibility'),
    ('Signoff & compute', 'checklist', 'Exit checklists for every milestone, ranked triage, waivers within policy, verified-fix store'),
    ('Signoff & compute', 'lsf-manager', 'Used vs allocated memory and CPU, right-sizing, stuck runs and idle sessions flagged, efficiency stats'),
]


def _strip_existing_slides(prs):
    sld = prs.slides._sldIdLst
    for s in list(sld):
        prs.part.drop_rel(s.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'))
        sld.remove(s)


def _rect(slide, l, t, w, h, fill, line=None):
    sh = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, l, t, w, h)
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line
        sh.line.width = Pt(0.75)
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    sh.shadow.inherit = False
    return sh


def _tb(slide, l, t, w, h, text, *, size=11, bold=False, color=INK, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP):
    tf = slide.shapes.add_textbox(l, t, w, h).text_frame
    tf.margin_left = tf.margin_right = Inches(0.04)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    p = tf.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    r.text = text
    r.font.name = FONT
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = color
    return tf


def _cell(cell, text, *, size=12, bold=False, color=BODY, fill=None, align=PP_ALIGN.LEFT):
    cell.text = ''
    tf = cell.text_frame
    tf.word_wrap = True
    cell.margin_left = cell.margin_right = Inches(0.08)
    cell.margin_top = cell.margin_bottom = Inches(0.03)
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    r.text = text
    r.font.name = FONT
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = color
    if fill is not None:
        cell.fill.solid()
        cell.fill.fore_color.rgb = fill


def slide_agents(prs):
    s = prs.slides.add_slide(prs.slide_layouts[4])          # Blank SS (template chrome)
    _tb(s, Inches(0.7), Inches(1.55), Inches(18.6), Inches(0.35), 'CBFLOW · AI AGENTS · NOV 2026',
        size=12, bold=True, color=TEAL_D)
    _tb(s, Inches(0.7), Inches(1.88), Inches(18.6), Inches(0.6),
        'CBflow AI agents — spec to GDS, tested internally, tape-out testing in progress', size=28, bold=True, color=NAVY)
    _rect(s, Inches(0.7), Inches(2.5), Inches(1.0), Inches(0.06), TEAL)

    # agents table (left)
    rows, cols = len(AGENTS) + 1, 3
    left, top, width = Inches(0.7), Inches(2.75), Inches(13.6)
    tbl = s.shapes.add_table(rows, cols, left, top, width, Inches(0.62) * rows).table
    widths = [2.2, 2.3, 9.1]
    for i, w in enumerate(widths):
        tbl.columns[i].width = Inches(w)
    for i, h in enumerate(['Area', 'Agent', 'Capability']):
        _cell(tbl.cell(0, i), h, size=14, bold=True, color=WHITE, fill=NAVY)
    prev = None
    for r, (area, name, cap) in enumerate(AGENTS, start=1):
        band = BAND if area in ('Spec & RTL', 'Signoff & compute') else WHITE
        _cell(tbl.cell(r, 0), area if area != prev else '', size=13, bold=True, color=TEAL_D, fill=band)
        _cell(tbl.cell(r, 1), name, size=14, bold=True, color=NAVY, fill=band)
        _cell(tbl.cell(r, 2), cap, size=13, color=BODY, fill=band)
        prev = area
    tbl.rows[0].height = Inches(0.5)
    for r in range(1, rows):
        tbl.rows[r].height = Inches(0.62)

    # porting project (right) — how we are ready to port
    px, py, pw, ph = Inches(14.6), Inches(2.75), Inches(4.7), Inches(5.5)
    _rect(s, px, py, pw, ph, PANEL, line=LINE)
    _rect(s, px, py, pw, Inches(0.55), NAVY)
    _tb(s, px + Inches(0.2), py + Inches(0.08), pw - Inches(0.4), Inches(0.42), 'Porting project — how we are ready',
        size=16, bold=True, color=WHITE)
    points = [
        ('Framework-native', 'the agents drive CBflow’s own flows, configs, releases and exits, so they move with the framework to a new project, node or tool set.'),
        ('Fast bring-up', 'project configs, hierarchy, library tags and exit plans set up from a reference project; runs launch from day one.'),
        ('Tool handlers in place', 'vendor tool handlers already exist in the framework; reports reach the agents through one summary layer.'),
        ('Library checks first', 'versioned library tags with view and cell checks catch missing or mismatched cells before the first run.'),
        ('Gates carry over', 'signoff verdicts, exit order, release locks, roles and audit work unchanged on the new project.'),
        ('Learnings transfer', 'verified fixes per technology and block, and measured compute sizing, are reused from the first run.'),
    ]
    y = py + Inches(0.7)
    for head, txt in points:
        tf = _tb(s, px + Inches(0.2), y, pw - Inches(0.4), Inches(0.78), '', size=11)
        p = tf.paragraphs[0]
        p.runs[0].text = head + ' — '
        p.runs[0].font.bold = True
        p.runs[0].font.color.rgb = TEAL_D
        r2 = p.add_run()
        r2.text = txt
        r2.font.name = FONT
        r2.font.size = Pt(11)
        r2.font.color.rgb = BODY
        y += Inches(0.79)

    # key KPIs (bottom band) — measured in internal testing
    ky = Inches(8.45)
    _tb(s, Inches(0.7), ky, Inches(10), Inches(0.35), 'KEY KPIs · INTERNAL TESTING', size=12, bold=True, color=TEAL_D)
    kpis = [
        ('25', 'exit milestones', 'checked at every exit'),
        ('16 / 16', 'hierarchy steps passed', 'rtl2gds, synthesis to signoff release'),
        ('5 / 5', 'spec2rtl gates clean', 'blind regeneration from spec'),
        ('98%', 'less log text read', 'per failure: 2,057 → ~25 lines'),
        ('420', 'regression tests', 'automated, passing'),
    ]
    kw, kg = Inches(3.576), Inches(0.18)
    kx = Inches(0.7)
    for i, (num, lbl, sub) in enumerate(kpis):
        fill = NAVY if i % 2 == 0 else TEAL_D
        _rect(s, kx, ky + Inches(0.4), kw, Inches(1.55), fill)
        _tb(s, kx, ky + Inches(0.45), kw, Inches(0.7), num, size=32, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
        _tb(s, kx, ky + Inches(1.1), kw, Inches(0.35), lbl, size=13, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
        _tb(s, kx + Inches(0.1), ky + Inches(1.45), kw - Inches(0.2), Inches(0.45), sub, size=11, color=BAND,
            align=PP_ALIGN.CENTER)
        kx += kw + kg

    notes = s.notes_slide.notes_text_frame
    notes.text = ('The CBflow agents cover spec to GDS: spec to RTL, the backend from synthesis to signoff and '
                  'release, floorplanning, timing and DRC closure, library management, exit checklists and compute. '
                  'They are tested internally end to end; testing on a tape-out project is in progress. For a porting '
                  'project they move with the CBflow framework: bring-up from a reference project, tool handlers and '
                  'one report summary layer already in place, library checks before the first run, the same gates, '
                  'roles and audit, and verified fixes and compute sizing reused from the start.')
    return s


def main():
    if not os.path.isfile(TEMPLATE):
        raise SystemExit(f'template not found: {TEMPLATE}')
    prs = Presentation(TEMPLATE)
    _strip_existing_slides(prs)
    slide_agents(prs)
    prs.save(OUT)
    print(f'wrote: {OUT}  ({len(prs.slides)} slide, {prs.slide_width / 914400:.2f}" x {prs.slide_height / 914400:.2f}")')


if __name__ == '__main__':
    main()
