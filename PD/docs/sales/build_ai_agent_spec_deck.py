#!/usr/bin/env python3
"""
Build CBflow_AI_Agent_Spec.pptx on the SmartSoC master template — a
specification document for the AI agent development team.

Structure (one agent per discipline):
    PD   → ECO Agent
    DFT  → (TBD)
    DV   → (TBD)
    RTL  → (TBD)

Each agent gets 3 slides: Mission + Architecture + KPIs/Delivery.
Currently shipping: PD · ECO Agent only. Call-site for new agents is
marked `# ADD NEW AGENT HERE` at the bottom of main().
"""

import os
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR

TEMPLATE = os.path.expanduser(
    '~/Downloads/SmartSoC_Presentation_Template V3.0  (Jan 26).pptx')
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                   'CBflow_AI_Agent_Spec.pptx')

# SmartSoC palette
NAVY   = RGBColor(0x0B, 0x1F, 0x3A)
NAVY_D = RGBColor(0x05, 0x12, 0x24)
TEAL   = RGBColor(0x0E, 0xA5, 0xE9)
TEAL_D = RGBColor(0x02, 0x74, 0x90)
ACCENT = RGBColor(0x4F, 0x46, 0xE5)
GREEN  = RGBColor(0x00, 0xA6, 0x4F)
GOLD   = RGBColor(0xC8, 0x8A, 0x04)
RED    = RGBColor(0xDC, 0x26, 0x26)
INK    = RGBColor(0x0F, 0x14, 0x1B)
BODY   = RGBColor(0x33, 0x39, 0x46)
MUTED  = RGBColor(0x6B, 0x72, 0x80)
WHITE  = RGBColor(0xFF, 0xFF, 0xFF)
PANEL  = RGBColor(0xF4, 0xF6, 0xFB)
PANEL2 = RGBColor(0xEB, 0xF4, 0xFA)
LINE   = RGBColor(0xD4, 0xDA, 0xE5)

FONT = 'Calibri'
MONO = 'Consolas'


# ── Helpers ────────────────────────────────────────────────────────────
def _strip_existing_slides(prs):
    sldIdLst = prs.slides._sldIdLst
    for sldId in list(sldIdLst):
        rId = sldId.get(
            '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
        prs.part.drop_rel(rId)
        sldIdLst.remove(sldId)


def _add_rect(slide, l, t, w, h, fill, line=None, line_w=0.75):
    sh = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, l, t, w, h)
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line
        sh.line.width = Pt(line_w)
    sh.fill.solid(); sh.fill.fore_color.rgb = fill
    sh.shadow.inherit = False
    return sh


def _add_round(slide, l, t, w, h, fill, line=None, corner=0.04):
    sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, l, t, w, h)
    sh.adjustments[0] = corner
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line
        sh.line.width = Pt(0.75)
    sh.fill.solid(); sh.fill.fore_color.rgb = fill
    sh.shadow.inherit = False
    return sh


def _tb(slide, l, t, w, h, text, *, font=FONT, size=11, bold=False,
        italic=False, color=INK, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP):
    tx = slide.shapes.add_textbox(l, t, w, h).text_frame
    tx.margin_left = tx.margin_right = Inches(0.04)
    tx.margin_top = tx.margin_bottom = Inches(0.02)
    tx.word_wrap = True
    tx.vertical_anchor = anchor
    p = tx.paragraphs[0]; p.alignment = align
    r = p.add_run(); r.text = text
    r.font.name = font; r.font.size = Pt(size); r.font.bold = bold
    r.font.italic = italic; r.font.color.rgb = color
    return tx


def _add_runs_with_bold(paragraph, text, *, size, color):
    parts = text.split('**')
    for i, chunk in enumerate(parts):
        if not chunk:
            continue
        r = paragraph.add_run(); r.text = chunk
        r.font.name = FONT; r.font.size = Pt(size); r.font.color.rgb = color
        r.font.bold = (i % 2 == 1)


