#!/usr/bin/env python3
"""
Build CBflow_AI_Capabilities_Deck.pptx — the CBflow update deck, in the
SmartSoC format: built on the SmartSoC master template with its own layouts,
brand palette and fonts (Template Guidelines slide: Montserrat + Calibri;
Grey #404040, Blue #2254C5, Green #00D700), written in plain, people-first
language.

Template: ~/Downloads/SmartSoC_Presentation_Template V3.0  (Jan 26).pptx
  20.0" x 11.25" (16:9). Layouts used:
    [1]  '1_Custom Layout'  — cover (waves + logo; title, subtitle, date)
    [2]  'Separator Slide'  — section opener (chip icon + section name)
    [3]  'Title slide 1'    — content pages (brand title placeholder)
    [0]  '6_Blank'          — Thank You

Slides:
  1  Cover
  2  What we'll cover
  3  ── 01 CBflow today
  4  One framework for the whole chip
  5  ── 02 How the agents work
  6  How they work with you
  7  From RFP to tape-out, an agent at every step (skills per stage + KPIs)
  8  ── 03 The skills we've built
  9  Skills I — spec to a placed block   (the one place each skill is named
  10 Skills II — timing, closure, flow     and described)
  11 ── 04 Where it is working
  12 Just ask — SmartGenie in everyday use
  13 Where we're putting this to work (22nm FDSOI)
  14 Quality gates that grow with the project
  15 Thank You
"""

import datetime
import os

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

TEMPLATE = os.path.expanduser('~/Downloads/SmartSoC_Presentation_Template V3.0  (Jan 26).pptx')
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'CBflow_AI_Capabilities_Deck.pptx')

# ── SmartSoC brand palette (Template Guidelines) + tints ──
GREY = RGBColor(0x40, 0x40, 0x40)      # brand Grey — body text
BLUE = RGBColor(0x22, 0x54, 0xC5)      # brand Blue 1 — primary accent
BLUE_DK = RGBColor(0x17, 0x39, 0x8A)   # Blue 1, darker — headings on tints
GREEN = RGBColor(0x00, 0xD7, 0x00)     # brand Green — accent bars, ticks
GREEN_DK = RGBColor(0x1E, 0x8E, 0x3E)  # Green, darker — readable on white
INK = RGBColor(0x1A, 0x1A, 0x1A)
MUTED = RGBColor(0x76, 0x7B, 0x86)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
TINT_B = RGBColor(0xEC, 0xF1, 0xFC)    # Blue tint panel
TINT_G = RGBColor(0xEA, 0xF8, 0xEC)    # Green tint panel
PANEL = RGBColor(0xF5, 0xF6, 0xF8)
LINE = RGBColor(0xD9, 0xDD, 0xE5)

TITLE_FONT = 'Montserrat'
FONT = 'Calibri'

L_COVER, L_SEP, L_CONTENT, L_THANKS = 1, 2, 3, 0
X0, CW = Inches(0.92), Inches(18.16)   # content left edge / width (title placeholder)


# ── helpers ────────────────────────────────────────────────────────────
def _strip_existing_slides(prs):
    sld = prs.slides._sldIdLst
    for s in list(sld):
        prs.part.drop_rel(s.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'))
        sld.remove(s)


def _rect(slide, l, t, w, h, fill, line=None, shape=MSO_SHAPE.RECTANGLE, corner=None):
    sh = slide.shapes.add_shape(shape, l, t, w, h)
    if corner is not None:
        sh.adjustments[0] = corner
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line
        sh.line.width = Pt(0.75)
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    sh.shadow.inherit = False
    return sh


def _card(slide, l, t, w, h, fill=WHITE, line=LINE):
    return _rect(slide, l, t, w, h, fill, line, MSO_SHAPE.ROUNDED_RECTANGLE, corner=0.06)


def _tb(slide, l, t, w, h, text, *, size=14, bold=False, italic=False, color=GREY, font=FONT,
        align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP):
    tf = slide.shapes.add_textbox(l, t, w, h).text_frame
    tf.margin_left = tf.margin_right = Inches(0.04)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    p = tf.paragraphs[0]
    p.alignment = align
    _runs(p, text, size=size, bold=bold, italic=italic, color=color, font=font)
    return tf


def _runs(p, text, *, size, color, bold=False, italic=False, font=FONT, bold_color=None):
    """Add `text` to paragraph p; **spans** are bold (in bold_color when given)."""
    for i, chunk in enumerate(text.split('**')):
        if not chunk:
            continue
        r = p.add_run()
        r.text = chunk
        r.font.name = font
        r.font.size = Pt(size)
        r.font.italic = italic
        r.font.bold = bold or i % 2 == 1
        r.font.color.rgb = (bold_color or color) if i % 2 == 1 else color


def _bullets(slide, l, t, w, h, items, *, size=14, color=GREY, mark='—', mark_color=GREEN_DK, gap=6):
    tf = slide.shapes.add_textbox(l, t, w, h).text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.04)
    for i, it in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(gap)
        r = p.add_run()
        r.text = f'{mark}  '
        r.font.name, r.font.size, r.font.bold, r.font.color.rgb = FONT, Pt(size), True, mark_color
        _runs(p, it, size=size, color=color, bold_color=INK)
    return tf


