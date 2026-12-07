"""SmartGrid IP-pool pages — browse the CBflow open-source IP pool (CBflow_clone/ip_pool).

    /ippool                         catalog: every function, filterable (text, category,
                                    silicon tier, status, licence), plus the families
    /ippool/<family>[/<version>]    one family version: licence, upstream pin, silicon
                                    evidence, dependencies, functions with their
                                    qualification (lint / sky130 synth / smoke test),
                                    how to use it in a block spec, files

Read-only: the data is ip_pool/catalog.json (ip_pool.py catalog --rebuild) and each
version's ip.yaml. The pool is framework-wide, so every project's SmartGrid shows it.
"""
import glob
import html
import json
import os
import re

import yaml

POOL = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))), 'ip_pool')

_NAME = re.compile(r'^[A-Za-z0-9_.\-]+$')
TIERS = ['proven', 'gray', 'fpga', 'none']
TIER_TIP = {
    'proven': 'cited working silicon with this IP',
    'gray': 'taped out without a published per-block result, or a close variant proven',
    'fpga': 'widely used / FPGA-proven, no ASIC evidence',
    'none': 'no silicon or FPGA evidence',
}


def _e(x):
    return html.escape('' if x is None else str(x), quote=True)


def catalog():
    p = os.path.join(POOL, 'catalog.json')
    if not os.path.exists(p):
        return None
    with open(p) as fh:
        return json.load(fh)


def _family_dirs(family):
    """{version: dir} of a family, from the pool tree (<category>/<family>/<version>/ip.yaml)."""
    out = {}
    if not _NAME.match(family or ''):
        return out
    for cat in sorted(os.listdir(POOL)):
        d = os.path.join(POOL, cat, family)
        if cat in ('recipes', 'schema') or not os.path.isdir(d):
            continue
        for v in os.listdir(d):
            if os.path.exists(os.path.join(d, v, 'ip.yaml')):
                out[v] = os.path.join(d, v)
    return out


def _vkey(v):
    return [int(x) if x.isdigit() else x for x in re.split(r'[.\-]', v.lstrip('v'))]


def _fmt(x, digits=0):
    if x in (None, ''):
        return '—'
    try:
        return f'{float(x):,.{digits}f}'
    except (TypeError, ValueError):
        return str(x)


def _tier(t):
    t = t or 'none'
    return f'<span class="ipt ipt-{_e(t)}" title="{_e(TIER_TIP.get(t, ""))}">{_e(t)}</span>'


def _status(s):
    return f'<span class="ips ips-{_e(s)}">{_e(s)}</span>'