def _bullets(slide, l, t, w, h, items, *, size=12, color=BODY, bullet='•'):
    tx = slide.shapes.add_textbox(l, t, w, h).text_frame
    tx.margin_left = tx.margin_right = Inches(0.04)
    tx.margin_top = tx.margin_bottom = Inches(0.02)
    tx.word_wrap = True
    for i, item in enumerate(items):
        p = tx.paragraphs[0] if i == 0 else tx.add_paragraph()
        p.alignment = PP_ALIGN.LEFT
        p.space_after = Pt(3)
        rb = p.add_run(); rb.text = f'{bullet}  '
        rb.font.name = FONT; rb.font.size = Pt(size); rb.font.color.rgb = TEAL_D
        rb.font.bold = True
        _add_runs_with_bold(p, item, size=size, color=color)
    return tx


def _code_box(slide, l, t, w, h, lines, *, size=10):
    _add_rect(slide, l, t, w, h, NAVY_D, line=TEAL_D)
    tx = slide.shapes.add_textbox(l, t, w, h).text_frame
    tx.margin_left = tx.margin_right = Inches(0.08)
    tx.margin_top = tx.margin_bottom = Inches(0.06)
    tx.word_wrap = False
    for i, line in enumerate(lines):
        p = tx.paragraphs[0] if i == 0 else tx.add_paragraph()
        p.alignment = PP_ALIGN.LEFT
        p.space_after = Pt(0)
        r = p.add_run(); r.text = line
        r.font.name = MONO; r.font.size = Pt(size)
        r.font.color.rgb = RGBColor(0xE2, 0xE8, 0xF0)


def _content_header(s, kicker, title):
    _tb(s, Inches(0.7), Inches(1.55), Inches(18.6), Inches(0.4),
        kicker.upper(), size=15, bold=True, color=TEAL_D)
    _tb(s, Inches(0.7), Inches(1.95), Inches(18.6), Inches(0.75),
        title, size=32, bold=True, color=NAVY)
    _add_rect(s, Inches(0.7), Inches(2.72), Inches(1.0), Inches(0.08), TEAL)


def _agent_badge(s, l, t, discipline, agent_name, color):
    """Discipline + agent name badge, top-right corner."""
    _add_round(s, l, t, Inches(3.0), Inches(0.55), color, corner=0.4)
    _tb(s, l, t, Inches(3.0), Inches(0.55),
        f'{discipline}  ·  {agent_name}', size=12, bold=True,
        color=WHITE, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)


# ══════════════════════════════════════════════════════════════════════
# PD · ECO AGENT — 3 slides
# ══════════════════════════════════════════════════════════════════════

