#!/usr/bin/env python3
"""
Build CBflow_AI_Capabilities_Deck.pptx on top of the SmartSoC master
template so the deck ships with the official brand chrome
(header group, divider line, confidentiality footer, slide number).

Template: ~/Downloads/SmartSoC_Presentation_Template V3.0  (Jan 26).pptx
  slide dims: 20.0" × 11.25"  (16:9 widescreen)
  layouts used:
    [7]  'Title Slide'  — cover (optional)
    [4]  'Blank SS'     — content pages (keeps brand chrome, our shapes on top)

Content — 3 slides:
  1  CBflow global overview — 12 PD / 7 DFT / 9 DV / 4 RTL, config cascade,
     engine + governance.
  2  SmartGenie — on-prem AI agent (natural language, KB, deployments).
  3  AI-native capabilities — AI-aware LSF · Die area optimizer · ECO agent.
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
                   'CBflow_AI_Capabilities_Deck.pptx')

# ── SmartSoC brand palette (match existing SmartSoC decks) ──
NAVY   = RGBColor(0x0B, 0x1F, 0x3A)
NAVY_D = RGBColor(0x05, 0x12, 0x24)
TEAL   = RGBColor(0x0E, 0xA5, 0xE9)
TEAL_D = RGBColor(0x02, 0x74, 0x90)
ACCENT = RGBColor(0x4F, 0x46, 0xE5)   # indigo
GREEN  = RGBColor(0x00, 0xA6, 0x4F)
GOLD   = RGBColor(0xC8, 0x8A, 0x04)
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
    """Keep layouts + masters, remove every pre-existing content slide."""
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


def _add_round(slide, l, t, w, h, fill, line=None, line_w=0.75, corner=0.04):
    sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, l, t, w, h)
    sh.adjustments[0] = corner
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line
        sh.line.width = Pt(line_w)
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


def _bullets(slide, l, t, w, h, items, *, size=12, color=BODY, bullet='•'):
    tx = slide.shapes.add_textbox(l, t, w, h).text_frame
    tx.margin_left = tx.margin_right = Inches(0.04)
    tx.margin_top = tx.margin_bottom = Inches(0.02)
    tx.word_wrap = True
    for i, item in enumerate(items):
        p = tx.paragraphs[0] if i == 0 else tx.add_paragraph()
        p.alignment = PP_ALIGN.LEFT
        p.space_after = Pt(3)
        # bullet
        rb = p.add_run(); rb.text = f'{bullet}  '
        rb.font.name = FONT; rb.font.size = Pt(size); rb.font.color.rgb = TEAL_D
        rb.font.bold = True
        # body — supports simple **bold** spans
        _add_runs_with_bold(p, item, size=size, color=color)
    return tx


def _add_runs_with_bold(paragraph, text, *, size, color):
    """Split `text` on **...** markers and emit bold runs for those spans."""
    parts = text.split('**')
    for i, chunk in enumerate(parts):
        if not chunk:
            continue
        r = paragraph.add_run(); r.text = chunk
        r.font.name = FONT; r.font.size = Pt(size); r.font.color.rgb = color
        r.font.bold = (i % 2 == 1)


def _pill(slide, l, t, w, h, text, *, fill, color=WHITE, size=10):
    sh = _add_round(slide, l, t, w, h, fill, corner=0.5)
    tx = sh.text_frame
    tx.margin_left = tx.margin_right = Inches(0.08)
    tx.margin_top = tx.margin_bottom = Inches(0.02)
    tx.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tx.paragraphs[0]; p.alignment = PP_ALIGN.CENTER
    r = p.add_run(); r.text = text
    r.font.name = FONT; r.font.size = Pt(size); r.font.bold = True
    r.font.color.rgb = color
    return sh


def _code_box(slide, l, t, w, h, lines, *, size=10):
    _add_rect(slide, l, t, w, h, NAVY_D, line=TEAL_D, line_w=0.5)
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


# ── Slide 1: CBflow global overview ───────────────────────────────────
def slide_cbflow(prs):
    s = prs.slides.add_slide(prs.slide_layouts[4])  # Blank SS
    _content_header(
        s, 'CBflow · Multi-Discipline Design Automation',
        'CBflow v2.0.0 — One framework, four disciplines')

    # Pitch line
    _tb(s, Inches(0.7), Inches(2.95), Inches(18.6), Inches(0.7),
        'A Python-native RACE DAG engine coordinating 32 EDA flows across PD, '
        'DFT, RTL-DV and RTL quality — SQLite tracking, per-scenario MMMC '
        'parallelism, web dashboard, and a project-level SmartGrid rollup for '
        'exit-milestone sign-off.',
        size=17, color=BODY)

    # Row 1 — four big-number cards (discipline counts)
    counts = [
        ('12', 'PD FLOWS',
         'SYNTH · PNR · SYNTH_PNR · FP · FCFP · STA · LEC · CLP · PV · '
         'EMIR · POPT · ECO', TEAL),
        ('7',  'DFT FLOWS',
         'DFT_INSERT P1/P2/P3 · SCAN_INSERT · ATPG · GLS_FUNC · GLS_SCAN_MBIST',
         GREEN),
        ('9',  'DV FLOWS',
         'SPEC_RAMP · PLANNING · TB_SETUP · M1–M4_EXEC · ECO_EXEC · DV_SIGNOFF',
         ACCENT),
        ('4',  'RTL FLOWS',
         'RTL_LINT · RTL_CDC · RTL_RDC · UPF_CHECK  (Spyglass / Jaspergold / '
         'VC-LP / Conformal)', GOLD),
    ]
    card_t = Inches(4.00); card_h = Inches(2.10)
    card_w = Inches(4.40); gap = Inches(0.20)
    left = Inches(0.70)
    for num, lbl, body, color in counts:
        _add_round(s, left, card_t, card_w, card_h, PANEL, line=LINE)
        _add_rect(s, left, card_t, Inches(0.14), card_h, color)  # left bar
        _tb(s, left + Inches(0.30), card_t + Inches(0.08), Inches(2.0),
            Inches(1.00), num, size=54, bold=True, color=color)
        _tb(s, left + Inches(1.80), card_t + Inches(0.22),
            card_w - Inches(2.0), Inches(0.5), lbl,
            size=15, bold=True, color=NAVY)
        _tb(s, left + Inches(1.80), card_t + Inches(0.74),
            card_w - Inches(2.0), Inches(1.30), body,
            size=13, color=BODY)
        left += card_w + gap

    # Row 2 — three capability cards
    cap_t = Inches(6.30); cap_h = Inches(4.40)
    cap_w = Inches(6.00); gap = Inches(0.25)
    cap_left = Inches(0.70)
    caps = [
        ('Architecture',
         [
             '**Umbrella root** + one dir per discipline + shared `global/` layer',
             'Single `cbflow` launcher; auto-dispatch per discipline',
             'Config cascade: project → tech → flow → node → user',
             'One array per flow — no tool-specific sub-arrays',
             '14-line command-file bootstrap; dynamic MMMC subnodes',
         ], TEAL_D),
        ('Engine & Data',
         [
             'Python **RACE DAG** engine; TCL config resolver via tclsh',
             'SQLite — 13 tables (jobs, DAG, metrics, release, checklist, …)',
             'Per-run dashboard: DAG · Grid · Overview',
             'LSF + xterm + local; preflight against silent zero-runs',
             'Ownership + waiver audit trail; 403 on unauthorized writes',
         ], ACCENT),
        ('Governance',
         [
             '**21 exit milestones** — 6 PD, 6 DFT, 9 DV (182 PD lib checks)',
             'Phase-aware checks (project-defined LC1-LC5 / P0-P3)',
             'Checklist CLI: list · generate · status · sign-off · waiver',
             '**SmartGrid rollup**: blocks × phases, chip per milestone',
             '`cbflow run release` auto-publishes to SmartGrid',
         ], GREEN),
    ]
    for title, items, accent in caps:
        _add_round(s, cap_left, cap_t, cap_w, cap_h, WHITE, line=LINE)
        _add_rect(s, cap_left, cap_t, cap_w, Inches(0.65), accent)
        _tb(s, cap_left + Inches(0.25), cap_t, cap_w, Inches(0.65),
            title, size=19, bold=True, color=WHITE,
            anchor=MSO_ANCHOR.MIDDLE)
        _bullets(s, cap_left + Inches(0.25), cap_t + Inches(0.85),
                 cap_w - Inches(0.5), cap_h - Inches(0.95),
                 items, size=14, color=BODY)
        cap_left += cap_w + gap


# ── Slide 2: SmartGenie — example gallery ─────────────────────────────
def slide_smartgenie(prs):
    s = prs.slides.add_slide(prs.slide_layouts[4])
    _content_header(
        s, 'SmartGenie · The AI Co-Pilot for CBflow',
        'Talk to your flow — six everyday scenarios')

    _tb(s, Inches(0.7), Inches(2.95), Inches(18.6), Inches(0.7),
        'SmartGenie turns plain-English requests into cbflow actions — '
        'creates workspaces, runs flows, diagnoses failures, writes ECOs, '
        'checks release readiness, and learns from every fix.',
        size=17, color=BODY)

    # Six example cards in a 3×2 grid
    r1_t  = Inches(3.95)
    row_h = Inches(3.30)
    col_w = Inches(6.10)
    gap_x = Inches(0.17)
    gap_y = Inches(0.20)
    left0 = Inches(0.70)

    examples = [
        {
            'tag':    'CREATE & RUN',
            'accent': TEAL_D,
            'prompt': '"Create a SYNTH_PNR workspace and run it"',
            'chain':  [
                '→ workspace create --config uc_SYNTH_PNR.tcl',
                '→ cd run_dir && cbflow run all',
            ],
            'result': '13/13 stages PASS  ·  run_dir: P0_run_SYNTH_PNR_test1',
        },
        {
            'tag':    'AUTO-CONFIG HAND-OFF',
            'accent': ACCENT,
            'prompt': '"Set up STA to read from the SYNTH_PNR run"',
            'chain':  [
                '→ write uc_STA_auto.tcl with from_run pointer',
                '→ workspace create → inputs auto-resolved',
            ],
            'result': 'sta(input,netlist|sdc|spef) all wired · ready to run',
        },
        {
            'tag':    'REGRESSION',
            'accent': GREEN,
            'prompt': '"Run all 6 flows and report results"',
            'chain':  [
                '→ parallel: SYNTH_PNR · PNR · SYNTH · STA · LEC · CLP',
                '→ collect per-flow status + stage counts',
            ],
            'result': '6/6 PASS  ·  table emitted with runtimes',
        },
        {
            'tag':    'ROOT-CAUSE DEBUG',
            'accent': GOLD,
            'prompt': '"Why did place1 fail in the last run?"',
            'chain':  [
                '→ search_kb("place legalization failure")',
                '→ read place1.log + run status --details',
            ],
            'result': 'High congestion (>85% util) · fix proposed · '
                      'learned to KB',
        },
        {
            'tag':    'RELEASE READINESS',
            'accent': TEAL_D,
            'prompt': '"Are we ready for BTO release?"',
            'chain':  [
                '→ run release-check --tag BTO --project bumblebee',
                '→ cross-reference checklist + release_info',
            ],
            'result': 'NOT READY  ·  cpu_core missing PV · 2 blocks '
                      'not started',
        },
        {
            'tag':    'LEARN & SHARE',
            'accent': ACCENT,
            'prompt': '"Remember that AOCV after CTS clears our hold "'
                      '"violations"',
            'chain':  [
                '→ learn(category=fix, content=…) → experience KB',
                '→ team-mates instantly retrieve on next hold search',
            ],
            'result': 'Fix stored  ·  retrievable via '
                      'smartgenie search "hold"',
        },
    ]

    for i, ex in enumerate(examples):
        row = i // 3
        col = i % 3
        left = left0 + col * (col_w + gap_x)
        top  = r1_t  + row * (row_h + gap_y)

        _add_round(s, left, top, col_w, row_h, WHITE, line=LINE)
        _add_rect(s, left, top, col_w, Inches(0.50), ex['accent'])
        _tb(s, left + Inches(0.25), top, col_w, Inches(0.50),
            ex['tag'], size=13, bold=True, color=WHITE,
            anchor=MSO_ANCHOR.MIDDLE)

        # user prompt (italic, navy)
        _tb(s, left + Inches(0.25), top + Inches(0.62),
            col_w - Inches(0.5), Inches(0.60),
            ex['prompt'], size=14, italic=True, color=NAVY)

        # action chain in code block
        chain_h = Inches(0.46) * len(ex['chain']) + Inches(0.14)
        _code_box(s, left + Inches(0.25), top + Inches(1.35),
                  col_w - Inches(0.5), chain_h,
                  ex['chain'], size=11.5)

        # result line
        res_y = top + Inches(1.35) + chain_h + Inches(0.15)
        res_h = row_h - (res_y - top) - Inches(0.20)
        _add_rect(s, left + Inches(0.25), res_y,
                  Inches(0.16), res_h, GREEN)
        _tb(s, left + Inches(0.50), res_y - Inches(0.03),
            col_w - Inches(0.80), res_h,
            ex['result'], size=13, bold=True, color=BODY)

    # Footer pills — capability summary strip above the template chrome
    foot_t = Inches(10.50)
    pills = [
        ('Natural language in',   TEAL_D),
        ('Tool-call orchestration', ACCENT),
        ('Logs · DAG · DB introspection', GREEN),
        ('Grows smarter with every fix', GOLD),
    ]
    pw = Inches(4.40); px = Inches(0.70)
    for txt, fill in pills:
        _pill(s, px, foot_t, pw, Inches(0.42), txt, fill=fill, size=13)
        px += pw + Inches(0.17)


# ── Slide 3: AI-native capabilities ────────────────────────────────────
def slide_ai_capabilities(prs):
    s = prs.slides.add_slide(prs.slide_layouts[4])
    _content_header(
        s, 'CBflow · AI-Native Capabilities',
        'Three agents, one flow — AI where it pays')

    _tb(s, Inches(0.7), Inches(2.95), Inches(18.6), Inches(0.7),
        'Beyond chat: targeted agents that learn from every run and quietly '
        'reclaim compute, silicon area, and engineer hours. Each ships as a '
        'first-class CBflow node — no external pipelines, no data egress.',
        size=17, color=BODY)

    # Three agent cards — row 1
    r1_t = Inches(3.90); r1_h = Inches(5.40)
    card_w = Inches(6.10); gap = Inches(0.17)
    left = Inches(0.70)

    agents = [
        {
            'title': 'AI-Aware LSF',
            'pill':  ('COMPUTE', TEAL_D),
            'tag':   TEAL_D,
            'lead':  'Predict the cost of every job before submit — right '
                     'queue, right memory, right slot count.',
            'bullets': [
                '**Learns from history**: feeds lsf_data_manager metrics '
                '(runtime, peak mem, exit code) into an on-prem model keyed '
                'by (flow, stage, design, scenario count).',
                '**Dynamic queue routing**: auto-picks XS/S/M/L/XL/ultra; '
                'replaces the heuristic in lsf_dynamic_queues.tcl.',
                '**Pre-empts OOM & stalls**: bumps memory on predicted tail '
                'jobs; fans out subnodes when queues are warm.',
                '**Cost card per release**: $/run, $/milestone — rolled up '
                'on the SmartGrid.',
            ],
            'code':  ['cbflow run lsf-predict --flow STA \\',
                      '    --scenarios 60',
                      '  → queue=L  mem=48G  est=22m  cost=$0.38'],
        },
        {
            'title': 'Die Area Optimizer',
            'pill':  ('SILICON', ACCENT),
            'tag':   ACCENT,
            'lead':  'Close on the smallest viable die — sweeps utilization, '
                     'aspect ratio, macro halos; picks the Pareto winner on '
                     'timing + congestion.',
            'bullets': [
                '**Parallel floorplan search**: spawns N FP/FCFP subnodes '
                'with perturbed utilization, aspect_ratio, macro_halo.',
                '**Surrogate ML model**: estimates WNS/TNS/DRC per '
                'candidate from a few real runs; trims search 10×.',
                '**Pareto front**: emits area × WNS × overflow with each '
                'candidate\'s run_dir + reports.',
                '**Integrates with PNR**: winner auto-promoted as the '
                'FP_EXIT release for downstream PNR/STA.',
            ],
            'code':  ['cbflow run die-opt --flow FCFP --budget 12',
                      '  → 7 candidates → 1 pareto winner',
                      '  area: 2.84mm²  (−8.1%)   WNS: −0.03ns'],
        },
        {
            'title': 'ECO Agent',
            'pill':  ('CLOSURE', GOLD),
            'tag':   GOLD,
            'lead':  'Turn a violation report into an actionable ECO script '
                     '— classify, propose, verify, iterate.',
            'bullets': [
                '**Report ingestion**: parses STA/EMIR/PV violations into '
                'structured findings (path, slack, type, candidate cells).',
                '**Fix synthesis**: picks buffer vs VT swap vs resize vs '
                'detour; calibrated on project\'s own ECO history (shared '
                'experience KB).',
                '**Safe-by-construction**: ECO script is diffed, '
                'LEC-checked and timing-regressed before sign-off.',
                '**Loops until clean**: re-pulls reports after each ECO; '
                'exits when WNS/TNS/DRC targets met OR budget consumed.',
            ],
            'code':  ['cbflow run eco-agent --from PRO_EXIT \\',
                      '    --target "WNS≥0, DRC==0"  --budget 3',
                      '  → iter 1: 142 paths → 38 buffers',
                      '  → iter 2:  11 paths → 4 VT swaps',
                      '  → converged.  ECO.tcl ready for review.'],
        },
    ]
    for a in agents:
        _add_round(s, left, r1_t, card_w, r1_h, WHITE, line=LINE)
        _add_rect(s, left, r1_t, card_w, Inches(0.65), a['tag'])
        _tb(s, left + Inches(0.25), r1_t, Inches(4.4), Inches(0.65),
            a['title'], size=19, bold=True, color=WHITE,
            anchor=MSO_ANCHOR.MIDDLE)
        _pill(s, left + card_w - Inches(1.30), r1_t + Inches(0.17),
              Inches(1.10), Inches(0.32), a['pill'][0],
              fill=WHITE, color=a['pill'][1], size=11)

        _tb(s, left + Inches(0.25), r1_t + Inches(0.85),
            card_w - Inches(0.5), Inches(0.90),
            a['lead'], size=13.5, italic=True, color=NAVY)
        _bullets(s, left + Inches(0.25), r1_t + Inches(1.80),
                 card_w - Inches(0.5), Inches(2.70),
                 a['bullets'], size=12.5, color=BODY)
        _code_box(s, left + Inches(0.25), r1_t + Inches(4.40),
                  card_w - Inches(0.5), Inches(0.90),
                  a['code'], size=11)
        left += card_w + gap

    # Bottom strip — 3 supporting cards
    r2_t = Inches(9.45); r2_h = Inches(1.65)
    s_left = Inches(0.70)
    support = [
        ('Shared Substrate',
         'Same stack: ChromaDB (shared_experience) + per-run RACE DB + '
         'SmartGrid at release-time. Same auth; same audit trail.'),
        ('Measurable ROI',
         'LSF: 20–40% compute spend cut  ·  Die opt: 5–10% area reclaim  ·  '
         'ECO: 2–3× faster closure vs manual loops.'),
        ('Roadmap Status',
         'LSF — data plane shipped; predictor next.  Die-opt — parallel FP '
         'shipped; surrogate next.  ECO — parsers ready; fix-synth next.'),
    ]
    for title, body in support:
        _add_round(s, s_left, r2_t, card_w, r2_h, PANEL, line=LINE)
        _tb(s, s_left + Inches(0.25), r2_t + Inches(0.10),
            card_w - Inches(0.5), Inches(0.40),
            title, size=15, bold=True, color=TEAL_D)
        _tb(s, s_left + Inches(0.25), r2_t + Inches(0.55),
            card_w - Inches(0.5), r2_h - Inches(0.60),
            body, size=12.5, color=BODY)
        s_left += card_w + gap


# ── Slide 4: Current engagements + reuse confidence ────────────────────
def slide_reuse(prs):
    s = prs.slides.add_slide(prs.slide_layouts[4])
    _content_header(
        s, 'Team Context · 22nm FDSOI Experience',
        'Active on MIPS · Delivering MCU · Ready to reuse the methodology')

    # Lead paragraph
    _tb(s, Inches(0.7), Inches(2.95), Inches(18.6), Inches(1.10),
        'Our team is 6 months into the MIPS program on 22nm FDSOI — '
        'owning Physical Design implementation of blocks, Full-Chip '
        'Timing (FCT), and Physical Verification, executing on the '
        'Synopsys toolchain with the Synopsys RM reference methodology. '
        'Tape-out is planned for Feb 2027. In parallel we are '
        'delivering an MCU implementation on the same node and '
        'methodology.',
        size=17, color=BODY)

    # ── KPI strip: four fact tiles above the engagement cards ──
    kpi_t = Inches(4.15); kpi_h = Inches(1.15)
    kpi_w = Inches(4.50); kpi_gap = Inches(0.20)
    kpi_left = Inches(0.70)
    kpis = [
        ('22nm FDSOI',      'Node in production',          TEAL_D),
        ('6 months',        'On MIPS program',             ACCENT),
        ('Tape-out Feb \'27','Planned milestone',          GOLD),
        ('Synopsys · RM',   'Toolchain · reference flow',  GREEN),
    ]
    for value, label, color in kpis:
        _add_round(s, kpi_left, kpi_t, kpi_w, kpi_h, WHITE, line=LINE)
        _add_rect(s, kpi_left, kpi_t, Inches(0.16), kpi_h, color)
        _tb(s, kpi_left + Inches(0.35), kpi_t + Inches(0.12),
            kpi_w - Inches(0.5), Inches(0.60),
            value, size=20, bold=True, color=NAVY)
        _tb(s, kpi_left + Inches(0.35), kpi_t + Inches(0.72),
            kpi_w - Inches(0.5), Inches(0.40),
            label, size=12, color=MUTED)
        kpi_left += kpi_w + kpi_gap

    # ── Two engagement cards side-by-side ──
    r1_t = Inches(5.50); r1_h = Inches(5.20)
    col_w = Inches(9.20); gap = Inches(0.40)
    l0    = Inches(0.70)

    engagements = [
        {
            'tag':   'ACTIVE · 6 MONTHS · 22nm FDSOI · TAPE-OUT FEB \'27',
            'color': TEAL_D,
            'title': 'MIPS · Physical Design Program',
            'sub':   'Synopsys toolchain · RM methodology',
            'bullets': [
                '**Block-level PD implementation** — floorplan, place, '
                'CTS, route, post-route optimization, signoff — across '
                'multiple blocks.',
                '**Full-Chip Timing (FCT)** — top-level timing closure, '
                'interface timing, block budgeting, ECO loops.',
                '**Physical Verification** — DRC / LVS / antenna / '
                'density clean; foundry-ready delivery.',
                'Day-to-day hands-on with the live MIPS methodology, '
                'Synopsys toolchain, and sign-off cadence.',
            ],
        },
        {
            'tag':   'PARALLEL · 22nm · SAME METHODOLOGY',
            'color': ACCENT,
            'title': 'MCU · Implementation Delivery',
            'sub':   'Synopsys toolchain · RM methodology',
            'bullets': [
                'Full MCU implementation in parallel on the same '
                '22nm node and the same Synopsys RM reference flow.',
                'Reinforces the same **PD · FCT · PV** scope on a '
                'second, independent tape-out.',
                'Full-cycle ownership from floorplan through sign-off '
                '— proving the methodology travels across designs.',
                'Direct exposure to design-reuse and variant spin-up '
                'patterns on top of the RM flow.',
            ],
        },
    ]
    for i, e in enumerate(engagements):
        left = l0 + i * (col_w + gap)
        _add_round(s, left, r1_t, col_w, r1_h, WHITE, line=LINE)
        _add_rect(s, left, r1_t, col_w, Inches(0.70), e['color'])
        _tb(s, left + Inches(0.30), r1_t, col_w, Inches(0.70),
            e['tag'], size=13, bold=True, color=WHITE,
            anchor=MSO_ANCHOR.MIDDLE)
        _tb(s, left + Inches(0.30), r1_t + Inches(0.85),
            col_w - Inches(0.6), Inches(0.55),
            e['title'], size=22, bold=True, color=NAVY)
        _tb(s, left + Inches(0.30), r1_t + Inches(1.45),
            col_w - Inches(0.6), Inches(0.35),
            e['sub'], size=13, italic=True, bold=True, color=TEAL_D)
        _bullets(s, left + Inches(0.30), r1_t + Inches(1.95),
                 col_w - Inches(0.6), r1_h - Inches(2.10),
                 e['bullets'], size=14, color=BODY)


# ── Slide 5: Phase-wise exit criteria + user-extensible milestones ────
def slide_checklist_templates(prs):
    s = prs.slides.add_slide(prs.slide_layouts[4])
    _content_header(
        s, 'Phase-Wise Exit Criteria · User-Extensible',
        'Checks activate progressively per project phase — '
        'teams add their own milestones + checks in config')

    _tb(s, Inches(0.7), Inches(2.95), Inches(18.6), Inches(0.9),
        'Every check is tagged with a phase index. As the project '
        'advances through its declared phases (LC1-LC5 or P0-P3), new '
        'checks turn on — early phases gate on timing + QoR, later '
        'phases add power, SI, DRC, constraints. Configs are editable: '
        'projects add their OWN milestones and inject custom checks.',
        size=17, color=BODY)

    # ── Phase ladder: real BTO example showing progressive activation ──
    lad_t = Inches(3.95); lad_h = Inches(3.20)
    _add_round(s, Inches(0.7), lad_t, Inches(18.6), lad_h, WHITE, line=LINE)
    _add_rect(s, Inches(0.7), lad_t, Inches(18.6), Inches(0.62), TEAL_D)
    _tb(s, Inches(0.95), lad_t, Inches(18.0), Inches(0.62),
        'EXAMPLE: BTO milestone — 182 checks, progressively enabled across 4 phases',
        size=15, bold=True, color=WHITE, anchor=MSO_ANCHOR.MIDDLE)

    # Phase bar — four cells, each showing what activates at that phase
    phase_t = lad_t + Inches(0.85); phase_h = Inches(2.20)
    phase_w = Inches(4.42); phase_gap = Inches(0.17)
    phase_left = Inches(0.95)
    phases = [
        {
            'tag':  'PHASE 0  ·  LC1 / P0',
            'kicker': 'Early — timing + QoR foundation',
            'color': ACCENT,
            'items': [
                'setup_wns, setup_tns — critical',
                'illegal_cells, cell_density',
                'bto_setup_timing · bto_qor',
                'bto_routing (RTG-001)',
            ],
        },
        {
            'tag':  'PHASE 1  ·  LC2 / P1',
            'kicker': 'Timing close + DRC',
            'color': TEAL_D,
            'items': [
                'bto_hold_timing (TMG-003)',
                'bto_signoff_drc (RTG-002)',
                'interface_timing · reg2reg_wns',
                'brickwall_density (PLC-004)',
            ],
        },
        {
            'tag':  'PHASE 2  ·  LC3 / P2',
            'kicker': 'Power + SI + legality',
            'color': GOLD,
            'items': [
                'bto_power (PWR-001)',
                'bto_si (CHK-001)',
                'bto_legality (PHY-001)',
                'metal_density, antenna checks',
            ],
        },
        {
            'tag':  'PHASE 3  ·  LC4 / P3',
            'kicker': 'Sign-off — constraints + full MFG',
            'color': GREEN,
            'items': [
                'bto_constraint_check (CHK-002)',
                'opc_friendly · lithography_hotspot',
                'esd_protection · cmp_uniformity',
                'full tape-out ready',
            ],
        },
    ]
    for p in phases:
        _add_round(s, phase_left, phase_t, phase_w, phase_h, PANEL, line=LINE)
        _add_rect(s, phase_left, phase_t, Inches(0.18), phase_h, p['color'])
        _tb(s, phase_left + Inches(0.32), phase_t + Inches(0.08),
            phase_w - Inches(0.5), Inches(0.35),
            p['tag'], size=13, bold=True, color=NAVY)
        _tb(s, phase_left + Inches(0.32), phase_t + Inches(0.42),
            phase_w - Inches(0.5), Inches(0.30),
            p['kicker'], size=11, italic=True, color=TEAL_D)
        _bullets(s, phase_left + Inches(0.32), phase_t + Inches(0.78),
                 phase_w - Inches(0.5), phase_h - Inches(0.85),
                 p['items'], size=11, color=BODY)
        phase_left += phase_w + phase_gap

    # Phase arrow / caption underneath
    _tb(s, Inches(0.95), lad_t + Inches(2.82), Inches(18.0), Inches(0.30),
        '→  check-count grows: ~4 at phase 0  →  ~8 cumulative at phase 1  →  '
        '~20 at phase 2  →  all 182 fully active at phase 3 (tape-out)',
        size=11, italic=True, color=MUTED)

    # ── Two bottom cards: user-extensible mechanism + example ──
    bot_t = Inches(7.35); bot_h = Inches(3.55)
    col_w = Inches(9.20); col_gap = Inches(0.25)

    # LEFT: how to extend — CLI + config paths
    _add_round(s, Inches(0.7), bot_t, col_w, bot_h, WHITE, line=LINE)
    _add_rect(s, Inches(0.7), bot_t, col_w, Inches(0.62), ACCENT)
    _tb(s, Inches(0.95), bot_t, col_w, Inches(0.62),
        'Teams add their OWN milestones + checks',
        size=15, bold=True, color=WHITE, anchor=MSO_ANCHOR.MIDDLE)
    _tb(s, Inches(0.95), bot_t + Inches(0.78),
        col_w - Inches(0.5), Inches(0.50),
        'Everything lives in config (global/config/exit/v1.0.0/). '
        'No code changes required.',
        size=13, italic=True, color=NAVY)
    _code_box(s, Inches(0.95), bot_t + Inches(1.35),
              col_w - Inches(0.5), Inches(1.85),
              [
                  '# Add a NEW check to an existing milestone',
                  'cbflow flow checklist add-check --milestone PRO_EXIT \\',
                  '    --name my_hold_margin --type mandatory \\',
                  '    --script check_timing.tcl \\',
                  '    --criteria "hold_wns >= 50ps"',
                  '',
                  '# Drop a NEW milestone config:',
                  'global/config/exit/v1.0.0/MY_CUSTOM_EXIT_config.tcl',
                  '    set milestone_info(discipline) "PD"',
                  '    array set mandatory_checks { my_check {…} }',
              ], size=11)

    # RIGHT: real check anatomy
    right_left = Inches(0.7) + col_w + col_gap
    _add_round(s, right_left, bot_t, col_w, bot_h, WHITE, line=LINE)
    _add_rect(s, right_left, bot_t, col_w, Inches(0.62), GOLD)
    _tb(s, right_left + Inches(0.25), bot_t, col_w, Inches(0.62),
        'Each check carries phase + severity + criteria',
        size=15, bold=True, color=WHITE, anchor=MSO_ANCHOR.MIDDLE)
    _tb(s, right_left + Inches(0.25), bot_t + Inches(0.78),
        col_w - Inches(0.5), Inches(0.50),
        'The phase index is what makes the checklist adapt as your '
        'project matures.',
        size=13, italic=True, color=NAVY)
    _code_box(s, right_left + Inches(0.25), bot_t + Inches(1.35),
              col_w - Inches(0.5), Inches(1.85),
              [
                  '# Example library check from PLACE_EXIT config:',
                  'TMG-007 {',
                  '    name        "interface_timing"',
                  '    script      "check_timing.tcl"',
                  '    min_phase   1          ;# activates at phase 1',
                  '    severity    major      ;# critical/major/minor',
                  '    category    "timing"',
                  '    criteria    "interface_wns >= 0"',
                  '}',
              ], size=11)


# ── Build ──────────────────────────────────────────────────────────────
def main():
    if not os.path.isfile(TEMPLATE):
        raise SystemExit(f'Template not found: {TEMPLATE}')
    prs = Presentation(TEMPLATE)
    _strip_existing_slides(prs)
    slide_cbflow(prs)
    slide_smartgenie(prs)
    slide_ai_capabilities(prs)
    slide_reuse(prs)
    slide_checklist_templates(prs)
    prs.save(OUT)
    print(f'Wrote: {OUT}')


if __name__ == '__main__':
    main()