_CSS = """<style>
  .ipp-wrap { max-width: 1400px; margin: 0 auto; padding: 0 20px 40px; }
  .ipp-stats { display:flex; flex-wrap:wrap; gap:10px; margin:14px 0; }
  .ipp-stat { background:var(--card, #fff); border:1px solid var(--line, #e5e7eb); border-radius:8px;
              padding:8px 14px; min-width:110px; }
  .ipp-stat b { display:block; font-size:20px; }
  .ipp-stat span { font-size:12px; color:#6b7280; }
  .ipp-filters { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin:10px 0 12px;
                 position:sticky; top:0; background:inherit; padding:6px 0; z-index:2; }
  .ipp-filters input, .ipp-filters select { padding:6px 8px; border:1px solid #d1d5db; border-radius:6px;
                 font:inherit; background:#fff; }
  .ipp-filters input[type=search] { min-width:280px; }
  .ipp-count { color:#6b7280; font-size:13px; margin-left:auto; }
  table.ipp { border-collapse:collapse; width:100%; font-size:13px; background:#fff; }
  table.ipp th, table.ipp td { border-bottom:1px solid #eef0f3; padding:6px 8px; text-align:left;
                 vertical-align:top; }
  table.ipp th { background:#f8fafc; position:sticky; top:44px; cursor:pointer; white-space:nowrap; }
  table.ipp td.num { text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }
  table.ipp tr:hover td { background:#f8fafc; }
  .ipp-sum { color:#374151; max-width:520px; }
  .ipp-kw { color:#9ca3af; font-size:11px; }
  .ipt, .ips { display:inline-block; padding:1px 7px; border-radius:10px; font-size:11px; font-weight:600; }
  .ipt-proven { background:#dcfce7; color:#166534; } .ipt-gray { background:#e5e7eb; color:#374151; }
  .ipt-fpga { background:#dbeafe; color:#1e40af; } .ipt-none { background:#f3f4f6; color:#9ca3af; }
  .ips-qualified { background:#dcfce7; color:#166534; } .ips-candidate { background:#fef3c7; color:#92400e; }
  .ips-rejected { background:#fee2e2; color:#991b1b; } .ips-deprecated { background:#f3f4f6; color:#6b7280; }
  .ipp-sec { background:#fff; border:1px solid #e5e7eb; border-radius:8px; padding:12px 16px; margin:12px 0; }
  .ipp-sec h2 { font-size:15px; margin:0 0 8px; }
  .ipp-kv { display:grid; grid-template-columns: 160px 1fr; gap:4px 12px; font-size:13px; }
  .ipp-kv div:nth-child(odd) { color:#6b7280; }
  .ipp-note { background:#fffbeb; border:1px solid #fde68a; border-radius:6px; padding:8px 10px;
              font-size:13px; white-space:pre-wrap; }
  .ipp pre, .ipp-sec pre { background:#f8fafc; padding:8px 10px; border-radius:6px; overflow-x:auto;
              font-size:12px; margin:4px 0; }
  .ipp-kcards { display:grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap:14px; margin:14px 0 6px; }
  .ipp-kcard { display:block; text-decoration:none; color:inherit; background:#fff; border:1px solid #e5e7eb;
               border-left:5px solid var(--k); border-radius:10px; padding:14px 18px; }
  .ipp-kcard:hover { box-shadow:0 2px 10px rgba(0,0,0,.08); }
  .ipp-kcard.on { outline:2px solid var(--k); }
  .ipp-k-soft { --k:#2563eb; } .ipp-k-hard { --k:#7c3aed; }
  .ipp-khead { font-size:17px; font-weight:700; color:var(--k); }
  .ipp-ksub { font-size:12px; color:#6b7280; margin-top:2px; }
  .ipp-kmetric { font-size:28px; font-weight:700; margin-top:8px; }
  .ipp-kmetric span { font-size:13px; font-weight:400; color:#6b7280; }
  .ipp-kbar { height:6px; background:#eef0f3; border-radius:3px; margin:8px 0 4px; overflow:hidden; }
  .ipp-kbar span { display:block; height:100%; background:var(--k); }
  .ipp-ktiers { margin-top:6px; font-size:12px; }
  @media (prefers-color-scheme: dark) { .ipp-kcard { background:#111827; border-color:#374151; } }
  .ipk { display:inline-block; padding:0 6px; border-radius:8px; font-size:10px; font-weight:700;
         background:#ede9fe; color:#5b21b6; margin-left:4px; }
  .ipp-res-skipped { color:#6b7280; }
  .ipp-res-pass { color:#166534; font-weight:600; } .ipp-res-fail { color:#991b1b; font-weight:600; }
  details.ipp-files summary { cursor:pointer; color:#2563eb; }
  .ipp-vers a { margin-right:10px; }
  .ipp-vers b { margin-right:10px; }
  @media (prefers-color-scheme: dark) {
    table.ipp, .ipp-sec, .ipp-stat, .ipp-filters input, .ipp-filters select { background:#111827; color:#e5e7eb;
                 border-color:#374151; }
    table.ipp th { background:#1f2937; } table.ipp tr:hover td { background:#1f2937; }
    table.ipp th, table.ipp td { border-color:#1f2937; } .ipp-sum { color:#d1d5db; }
    .ipp pre, .ipp-sec pre { background:#1f2937; } .ipp-note { background:#422006; border-color:#854d0e; }
  }
</style>"""

_JS = """<script>
(function () {
  const q = document.getElementById('ipp-q'), rows = [...document.querySelectorAll('#ipp-fn tbody tr')];
  const sel = ['cat', 'class', 'tier', 'status', 'lic'].map(k => [k, document.getElementById('ipp-' + k)])
                                                .filter(([, s]) => s);
  const cnt = document.getElementById('ipp-count');
  const params = new URLSearchParams(location.search);
  if (params.get('q')) q.value = params.get('q');
  sel.forEach(([k, s]) => { if (params.get(k)) s.value = params.get(k); });
  function apply() {
    const terms = q.value.toLowerCase().split(/\\s+/).filter(Boolean);
    let n = 0;
    rows.forEach(r => {
      const hay = r.dataset.text;
      let ok = terms.every(t => hay.includes(t));
      sel.forEach(([k, s]) => { if (s.value && !(r.dataset[k] || '').split('|').includes(s.value)) ok = false; });
      r.style.display = ok ? '' : 'none'; if (ok) n++;
    });
    cnt.textContent = n + ' of ' + rows.length + ' functions';
    const p = new URLSearchParams();
    if (q.value) p.set('q', q.value);
    sel.forEach(([k, s]) => { if (s.value) p.set(k, s.value); });
    history.replaceState(null, '', location.pathname + (p.toString() ? '?' + p : ''));
  }
  q.addEventListener('input', apply); sel.forEach(([, s]) => s.addEventListener('change', apply));
  document.querySelectorAll('#ipp-fn th').forEach((th, i) => th.addEventListener('click', () => {
    const tb = th.closest('table').tBodies[0], num = th.dataset.num !== undefined;
    const dir = th.dataset.dir = th.dataset.dir === 'asc' ? 'desc' : 'asc';
    [...tb.rows].sort((a, b) => {
      let x = a.cells[i].dataset.v ?? a.cells[i].textContent, y = b.cells[i].dataset.v ?? b.cells[i].textContent;
      if (num) { x = parseFloat(x) || -1; y = parseFloat(y) || -1; return dir === 'asc' ? x - y : y - x; }
      return dir === 'asc' ? x.localeCompare(y) : y.localeCompare(x);
    }).forEach(r => tb.appendChild(r));
  }));
  apply();
})();
</script>"""