def slide_eco_mission(prs):
    s = prs.slides.add_slide(prs.slide_layouts[4])
    _content_header(
        s, 'Agent Spec · PD · ECO Agent  (Slide 1 of 3)',
        'Mission · Scope · Functional Specification')
    _agent_badge(s, Inches(16.3), Inches(1.55), 'PD', 'ECO Agent', TEAL_D)

    # Mission statement — bigger, bolder
    _tb(s, Inches(0.7), Inches(2.95), Inches(18.6), Inches(1.10),
        'MISSION:  Turn a violation report (STA / EMIR / PV) into an '
        'actionable, safe-by-construction ECO script. Classify issues, '
        'propose minimal-impact fixes, verify each fix, iterate until '
        'closure targets are met or the fix budget is exhausted — '
        'without engineer intervention in the inner loop.',
        size=19, color=BODY)

    # ── Two full-height columns: SCOPE (what it does) + SPEC (how it behaves) ──
    col_t  = Inches(4.30); col_h = Inches(5.70)
    col_w  = Inches(9.20); col_gap = Inches(0.25)

    # LEFT — IN SCOPE (deep)
    left_l = Inches(0.70)
    _add_round(s, left_l, col_t, col_w, col_h, WHITE, line=LINE)
    _add_rect(s, left_l, col_t, col_w, Inches(0.72), TEAL_D)
    _tb(s, left_l + Inches(0.30), col_t, col_w, Inches(0.72),
        'IN SCOPE — WHAT THE AGENT DOES', size=18, bold=True,
        color=WHITE, anchor=MSO_ANCHOR.MIDDLE)
    _bullets(s, left_l + Inches(0.30), col_t + Inches(0.90),
             col_w - Inches(0.6), col_h - Inches(1.05),
             [
                 '**Setup-timing ECOs** — close post-route negative-'
                 'slack paths (reg2reg, io-boundary, cross-corner).',
                 '**Hold-timing ECOs** — fix hold-violation paths '
                 'across setup and hold corners simultaneously.',
                 '**Fix classes** — buffer insert, VT swap (HVT→SVT'
                 '→LVT→ULVT), cell resize (drive-strength up/down), '
                 'route detour, clock-tree margin tweak.',
                 '**Trigger stages** — post-PRO (pre-BTO), post-STA '
                 'report, post-EMIR violation list, post-PV DRC pass.',
                 '**Design granularity** — per-block ECO loop; '
                 'top-level ECO runs on a dedicated top integrator run.',
                 '**Tool stack** — Synopsys (PT + ICC2 + Formality) '
                 'OR Cadence (Tempus + Innovus + Conformal); vendor '
                 'picked from the block\'s `node_config`.',
                 '**Multi-corner awareness** — fix across full MMMC '
                 'scenario set from `scenario_sets(signoff)`.',
                 '**Experience-driven** — reads team\'s past ECO '
                 'recipes from shared `experience` KB and applies '
                 'patterns proven on prior tape-outs.',
             ], size=15, color=BODY)

    # RIGHT — FUNCTIONAL SPEC (behavior contract)
    right_l = Inches(0.70) + col_w + col_gap
    _add_round(s, right_l, col_t, col_w, col_h, WHITE, line=LINE)
    _add_rect(s, right_l, col_t, col_w, Inches(0.72), ACCENT)
    _tb(s, right_l + Inches(0.30), col_t, col_w, Inches(0.72),
        'FUNCTIONAL SPEC — HOW IT BEHAVES', size=18, bold=True,
        color=WHITE, anchor=MSO_ANCHOR.MIDDLE)
    _bullets(s, right_l + Inches(0.30), col_t + Inches(0.90),
             col_w - Inches(0.6), col_h - Inches(1.05),
             [
                 '**Deterministic in test-mode** — identical inputs → '
                 'identical ECO script (seed-reproducible for CI).',
                 '**Bounded iteration** — hard cap on iterations + per-'
                 'iteration fix cap; converges to closure OR explicit '
                 '"budget exhausted" with partial ECO + reason report.',
                 '**Idempotent apply** — re-running on an already-closed '
                 'design produces an empty ECO (no churn).',
                 '**Minimal-impact priority** — prefers fewer VT swaps '
                 'over more buffers; prefers smaller detours over bigger '
                 'cell-area deltas.',
                 '**No silent regressions** — any ECO that worsens WNS '
                 'or TNS on out-of-scope paths is rejected by the '
                 'verifier and the agent retries with a different fix '
                 'class.',
                 '**Partial-success friendly** — if 80% of paths close, '
                 'ships the ECO with those fixes and a punch-list of '
                 'the remaining paths.',
                 '**Explainable** — every proposed fix carries the '
                 'reasoning (path signature, matched KB entry, '
                 'confidence score).',
             ], size=15, color=BODY)

    # ── Non-goals strip at the bottom (full-width) ──
    ng_t = Inches(10.20); ng_h = Inches(0.90)
    _add_round(s, Inches(0.7), ng_t, Inches(18.6), ng_h, PANEL, line=LINE)
    _add_rect(s, Inches(0.7), ng_t, Inches(0.22), ng_h, RED)
    _tb(s, Inches(1.05), ng_t + Inches(0.08), Inches(5.0), Inches(0.35),
        'NON-GOALS (explicitly out of scope)',
        size=12, bold=True, color=RED)
    _tb(s, Inches(1.05), ng_t + Inches(0.42), Inches(17.5), Inches(0.50),
        'No re-synthesis · No floorplan changes · No clock-tree re-build '
        '· No RTL edits · No DFT structure changes · '
        'No non-sign-off corner optimization · No manual-override of '
        'LEC/timing gates.',
        size=13, color=BODY)