def _pill(slide, l, t, w, h, text, *, fill, color=WHITE, size=12, bold=True):
    sh = _rect(slide, l, t, w, h, fill, None, MSO_SHAPE.ROUNDED_RECTANGLE, corner=0.5)
    tf = sh.text_frame
    tf.margin_left = tf.margin_right = Inches(0.08)
    tf.margin_top = tf.margin_bottom = Inches(0.01)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    _runs(p, text, size=size, bold=bold, color=color)
    return sh


def _footer(s, n):
    _tb(s, Inches(15.92), Inches(10.56), Inches(3.17), Inches(0.4), 'Confidential', size=10, color=MUTED,
        align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE)
    _tb(s, Inches(9.6), Inches(10.56), Inches(0.8), Inches(0.4), str(n), size=10, color=MUTED,
        align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)


def _notes(s, text):
    s.notes_slide.notes_text_frame.text = text


def content(prs, title, lead=None):
    """A content page: brand title placeholder + an optional one-line lead under it."""
    s = prs.slides.add_slide(prs.slide_layouts[L_CONTENT])
    ph = s.shapes.title
    ph.text_frame.clear()
    p = ph.text_frame.paragraphs[0]
    r = p.add_run()
    r.text = title
    r.font.name, r.font.size, r.font.color.rgb = TITLE_FONT, Pt(30), GREY
    _rect(s, X0, Inches(1.92), Inches(0.9), Inches(0.07), GREEN)
    if lead:
        _tb(s, X0, Inches(2.12), CW, Inches(0.8), lead, size=17, color=GREY)
    _footer(s, len(prs.slides))
    return s


def separator(prs, number, name, line):
    s = prs.slides.add_slide(prs.slide_layouts[L_SEP])
    for ph in s.placeholders:
        tf = ph.text_frame
        tf.clear()
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        _runs(p, f'{number}  ', size=30, color=GREEN_DK, bold=True, font=TITLE_FONT)
        _runs(p, name, size=30, color=GREY, bold=True, font=TITLE_FONT)
        p2 = tf.add_paragraph()
        p2.alignment = PP_ALIGN.CENTER
        _runs(p2, line, size=16, color=MUTED)
    return s


# ── 1  Cover ───────────────────────────────────────────────────────────
def slide_cover(prs):
    s = prs.slides.add_slide(prs.slide_layouts[L_COVER])
    for ph in s.placeholders:
        idx = ph.placeholder_format.idx
        tf = ph.text_frame
        tf.clear()
        tf.word_wrap = True
        p = tf.paragraphs[0]
        if idx == 0:
            _runs(p, 'CBflow, with AI agents on the team', size=34, color=GREY, bold=True, font=TITLE_FONT)
        elif idx == 2:
            _runs(p, 'SmartSoC Solutions  |  CBflow update — agents and skills', size=18, color=BLUE,
                  font=TITLE_FONT)
        elif idx == 10:
            _runs(p, datetime.date.today().strftime('%B %Y'), size=14, color=MUTED, font=TITLE_FONT)
    _notes(s, 'An update on CBflow: where the framework is today, the AI agents we have added, '
              'the skills behind them, and where they are already earning their keep.')


# ── 2  Agenda ──────────────────────────────────────────────────────────
def slide_agenda(prs):
    s = content(prs, 'What we’ll cover')
    items = [
        ('01', 'CBflow today', 'One framework that runs every discipline of a chip, the same way.'),
        ('02', 'How the agents work', 'How an agent works alongside you, and where each one fits from RFP to tape-out.'),
        ('03', 'The skills we’ve built', 'All twenty, in plain words: what each does and what you can ask it.'),
        ('04', 'Where it is working', 'Everyday use, live programs, and the quality gates behind every exit.'),
    ]
    w, g, t = Inches(4.34), Inches(0.27), Inches(3.0)
    for i, (n, head, sub) in enumerate(items):
        l = X0 + i * (w + g)
        _card(s, l, t, w, Inches(5.6), fill=PANEL, line=None)
        _tb(s, l + Inches(0.4), t + Inches(0.45), w, Inches(1.1), n, size=54, bold=True,
            color=BLUE if i % 2 == 0 else GREEN_DK, font=TITLE_FONT)
        _rect(s, l + Inches(0.45), t + Inches(1.7), Inches(0.7), Inches(0.06), GREEN)
        _tb(s, l + Inches(0.4), t + Inches(1.95), w - Inches(0.7), Inches(0.9), head, size=22, bold=True,
            color=GREY, font=TITLE_FONT)
        _tb(s, l + Inches(0.4), t + Inches(2.95), w - Inches(0.75), Inches(2.4), sub, size=16, color=GREY)


