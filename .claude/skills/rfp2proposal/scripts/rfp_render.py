#!/usr/bin/env python3
"""rfp2proposal renderer — one data bundle, four outputs, two audiences.

    rfp_render.py --work W

  out/proposal_internal.html   all sections + cost build-up + basis of estimate (sources)
  out/proposal_customer.html   customer view: no rates, cost build-up, margin or sources
  out/<C>_<ID>_proposal_customer.pptx / _internal.pptx   SmartSoC template
  out/estimates.xlsx           live formulas from the rate inputs; Sources sheet
  out/compliance.csv           requirement -> status / response
  out/render_manifest.json     the numbers each output carries (rfp.py verify reconciles)

Renders only an estimated, approved proposal (rfp.py estimate first).
"""
import argparse
import csv
import html as H
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rfp  # noqa: E402

PLACEHOLDER_RE = re.compile(r'\b(TBD|TODO|XXX|lorem ipsum|FIXME|to be decided|placeholder)\b', re.I)


def bundle(w):
    ok, rec = rfp.approval_ok(w)
    if not ok:
        rfp.die(rec, 2)
    est = rfp.jload(os.path.join(w, 'estimates.json'))
    if est.get('approval', {}).get('fingerprint') != rec['fingerprint']:
        rfp.die('estimates.json predates the current approval — rfp.py estimate', 2)
    comp = rfp.jload(os.path.join(w, 'compliance.json'), default={'items': []})
    return {'defaults': rfp.assumed_defaults(w),
            'ctx': rfp.jload(os.path.join(w, 'ctx.json')), 'p': rfp.proposal(w), 'est': est,
            'req': rfp.jload(os.path.join(w, 'requirements.json')).get('requirements', []),
            'comp': {c['req']: c for c in comp.get('items', [])}, 'approval': rec}


def money(b, v):
    return f'{b["est"]["finance"]["currency"]} {v:,.0f}'


def headline(b):
    e = b['est']
    return {'price': money(b, e['finance']['price']), 'effort_pm': f'{sum(e["staffed_pm"].values()):.1f}',
            'months': str(e['months']), 'peak': f'{e["peak_headcount"]:.1f}'}


# ── HTML ────────────────────────────────────────────────────────────────────
CSS = """
:root{--navy:#0B1F3A;--teal:#0EA5E9;--teald:#027490;--ink:#0F141B;--body:#333946;--mute:#6B7280;--panel:#F4F6FB;--line:#D4DAE5;--green:#00A64F;--red:#DC2626;--gold:#C88A04}
body{margin:0;background:#fff;color:var(--ink);font:15px/1.55 Calibri,"Segoe UI",system-ui,sans-serif}
.wrap{max-width:1240px;margin:0 auto;padding:0 max(3vw,16px) 40px}
header{background:var(--navy);color:#fff;padding:28px max(3vw,16px)}
header .k{color:#7dd3fc;font-weight:700;letter-spacing:.08em;text-transform:uppercase;font-size:13px}
header h1{margin:6px 0 4px;font-size:clamp(26px,3.4vw,40px);line-height:1.1}
header p{margin:0;color:#cbd5e1}
nav{display:flex;flex-wrap:wrap;gap:6px 16px;padding:12px 0;border-bottom:1px solid var(--line);font-size:14px}
nav a{color:var(--teald);text-decoration:none}
section{padding:18px 0 6px;border-bottom:1px solid var(--line)}
h2{color:var(--navy);font-size:22px;margin:0 0 10px}
h2 small{color:var(--teald);font-size:13px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;display:block}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:16px 0}
.kpi{background:var(--navy);color:#fff;border-radius:10px;padding:14px 16px}
.kpi:nth-child(even){background:var(--teald)}
.kpi b{display:block;font-size:28px;line-height:1.15;font-variant-numeric:tabular-nums}
.kpi span{font-size:13px;color:#e0f2fe}
.tw{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13.5px;margin:6px 0 10px}
th{background:var(--navy);color:#fff;text-align:left;font-weight:700}
td,th{padding:6px 8px;border:1px solid var(--line);vertical-align:top}
tr:nth-child(even) td{background:var(--panel)}
td.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.pill{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;font-weight:700}
.comply{background:#dcfce7;color:#166534}.partial{background:#fef9c3;color:#854d0e}.exception{background:#fee2e2;color:#991b1b}.clarify{background:#e0f2fe;color:#075985}
.low{color:var(--green);font-weight:700}.medium{color:var(--gold);font-weight:700}.high{color:var(--red);font-weight:700}
.gantt{display:grid;gap:4px;font-size:13px}
.grow{display:grid;grid-template-columns:200px 1fr;gap:8px;align-items:center}
.gbar{position:relative;height:22px;background:var(--panel);border-radius:4px}
.gbar i{position:absolute;top:0;bottom:0;background:var(--teal);border-radius:4px;color:#fff;font-style:normal;font-size:11.5px;padding:2px 6px;white-space:nowrap;overflow:hidden}
.src{font-size:12px;color:var(--mute)}
.note{font-size:13px;color:var(--mute)}
@media(max-width:640px){.grow{grid-template-columns:110px 1fr}}
"""