def slide_eco_architecture(prs):
    s = prs.slides.add_slide(prs.slide_layouts[4])
    _content_header(
        s, 'Agent Spec · PD · ECO Agent  (Slide 2 of 2)',
        'Core Loop · Safety Rails · Success Metrics')
    _agent_badge(s, Inches(16.3), Inches(1.55), 'PD', 'ECO Agent', TEAL_D)

    # ── Core loop strip ──
    wf_t = Inches(2.95); wf_h = Inches(1.90)
    _add_round(s, Inches(0.7), wf_t, Inches(18.6), wf_h, PANEL, line=LINE)
    _tb(s, Inches(0.95), wf_t + Inches(0.12), Inches(18.0), Inches(0.40),
        'CORE LOOP', size=16, bold=True, color=TEAL_D)

    nodes = [
        ('1. INGEST',    'Parse reports → findings\n(path, slack, type)',  TEAL_D),
        ('2. CLASSIFY',  'Group by fix class\n(buffer / VT / resize / detour)', ACCENT),
        ('3. PROPOSE',   'Synthesize ECO.tcl\n(LLM + experience KB)', GOLD),
        ('4. VERIFY',    'LEC + timing regress\n(STA sign-off views)', GREEN),
        ('5. ITERATE',   'Converged OR\nbudget exhausted', RED),
    ]
    node_w = Inches(3.40); node_gap = Inches(0.25)
    node_left = Inches(0.95)
    for i, (tag, body, color) in enumerate(nodes):
        _add_round(s, node_left, wf_t + Inches(0.60),
                   node_w, Inches(1.15), WHITE, line=LINE)
        _add_rect(s, node_left, wf_t + Inches(0.60),
                  Inches(0.14), Inches(1.15), color)
        _tb(s, node_left + Inches(0.28), wf_t + Inches(0.66),
            node_w - Inches(0.35), Inches(0.35),
            tag, size=14, bold=True, color=NAVY)
        _tb(s, node_left + Inches(0.28), wf_t + Inches(1.00),
            node_w - Inches(0.35), Inches(0.70),
            body, size=12, color=BODY)
        if i < len(nodes) - 1:
            _tb(s, node_left + node_w - Inches(0.04), wf_t + Inches(1.00),
                Inches(0.3), Inches(0.5),
                '→', size=22, bold=True, color=TEAL_D)
        node_left += node_w + node_gap

    # ── Two columns below: Safety rails + KPI table ──
    col_t = Inches(5.10); col_h = Inches(6.00)
    col_w = Inches(9.20); col_gap = Inches(0.25)

    # LEFT: Safety rails (non-negotiable)
    _add_round(s, Inches(0.7), col_t, col_w, col_h, WHITE, line=LINE)
    _add_rect(s, Inches(0.7), col_t, col_w, Inches(0.70), RED)
    _tb(s, Inches(0.95), col_t, col_w, Inches(0.70),
        'SAFETY RAILS · NON-NEGOTIABLE', size=18, bold=True,
        color=WHITE, anchor=MSO_ANCHOR.MIDDLE)
    _bullets(s, Inches(0.95), col_t + Inches(0.90),
             col_w - Inches(0.5), col_h - Inches(1.05),
             [
                 '**LEC GATE**: every proposed ECO must pass '
                 'Formality / Conformal before commit.',
                 '**Timing-regression gate**: post-ECO sign-off STA '
                 'must show WNS / TNS no worse than pre-ECO baseline '
                 'on out-of-scope paths.',
                 '**Diff cap per iteration**: ≤ 50 buffer inserts, '
                 '≤ 20 VT swaps, ≤ 10 detours — hard-coded policy.',
                 '**Human-in-the-loop**: final `ECO.tcl` requires '
                 'explicit lead sign-off before apply.',
                 '**Audit trail**: every decision + alternative '
                 'logged with LLM prompt + response snapshot.',
                 '**Atomic rollback**: ECO is a single commit — '
                 'revert if post-apply verification fails.',
                 '**Deterministic in test-mode**: same inputs → '
                 'same ECO (seed-reproducible for CI).',
             ], size=15, color=BODY)

    # RIGHT: KPI table
    right_left = Inches(0.7) + col_w + col_gap
    _add_round(s, right_left, col_t, col_w, col_h, WHITE, line=LINE)
    _add_rect(s, right_left, col_t, col_w, Inches(0.70), GOLD)
    _tb(s, right_left + Inches(0.25), col_t, col_w, Inches(0.70),
        'SUCCESS METRICS · KPI TARGETS', size=18, bold=True,
        color=WHITE, anchor=MSO_ANCHOR.MIDDLE)

    kpi_rows = [
        ('Metric',             'Target',        'Fail band'),
        ('Closure success',    '≥ 90 %',        '< 85 %'),
        ('Fix minimality',     '≤ 1.2× human',  '> 1.5×'),
        ('Closure time',       '≤ 30 min',      '> 60 min'),
        ('LEC pass rate',      '100 %',         '< 100 % = HARD FAIL'),
        ('Timing-regress safe','100 %',         '< 100 % = HARD FAIL'),
        ('Iterations',         '≤ 3 median',    '> 5'),
        ('Human acceptance',   '≥ 85 %',        '< 70 %'),
    ]
    col_rx = [
        right_left + Inches(0.30),
        right_left + Inches(4.30),
        right_left + Inches(6.30),
    ]
    col_rw = [Inches(4.0), Inches(2.0), Inches(2.70)]
    row_y = col_t + Inches(1.00)
    row_h = Inches(0.53)
    for idx, row in enumerate(kpi_rows):
        is_header = (idx == 0)
        if is_header:
            for col_i, text in enumerate(row):
                _tb(s, col_rx[col_i], row_y, col_rw[col_i], row_h,
                    text, size=13, bold=True, color=TEAL_D)
        else:
            if idx % 2 == 0:
                _add_rect(s, right_left + Inches(0.15), row_y + Inches(0.03),
                          col_w - Inches(0.3), row_h - Inches(0.06), PANEL2)
            for col_i, text in enumerate(row):
                is_fail = (col_i == 2 and 'HARD FAIL' in text)
                _tb(s, col_rx[col_i], row_y, col_rw[col_i], row_h,
                    text, size=14,
                    color=(RED if is_fail else BODY),
                    bold=(col_i == 1 or is_fail),
                    anchor=MSO_ANCHOR.MIDDLE)
        row_y += row_h + Inches(0.03)