def _page(title, chrome, style, body):
    return ''.join(['<!DOCTYPE html><html><head><meta charset="utf-8">',
                    '<meta name="viewport" content="width=device-width, initial-scale=1">',
                    f'<title>{_e(title)} — CBflow-SmartGrid</title>', style, _CSS,
                    '</head><body>', chrome, '<div class="ipp-wrap">', body, '</div></body></html>'])


KINDS = [('soft', 'Digital IP', 'RTL: bus, peripherals, processors, crypto, memory controllers'),
         ('hard', 'Analog IP', 'sky130 macros: clocks, converters, power / reference, bias')]


def tile_stats(kind=None):
    """families / functions / qualified / candidate / per-tier families, optionally of one kind
    (soft = digital RTL, hard = analog macros)"""
    c = catalog()
    if not c:
        return None
    fns = [f for f in c.get('functions') or [] if kind is None or (f.get('kind') or 'soft') == kind]
    fams = {}
    for f in fns:
        fams[f['family']] = f
    return {'families': len(fams), 'functions': len(fns),
            'qualified': sum(1 for f in fns if f.get('status') == 'qualified'),
            'candidate': sum(1 for f in fns if f.get('status') == 'candidate'),
            'tiers': {t: sum(1 for f in fams.values() if (f.get('tier') or 'none') == t) for t in TIERS},
            'proven': sum(1 for f in fams.values() if f.get('tier') == 'proven'),
            'generated': c.get('generated') or ''}


def kind_cards():
    """one card per kind (digital / analog), linking to the filtered catalog"""
    out = []
    for k, title, sub in KINDS:
        st = tile_stats(k) or {'families': 0, 'functions': 0, 'qualified': 0, 'candidate': 0,
                                'tiers': {t: 0 for t in TIERS}}
        pct = round(100.0 * st['qualified'] / st['functions']) if st['functions'] else 0
        tiers = ' '.join(f'{_tier(t)} {st["tiers"][t]}' for t in TIERS if st['tiers'][t])
        out.append(
            f'<a class="ipp-kcard ipp-k-{k}" href="/ippool/{"analog" if k == "hard" else "digital"}">'
            f'<div class="ipp-khead">{_e(title)}</div><div class="ipp-ksub">{_e(sub)}</div>'
            f'<div class="ipp-kmetric">{st["families"]}<span> families · {st["functions"]} '
            f'{"cells" if k == "hard" else "functions"}</span></div>'
            f'<div class="ipp-kbar"><span style="width:{pct}%"></span></div>'
            f'<div class="ipp-ksub">{st["qualified"]} qualified · {st["candidate"]} candidate</div>'
            f'<div class="ipp-ktiers">{tiers or "—"}</div></a>')
    return '<div class="ipp-kcards">' + ''.join(out) + '</div>'


def _opts(vals, label):
    return f'<option value="">{_e(label)}</option>' + ''.join(f'<option>{_e(v)}</option>' for v in vals)


_NO_CATALOG = ('<h1 class="detail-h1">IP pool</h1><div class="ipp-note">No catalog: run '
               '<code>python3 RTL/utils/oss/ip_pool.py catalog --rebuild</code>.</div>')
_TIER_NOTE = ('Silicon tier: proven (cited working silicon) · gray (taped out, no published result) · '
              'fpga · none.')


def render_landing(chrome, style):
    """/ippool — one card per kind, each opening its own page"""
    c = catalog()
    if c is None:
        return _page('IP pool', chrome, style, _NO_CATALOG)
    body = ''.join([
        '<section class="detail-top"><h1 class="detail-h1">IP pool</h1>',
        '<div class="detail-sub">CBflow open-source IP pool: permissive licences only, every version pinned to an '
        f'upstream commit and qualified in the CBflow tool container. {_TIER_NOTE} Catalog generated '
        f'{_e(c.get("generated"))}.</div></section>', kind_cards()])
    return _page('IP pool', chrome, style, body)