def _t(headers, rows, num_cols=()):
    h = '<div class="tw"><table><tr>' + ''.join(f'<th>{H.escape(str(x))}</th>' for x in headers) + '</tr>'
    for r in rows:
        h += '<tr>' + ''.join(f'<td class="{"n" if i in num_cols else ""}">{x}</td>' for i, x in enumerate(r)) + '</tr>'
    return h + '</table></div>'


def _e(x):
    return H.escape('' if x is None else str(x))


def html_page(b, audience):
    ctx, p, e = b['ctx'], b['p'], b['est']
    f = e['finance']
    hd = headline(b)
    internal = audience == 'internal'
    sec = []
    nav = []

    def add(sid, kicker, title, body):
        nav.append(f'<a href="#{sid}">{_e(title)}</a>')
        sec.append(f'<section id="{sid}"><h2><small>{_e(kicker)}</small>{_e(title)}</h2>{body}</section>')

    summ = rfp._val(p.get('summary')) or ''
    add('summary', 'Overview', 'Executive summary',
        f'<p>{_e(summ)}</p><div class="kpis">'
        f'<div class="kpi"><b data-k="months">{hd["months"]}</b><span>months</span></div>'
        f'<div class="kpi"><b data-k="effort_pm">{hd["effort_pm"]}</b><span>person-months</span></div>'
        f'<div class="kpi"><b data-k="peak">{hd["peak"]}</b><span>peak team (FTE)</span></div>'
        f'<div class="kpi"><b data-k="price">{_e(hd["price"])}</b><span>price</span></div></div>')
    reqrows = [[_e(r['id']), _e(r['section']), _e(r['level']), _e(r['discipline']), _e(r['category']), _e(r['quote'])]
               for r in b['req']]
    add('req', 'Requirement', 'Our understanding of the RFP', _t(['id', 'section', 'level', 'discipline', 'category',
                                                                 'requirement (RFP text)'], reqrows))
    sc = p.get('scope') or {}
    rows = []
    for d in rfp.DISCIPLINES:
        s = sc.get(d) or {}
        if rfp._val(s.get('in_scope')) is True:
            rows.append([d, _e(', '.join(rfp._val(s.get('flows')) or [])), _e(rfp._val(s.get('deliverables')) or ''),
                         f'{e["staffed_pm"].get(d, 0):.1f}'])
    add('scope', 'Scope', 'Scope per discipline', _t(['discipline', 'flows', 'deliverables', 'person-months (staffed)'], rows, (3,))
        + f'<p class="note">Staffing in multiples of {e["fte_step"]:g} FTE per role per month.</p>')
    rows = [[d, f'<span class="{c["level"]}">{c["level"]}</span>', f'{c["score"]}',
             _e(', '.join(f'{x["name"]} {x["value"]:g}' for x in c['drivers']))] for d, c in e['complexity'].items()]
    add('complexity', 'Complexity', 'Design complexity', _t(['discipline', 'level', 'score', 'drivers'], rows, (2,)))
    rows = [[_e(i['name']), _e(rfp._val(i.get('function'))), _e(rfp._val(i.get('sourcing'))),
             _e(', '.join(o.get('name', '') for o in i.get('options') or []))] for i in p.get('ip') or []]
    if rows:
        add('ip', 'IP', 'IP sourcing', _t(['IP', 'function', 'sourcing', 'options considered'], rows))
    months = e['months']
    g = '<div class="gantt">' + ''.join(
        f'<div class="grow"><b>{_e(ph["name"])}</b><div class="gbar"><i style="left:{100 * (ph["start"] - 1) / months:.2f}%;'
        f'width:{100 * (ph["end"] - ph["start"] + 1) / months:.2f}%">M{ph["start"]}–M{ph["end"]} · '
        f'{_e(", ".join(ph["disciplines"]))}{" · " + _e(", ".join(ph["exits"])) if ph["exits"] else ""}</i></div></div>'
        for ph in e['phases']) + '</div>'
    add('timeline', 'Schedule', 'Phases and timeline', g)
    mcols = list(range(1, months + 1))
    rows = [[_e(r)] + [f'{per.get(str(m), 0):.1f}' if per.get(str(m), 0) else '' for m in mcols] +
            [f'{sum(per.values()):.1f}'] for r, per in e['staffing'].items()]
    add('team', 'Resources', 'Team and staffing (FTE per month)',
        _t(['role'] + [f'M{m}' for m in mcols] + ['person-months'], rows, tuple(range(1, months + 2))))
    rows = [[_e(t), _e(x['discipline']), _e(x['provided_by']), f'{x["seat_months"]}'] +
            ([money(b, x['cost'])] if internal else []) for t, x in e['licences'].items()]
    add('licences', 'Resources', 'EDA licences',
        _t(['tool', 'discipline', 'provided by', 'seat-months'] + (['cost'] if internal else []), rows, (3, 4)))
    if e['compute']['rows']:
        rows = [[_e(c['flow']), _e(c['block']), f'{c["core_hours"]:,.0f}', f'{c["gb_hours"]:,.0f}'] for c in e['compute']['rows']]
        add('compute', 'Resources', 'Compute', _t(['flow', 'block', 'core-hours', 'GB-hours'], rows, (2, 3)))
    fin = ''
    if internal:
        fin += _t(['item', 'amount'], [['labour', money(b, f['labour'])], ['licences', money(b, f['licences'])],
                                       ['compute', money(b, f['compute'])], ['IP', money(b, f['ip'])],
                                       ['subtotal', money(b, f['subtotal'])],
                                       [f'contingency {f["contingency_pct"]:g}%', money(b, f['cost'] - f['subtotal'])],
                                       ['cost', f'<span data-k="cost">{money(b, f["cost"])}</span>'],
                                       [f'{f["price_mode"]} {f["margin_pct"]:g}%', money(b, f['price'] - f['cost'])],
                                       ['price', money(b, f['price'])]], (1,))
        fin += _t(['role', 'region', 'person-months', 'rate', 'cost'],
                  [[_e(r['role']), _e(r['region']), f'{r["person_months"]:.2f}', money(b, r['rate']), money(b, r['cost'])]
                   for r in e['labour']], (2, 3, 4))
    fin += f'<p><b>Price: {_e(money(b, f["price"]))}</b></p>'
    if e['payments']:
        fin += _t(['payment milestone', 'at', '%', 'amount'],
                  [[_e(x['name']), _e(x['at']), f'{x["pct"]:g}', money(b, x['amount'])] for x in e['payments']], (2, 3))
    add('finance', 'Commercial', 'Finances', fin)
    risks = [rfp._val(x) for x in p.get('risks') or []]
    if risks:
        add('risks', 'Risks', 'Risks', '<ul>' + ''.join(f'<li>{_e(x)}</li>' for x in risks) + '</ul>')
    rows = []
    for r in b['req']:
        c = b['comp'].get(r['id'], {})
        rows.append([_e(r['id']), _e(r['quote'][:180]), f'<span class="pill {_e(c.get("status"))}">{_e(c.get("status"))}</span>',
                     _e(c.get('response'))])
    add('compliance', 'Compliance', 'Compliance matrix', _t(['id', 'requirement', 'status', 'our response'], rows))
    cl = p.get('clarifications') or []
    if cl:
        add('clar', 'Open', 'Open clarifications (to be confirmed by the customer)',
            '<ul>' + ''.join(f'<li>{_e(x.get("question"))}</li>' for x in cl) + '</ul>')
    if internal:
        rows = [[_e(l['id']), _e(l['category']), _e(l['item']), f'{l["value"]:,}' if isinstance(l['value'], (int, float)) else _e(l['value']),
                 _e(l['unit']), _e(l['formula']),
                 '<br>'.join(f'{_e(i["name"])} = {_e(i["value"])} <span class="src">[{_e(_srctxt(i.get("source")))}]</span>'
                             for i in l['inputs'])] for l in e['lines']]
        add('basis', 'Appendix', 'Basis of estimate (every number and its source)',
            _t(['line', 'category', 'item', 'value', 'unit', 'formula', 'inputs and sources'], rows, (3,)))
    title = f'{ctx["customer"]} · {rfp._val(p.get("project_name")) or ctx["rfp_id"]}'
    aud = 'Internal — contains rates, cost build-up and sources' if internal else 'Proposal'
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>{_e(title)} — proposal</title><style>{CSS}</style></head>'
            f'<body><header><div class="k">SmartSoC · {_e(aud)}</div><h1>{_e(title)}</h1><p>RFP {_e(ctx["rfp_id"])} · '
            f'{_e(ctx["node"])} · analysis approved by {_e(b["approval"]["by"])} on {_e(b["approval"]["at"][:10])}</p></header>'
            + (f'<div style="background:#fef3c7;border-bottom:2px solid #C88A04;padding:10px max(3vw,16px);font-weight:700;'
               f'color:#7c4a03">DRAFT — {len(b["defaults"])} value(s) are assumed defaults authorised by '
               f'{_e(b["defaults"][0]["by"])}; confirm each before this proposal is shared.</div>' if b['defaults'] else '') +
            f'<div class="wrap"><nav>{"".join(nav)}</nav>{"".join(sec)}'
            f'<p class="note">Every figure is computed from the RFP, recorded answers, the SmartSoC rate card / estimate '
            f'model or measured run history — nothing is assumed.</p></div></body></html>')