def slide_eco_kpi_delivery(prs):
    s = prs.slides.add_slide(prs.slide_layouts[4])
    _content_header(
        s, 'Agent Spec · PD · ECO Agent  (Slide 3 of 3)',
        'KPIs · Delivery Phases · Acceptance Criteria')
    _agent_badge(s, Inches(16.3), Inches(1.55), 'PD', 'ECO Agent', TEAL_D)

    # ── KPI table (top half) ─────────────────────────────────────────
    _tb(s, Inches(0.7), Inches(2.95), Inches(18.6), Inches(0.5),
        'Success metrics — measurable, auditable, release-gated:',
        size=19, bold=True, color=NAVY)

    kpi_t = Inches(3.65); kpi_h = Inches(4.15)
    _add_round(s, Inches(0.7), kpi_t, Inches(18.6), kpi_h, WHITE, line=LINE)
    _add_rect(s, Inches(0.7), kpi_t, Inches(18.6), Inches(0.65), GOLD)
    _tb(s, Inches(0.95), kpi_t, Inches(18.0), Inches(0.65),
        'KPIs — Targets @ Phase-2 Acceptance', size=17, bold=True,
        color=WHITE, anchor=MSO_ANCHOR.MIDDLE)

    # KPI rows
    kpi_rows = [
        ('KPI',               'Target',       'Measured by',                               'Pass band'),
        ('Closure success',   '≥ 90 %',       'violations closed / total input',           '≥ 85 % = yellow'),
        ('Fix minimality',    '≤ 1.2× human', 'buffer+VT count vs manual-ECO baseline',    '≤ 1.5× = yellow'),
        ('Closure time',      '≤ 30 min',     'end-to-end per-block run (LEC + STA incl.)','≤ 60 min = yellow'),
        ('LEC pass rate',     '100 %',        'LEC runs clean / LEC runs attempted',       '< 100 % = HARD FAIL'),
        ('Timing-regress safe','100 %',       'WNS/TNS non-regressing on out-of-scope paths','< 100 % = HARD FAIL'),
        ('Iterations',        '≤ 3',          'median iterations to convergence',          '> 5 = yellow'),
        ('Human acceptance',  '≥ 85 %',       'ECOs approved by lead without rework',      '< 70 % = red'),
    ]
    col_x = [
        Inches(0.95),   # KPI
        Inches(6.95),   # Target
        Inches(9.95),   # Measured by
        Inches(15.50),  # Pass band
    ]
    col_w = [Inches(6.0), Inches(3.0), Inches(5.55), Inches(3.85)]
    row_y = kpi_t + Inches(0.70)
    row_h = Inches(0.35)
    for idx, row in enumerate(kpi_rows):
        is_header = (idx == 0)
        for col_i, text in enumerate(row):
            if is_header:
                _tb(s, col_x[col_i], row_y, col_w[col_i], row_h,
                    text, size=11, bold=True, color=TEAL_D)
            else:
                # Shade alt rows
                if idx % 2 == 0:
                    _add_rect(s, col_x[0] - Inches(0.08), row_y + Inches(0.02),
                              Inches(18.4), row_h - Inches(0.03), PANEL2) if col_i == 0 else None
                _tb(s, col_x[col_i], row_y, col_w[col_i], row_h,
                    text, size=12, color=BODY,
                    bold=(col_i == 1))  # bold the target value
        row_y += row_h + Inches(0.03)

    # ── Delivery phases (bottom) ─────────────────────────────────────
    del_t = Inches(7.45); del_h = Inches(3.50)
    phases = [
        {
            'tag':   'P1  ·  BOOTSTRAP',
            'dur':   '8 weeks',
            'color': ACCENT,
            'items': [
                'Report ingestion (STA / EMIR / PV)',
                'Fix-class policies: buffer insert only',
                'Deterministic propose (no LLM yet)',
                'LEC + STA-regress gates wired',
            ],
        },
        {
            'tag':   'P2  ·  LLM-DRIVEN',
            'dur':   '10 weeks',
            'color': TEAL_D,
            'items': [
                'LLM proposer (on-prem Ollama)',
                'All fix classes active',
                'Experience KB — write-back loop',
                '**All KPI targets met on cpu_core**',
            ],
        },
        {
            'tag':   'P3  ·  PROD HARDEN',
            'dur':   '6 weeks',
            'color': GOLD,
            'items': [
                'Multi-block parallelism',
                'SmartGrid roll-up integration',
                'Hybrid Claude-teaches-local mode',
                'Opens to 2nd design (MCU variant)',
            ],
        },
        {
            'tag':   'P4  ·  GENERAL AVAIL',
            'dur':   'Ongoing',
            'color': GREEN,
            'items': [
                'Rollout to all MIPS blocks',
                'Human-acceptance ≥ 85 %',
                'Agent self-reports on SmartGrid',
                'Experience KB shared across team',
            ],
        },
    ]
    pw = Inches(4.42); pg = Inches(0.20)
    pl = Inches(0.70)
    for p in phases:
        _add_round(s, pl, del_t, pw, del_h, WHITE, line=LINE)
        _add_rect(s, pl, del_t, pw, Inches(0.60), p['color'])
        _tb(s, pl + Inches(0.20), del_t, pw, Inches(0.60),
            p['tag'], size=13, bold=True, color=WHITE,
            anchor=MSO_ANCHOR.MIDDLE)
        _tb(s, pl + Inches(0.20), del_t + Inches(0.70),
            pw - Inches(0.4), Inches(0.35),
            p['dur'], size=12, italic=True, bold=True, color=TEAL_D)
        _bullets(s, pl + Inches(0.20), del_t + Inches(1.10),
                 pw - Inches(0.4), del_h - Inches(1.20),
                 p['items'], size=11.5, color=BODY)
        pl += pw + pg