def render_digital(chrome, style):
    """/ippool/digital — soft (RTL) IP: every function, filterable"""
    c = catalog()
    if c is None:
        return _page('Digital IP', chrome, style, _NO_CATALOG)
    fns = [f for f in c.get('functions') or [] if (f.get('kind') or 'soft') == 'soft']
    fams = {}
    for f in fns:
        fams.setdefault((f['family'], f['version']), []).append(f)
    by_tier = {t: len({k for k, v in fams.items() if (v[0].get('tier') or 'none') == t}) for t in TIERS}
    cats = sorted({f['category'] for f in fns})
    lics = sorted({p.strip() for f in fns for p in re.split(r'\s+AND\s+', f.get('license') or '') if p.strip()})
    statuses = sorted({f.get('status') or '' for f in fns})
    stats = ''.join(f'<div class="ipp-stat"><b>{v}</b><span>{_e(k)}</span></div>' for k, v in [
        ('families', len(fams)), ('functions', len(fns)),
        ('qualified functions', sum(1 for f in fns if f.get('status') == 'qualified'))]
        + [(f'{t} families', by_tier[t]) for t in TIERS])
    rows = []
    for f in sorted(fns, key=lambda f: (f['category'], f['family'], f['name'])):
        prot = ', '.join(f.get('protocols') or [])
        kw = ' '.join(f.get('keywords') or [])
        text = ' '.join([f['name'], f['family'], f.get('top') or '', f.get('summary') or '', kw, prot,
                         f['category'], f.get('license') or '']).lower()
        lic_parts = '|'.join(p.strip() for p in re.split(r'\s+AND\s+', f.get('license') or ''))
        href = f'/ippool/{_e(f["family"])}/{_e(f["version"])}'
        rows.append(
            f'<tr data-text="{_e(text)}" data-cat="{_e(f["category"])}" data-tier="{_e(f.get("tier") or "none")}" '
            f'data-status="{_e(f.get("status"))}" data-lic="{_e(lic_parts)}">'
            f'<td><a href="{href}#fn-{_e(f["name"])}"><b>{_e(f["name"])}</b></a></td>'
            f'<td><a href="{href}">{_e(f["family"])}</a><br><span class="ipp-kw">{_e(f["version"])}</span></td>'
            f'<td>{_e(f["category"])}</td><td data-v="{TIERS.index(f.get("tier") or "none")}">{_tier(f.get("tier"))}</td>'
            f'<td>{_status(f.get("status"))}</td><td>{_e(f.get("license"))}</td>'
            f'<td class="num" data-v="{_e(f.get("area_um2") or "")}">{_fmt(f.get("area_um2"))}</td>'
            f'<td class="num" data-v="{_e(f.get("fmax_mhz") or "")}">{_fmt(f.get("fmax_mhz"), 1)}</td>'
            f'<td>{_e(prot)}</td>'
            f'<td class="ipp-sum">{_e(f.get("summary"))}<br><span class="ipp-kw">{_e(kw)}</span></td></tr>')
    body = ''.join([
        '<section class="detail-top"><h1 class="detail-h1">Digital IP</h1>',
        '<div class="detail-sub">Soft (RTL) IP. <b>qualified</b> = lint clean (slang + Verilator) + sky130 synthesis '
        '(area / Fmax at the ss 1.60 V 100 °C corner, 10 ns clock) + a passing smoke test. '
        f'{_TIER_NOTE} Use one in a block spec with <code>ips:</code> (openip skill).</div></section>',
        f'<div class="ipp-stats">{stats}</div>',
        '<div class="ipp-filters">',
        '<input id="ipp-q" type="search" placeholder="Search: fifo, apb uart, axi crossbar, riscv, aes …" autofocus>',
        f'<select id="ipp-cat">{_opts(cats, "all categories")}</select>',
        f'<select id="ipp-tier">{_opts(TIERS, "all tiers")}</select>',
        f'<select id="ipp-status">{_opts(statuses, "all statuses")}</select>',
        f'<select id="ipp-lic">{_opts(lics, "all licences")}</select>',
        '<span class="ipp-count" id="ipp-count"></span></div>',
        '<table class="ipp" id="ipp-fn"><thead><tr><th>Function</th><th>Family / version</th><th>Category</th>',
        '<th>Tier</th><th>Status</th><th>Licence</th><th data-num>Area µm²</th><th data-num>Fmax MHz</th>',
        '<th>Protocols</th><th>Summary</th></tr></thead><tbody>', ''.join(rows), '</tbody></table>', _JS])
    return _page('Digital IP', chrome, style, body)


ANALOG_CLASSES = [
    ('Clocking', ('oscillator', 'osc', 'pll', 'dll', 'clock', 'xtal', 'crystal')),
    ('Data converters', ('adc', 'dac', 'comparator', 'sample', 'samplehold', 'sar', 'opamp', 'amplifier')),
    ('Power / reference', ('por', 'reset', 'brownout', 'ldo', 'regulator', 'bandgap', 'vref', 'reference',
                           'overvoltage', 'temperature', 'tempsensor', 'temp_sensor', 'supply')),
    ('Bias / switches', ('bias', 'biasgen', 'switch', 'amux', 'mux', 'current')),
]


def analog_class(p):
    words = [w.lower() for w in (p.get('keywords') or [])] + re.split(r'[\W_]+', (p.get('name') or '').lower())
    for cls, keys in ANALOG_CLASSES:
        if any(w in keys for w in words):
            return cls
    return 'Other'


def analog_rows():
    """[(ip, provide, qual)] of every hard IP version on disk"""
    out = []
    ad = os.path.join(POOL, 'analog')
    for y in sorted(glob.glob(os.path.join(ad, '*', '*', 'ip.yaml'))):
        with open(y) as fh:
            ip = yaml.safe_load(fh) or {}
        ip['_dir'] = os.path.dirname(y)
        q = (ip.get('qualification') or {}).get('functions') or {}
        for p in ip.get('provides') or []:
            out.append((ip, p, q.get(p['name']) or {}))
    return out