# ── 4  CBflow today ────────────────────────────────────────────────────
def slide_cbflow(prs):
    s = content(prs, 'One framework for the whole chip',
                'CBflow runs every step of chip design — RTL checks to signoff, analog included — the same way, '
                'for every block and every team.')
    tiles = [
        ('12', 'Physical design', 'Synthesis to signoff: floorplan, place & route, timing, power, physical checks, ECOs'),
        ('7', 'Design for test', 'Test insertion, scan, ATPG and gate-level simulation'),
        ('9', 'Verification', 'From spec ramp-up and test planning to milestone regressions and signoff'),
        ('5', 'RTL quality', 'Spec, lint, clock- and reset-domain crossings, power intent'),
        ('5', 'Analog design', 'Spec, schematic, simulation, post-layout checks and models'),
        ('5', 'Analog layout', 'Layout, DRC / LVS, extraction and abstracts handed to PD'),
    ]
    w, g, t, h = Inches(2.86), Inches(0.2), Inches(3.05), Inches(2.55)
    for i, (n, name, sub) in enumerate(tiles):
        l = X0 + i * (w + g)
        _card(s, l, t, w, h, fill=TINT_B if i % 2 == 0 else TINT_G, line=None)
        _tb(s, l + Inches(0.25), t + Inches(0.12), w, Inches(0.9), n, size=40, bold=True,
            color=BLUE if i % 2 == 0 else GREEN_DK, font=TITLE_FONT)
        _tb(s, l + Inches(0.25), t + Inches(0.98), w - Inches(0.4), Inches(0.4), name, size=15, bold=True, color=INK)
        _tb(s, l + Inches(0.25), t + Inches(1.38), w - Inches(0.4), Inches(1.15), sub, size=12.5, color=GREY)
    _tb(s, X0, t + h + Inches(0.08), CW, Inches(0.35), '43 flows in all, each one a CBflow run you can watch, '
        'repeat and release.', size=13, italic=True, color=MUTED)
    cards = [
        ('Built to be trusted', BLUE, [
            'A run only counts when the tool **really ran** and the outputs are real — no silent passes.',
            'Every exit has a checklist: **32 milestones** across six disciplines.',
            'Releases are **versioned, ordered and locked** when it matters.']),
        ('Visible to everyone', GREEN_DK, [
            'A **live dashboard** for every run, from the first stage to the release.',
            '**SmartGrid** shows every block, phase and exit of the whole chip.',
            'Clear roles and approvals, so the **right person signs off**.']),
        ('Works with the tools you have', GREY, [
            '**Synopsys and Cadence** flows, side by side.',
            'A complete **open-source flow on sky130** for fast bring-up.',
            'Runs on a workstation or on **LSF**, with compute tracked per job.']),
    ]
    w, g, t, h = Inches(5.92), Inches(0.2), Inches(6.2), Inches(4.1)
    for i, (head, col, items) in enumerate(cards):
        l = X0 + i * (w + g)
        _card(s, l, t, w, h)
        _rect(s, l, t + Inches(0.3), Inches(0.09), Inches(0.5), col)
        _tb(s, l + Inches(0.35), t + Inches(0.28), w, Inches(0.55), head, size=19, bold=True, color=col,
            font=TITLE_FONT)
        _bullets(s, l + Inches(0.35), t + Inches(1.0), w - Inches(0.6), h - Inches(1.1), items, size=14)
    _notes(s, 'Six disciplines, 43 flows, one way of working. What makes it trustworthy: a stage only passes '
              'when the tool genuinely ran, every exit has a checklist, and releases are versioned and ordered.')


# ── skill groups (colours for the catalogue) ───────────────────────────
GROUPS = [
    ('Front end', 'From the customer’s RFP to clean, verified RTL', BLUE, [
        ('rfp2proposal', 'RFP to proposal'), ('project-kickoff', 'new project setup'),
        ('reverse-engineering', 'legacy RTL to spec'), ('spec2rtl', 'spec to clean RTL'),
        ('openip', 'reuse proven open IP'), ('flow-diagram', 'block & pipeline diagrams')]),
    ('Implementation', 'From RTL to a placed, routed and released block', GREEN_DK, [
        ('rtl2gds', 'the whole backend, bottom-up'), ('floorplan', 'macros, pins, congestion'),
        ('mmmc-manager', 'the corners that matter'), ('library-manager', 'library tags & views'),
        ('rtl-timing', 'timing fixes in the RTL')]),
    ('Closure & signoff', 'Close timing and DRC, and clear every exit', BLUE_DK, [
        ('timing-analysis', 'what fails, and why'), ('timing-eco', 'smallest safe timing fix'),
        ('drc-fix', 'local DRC repair'), ('checklist', 'exit checklists & waivers')]),
    ('Running the flow', 'Configs, commands, releases, compute and people', GREY, [
        ('config-manager', 'where a setting comes from'), ('cmd-manager', 'command files & stages'),
        ('flow-manager', 'framework releases'), ('lsf-manager', 'compute used vs asked'),
        ('user-manager', 'roles & access')]),
]