def _srctxt(s):
    if not isinstance(s, dict):
        return 'computed'
    t = s.get('type')
    return {'rfp': f'RFP {s.get("req")}', 'user': f'answer {s.get("answer")}' + (' (assumed default)' if s.get('default') else ''), 'config': f'config {s.get("key")}',
            'history': f'history {s.get("samples")} runs', 'computed': 'computed'}.get(t, t or 'computed')


# ── PPTX ────────────────────────────────────────────────────────────────────
def deck(b, audience, path):
    import smartsoc as S
    from pptx.util import Inches
    ctx, p, e = b['ctx'], b['p'], b['est']
    f = e['finance']
    hd = headline(b)
    internal = audience == 'internal'
    prs = S.open_template()
    proj = rfp._val(p.get('project_name')) or ctx['rfp_id']
    S.cover(prs, f'{ctx["customer"]} · {proj}', ('DRAFT — ' if b['defaults'] else '') + 'Proposal' + (' — internal' if internal else ''),
            f'RFP {ctx["rfp_id"]} · {ctx["node"]} · {hd["months"]} months · {hd["effort_pm"]} person-months', '')
    s = S.content_slide(prs, 'Overview', 'Executive summary')
    S.tb(s, Inches(0.7), Inches(2.9), Inches(18.6), Inches(2.4), rfp._val(p.get('summary')) or '', size=16, color=S.BODY)
    kp = [('months', hd['months'], 'months'), ('effort_pm', hd['effort_pm'], 'person-months'),
          ('peak', hd['peak'], 'peak team (FTE)'), ('price', hd['price'], 'price')]
    x, wk = Inches(0.7), Inches(4.5)
    for i, (k, v, l) in enumerate(kp):
        S.kpi(s, x, Inches(5.6), wk, Inches(1.7), v, l, fill=S.NAVY if i % 2 == 0 else S.TEAL_D, name=f'kpi:{k}')
        x += wk + Inches(0.2)
    rows = []
    for d in rfp.DISCIPLINES:
        sd = (p.get('scope') or {}).get(d) or {}
        if rfp._val(sd.get('in_scope')) is True:
            cx = e['complexity'].get(d, {})
            rows.append([d, ', '.join(rfp._val(sd.get('flows')) or []), cx.get('level', ''), f'{e["staffed_pm"].get(d, 0):.1f}'])
    s = S.content_slide(prs, 'Scope', 'Scope per discipline and complexity')
    S.table(s, Inches(0.7), Inches(3.0), Inches(18.6), ['discipline', 'flows', 'complexity', 'person-months'], rows,
            [2.4, 11.2, 2.5, 2.5], size=13, row_h=0.55)
    ips = p.get('ip') or []
    if ips:
        s = S.content_slide(prs, 'IP', 'IP sourcing')
        S.table(s, Inches(0.7), Inches(3.0), Inches(18.6), ['IP', 'function', 'sourcing'],
                [[i['name'], rfp._val(i.get('function')) or '', rfp._val(i.get('sourcing')) or ''] for i in ips[:14]],
                [4.0, 10.6, 4.0], size=12)
    s = S.content_slide(prs, 'Schedule', 'Phases and timeline')
    months = e['months']
    gx, gw, gy = Inches(3.2), Inches(16.1), Inches(3.1)
    for m in range(1, months + 1):
        S.tb(s, gx + int(gw * (m - 1) / months), gy, int(gw / months), Inches(0.3), f'M{m}', size=10, color=S.MUTED,
             align=S.PP_ALIGN.CENTER)
    for i, ph in enumerate(e['phases']):
        y = gy + Inches(0.45) + Inches(0.72) * i
        S.tb(s, Inches(0.7), y, Inches(2.4), Inches(0.5), ph['name'], size=13, bold=True, color=S.NAVY)
        S.rect(s, gx, y, gw, Inches(0.5), S.PANEL)
        bx = gx + int(gw * (ph['start'] - 1) / months)
        bw = int(gw * (ph['end'] - ph['start'] + 1) / months)
        S.rect(s, bx, y, bw, Inches(0.5), S.TEAL)
        S.tb(s, bx + Inches(0.08), y + Inches(0.08), bw, Inches(0.4),
             ', '.join(ph['disciplines']) + ('  ·  ' + ', '.join(ph['exits']) if ph['exits'] else ''), size=11,
             bold=True, color=S.WHITE)
    s = S.content_slide(prs, 'Resources', 'Team and staffing (FTE per month)')
    cols = list(range(1, months + 1))
    rows = [[r] + [f'{per.get(str(m), 0):.1f}' if per.get(str(m), 0) else '' for m in cols] + [f'{sum(per.values()):.1f}']
            for r, per in e['staffing'].items()]
    rw = 3.0
    cw = (18.6 - rw - 1.6) / max(1, months)
    S.table(s, Inches(0.7), Inches(3.0), Inches(18.6), ['role'] + [f'M{m}' for m in cols] + ['p-m'], rows,
            [rw] + [cw] * months + [1.6], size=10 if months > 12 else 11)
    s = S.content_slide(prs, 'Resources', 'EDA licences')
    hdr = ['tool', 'discipline', 'provided by', 'seat-months'] + (['cost'] if internal else [])
    rows = [[t, x['discipline'], x['provided_by'], x['seat_months']] + ([money(b, x['cost'])] if internal else [])
            for t, x in e['licences'].items()]
    S.table(s, Inches(0.7), Inches(3.0), Inches(18.6 if internal else 15.0), hdr, rows[:14],
            [4.0, 3.0, 3.5, 3.5] + ([4.6] if internal else []), size=12)
    s = S.content_slide(prs, 'Commercial', 'Price and payment milestones')
    S.kpi(s, Inches(0.7), Inches(3.0), Inches(5.5), Inches(1.7), hd['price'], 'price', name='kpi:price2')
    if e['payments']:
        S.table(s, Inches(6.6), Inches(3.0), Inches(12.7), ['milestone', 'at', '%', 'amount'],
                [[x['name'], x['at'] or '', f'{x["pct"]:g}', money(b, x['amount'])] for x in e['payments']],
                [4.7, 3.5, 1.5, 3.0], size=12)
    if internal:
        S.table(s, Inches(0.7), Inches(5.2), Inches(5.5), ['cost build-up', 'amount'],
                [['labour', money(b, f['labour'])], ['licences', money(b, f['licences'])], ['compute', money(b, f['compute'])],
                 ['IP', money(b, f['ip'])], [f'contingency {f["contingency_pct"]:g}%', money(b, f['cost'] - f['subtotal'])],
                 ['cost', money(b, f['cost'])], [f'{f["price_mode"]} {f["margin_pct"]:g}%', money(b, f['price'] - f['cost'])]],
                [3.0, 2.5], size=11, name='tbl:costs')
    items = b['req']
    for k in range(0, len(items), 12):
        s = S.content_slide(prs, 'Compliance', 'Compliance matrix' + (f' ({k // 12 + 1})' if len(items) > 12 else ''))
        S.table(s, Inches(0.7), Inches(3.0), Inches(18.6), ['id', 'requirement', 'status', 'our response'],
                [[r['id'], r['quote'][:150], b['comp'].get(r['id'], {}).get('status', ''),
                  (b['comp'].get(r['id'], {}).get('response') or '')[:150]] for r in items[k:k + 12]],
                [1.0, 8.4, 1.8, 7.4], size=10, row_h=0.55)
    cl = p.get('clarifications') or []
    if cl:
        s = S.content_slide(prs, 'Open', 'Clarifications requested from the customer')
        S.table(s, Inches(0.7), Inches(3.0), Inches(18.6), ['#', 'clarification'],
                [[i + 1, x.get('question', '')] for i, x in enumerate(cl[:14])], [1.0, 17.6], size=12)
    prs.save(path)
    return len(prs.slides)