def render_analog(chrome, style):
    """/ippool/analog — hard (analog / mixed-signal) macros with their physical sign-off"""
    rows_in = analog_rows()

    def res(x, extra=''):
        v = (x or {}).get('result') or '—'
        return f'<span class="ipp-res-{_e(v)}">{_e(v)}</span>{extra}'
    fams = {(ip['family'], ip['version']) for ip, _, _ in rows_in}
    by_tier = {t: len({(ip['family'], ip['version']) for ip, _, _ in rows_in
                       if (ip.get('silicon') or {}).get('tier', 'none') == t}) for t in TIERS}
    stats = ''.join(f'<div class="ipp-stat"><b>{v}</b><span>{_e(k)}</span></div>' for k, v in [
        ('families', len(fams)), ('cells', len(rows_in)),
        ('qualified cells', sum(1 for ip, _, _ in rows_in if ip.get('status') == 'qualified'))]
        + [(f'{t} families', by_tier[t]) for t in TIERS])
    classes = [c for c, _ in ANALOG_CLASSES] + ['Other']
    statuses = sorted({ip.get('status') or '' for ip, _, _ in rows_in})
    rows = []
    for ip, p, r in sorted(rows_in, key=lambda x: ([c for c, _ in ANALOG_CLASSES] + ['Other']).index(analog_class(x[1]))):
        cls = analog_class(p)
        tier = (ip.get('silicon') or {}).get('tier', 'none')
        drc, lvs, mdl, mac = (r.get(k) or {} for k in ('drc', 'lvs', 'model', 'macro'))
        mg = drc.get('magic') or {}
        sup = ', '.join(f'{x.get("pin")} {x.get("volts")} V' for x in p.get('supplies') or [] if x.get('volts'))
        specs = ', '.join(f'{k.replace("_", " ")} {v}' for k, v in (p.get('specs') or {}).items()
                          if k not in ('width_um', 'height_um'))
        views = ' '.join(sorted((ip.get('views') or {}).keys()))
        size = f'{mac.get("width_um")} × {mac.get("height_um")}' if mac else '—'
        text = ' '.join([p['name'], ip['family'], p.get('top') or '', p.get('summary') or '', specs,
                         ' '.join(p.get('keywords') or []), cls, views]).lower()
        href = f'/ippool/{_e(ip["family"])}/{_e(ip["version"])}'
        drc_x = (f'<br><span class="ipp-kw">KLayout {_e(drc.get("open", "—"))} · Magic {_e(mg.get("open", "—"))}</span>'
                 if drc.get('result') not in (None, 'skipped') else '')
        rows.append(
            f'<tr data-text="{_e(text)}" data-class="{_e(cls)}" data-tier="{_e(tier)}" data-status="{_e(ip.get("status"))}">'
            f'<td><a href="{href}#fn-{_e(p["name"])}"><b>{_e(p["name"])}</b></a><br><span class="ipp-kw">{_e(p.get("top"))}</span></td>'
            f'<td><a href="{href}">{_e(ip["family"])}</a><br><span class="ipp-kw">{_e(ip["version"])}</span></td>'
            f'<td>{_e(cls)}</td><td data-v="{TIERS.index(tier)}">{_tier(tier)}</td><td>{_status(ip.get("status"))}</td>'
            f'<td class="num" data-v="{_e(mac.get("area_um2") or "")}">{_e(size)}</td><td>{_e(sup) or "—"}</td>'
            f'<td>{res(drc, drc_x)}</td><td>{res(lvs)}</td><td>{res(mdl)}</td>'
            f'<td class="ipp-kw">{_e(views)}</td><td>{_e((ip.get("license") or {}).get("spdx"))}</td>'
            f'<td class="ipp-sum">{_e(p.get("summary"))}<br><span class="ipp-kw">{_e(specs)}</span></td></tr>')
    body = ''.join([
        '<section class="detail-top"><h1 class="detail-h1">Analog IP</h1>',
        '<div class="detail-sub">Hard (analog / mixed-signal) macros for sky130A. <b>qualified</b> = views complete '
        '(GDS, SPICE, Verilog model) + DRC clean in KLayout <i>and</i> Magic + LVS match (Netgen) + the behavioural '
        f'model compiles. {_TIER_NOTE} Use one as a macro: add its <code>views/</code> to a library tag '
        '(<code>library-manager add --category analog</code>).</div></section>',
        f'<div class="ipp-stats">{stats}</div>',
        '<div class="ipp-filters">',
        '<input id="ipp-q" type="search" placeholder="Search: oscillator, adc, por, ldo, bandgap …" autofocus>',
        f'<select id="ipp-class">{_opts(classes, "all classes")}</select>',
        f'<select id="ipp-tier">{_opts(TIERS, "all tiers")}</select>',
        f'<select id="ipp-status">{_opts(statuses, "all statuses")}</select>',
        '<span class="ipp-count" id="ipp-count"></span></div>',
        '<table class="ipp" id="ipp-fn"><thead><tr><th>Cell</th><th>Family / version</th><th>Class</th><th>Tier</th>',
        '<th>Status</th><th data-num>Size µm</th><th>Supplies</th><th>DRC</th><th>LVS</th><th>Model</th>',
        '<th>Views</th><th>Licence</th><th>Summary / specs</th></tr></thead><tbody>',
        ''.join(rows) if rows else '<tr><td colspan="13">No analog IP imported yet.</td></tr>',
        '</tbody></table>', _JS])
    return _page('Analog IP', chrome, style, body)