# ══════════════════════════════════════════════════════════════════════
# COVER + DISCIPLINE LANDING (reusable template for future disciplines)
# ══════════════════════════════════════════════════════════════════════

def slide_cover(prs):
    s = prs.slides.add_slide(prs.slide_layouts[7])
    for ph in s.placeholders:
        name = ph.name.lower()
        tf = ph.text_frame; tf.clear()
        p = tf.paragraphs[0]; p.alignment = PP_ALIGN.LEFT
        if 'title' in name and 'subtitle' not in name:
            r = p.add_run()
            r.text = 'CBflow · AI Agent Development Spec'
            r.font.size = Pt(44); r.font.bold = True; r.font.color.rgb = NAVY
            p2 = tf.add_paragraph()
            r2 = p2.add_run()
            r2.text = 'Per-discipline agent specifications — targets, KPIs, delivery plan'
            r2.font.size = Pt(26); r2.font.bold = True; r2.font.color.rgb = TEAL_D
        elif 'subtitle' in name:
            r = p.add_run()
            r.text = ('Audience: AI agent dev team   ·   Scope: one agent per discipline'
                      '   ·   Shipping: PD · ECO Agent (first)')
            r.font.size = Pt(18); r.font.color.rgb = BODY
            p2 = tf.add_paragraph()
            r2 = p2.add_run()
            r2.text = 'Owner: SmartSoC CAD  ·  varun@smartsocs.com'
            r2.font.size = Pt(14); r2.font.bold = True; r2.font.color.rgb = NAVY