# ── XLSX (live formulas) ────────────────────────────────────────────────────
def workbook(b, path):
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    e, p = b['est'], b['p']
    f = e['finance']
    wb = openpyxl.Workbook()
    hfill = PatternFill('solid', fgColor='0B1F3A')
    hfont = Font(bold=True, color='FFFFFF')

    def sheet(name, headers, first=False):
        ws = wb.active if first else wb.create_sheet(name)
        ws.title = name
        ws.append(headers)
        for c in ws[1]:
            c.fill, c.font = hfill, hfont
        return ws
    inp = sheet('Inputs', ['input', 'value', 'source'], first=True)
    refs = {}

    def put_in(key, value, src):
        inp.append([key, value, src])
        refs[key] = f'Inputs!B{inp.max_row}'
    put_in('contingency_pct', f['contingency_pct'], 'rate card / answer')
    put_in('margin_pct', f['margin_pct'], 'rate card / answer')
    put_in('price_mode', f['price_mode'], 'rate card / answer')
    lab = sheet('Labour', ['role', 'region', 'person-months', 'rate', 'cost'])
    for r in e['labour']:
        rk = 'rate ' + r['role'] + ' ' + r['region']
        put_in(rk, r['rate'], 'rate card / answer')
        n = lab.max_row + 1
        lab.append([r['role'], r['region'], r['person_months'], '=' + refs[rk], f'=C{n}*D{n}'])
    lab_tot = f'SUM(Labour!E2:E{max(2, lab.max_row)})'
    lic = sheet('Licences', ['tool', 'discipline', 'provided by', 'seat-months', 'cost per seat-year', 'cost'])
    for t, x in e['licences'].items():
        lk = 'licence ' + t + ' cost per seat-year'
        put_in(lk, x['cost_per_seat_year'], 'rate card / answer' if x['provided_by'] == 'us' else 'customer-provided')
        n = lic.max_row + 1
        lic.append([t, x['discipline'], x['provided_by'], x['seat_months'], '=' + refs[lk], f'=D{n}*E{n}/12'])
    lic_tot = f'SUM(Licences!F2:F{max(2, lic.max_row)})'
    cmp_ = sheet('Compute', ['flow', 'block', 'core-hours', 'GB-hours'])
    for c in e['compute']['rows']:
        cmp_.append([c['flow'], c['block'], round(c['core_hours'], 4), round(c['gb_hours'], 4)])
    cc = next((i['value'] for l in e['lines'] if l['category'] == 'compute_cost' for i in l['inputs']
               if i['name'] == 'cost per core-hour'), 0)
    gc = next((i['value'] for l in e['lines'] if l['category'] == 'compute_cost' for i in l['inputs']
               if i['name'] == 'cost per GB-hour'), 0)
    put_in('cost per core-hour', cc, 'rate card / answer')
    put_in('cost per GB-hour', gc, 'rate card / answer')
    end = max(2, cmp_.max_row)
    comp_tot = f'(SUM(Compute!C2:C{end})*{refs["cost per core-hour"]}+SUM(Compute!D2:D{end})*{refs["cost per GB-hour"]})'
    ipw = sheet('IP', ['IP', 'sourcing', 'cost'])
    for r in e['ip']:
        ipw.append([r['name'], r['sourcing'], r['cost']])
    ip_tot = f'SUM(IP!C2:C{max(2, ipw.max_row)})'
    sm = wb.create_sheet('Summary', 0)
    sm.append(['item', 'amount'])
    for c in sm[1]:
        c.fill, c.font = hfill, hfont
    sm.append(['labour', f'={lab_tot}'])
    sm.append(['licences', f'={lic_tot}'])
    sm.append(['compute', f'={comp_tot}'])
    sm.append(['IP', f'={ip_tot}'])
    sm.append(['subtotal', '=B2+B3+B4+B5'])
    sm.append(['cost (with contingency)', f'=B6*(1+{refs["contingency_pct"]}/100)'])
    sm.append(['price', f'=B7*(1+{refs["margin_pct"]}/100)' if f['price_mode'] == 'markup'
               else f'=B7/(1-{refs["margin_pct"]}/100)'])
    sm.append(['currency', f['currency']])
    ef = sheet('Effort', ['discipline', 'model effort (person-months)', f'staffed (multiples of {e["fte_step"]:g} FTE)'])
    for d, v in e['effort_pm'].items():
        ef.append([d, v, e['staffed_pm'].get(d, 0)])
    stf = sheet('Staffing', ['role'] + [f'M{m}' for m in range(1, e['months'] + 1)])
    for r, per in e['staffing'].items():
        stf.append([r] + [per.get(str(m), 0) for m in range(1, e['months'] + 1)])
    cp = sheet('Compliance', ['id', 'level', 'requirement', 'status', 'response'])
    for r in b['req']:
        c = b['comp'].get(r['id'], {})
        cp.append([r['id'], r['level'], r['quote'], c.get('status'), c.get('response')])
    so = sheet('Sources', ['line', 'category', 'item', 'value', 'unit', 'formula', 'inputs'])
    for l in e['lines']:
        so.append([l['id'], l['category'], l['item'], l['value'] if not isinstance(l['value'], list) else str(l['value']),
                   l['unit'], l['formula'], '; '.join(f'{i["name"]}={i["value"]} [{_srctxt(i.get("source"))}]'
                                                       for i in l['inputs'])])
    for ws in wb.worksheets:
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = min(60, max(10, max(len(str(c.value or '')) for c in col) + 2))
    wb.save(path)


