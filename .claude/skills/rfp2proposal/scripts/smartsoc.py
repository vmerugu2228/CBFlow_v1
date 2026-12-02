"""SmartSoC presentation helpers (template, palette, shapes) for rfp2proposal.

Copied from PD/docs/sales/build_cbflow_agents_slide_smartsoc.py and
build_micron_rfp_deck_smartsoc.py (those builders are not modified):
template layouts 7 (Title Slide) and 4 (Blank SS, keeps the brand chrome),
20 x 11.25 in, content below y = 1.65 in.
"""
import os

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

TEMPLATE = os.environ.get('SMARTSOC_TEMPLATE') or os.path.expanduser(
    '~/Downloads/SmartSoC_Presentation_Template V3.0  (Jan 26).pptx')

NAVY = RGBColor(0x0B, 0x1F, 0x3A)
TEAL = RGBColor(0x0E, 0xA5, 0xE9)
TEAL_D = RGBColor(0x02, 0x74, 0x90)
GREEN = RGBColor(0x00, 0xA6, 0x4F)
GOLD = RGBColor(0xC8, 0x8A, 0x04)
RED = RGBColor(0xDC, 0x26, 0x26)
INK = RGBColor(0x0F, 0x14, 0x1B)
BODY = RGBColor(0x33, 0x39, 0x46)
MUTED = RGBColor(0x6B, 0x72, 0x80)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
PANEL = RGBColor(0xF4, 0xF6, 0xFB)
LINE = RGBColor(0xD4, 0xDA, 0xE5)
BAND = RGBColor(0xE0, 0xF2, 0xFE)
FONT = 'Calibri'
DISC_COLORS = {'RTL': RGBColor(0x15, 0x65, 0xC0), 'DV': RGBColor(0xC2, 0x18, 0x5B),
               'DFT': RGBColor(0x0D, 0x94, 0x88), 'PD': RGBColor(0x0D, 0x47, 0xA1)}


def open_template():
    if not os.path.isfile(TEMPLATE):
        raise SystemExit(f'SmartSoC template not found: {TEMPLATE} (set SMARTSOC_TEMPLATE)')
    prs = Presentation(TEMPLATE)
    sld = prs.slides._sldIdLst
    for s in list(sld):
        prs.part.drop_rel(s.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'))
        sld.remove(s)
    return prs


def rect(slide, l, t, w, h, fill, line=None, name=None):
    sh = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, l, t, w, h)
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line
        sh.line.width = Pt(0.75)
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    sh.shadow.inherit = False
    if name:
        sh.name = name
    return sh


def tb(slide, l, t, w, h, text, *, size=12, bold=False, color=INK, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
       name=None):
    box = slide.shapes.add_textbox(l, t, w, h)
    if name:
        box.name = name
    tf = box.text_frame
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


def cell(c, text, *, size=11, bold=False, color=BODY, fill=None, align=PP_ALIGN.LEFT):
    c.text = ''
    tf = c.text_frame
    tf.word_wrap = True
    c.margin_left = c.margin_right = Inches(0.06)
    c.margin_top = c.margin_bottom = Inches(0.02)
    c.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    r.text = str(text)
    r.font.name = FONT
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = color
    if fill is not None:
        c.fill.solid()
        c.fill.fore_color.rgb = fill


def content_slide(prs, kicker, title):
    s = prs.slides.add_slide(prs.slide_layouts[4])
    tb(s, Inches(0.7), Inches(1.65), Inches(18.6), Inches(0.35), kicker.upper(), size=12, bold=True, color=TEAL_D)
    tb(s, Inches(0.7), Inches(2.0), Inches(18.6), Inches(0.6), title, size=28, bold=True, color=NAVY)
    rect(s, Inches(0.7), Inches(2.65), Inches(1.0), Inches(0.06), TEAL)
    return s


def cover(prs, title, line2, subtitle, submitter):
    s = prs.slides.add_slide(prs.slide_layouts[7])
    for ph in s.placeholders:
        name = ph.name.lower()
        tf = ph.text_frame
        tf.clear()
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.LEFT
        if 'title' in name and 'subtitle' not in name:
            r = p.add_run()
            r.text = title
            r.font.size = Pt(40)
            r.font.bold = True
            r.font.color.rgb = NAVY
            r2 = tf.add_paragraph().add_run()
            r2.text = line2
            r2.font.size = Pt(24)
            r2.font.bold = True
            r2.font.color.rgb = TEAL_D
        elif 'subtitle' in name:
            r = p.add_run()
            r.text = subtitle
            r.font.size = Pt(18)
            r.font.color.rgb = BODY
            if submitter:
                r2 = tf.add_paragraph().add_run()
                r2.text = submitter
                r2.font.size = Pt(14)
                r2.font.bold = True
                r2.font.color.rgb = NAVY
    return s


def table(slide, l, t, w, headers, rows, widths, *, size=11, row_h=0.42, name=None):
    """banded table with a navy header; widths in inches"""
    shp = slide.shapes.add_table(len(rows) + 1, len(headers), l, t, w, Inches(row_h) * (len(rows) + 1))
    if name:
        shp.name = name
    tbl = shp.table
    for i, wd in enumerate(widths):
        tbl.columns[i].width = Inches(wd)
    for i, h in enumerate(headers):
        cell(tbl.cell(0, i), h, size=size + 1, bold=True, color=WHITE, fill=NAVY)
    for r, row in enumerate(rows, 1):
        fill = BAND if r % 2 == 0 else WHITE
        for c, v in enumerate(row):
            cell(tbl.cell(r, c), v, size=size, color=BODY, fill=fill,
                 align=PP_ALIGN.RIGHT if isinstance(v, (int, float)) else PP_ALIGN.LEFT)
    for r in range(len(rows) + 1):
        tbl.rows[r].height = Inches(row_h)
    return tbl


def kpi(slide, l, t, w, h, value, label, sub='', fill=NAVY, name=None):
    rect(slide, l, t, w, h, fill)
    tb(slide, l, t + Inches(0.08), w, Inches(0.75), value, size=30, bold=True, color=WHITE, align=PP_ALIGN.CENTER,
       name=name)
    tb(slide, l, t + Inches(0.85), w, Inches(0.35), label, size=13, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
    if sub:
        tb(slide, l + Inches(0.1), t + Inches(1.18), w - Inches(0.2), Inches(0.4), sub, size=10.5, color=BAND,
           align=PP_ALIGN.CENTER)