def slide_agent_overview(prs):
    """Index slide — one row per discipline → its agent."""
    s = prs.slides.add_slide(prs.slide_layouts[4])
    _content_header(
        s, 'Deck Overview', 'One agent per discipline')

    _tb(s, Inches(0.7), Inches(2.95), Inches(18.6), Inches(0.9),
        'Each discipline owns exactly one AI agent targeting its highest-'
        'leverage automation. Specs are written against CBflow — the '
        'agent is a first-class flow stage, reads via `release_tag` + '
        '`from_run`, writes its decisions to the RACE DB, and surfaces '
        'on the SmartGrid at release.',
        size=17, color=BODY)

    # 4 discipline rows
    r_t = Inches(4.05); r_h = Inches(6.60) / 4; r_gap = Inches(0.15)
    rows = [
        ('PD',  'ECO Agent',          'Classify → propose → verify ECO loop',
         'SHIPPING — see slides 3-5', TEAL_D, False),
        ('DFT', 'Coverage Agent',     'Pattern gen · fault-sim · coverage close (planned)',
         'PENDING', ACCENT, True),
        ('DV',  'Regression Agent',   'Testplan exec · failure triage · re-regression (planned)',
         'PENDING', GOLD, True),
        ('RTL', 'Lint / CDC Agent',   'Lint waivers · CDC schema close · UPF review (planned)',
         'PENDING', GREEN, True),
    ]
    r_y = r_t
    for disc, name, desc, status, color, is_pending in rows:
        _add_round(s, Inches(0.7), r_y, Inches(18.6), r_h, WHITE, line=LINE)
        _add_rect(s, Inches(0.7), r_y, Inches(0.22), r_h, color)
        # Discipline cell
        _tb(s, Inches(1.05), r_y, Inches(1.8), r_h,
            disc, size=28, bold=True, color=NAVY,
            anchor=MSO_ANCHOR.MIDDLE)
        # Agent name
        _tb(s, Inches(2.95), r_y, Inches(5.4), r_h,
            name, size=20, bold=True, color=TEAL_D,
            anchor=MSO_ANCHOR.MIDDLE)
        # Description
        _tb(s, Inches(8.50), r_y, Inches(7.0), r_h,
            desc, size=14, color=BODY, anchor=MSO_ANCHOR.MIDDLE)
        # Status badge
        _add_round(s, Inches(15.60), r_y + (r_h - Inches(0.50)) / 2,
                   Inches(3.6), Inches(0.50),
                   MUTED if is_pending else GREEN, corner=0.4)
        _tb(s, Inches(15.60), r_y + (r_h - Inches(0.50)) / 2,
            Inches(3.6), Inches(0.50),
            status, size=11, bold=True, color=WHITE,
            align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        r_y += r_h + r_gap


# ══════════════════════════════════════════════════════════════════════
# Build
# ══════════════════════════════════════════════════════════════════════

def main():
    if not os.path.isfile(TEMPLATE):
        raise SystemExit(f'Template not found: {TEMPLATE}')
    prs = Presentation(TEMPLATE)
    _strip_existing_slides(prs)

    slide_cover(prs)

    # PD · ECO Agent — 2 spec slides (cleaner, no timelines, no index)
    slide_eco_mission(prs)        # Mission + Scope + Spec + Non-goals
    slide_eco_architecture(prs)   # Core loop + Safety rails + KPI targets

    # ADD NEW AGENT HERE (each contributes 2 spec slides):
    #   DFT · Coverage Agent
    #   DV  · Regression Agent
    #   RTL · Lint / CDC Agent

    prs.save(OUT)
    print(f'Wrote: {OUT}')


if __name__ == '__main__':
    main()