def xlsx_eval(path, sheet, ref):
    """evaluate a cell of our own workbook (=refs, + - * /, SUM ranges)"""
    import openpyxl
    from openpyxl.utils import range_boundaries
    wb = openpyxl.load_workbook(path)

    def val(sh, r):
        v = wb[sh][r].value
        if isinstance(v, str) and v.startswith('='):
            return ev(sh, v[1:])
        return v if isinstance(v, (int, float)) else (0 if v in (None, '') else v)

    def ev(sh, expr):
        def rng(m):
            s2 = m.group(1) or sh
            c1, r1, c2, r2 = range_boundaries(m.group(2))
            tot = 0.0
            for row in wb[s2].iter_rows(min_row=r1, max_row=r2, min_col=c1, max_col=c2):
                for c in row:
                    tot += float(val(s2, c.coordinate) or 0)
            return repr(tot)
        expr = re.sub(r'SUM\((?:(\w+)!)?([A-Z]+\d+:[A-Z]+\d+)\)', rng, expr)
        expr = re.sub(r'(?:(\w+)!)?\b([A-Z]{1,2}\d+)\b', lambda m: repr(float(val(m.group(1) or sh, m.group(2)) or 0)), expr)
        if not re.fullmatch(r'[\d.eE+\-*/() ]+', expr):
            raise ValueError(f'unexpected formula {expr}')
        return eval(expr)                                     # digits and operators only (checked above)
    return val(sheet, ref)