def _hard_sections(ip, q):
    """hard (analog) IP: cells with supplies / specs, the views, DRC / LVS / model results"""
    def res(x):
        v = (x or {}).get('result') or '—'
        return f'<span class="ipp-res-{_e(v)}">{_e(v)}</span>'
    rows = []
    for p in ip.get('provides') or []:
        r = q.get(p['name']) or {}
        drc, lvs, mdl, vw, mac = (r.get(k) or {} for k in ('drc', 'lvs', 'model', 'views', 'macro'))
        mg = drc.get('magic') or {}
        sup = ', '.join(f'{x.get("pin")} {x.get("volts")} V' for x in p.get('supplies') or [])
        specs = ', '.join(f'{k} {v}' for k, v in (p.get('specs') or {}).items())
        drc_rules = '; '.join(f'{k} ×{n}' for k, n in list((drc.get('rules') or {}).items())[:4])
        mg_rules = '; '.join(f'{k} ×{n}' for k, n in list((mg.get('rules') or {}).items())[:4])
        size = f'{mac.get("width_um")} × {mac.get("height_um")}' if mac else '—'
        rows.append(
            f'<tr id="fn-{_e(p["name"])}"><td><b>{_e(p["name"])}</b><br><span class="ipp-kw">cell {_e(p.get("top"))}</span></td>'
            f'<td class="ipp-sum">{_e(p.get("summary"))}<br><span class="ipp-kw">{_e(specs)}</span></td>'
            f'<td>{_e(sup) or "—"}</td>'
            f'<td>{res(vw)}<br><span class="ipp-kw">{_e("missing " + ", ".join(vw.get("missing") or []) if vw.get("missing") else "")}'
            f'{_e(" · no " + ", ".join(vw.get("optional_missing") or []) if vw.get("optional_missing") else "")}</span></td>'
            f'<td>{res(drc)}<br><span class="ipp-kw">KLayout {_e(drc.get("open", "—"))} open'
            f'{(" (" + _e(drc_rules) + ")") if drc_rules else ""} · Magic {_e(mg.get("open", "—"))} open'
            f'{(" (" + _e(mg_rules) + ")") if mg_rules else ""}</span></td>'
            f'<td>{res(lvs)}<br><span class="ipp-kw">{_e(lvs.get("final"))}</span></td>'
            f'<td>{res(mdl)}<br><span class="ipp-kw">{_e(mdl.get("tool"))}</span></td>'
            f'<td class="num">{size}'
            f'{"<br><span class=ipp-kw>LEF generated</span>" if r.get("abstract") else ""}</td></tr>')
    views =''.join(f'<tr><td>{_e(k)}</td><td><code>{_e(" ".join(os.path.basename(f) for f in v))}</code></td></tr>'
                    for k, v in sorted((ip.get('views') or {}).items()))
    cb = [f for v in (ip.get('views_upstream') or {}).values() for f in v if str(f).startswith('cbflow:')]
    return ('<div class="ipp-sec"><h2>Cells and qualification</h2>'
            f'<p class="ipp-kw">Hard IP for {_e(ip.get("tech"))}. DRC: KLayout sky130A_mr.drc and Magic drc(full); '
            'LVS: Magic extraction vs the SPICE netlist (Netgen); model: the Verilog behavioural model compiles.</p>'
            '<table class="ipp"><tr><th>Cell</th><th>Summary / specs</th><th>Supplies</th><th>Views</th><th>DRC</th>'
            '<th>LVS</th><th>Model</th><th>Size µm</th></tr>' + ''.join(rows) + '</table></div>'
            '<div class="ipp-sec"><h2>Views</h2><table class="ipp"><tr><th>Kind</th><th>Files</th></tr>' + views + '</table>'
            + (f'<p class="ipp-kw">CBflow-authored: {_e(", ".join(c[len("cbflow:"):] for c in cb))}</p>' if cb else '')
            + '<p>Use it as a macro: add the version\'s <code>views/</code> to a library tag '
            '(<code>library-manager add --category analog --path ip_pool/' + _e(os.path.relpath(ip['_dir'], POOL)) + '/views</code>), '
            'instantiate the cell in RTL, simulate with the behavioural model.</p></div>')