def slide_how(prs):
    s = content(prs, 'How they work with you',
                'You stay in charge. The agent does the legwork, shows you exactly what it wants to do, and waits '
                'for your go-ahead.')
    steps = [('You ask', 'In plain words, from your terminal.'),
             ('The agent takes it on', 'It picks the right tools and does the digging.'),
             ('It shows you the plan', 'Exactly what it will change or run, and why.'),
             ('You say yes', 'Or the Chip Lead approves it on SmartGrid.'),
             ('It runs in CBflow', 'Real runs you can watch on the dashboard.')]
    w, aw, t, h = Inches(3.2), Inches(0.54), Inches(3.1), Inches(2.1)
    for i, (head, sub) in enumerate(steps):
        l = X0 + i * (w + aw)
        _card(s, l, t, w, h, fill=TINT_B if i != 3 else TINT_G, line=None)
        _pill(s, l + Inches(0.25), t + Inches(0.25), Inches(0.5), Inches(0.5), str(i + 1),
              fill=BLUE if i != 3 else GREEN_DK, size=15)
        _tb(s, l + Inches(0.25), t + Inches(0.88), w - Inches(0.4), Inches(0.45), head, size=17, bold=True,
            color=INK, font=TITLE_FONT)
        _tb(s, l + Inches(0.25), t + Inches(1.35), w - Inches(0.4), Inches(0.7), sub, size=13.5, color=GREY)
        if i < len(steps) - 1:
            _rect(s, l + w + Inches(0.1), t + h / 2 - Inches(0.17), aw - Inches(0.2), Inches(0.34), GREEN,
                  None, MSO_SHAPE.RIGHT_ARROW)
    cards = [
        ('Nothing happens without a yes', BLUE, [
            'Anything that **writes, launches or releases** stops and asks first.',
            'An approval is **single-use** and tied to exactly what you were shown.',
            '**Releases, waivers and access** always need a person — never automatic.']),
        ('Focused, not flooded', GREEN_DK, [
            'Agents read a **short triage** of a log, not the whole thing.',
            'They get **straight to the first real error** instead of wading through the log.',
            'We track what each skill uses, so we can **keep it lean**.']),
        ('Same rules as everyone', GREY, [
            'Agents launch **real CBflow runs** you can follow live.',
            'Exit order, release locks and checklists **apply unchanged**.',
            'Fixes that worked are **remembered, with proof**, and reused next time.']),
    ]
    w, g, t, h = Inches(5.92), Inches(0.2), Inches(5.55), Inches(4.75)
    for i, (head, col, items) in enumerate(cards):
        l = X0 + i * (w + g)
        _card(s, l, t, w, h)
        _rect(s, l, t + Inches(0.3), Inches(0.09), Inches(0.5), col)
        _tb(s, l + Inches(0.35), t + Inches(0.28), w, Inches(0.55), head, size=19, bold=True, color=col,
            font=TITLE_FONT)
        _bullets(s, l + Inches(0.35), t + Inches(1.05), w - Inches(0.6), h - Inches(1.2), items, size=15, gap=10)
    _notes(s, 'Every agent works through its own small set of tools. Anything that changes state comes back '
              'as a preview first, and only runs once a person says yes — in the session, or the Chip Lead on '
              'SmartGrid. Releases, waivers and access are never automatic.')