# ── render + reconcile ──────────────────────────────────────────────────────
def render(w):
    b = bundle(w)
    out = os.path.join(w, 'out')
    os.makedirs(out, exist_ok=True)
    tag = f'{b["ctx"]["customer"]}_{b["ctx"]["rfp_id"]}'
    files = {}
    for aud in ('internal', 'customer'):
        hp = os.path.join(out, f'proposal_{aud}.html')
        open(hp, 'w').write(html_page(b, aud))
        files[f'html_{aud}'] = hp
        pp = os.path.join(out, f'{tag}_proposal_{aud}.pptx')
        n = deck(b, aud, pp)
        files[f'pptx_{aud}'] = pp
        files[f'pptx_{aud}_slides'] = n
    xp = os.path.join(out, 'estimates.xlsx')
    workbook(b, xp)
    files['xlsx'] = xp
    cp = os.path.join(out, 'compliance.csv')
    with open(cp, 'w', newline='') as fh:
        wr = csv.writer(fh)
        wr.writerow(['id', 'section', 'page', 'level', 'discipline', 'requirement', 'status', 'response'])
        for r in b['req']:
            c = b['comp'].get(r['id'], {})
            wr.writerow([r['id'], r['section'], r.get('page', ''), r['level'], r['discipline'], r['quote'],
                         c.get('status', ''), c.get('response', '')])
    files['csv'] = cp
    rfp.jsave(os.path.join(out, 'render_manifest.json'), {'headline': headline(b), 'price': b['est']['finance']['price'],
                                                          'files': files, 'rendered': rfp.now()})
    return files