def render_family(chrome, style, family, version=None):
    """-> html, or None when the family / version does not exist."""
    vers = _family_dirs(family)
    if not vers:
        return None
    if version is None:
        version = sorted(vers, key=_vkey)[-1]
    if version not in vers:
        return None
    d = vers[version]
    with open(os.path.join(d, 'ip.yaml')) as fh:
        ip = yaml.safe_load(fh) or {}
    ip['_dir'] = d
    q = (ip.get('qualification') or {}).get('functions') or {}
    up = ip.get('upstream') or {}
    lic = ip.get('license') or {}
    sil = ip.get('silicon') or {}

    vlinks = ' '.join(f'<b>{_e(v)}</b>' if v == version else f'<a href="/ippool/{_e(family)}/{_e(v)}">{_e(v)}</a>'
                      for v in sorted(vers, key=_vkey))
    url = up.get('url') or ''
    url_html = f'<a href="{_e(url)}" target="_blank" rel="noopener">{_e(url)}</a>' if url.startswith('http') else _e(url)
    kv = [('Status', _status(ip.get('status'))), ('Silicon tier', _tier(sil.get('tier'))),
          ('Category', _e(ip.get('category'))), ('Vendor', _e(ip.get('vendor'))),
          ('Licence', _e(lic.get('spdx'))), ('Licence files', _e(', '.join(lic.get('files') or []) or '—')),
          ('Upstream', url_html), ('Ref / commit', f'{_e(up.get("ref"))} · <code>{_e(up.get("commit"))}</code>'),
          ('Fetched', _e(up.get('fetched'))), ('Qualified', _e((ip.get('qualification') or {}).get('date') or '—')),
          ('Language', _e(ip.get('language'))), ('Versions', vlinks)]
    if ip.get('generated'):
        kv.append(('Generated', _e(json.dumps(ip['generated']))))
    head = ''.join(f'<div>{k}</div><div>{v}</div>' for k, v in kv)

    secs = [f'<div class="ipp-sec"><div class="ipp-kv">{head}</div>'
            f'<p>{_e(ip.get("summary"))}</p>'
            + (f'<p><b>Maturity.</b> {_e(ip.get("maturity"))}</p>' if ip.get('maturity') else '')
            + (f'<div class="ipp-note">{_e(ip.get("notes"))}</div>' if ip.get('notes') else '') + '</div>']

    if lic.get('per_file'):
        secs.append('<div class="ipp-sec"><h2>Per-file licences</h2><table class="ipp"><tr><th>File</th><th>Licence</th></tr>'
                    + ''.join(f'<tr><td><code>{_e(k)}</code></td><td>{_e(v)}</td></tr>'
                              for k, v in sorted(lic['per_file'].items())) + '</table></div>')

    ev = sil.get('evidence') or []
    secs.append('<div class="ipp-sec"><h2>Silicon evidence</h2>' + (
        '<table class="ipp"><tr><th>Chip</th><th>Process</th><th>Year</th><th>Note</th><th>Source</th></tr>'
        + ''.join(f'<tr><td>{_e(x.get("chip"))}</td><td>{_e(x.get("process"))}</td><td>{_e(x.get("year"))}</td>'
                  f'<td>{_e(x.get("note"))}</td><td>' + (f'<a href="{_e(x.get("url"))}" target="_blank" rel="noopener">link</a>'
                                                         if str(x.get('url') or '').startswith('http') else '') + '</td></tr>'
                  for x in ev) + '</table>' if ev else f'<p>{_e(TIER_TIP.get(sil.get("tier") or "none"))}.</p>') + '</div>')

    deps = ip.get('depends') or []
    if deps:
        secs.append('<div class="ipp-sec"><h2>Depends on</h2><table class="ipp"><tr><th>Family</th><th>Version range</th></tr>'
                    + ''.join(f'<tr><td><a href="/ippool/{_e(x.get("family"))}">{_e(x.get("family"))}</a></td>'
                              f'<td><code>{_e(x.get("version") or "any")}</code></td></tr>' for x in deps) + '</table></div>')
    # reverse dependencies: every other family version whose ip.yaml depends on this family
    rdeps = []
    for cat in sorted(os.listdir(POOL)):
        cd = os.path.join(POOL, cat)
        if cat in ('recipes', 'schema') or not os.path.isdir(cd):
            continue
        for fam in sorted(os.listdir(cd)):
            for v in sorted(os.listdir(os.path.join(cd, fam))) if os.path.isdir(os.path.join(cd, fam)) else []:
                y = os.path.join(cd, fam, v, 'ip.yaml')
                if fam != family and os.path.exists(y):
                    with open(y) as fh:
                        if re.search(rf'^\s*- family: {re.escape(family)}\s*$', fh.read(), re.M):
                            rdeps.append((fam, v))
    if rdeps:
        secs.append('<div class="ipp-sec"><h2>Used by</h2>' + ' · '.join(
            f'<a href="/ippool/{_e(f)}/{_e(v)}">{_e(f)} {_e(v)}</a>' for f, v in rdeps) + '</div>')

    if ip.get('kind') == 'hard':
        secs.append(_hard_sections(ip, q))
    fn_html = []
    for p in ([] if ip.get('kind') == 'hard' else ip.get('provides') or []):
        r = q.get(p['name']) or {}
        lint, syn, tst = r.get('lint') or {}, r.get('synth') or {}, r.get('test') or {}

        def res(x):
            v = (x or {}).get('result') or '—'
            return f'<span class="ipp-res-{_e(v)}">{_e(v)}</span>'
        prot = ', '.join(f'{x.get("protocol")}:{x.get("role")}' + (f' ({x.get("prefix")})' if x.get('prefix') else '')
                         for x in p.get('protocols') or [])
        params = (p.get('qual') or {}).get('params') or r.get('params') or {}
        fn_html.append(
            f'<tr id="fn-{_e(p["name"])}"><td><b>{_e(p["name"])}</b><br><span class="ipp-kw">top {_e(p.get("top"))}</span></td>'
            f'<td class="ipp-sum">{_e(p.get("summary"))}<br><span class="ipp-kw">{_e(" ".join(p.get("keywords") or []))}</span></td>'
            f'<td>{_e(prot) or "—"}</td><td><code>{_e(", ".join(f"{k}={v}" for k, v in params.items())) or "—"}</code></td>'
            f'<td>{res(lint)}<br><span class="ipp-kw">slang {_e(lint.get("slang_errors"))} err · verilator '
            f'{_e(lint.get("verilator_errors"))} err / {_e(lint.get("verilator_warnings"))} warn</span></td>'
            f'<td>{res(syn)}</td><td class="num">{_fmt(syn.get("area_um2"))}</td><td class="num">{_fmt(syn.get("fmax_mhz"), 1)}</td>'
            f'<td>{res(tst)}<br><span class="ipp-kw">{_e(tst.get("kind"))}</span></td></tr>')
    if fn_html:
        secs.append('<div class="ipp-sec"><h2>Functions and qualification</h2>'
                '<p class="ipp-kw">sky130 hd, ss 1.60 V 100 °C, 10 ns clock; Fmax from OpenSTA on the unplaced netlist.</p>'
                '<table class="ipp"><tr><th>Function</th><th>Summary</th><th>Protocols</th><th>Qual params</th>'
                '<th>Lint</th><th>Synth</th><th>Area µm²</th><th>Fmax MHz</th><th>Test</th></tr>'
                + ''.join(fn_html) + '</table></div>')

    first = (ip.get('provides') or [{}])[0]
    if first.get('name') and ip.get('kind') != 'hard':
        snippet = (f'ips:\n  - {{inst: u_{first["name"]}, ip: {first["name"]}, '
                   f'version: "{version.split("-")[0] if version.startswith("0.0.0") else ">=" + version.lstrip("v")}"'
                   + (f', params: {{{", ".join(f"{k}: {v}" for k, v in ((first.get("qual") or {}).get("params") or {}).items())}}}'
                      if (first.get('qual') or {}).get('params') else '') + '}')
        secs.append('<div class="ipp-sec"><h2>Use it in a block spec</h2>'
                    '<p>Add to <code>inputs/&lt;project&gt;/&lt;block&gt;/&lt;phase&gt;/spec/&lt;block&gt;.spec.yaml</code>; '
                    'RTL_SPEC resolves the dependency closure, RTL_LINT / SYNTH read the IP files, releases carry them '
                    'under <code>rtl/ip/&lt;family&gt;/&lt;version&gt;/</code> with the licences.</p>'
                    f'<pre>{_e(snippet)}</pre></div>')

    fl = ip.get('filelist') or {}
    mods = ip.get('modules') or []
    secs.append('<div class="ipp-sec"><h2>Files</h2>'
                f'<p>Pool path <code>ip_pool/{_e(os.path.relpath(d, POOL))}</code> · {len(fl.get("files") or [])} files in the '
                f'filelist · {len(mods)} modules · {len(ip.get("packages") or [])} packages'
                + (' · single compilation unit' if fl.get('single_unit') else '') + '</p>'
                + (f'<p>Include dirs <code>{_e(" ".join(fl.get("incdirs") or []))}</code></p>' if fl.get('incdirs') else '')
                + (f'<p>Defines <code>{_e(" ".join(f"{k}={v}" if v not in (None, "") else k for k, v in (fl.get("defines") or {}).items()))}</code></p>'
                   if fl.get('defines') else '')
                + '<details class="ipp-files"><summary>filelist</summary><pre>'
                + _e('\n'.join(fl.get('files') or [])) + '</pre></details>'
                + '<details class="ipp-files"><summary>modules</summary><pre>' + _e(' '.join(mods)) + '</pre></details></div>')

    body = ''.join([f'<section class="detail-top"><h1 class="detail-h1">{_e(family)} <span class="ipp-kw" '
                    f'style="font-size:16px">{_e(version)}</span></h1>'
                    f'<div class="detail-sub"><a href="/ippool/{"analog" if ip.get("kind") == "hard" else "digital"}">'
                    f'← {"Analog" if ip.get("kind") == "hard" else "Digital"} IP</a></div></section>', *secs])
    return _page(f'{family} {version} · IP pool', chrome, style, body)