def slide_chain(prs):
    s = content(prs, 'From RFP to tape-out, an agent at every step',
                'The agents hand work to each other along the way: the one that reads timing names who should fix '
                'it, and the backend agent calls in floorplan, timing or DRC help when a step needs it.')
    stages = [('RFP & proposal', ['rfp2proposal']), ('Kickoff', ['project-kickoff']),
              ('Spec & IP', ['reverse-engineering', 'openip', 'flow-diagram']), ('RTL', ['spec2rtl', 'rtl-timing']),
              ('Backend', ['rtl2gds', 'floorplan', 'library-manager', 'mmmc-manager']),
              ('Closure', ['timing-analysis', 'timing-eco', 'drc-fix']), ('Exit & release', ['checklist'])]
    t, h, w, step = Inches(3.2), Inches(0.85), Inches(2.78), Inches(2.6)
    for i, (name, agents) in enumerate(stages):
        l = X0 + i * step
        ch = s.shapes.add_shape(MSO_SHAPE.PENTAGON if i == 0 else MSO_SHAPE.CHEVRON, l, t, w, h)
        ch.fill.solid()
        ch.fill.fore_color.rgb = BLUE if i % 2 == 0 else GREEN_DK
        ch.line.fill.background()
        ch.shadow.inherit = False
        tf = ch.text_frame
        tf.margin_left, tf.margin_right = Inches(0.35), Inches(0.2)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        _runs(p, name, size=14, bold=True, color=WHITE)
        _card(s, l + Inches(0.22), t + h + Inches(0.2), w - Inches(0.44), Inches(1.45), fill=PANEL, line=None)
        _tb(s, l + Inches(0.22), t + h + Inches(0.3), w - Inches(0.44), Inches(0.7), str(len(agents)), size=30,
            bold=True, color=BLUE if i % 2 == 0 else GREEN_DK, align=PP_ALIGN.CENTER, font=TITLE_FONT)
        _tb(s, l + Inches(0.22), t + h + Inches(1.0), w - Inches(0.44), Inches(0.4),
            'skill' if len(agents) == 1 else 'skills', size=13, color=GREY, align=PP_ALIGN.CENTER)
    on_t = Inches(6.0)
    _card(s, X0, on_t, CW, Inches(0.6), fill=TINT_G, line=None)
    tf = _tb(s, X0 + Inches(0.3), on_t, CW - Inches(0.5), Inches(0.6), '', size=14, anchor=MSO_ANCHOR.MIDDLE)
    _runs(tf.paragraphs[0], '**+ 5 always on**   keeping configs, command files, framework releases, compute and '
          'people in order at every step. Every skill is described in the next section.', size=14, color=GREY,
          bold_color=GREEN_DK)
    ky = Inches(7.0)
    _tb(s, X0, ky, Inches(10), Inches(0.35), 'WHAT WE HAVE MEASURED SO FAR', size=13, bold=True, color=BLUE)
    kpis = [('20', 'skills, each with an agent', 'every one behind an approval gate'),
            ('16 / 16', 'hierarchy steps passed', 'rtl2gds, synthesis to signoff release'),
            ('5 / 5', 'spec2rtl gates clean', 'blind regeneration from the spec'),
            ('98%', 'less log reading', 'per failure: 2,057 → ~25 lines')]
    kw, kg = Inches(4.39), Inches(0.2)
    for i, (num, lbl, sub) in enumerate(kpis):
        l = X0 + i * (kw + kg)
        _card(s, l, ky + Inches(0.42), kw, Inches(1.55), fill=BLUE if i % 2 == 0 else GREEN_DK, line=None)
        _tb(s, l, ky + Inches(0.45), kw, Inches(0.7), num, size=30, bold=True, color=WHITE, align=PP_ALIGN.CENTER,
            font=TITLE_FONT)
        _tb(s, l, ky + Inches(1.1), kw, Inches(0.35), lbl, size=14, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
        _tb(s, l + Inches(0.1), ky + Inches(1.45), kw - Inches(0.2), Inches(0.45), sub, size=11.5, color=WHITE,
            align=PP_ALIGN.CENTER)
    _notes(s, 'There is an agent at every step from the RFP to the release. The numbers come from our own '
              'end-to-end testing on the open-source sky130 projects; testing on a tape-out project is under way.')


# ── 10-11  Skills catalogue ────────────────────────────────────────────
SKILLS = [
    # (skill, group, what it does, try asking)
    ('rfp2proposal', 'Front end', 'Reads a customer RFP section by section and quotes every requirement word for word. '
     'It asks about anything the RFP leaves open, then builds the estimate, compliance matrix and proposal deck — '
     'every number traceable.', 'Turn this RFP into a proposal for 22nm.'),
    ('project-kickoff', 'Front end', 'Sets up a new project from one we already trust: phases, hierarchy, corners, '
     'library tag, owners and the full config set — then proves a first run launches.',
     'Kick off a new project like opensky, on sky130.'),
    ('reverse-engineering', 'Front end', 'Takes legacy RTL and old constraints and writes back the spec, registers and '
     'micro-architecture, with file-and-line evidence — then proves it against the original design.',
     'Recover the spec of this UART so we can port it.'),
    ('spec2rtl', 'Front end', 'Turns a block spec into a micro-architecture you approve, then RTL, a reference model '
     'and a self-checking testbench — and keeps going until lint, synthesis and simulation are clean.',
     'Write the RTL for gcd from its P3 spec.'),
    ('openip', 'Front end', 'Searches our open-source IP pool by function or protocol, checks licence and silicon '
     'history, proposes what to reuse, and audits the licences of a finished design.',
     'Do we have a proven APB UART we can reuse?'),
    ('flow-diagram', 'Front end', 'Draws block, pipeline and data-path diagrams from a small data file, in our clean '
     'datasheet style, and releases them with the spec.', 'Draw the pipeline of the AI subsystem.'),
    ('rtl2gds', 'Implementation', 'Runs the whole backend bottom-up across the hierarchy — synthesis, floorplan, '
     'place and route, signoff, release and checklist — in parallel, with live progress.',
     'Take opensky to PRO_EXIT.'),
    ('floorplan', 'Implementation', 'Places macros and pins by our rules inside a fixed die, probes congestion on a '
     'few candidates in one run, and recommends the cleanest.', 'Floorplan ai_subsys and check congestion.'),
    ('mmmc-manager', 'Implementation', 'Works out which corners and modes really matter — dominant, redundant or '
     'missing — and recommends the scenario sets for PNR, signoff and power.', 'Which corners can we drop for PNR?'),
    ('library-manager', 'Implementation', 'Builds and checks the versioned library tags our flows read: the right views '
     'for every cell and block, and matching ports on every hard block.',
     'Build a new project tag with the latest block releases.'),
    ('rtl-timing', 'Implementation', 'Finds which RTL chains create the critical paths, module by module, and proposes '
     'RTL fixes with their cycle cost when the backend alone can’t close them.',
     'Which RTL should we change to close gcd timing?'),
    ('timing-analysis', 'Closure & signoff', 'Reads the timing of a run and gives a straight verdict per path group and '
     'corner: what fails, why, and who should fix it. Read-only.', 'Why is STA failing on ctrl_subsys?'),
    ('timing-eco', 'Closure & signoff', 'Proposes the smallest set of buffers, resizes and hold fixes, runs the ECO with '
     'STA and equivalence checks, and keeps it only if nothing got worse.', 'Fix the hold violations after BTO STA.'),
    ('drc-fix', 'Closure & signoff', 'Groups DRC errors by rule and hotspot, repairs them locally through the ECO flow, '
     'and re-checks with physical verification.', 'Clean up the PV DRC errors on gcd.'),
    ('checklist', 'Closure & signoff', 'Runs the exit checklist, explains what is blocking a milestone and why, suggests '
     'fixes and waivers within policy, and points out checks we are missing.', 'Why is BTO blocked for mac_array?'),
    ('config-manager', 'Running the flow', 'Answers “where is this set, and which value wins?” across the config '
     'cascade, and makes owner-approved edits with a backup and an automatic undo.',
     'Why is the PNR utilisation set to 0.6?'),
    ('cmd-manager', 'Running the flow', 'Keeps command files and stage handlers healthy: finds gaps, lints, scaffolds a '
     'new stage from a sibling, and retires old ones safely.', 'Add a new stage to the open-source PNR flow.'),
    ('flow-manager', 'Running the flow', 'Tracks which framework release each project runs, what has changed since, and '
     'the failures that keep coming back — and cuts new releases with approval.',
     'Is opensky on the latest flow release?'),
    ('lsf-manager', 'Running the flow', 'Shows compute requested versus actually used, flags stuck jobs and forgotten '
     'sessions, and right-sizes memory per block and stage.', 'Where are we wasting compute this week?'),
    ('user-manager', 'Running the flow', 'Looks after people and roles: who can do what, onboarding and offboarding, '
     'access checks, and the move to enforced access.', 'Can this engineer release BTO on opensky?'),
]
GROUP_COL = {g[0]: g[2] for g in GROUPS}


def slide_skills(prs, title, lead, items):
    s = content(prs, title, lead)
    cols, w, g = 2, Inches(8.98), Inches(0.2)
    t0, h, gy = Inches(2.95), Inches(1.43), Inches(0.08)
    for i, (name, grp, what, ask) in enumerate(items):
        col = GROUP_COL[grp]
        l = X0 + (i % cols) * (w + g)
        t = t0 + (i // cols) * (h + gy)
        _card(s, l, t, w, h)
        _rect(s, l, t + Inches(0.18), Inches(0.08), h - Inches(0.36), col)
        _tb(s, l + Inches(0.3), t + Inches(0.1), Inches(4), Inches(0.4), name, size=15.5, bold=True, color=col)
        _pill(s, l + w - Inches(2.05), t + Inches(0.14), Inches(1.85), Inches(0.32), grp, fill=PANEL, color=col,
              size=10.5)
        _tb(s, l + Inches(0.3), t + Inches(0.47), w - Inches(0.5), Inches(0.66), what, size=12, color=GREY)
        _tb(s, l + Inches(0.3), t + Inches(1.08), w - Inches(0.5), Inches(0.32), f'Try: “{ask}”', size=11.5,
            italic=True, color=col)
    return s


# ── 13  SmartGenie ─────────────────────────────────────────────────────
def slide_smartgenie(prs):
    s = content(prs, 'Just ask — SmartGenie in everyday use',
                'SmartGenie is our on-prem assistant for CBflow. You describe what you need; it creates the '
                'workspace, runs the flow, finds the cause of a failure and remembers what fixed it.')
    ex = [('Create & run', '“Create a SYNTH_PNR workspace and run it.”',
           'Set up the workspace and ran the full flow.', '13 of 13 stages passed'),
          ('Hand-off between flows', '“Set up STA to read from the SYNTH_PNR run.”',
           'Pointed STA at the earlier run; every input wired automatically.', 'Netlist, SDC and SPEF ready'),
          ('Regression', '“Run all six flows and tell me how they did.”',
           'Ran the flows in parallel and summarised each one.', '6 of 6 passed, with runtimes'),
          ('Root cause', '“Why did place1 fail in the last run?”',
           'Read the log and the run history, checked the knowledge base.', 'Congestion above 85% — fix proposed'),
          ('Release readiness', '“Are we ready for the BTO release?”',
           'Checked every block’s checklist and release status.', 'Not yet: one block missing PV, two not started'),
          ('Learn & share', '“Remember that AOCV after CTS cleared our hold violations.”',
           'Saved the fix to the shared experience base.', 'The whole team finds it next time')]
    w, g, h, gy, t0 = Inches(5.92), Inches(0.2), Inches(3.4), Inches(0.2), Inches(3.05)
    for i, (tag, prompt, did, res) in enumerate(ex):
        l = X0 + (i % 3) * (w + g)
        t = t0 + (i // 3) * (h + gy)
        col = BLUE if i % 2 == 0 else GREEN_DK
        _card(s, l, t, w, h)
        _tb(s, l + Inches(0.35), t + Inches(0.25), w, Inches(0.4), tag.upper(), size=12, bold=True, color=col)
        _tb(s, l + Inches(0.35), t + Inches(0.7), w - Inches(0.6), Inches(0.9), prompt, size=16, italic=True,
            color=INK, font=TITLE_FONT)
        _tb(s, l + Inches(0.35), t + Inches(1.7), w - Inches(0.6), Inches(0.8), did, size=13.5, color=GREY)
        _card(s, l + Inches(0.35), t + Inches(2.55), w - Inches(0.7), Inches(0.55), fill=TINT_G, line=None)
        _tb(s, l + Inches(0.55), t + Inches(2.55), w - Inches(1.0), Inches(0.55), f'✓  {res}', size=13.5, bold=True,
            color=GREEN_DK, anchor=MSO_ANCHOR.MIDDLE)


# ── 14  Team context ───────────────────────────────────────────────────
def slide_team(prs):
    s = content(prs, 'Where we’re putting this to work',
                'Our team is six months into the MIPS program on 22nm FDSOI, and delivering an MCU on the same '
                'node and methodology in parallel.')
    kpis = [('22nm FDSOI', 'node in production'), ('6 months', 'on the MIPS program'),
            ('Feb 2027', 'planned tape-out'), ('Synopsys · RM', 'toolchain and reference flow')]
    w, g, t = Inches(4.39), Inches(0.2), Inches(3.05)
    for i, (v, lab) in enumerate(kpis):
        l = X0 + i * (w + g)
        _card(s, l, t, w, Inches(1.3), fill=TINT_B if i % 2 == 0 else TINT_G, line=None)
        _tb(s, l + Inches(0.35), t + Inches(0.15), w, Inches(0.6), v, size=24, bold=True,
            color=BLUE if i % 2 == 0 else GREEN_DK, font=TITLE_FONT)
        _tb(s, l + Inches(0.35), t + Inches(0.8), w, Inches(0.4), lab, size=14, color=GREY)
    eng = [('MIPS · physical design program', 'Active · tape-out planned Feb 2027', BLUE, [
               '**Block implementation** — floorplan, place, CTS, route, post-route optimisation and signoff, '
               'across several blocks.',
               '**Full-chip timing** — top-level closure, interface timing, block budgets and ECO loops.',
               '**Physical verification** — DRC, LVS, antenna and density clean, ready for the foundry.']),
           ('MCU · implementation delivery', 'In parallel · same node, same methodology', GREEN_DK, [
               'A full MCU implementation on the **same 22nm node** and Synopsys reference flow.',
               'The same **PD, full-chip timing and PV** scope on a second, independent tape-out.',
               'Floorplan-to-signoff ownership — proof that **the methodology travels** between designs.'])]
    w, g, t, h = Inches(8.98), Inches(0.2), Inches(4.6), Inches(5.7)
    for i, (head, sub, col, items) in enumerate(eng):
        l = X0 + i * (w + g)
        _card(s, l, t, w, h)
        _rect(s, l, t + Inches(0.35), Inches(0.09), Inches(0.9), col)
        _tb(s, l + Inches(0.4), t + Inches(0.3), w, Inches(0.55), head, size=21, bold=True, color=INK,
            font=TITLE_FONT)
        _tb(s, l + Inches(0.4), t + Inches(0.85), w, Inches(0.4), sub, size=14, bold=True, color=col)
        _bullets(s, l + Inches(0.4), t + Inches(1.5), w - Inches(0.8), h - Inches(1.6), items, size=15, gap=12)


# ── 15  Exit criteria ──────────────────────────────────────────────────
def slide_gates(prs):
    s = content(prs, 'Quality gates that grow with the project',
                'Checks switch on as the project moves through its phases: early phases gate on timing and QoR, '
                'later ones add power, SI, DRC and constraints. Teams can add their own.')
    phases = [('Phase 0', 'Getting the basics right', ['Setup WNS / TNS', 'Illegal cells, cell density', 'QoR and routing']),
              ('Phase 1', 'Timing closure and DRC', ['Hold timing', 'Signoff DRC', 'Interface and reg-to-reg timing']),
              ('Phase 2', 'Power, SI and legality', ['Power and SI checks', 'Placement legality', 'Metal density, antenna']),
              ('Phase 3', 'Ready for tape-out', ['Constraint checks', 'Lithography and OPC', 'ESD, CMP — all checks on'])]
    w, g, t, h = Inches(4.39), Inches(0.2), Inches(3.15), Inches(3.55)
    for i, (ph, head, items) in enumerate(phases):
        l = X0 + i * (w + g)
        _card(s, l, t, w, h, fill=TINT_B if i < 2 else TINT_G, line=None)
        _tb(s, l + Inches(0.35), t + Inches(0.25), w, Inches(0.45), ph.upper(), size=13, bold=True,
            color=BLUE if i < 2 else GREEN_DK)
        _tb(s, l + Inches(0.35), t + Inches(0.65), w - Inches(0.6), Inches(0.5), head, size=18, bold=True, color=INK,
            font=TITLE_FONT)
        _bullets(s, l + Inches(0.35), t + Inches(1.35), w - Inches(0.6), h - Inches(1.4), items, size=14.5)
    _tb(s, X0, t + h + Inches(0.12), CW, Inches(0.4), 'Example: the BTO milestone — about 4 checks at phase 0, '
        'growing to all 182 at tape-out.', size=14, italic=True, color=MUTED)
    cards = [('Add your own checks', BLUE, ['A new check is one command — no code changes.',
                                           'Give it a phase, a severity and a pass criterion.']),
             ('Add your own milestones', GREEN_DK, ['A new exit is one small config file.',
                                                    'It joins the checklist, releases and SmartGrid like any other.'])]
    w, t, h = Inches(8.98), Inches(7.4), Inches(2.9)
    for i, (head, col, items) in enumerate(cards):
        l = X0 + i * (w + Inches(0.2))
        _card(s, l, t, w, h)
        _rect(s, l, t + Inches(0.3), Inches(0.09), Inches(0.5), col)
        _tb(s, l + Inches(0.4), t + Inches(0.28), w, Inches(0.5), head, size=19, bold=True, color=col, font=TITLE_FONT)
        _bullets(s, l + Inches(0.4), t + Inches(1.0), w - Inches(0.8), h - Inches(1.1), items, size=15, gap=10)


# ── 16  Thank you ──────────────────────────────────────────────────────
def slide_thanks(prs):
    s = prs.slides.add_slide(prs.slide_layouts[L_THANKS])
    for ph in s.placeholders:
        tf = ph.text_frame
        tf.clear()
        p = tf.paragraphs[0]
        if ph.placeholder_format.idx == 0:
            _runs(p, 'Thank You', size=44, bold=True, color=GREY, font=TITLE_FONT)
        else:
            _runs(p, 'www.smartsocs.com    |    sales@smartsocs.com', size=20, color=GREY, font=TITLE_FONT)


# ── build ──────────────────────────────────────────────────────────────
def main():
    if not os.path.isfile(TEMPLATE):
        raise SystemExit(f'Template not found: {TEMPLATE}')
    prs = Presentation(TEMPLATE)
    _strip_existing_slides(prs)
    slide_cover(prs)
    slide_agenda(prs)
    separator(prs, '01', 'CBflow today', 'One framework, six disciplines, every block')
    slide_cbflow(prs)
    separator(prs, '02', 'How the agents work', 'Specialists that work the way our engineers do')
    slide_how(prs)
    slide_chain(prs)
    separator(prs, '03', 'The skills we’ve built', 'What each one does, and what you can ask it')
    slide_skills(prs, 'Skills, part one — from spec to a placed block',
                 'Each skill is a packaged way of working: its procedure, its tools and its checks. You call it in '
                 'plain words; its agent does the work.', SKILLS[:10])
    slide_skills(prs, 'Skills, part two — timing, closure and running the flow',
                 'Ten more, from RTL timing and signoff closure to configs, compute and people.', SKILLS[10:])
    separator(prs, '04', 'Where it is working', 'Everyday use, live programs and the gates behind every exit')
    slide_smartgenie(prs)
    slide_team(prs)
    slide_gates(prs)
    slide_thanks(prs)
    prs.save(OUT)
    print(f'Wrote: {OUT}  ({len(prs.slides)} slides)')


if __name__ == '__main__':
    main()