def reconcile(w):
    """problems between estimates.json and the rendered outputs ([] = consistent)"""
    from pptx import Presentation
    probs = []
    m = rfp.jload(os.path.join(w, 'out', 'render_manifest.json'))
    est = rfp.jload(os.path.join(w, 'estimates.json'))
    b = bundle(w)
    hd = headline(b)
    if hd != m['headline']:
        probs.append('outputs predate the current estimate — re-render')
    for aud in ('internal', 'customer'):
        t = open(m['files'][f'html_{aud}']).read()
        for k, v in hd.items():
            got = re.search(rf'data-k="{k}">([^<]*)<', t)
            if not got or H.unescape(got.group(1)) != v:
                probs.append(f'html {aud}: {k} shows {got.group(1) if got else "nothing"}, estimate {v}')
        if aud == 'customer':
            txt = re.sub(r'<[^>]+>', ' ', t)
            ph = PLACEHOLDER_RE.findall(txt)
            if ph:
                probs.append(f'html customer: placeholder text {sorted(set(ph))}')
            if 'data-k="cost"' in t or 'Basis of estimate' in t or '(assumed default)' in t:
                probs.append('html customer: contains internal cost build-up / sources')
        prs = Presentation(m['files'][f'pptx_{aud}'])
        names = {sh.name: sh for sl in prs.slides for sh in sl.shapes}
        for k, v in hd.items():
            sh = names.get(f'kpi:{k}')
            if not sh or sh.text_frame.text.strip() != v:
                probs.append(f'pptx {aud}: kpi {k} = {sh.text_frame.text.strip() if sh else "missing"}, estimate {v}')
        alltxt = ' '.join(sh.text_frame.text for sl in prs.slides for sh in sl.shapes if sh.has_text_frame)
        if aud == 'customer':
            if PLACEHOLDER_RE.search(alltxt):
                probs.append('pptx customer: placeholder text')
            if 'tbl:costs' in names:
                probs.append('pptx customer: contains the cost build-up')
        for sl in prs.slides:
            for sh in sl.shapes:
                if sh.left is not None and (sh.left + sh.width > prs.slide_width + 10 or sh.top + sh.height > prs.slide_height + 10):
                    probs.append(f'pptx {aud}: shape {sh.name} outside the slide')
                    break
    price = xlsx_eval(m['files']['xlsx'], 'Summary', 'B8')
    if abs(price - est['finance']['price']) > 0.5:
        probs.append(f'xlsx price {price:,.2f} != estimate {est["finance"]["price"]:,.2f}')
    for k, ref in (('labour', 'B2'), ('licences', 'B3'), ('compute', 'B4'), ('ip', 'B5')):
        v = xlsx_eval(m['files']['xlsx'], 'Summary', ref)
        if abs(v - est['finance'][k]) > 0.5:
            probs.append(f'xlsx {k} {v:,.2f} != estimate {est["finance"][k]:,.2f}')
    with open(m['files']['csv']) as fh:
        n = sum(1 for _ in csv.reader(fh)) - 1
    if n != len(b['req']):
        probs.append(f'compliance.csv has {n} rows, requirements {len(b["req"])}')
    return probs


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--work', required=True)
    a = ap.parse_args()
    w = os.path.abspath(a.work)
    files = render(w)
    for k, v in files.items():
        print(f'  {k:22s} {v}')
    probs = reconcile(w)
    print('reconcile: ' + ('PASS' if not probs else 'FAIL\n  - ' + '\n  - '.join(probs)))
    return 0 if not probs else 1


if __name__ == '__main__':
    sys.exit(main())
