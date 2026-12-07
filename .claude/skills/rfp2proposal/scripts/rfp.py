#!/usr/bin/env python3
"""rfp2proposal helper — RFP + tech node -> traceable proposal.

    rfp.py intake    --customer C --rfp-id ID --node N --files F [F …]
    rfp.py extract   --work W [--list | --section S3]   RFP text per page / section
    rfp.py trace     --work W [--crosscheck FILE]       quotes verbatim, numbers, coverage
    rfp.py analysis  --work W                           RFP analysis for the user (md + html)
    rfp.py approve   --work W                           record the user's approval of the analysis
    rfp.py questions --work W                           what is still unknown (to ask the user)
    rfp.py answer    --work W --q Q3 (--value V | --customer TEXT | --no-requirement)
    rfp.py calibrate --work W                           measured compute from our run history
    rfp.py estimate  --work W                           deterministic estimates (needs approval, no open question)
    rfp.py verify    --work W                           provenance + consistency gates (exit 1 on FAIL)
    rfp.py kickoff-spec --work W                        input for the project-kickoff skill

Rule (owner): no guesswork. Every value carries a source — rfp (requirement
with a verbatim quote), user (recorded answer), config (owner-set key) or
history (measured, enough samples). Anything else is a question for the user.
Render: rfp_render.py. Work dir: <proposal(root)>/<customer>/<rfp_id>.
"""
import argparse
import datetime
import glob
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))
CONFIG_VER = 'v1.0.0'                      # the config tree version every skill reads
CONFIG_DIR = os.environ.get('RFP_CONFIG_DIR') or os.path.join(ROOT, 'global', 'config', 'proposal', CONFIG_VER)
DISCIPLINES = ['RTL', 'DV', 'DFT', 'PD']   # CBflow disciplines (flow(disciplines))
SOURCE_TYPES = {'rfp', 'user', 'config', 'history'}
sys.path.insert(0, os.path.join(ROOT, 'global', 'utils'))


def die(msg, code=1):
    print(f'rfp: {msg}', file=sys.stderr)
    sys.exit(code)


def now():
    return datetime.datetime.now().isoformat(timespec='seconds')


def sha(path):
    return hashlib.sha256(open(path, 'rb').read()).hexdigest()


def jload(p, default=None):
    if not os.path.isfile(p):
        if default is not None:
            return default
        die(f'{p} missing')
    return json.load(open(p))


def jsave(p, obj):
    with open(p, 'w') as fh:
        json.dump(obj, fh, indent=1, default=str)


def yload(p):
    import yaml
    return yaml.safe_load(open(p)) if os.path.isfile(p) else None


def ysave(p, obj):
    import yaml
    with open(p, 'w') as fh:
        yaml.safe_dump(obj, fh, sort_keys=False, allow_unicode=True, width=110)


def whoami():
    try:
        from core import access
        return access.whoami()
    except Exception:
        import pwd
        return pwd.getpwuid(os.getuid()).pw_name


# ── configs ─────────────────────────────────────────────────────────────────
def load_config():
    """proposal() array of rate_card.tcl + estimate_model.tcl -> {key: value}
    (Tcl lists stay strings; split with tcl_list())."""
    out = {}
    for f in ('rate_card.tcl', 'estimate_model.tcl'):
        p = os.path.join(CONFIG_DIR, f)
        if not os.path.isfile(p):
            die(f'config missing: {p}')
        script = (f'array set proposal {{}}\nsource {{{p}}}\n'
                  'foreach k [lsort [array names proposal]] { puts "$k\\x01[string map {\\n { }} $proposal($k)]" }\n')
        r = subprocess.run(['tclsh'], input=script, capture_output=True, text=True)
        if r.returncode:
            die(f'{p}: {r.stderr.strip()[-300:]}')
        for ln in r.stdout.splitlines():
            k, _, v = ln.partition('\x01')
            if v.strip() != '':
                out[k] = (v.strip(), f)
    return out


def tcl_list(s):
    """a Tcl list string -> [str] ({a b} braces group words)"""
    return [a or b for a, b in re.findall(r'\{([^}]*)\}|(\S+)', str(s or ''))]


def param(p, cfg, key):
    """a model / rate parameter as text: per-proposal answer (override) else config, else None"""
    ov = (p.get('overrides') or {}).get(key)
    if ov and ov.get('value') not in (None, ''):
        v = ov['value']
        return ' '.join(str(x) for x in v) if isinstance(v, list) else str(v)
    return cfg[key][0] if key in cfg else None


def ip_catalog():
    import yaml
    p = os.path.join(CONFIG_DIR, 'ip_catalog.yaml')
    d = yaml.safe_load(open(p)) if os.path.isfile(p) else None
    return (d or {}).get('ip') or []


def work(a):
    w = os.path.abspath(a.work)
    if not os.path.isfile(os.path.join(w, 'ctx.json')):
        die(f'{w}: not a proposal work dir (run intake)')
    return w


# ── intake ──────────────────────────────────────────────────────────────────
def cmd_intake(a):
    cfg = load_config()
    if 'root' not in cfg:
        die('proposal(root) is not set in rate_card.tcl — ask the owner for the confidential proposals area '
            '(config-manager), or pass --work-root for this proposal', 2) if not a.work_root else None
    root = a.work_root or cfg['root'][0]
    for x in (a.customer, a.rfp_id):
        if not re.match(r'^[A-Za-z0-9_.-]+$', x):
            die(f'{x!r}: letters, digits, _ . - only')
    w = os.path.join(root, a.customer, a.rfp_id)
    if os.path.exists(os.path.join(w, 'ctx.json')) and not a.force:
        die(f'{w} exists — --force to re-intake (keeps answers.yaml)')
    os.makedirs(os.path.join(w, 'rfp'), exist_ok=True)
    files = []
    for f in a.files:
        if not os.path.isfile(f):
            die(f'{f} not found')
        dst = os.path.join(w, 'rfp', os.path.basename(f))
        shutil.copy2(f, dst)
        files.append({'name': os.path.basename(f), 'sha256': sha(dst), 'from': os.path.abspath(f)})
    tech = os.path.isdir(os.path.join(ROOT, 'global', 'config', 'tech', a.node))
    node_cfg = any(k.startswith(f'model,node,{a.node},') for k in cfg)
    ctx = {'customer': a.customer, 'rfp_id': a.rfp_id, 'node': a.node, 'files': files, 'created': now(),
           'by': whoami(), 'node_known': {'cbflow_tech': tech, 'estimate_model': node_cfg}}
    jsave(os.path.join(w, 'ctx.json'), ctx)
    print(f'intake: {len(files)} file(s) -> {w}')
    if not tech:
        print(f'  NOTE: node {a.node} has no CBflow tech config (global/config/tech/{a.node})')
    if not node_cfg:
        print(f'  NOTE: node {a.node} has no multipliers in estimate_model.tcl — it will be a question')
    print(f'next: rfp.py extract --work {w}')
    return 0


# ── extract ─────────────────────────────────────────────────────────────────
HEAD_RE = re.compile(r'^\s*((\d+(\.\d+){0,3})[.)]?\s+\S.{0,90}|section\s+\d+.{0,80}|[A-Z][A-Z0-9 &/,()-]{5,70})\s*$', re.I)


def norm(t):
    t = t.replace('­', '').replace('‐', '-').replace('‑', '-')
    t = re.sub(r'-\n\s*', '', t)                       # de-hyphenate line breaks
    t = t.replace('‘', "'").replace('’', "'").replace('“', '"').replace('”', '"')
    return re.sub(r'\s+', ' ', t).strip()


def _pages_pdf(p):
    r = subprocess.run(['pdfinfo', p], capture_output=True, text=True)
    m = re.search(r'Pages:\s+(\d+)', r.stdout)
    if not m:
        die(f'{p}: pdfinfo failed ({r.stderr.strip()[:200]}) — poppler (pdftotext / pdfinfo) needed')
    out = []
    for n in range(1, int(m.group(1)) + 1):
        t = subprocess.run(['pdftotext', '-layout', '-f', str(n), '-l', str(n), p, '-'],
                           capture_output=True, text=True).stdout
        out.append({'n': n, 'text': t})
    return out


def _pages_docx(p):
    import docx
    d = docx.Document(p)
    lines = []
    for block in d.element.body.iterchildren():
        tag = block.tag.split('}')[-1]
        if tag == 'p':
            para = docx.text.paragraph.Paragraph(block, d)
            st = (para.style.name or '').lower() if para.style is not None else ''
            txt = para.text.strip()
            if txt:
                lines.append(('# ' + txt) if st.startswith('heading') or st == 'title' else txt)
        elif tag == 'tbl':
            tbl = docx.table.Table(block, d)
            for row in tbl.rows:
                lines.append(' | '.join(c.text.strip() for c in row.cells))
    return [{'n': 1, 'text': '\n'.join(lines)}]


def _pages_xlsx(p):
    import openpyxl
    wb = openpyxl.load_workbook(p, data_only=True)
    out = []
    for i, ws in enumerate(wb.worksheets, 1):
        rows = [' | '.join('' if c is None else str(c) for c in r) for r in ws.iter_rows(values_only=True)]
        out.append({'n': i, 'text': f'# {ws.title}\n' + '\n'.join(r for r in rows if r.strip(' |'))})
    return out


def _sections(fname, pages, start):
    secs, cur = [], None
    for pg in pages:
        for ln in pg['text'].splitlines():
            s = ln.strip()
            is_head = s.startswith('# ') or (HEAD_RE.match(s) and len(s.split()) <= 14 and not s.endswith(('.', ',', ';')))
            if is_head:
                cur = {'id': f'S{start + len(secs) + 1}', 'file': fname, 'page': pg['n'], 'title': s.lstrip('# ').strip(),
                       'lines': []}
                secs.append(cur)
            elif s:
                if cur is None:
                    cur = {'id': f'S{start + len(secs) + 1}', 'file': fname, 'page': pg['n'], 'title': '(front matter)',
                           'lines': []}
                    secs.append(cur)
                cur['lines'].append(s)
    for s in secs:
        s['text'] = '\n'.join(s.pop('lines'))
        s['words'] = len(s['text'].split())
    return secs


def cmd_extract(a):
    w = work(a)
    tp = os.path.join(w, 'rfp_text.json')
    if a.section or a.list:
        d = jload(tp)
        if a.list:
            for s in d['sections']:
                print(f'{s["id"]:5s} p{s["page"]:<3} {s["words"]:5d}w  {s["title"][:80]}')
            return 0
        s = next((x for x in d['sections'] if x['id'] == a.section), None)
        if not s:
            die(f'no section {a.section}')
        print(f'== {s["id"]} {s["title"]} ({s["file"]} p{s["page"]})\n{s["text"]}')
        return 0
    ctx = jload(os.path.join(w, 'ctx.json'))
    files, sections = [], []
    for f in ctx['files']:
        p = os.path.join(w, 'rfp', f['name'])
        ext = os.path.splitext(p)[1].lower()
        if ext == '.pdf':
            pages = _pages_pdf(p)
        elif ext == '.docx':
            pages = _pages_docx(p)
        elif ext in ('.xlsx', '.xlsm'):
            pages = _pages_xlsx(p)
        elif ext in ('.md', '.txt', '.csv'):
            pages = [{'n': 1, 'text': open(p, errors='replace').read()}]
        else:
            die(f'{f["name"]}: unsupported format {ext} (pdf, docx, xlsx, md, txt, csv)')
        files.append({'name': f['name'], 'pages': pages})
        sections += _sections(f['name'], pages, len(sections))
    jsave(tp, {'files': files, 'sections': sections, 'extracted': now()})
    print(f'extract: {len(files)} file(s), {sum(len(f["pages"]) for f in files)} page(s), {len(sections)} section(s)')
    print(f'  rfp.py extract --work {w} --list     (index)   --section S<n>   (one section)')
    return 0


# ── trace ───────────────────────────────────────────────────────────────────
NUM_RE = re.compile(r'(?<![\w.])-?\d+(?:[.,]\d+)*(?:\.\d+)?')


def _nums(t):
    return {x.replace(',', '') for x in NUM_RE.findall(t or '')}


def _numkey(s):
    try:
        f = float(str(s).replace(',', ''))
    except ValueError:
        return str(s)
    return repr(int(f)) if f == int(f) else repr(f)


def trace(w, crosscheck=None):
    d = jload(os.path.join(w, 'rfp_text.json'))
    rq = jload(os.path.join(w, 'requirements.json'))
    secs = {s['id']: s for s in d['sections']}
    full = norm(' '.join(s['text'] for s in d['sections']))
    issues, mapped = [], set()
    ids = set()
    for r in rq.get('requirements', []):
        rid = r.get('id')
        if rid in ids:
            issues.append(f'{rid}: duplicate id')
        ids.add(rid)
        for k in ('id', 'section', 'quote', 'category', 'discipline', 'level'):
            if not r.get(k):
                issues.append(f'{rid}: missing {k}')
        if r.get('level') not in ('must', 'should', 'info'):
            issues.append(f'{rid}: level must be must | should | info')
        q = norm(r.get('quote', ''))
        s = secs.get(r.get('section'))
        if not s:
            issues.append(f'{rid}: section {r.get("section")} not in the RFP index')
        elif q and q not in norm(s['text']):
            where = 'elsewhere in the RFP' if q in full else 'nowhere in the RFP'
            issues.append(f'{rid}: quote not found verbatim in {s["id"]} ({where}): "{q[:80]}"')
        else:
            mapped.add(r.get('section'))
        for qn in r.get('quantities') or []:
            v = str(qn.get('value', '')).replace(',', '')
            if v and _numkey(v) not in {_numkey(n) for n in _nums(q)}:
                issues.append(f'{rid}: quantity {qn.get("value")} {qn.get("unit", "")} not in its quote')
    nr = {x['section']: x for x in rq.get('sections_without_requirements', [])}
    ans = answers(w)
    for sid, x in nr.items():
        if x.get('answer') not in ans:
            issues.append(f'{sid}: marked without requirements but no recorded user answer ({x.get("answer")})')
    unmapped = [s['id'] for s in d['sections'] if s['words'] >= 3 and s['id'] not in mapped and s['id'] not in nr]
    cc = {}
    if crosscheck or rq.get('crosscheck'):
        cpath = crosscheck or rq['crosscheck']['file']
        other = jload(cpath if os.path.isabs(cpath) else os.path.join(w, cpath))
        # every item the independent reading found must be in requirements.json;
        # where it judged an item binding (must / constraint) and we marked it
        # info, the level is a decision for the user (resolved or dismissed)
        prim = [(norm(r['quote']), r) for r in rq.get('requirements', [])]
        dismissed = {norm(x['quote']) for x in rq.get('crosscheck_dismissed', []) if x.get('answer') in ans}
        miss, level = [], []
        for r in other.get('requirements', []):
            q = norm(r.get('quote', ''))
            if q in dismissed:
                continue
            hit = next((pr for p, pr in prim if q in p or p in q or _overlap(q, p) > 0.6), None)
            if hit is None:
                miss.append(q)
            elif r.get('level', 'must') in ('must', 'constraint') and hit.get('level') == 'info':
                level.append(f'{hit["id"]} is "info" here but the independent reading has it as '
                             f'"{r.get("level", "must")}": "{q[:70]}"')
        cc = {'file': cpath, 'missing_in_primary': miss, 'level_differences': level}
        rq['crosscheck'] = {'file': cpath, 'checked': now()}
        jsave(os.path.join(w, 'requirements.json'), rq)
        for m in miss:
            issues.append(f'crosscheck: requirement not in requirements.json: "{m[:90]}"')
        for lv in level:
            issues.append(f'crosscheck level: {lv} — decide the level (fix requirements.json) or dismiss it')
    res = {'checked': now(), 'requirements': len(rq.get('requirements', [])), 'sections': len(d['sections']),
           'mapped': len(mapped), 'unmapped_sections': unmapped, 'issues': issues, 'crosscheck': cc,
           'coverage_pct': round(100 * (len(mapped) + len(nr)) / max(1, len([s for s in d['sections'] if s['words'] >= 3])), 1)}
    for sid in unmapped:
        issues.append(f'{sid} ({secs[sid]["title"][:50]}): no requirement mapped and not marked "no requirement"')
    res['verdict'] = 'PASS' if not issues else 'FAIL'
    jsave(os.path.join(w, 'trace.json'), res)
    return res


def _overlap(a, b):
    sa, sb = set(a.lower().split()), set(b.lower().split())
    return len(sa & sb) / max(1, min(len(sa), len(sb)))


def cmd_trace(a):
    w = work(a)
    r = trace(w, a.crosscheck)
    print(f'trace: {r["verdict"]} — {r["requirements"]} requirement(s), sections mapped {r["mapped"]}/{r["sections"]} '
          f'(coverage {r["coverage_pct"]}%)')
    for i in r['issues'][:40]:
        print('  -', i)
    return 0 if r['verdict'] == 'PASS' else 1


# ── proposal model: sourced values ──────────────────────────────────────────
def answers(w):
    d = yload(os.path.join(w, 'answers.yaml')) or {}
    return {x['id']: x for x in d.get('answers', [])}


def proposal(w):
    p = yload(os.path.join(w, 'proposal.yaml'))
    if p is None:
        die('proposal.yaml missing — the model writes it from requirements.json (SKILL.md step A2)')
    return p


def sourced_leaves(obj, path=''):
    """every {value, source} leaf of the proposal -> (path, leaf)"""
    if isinstance(obj, dict):
        if 'value' in obj and ('source' in obj or set(obj) <= {'value', 'source', 'note'}):
            yield path, obj
            return
        for k, v in obj.items():
            yield from sourced_leaves(v, f'{path}.{k}' if path else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from sourced_leaves(v, f'{path}[{i}]')


def check_source(w, path, leaf, reqs, ans, cfg):
    """'' when the leaf's source is allowed and consistent, else the problem"""
    v, s = leaf.get('value'), leaf.get('source')
    if v is None or v == '' or v == []:
        return ''                                         # unknown: a question, not a provenance error
    if not isinstance(s, dict) or s.get('type') not in SOURCE_TYPES:
        return f'{path}: value {v!r} has no allowed source (rfp | user | config | history)'
    t = s['type']
    if t == 'rfp':
        r = reqs.get(s.get('req'))
        if not r:
            return f'{path}: source requirement {s.get("req")} not in requirements.json'
        vals = v if isinstance(v, list) else [v]
        qn = {_numkey(n) for n in _nums(r['quote'])}
        for x in vals:
            if isinstance(x, (int, float)) and not isinstance(x, bool) and _numkey(str(x)) not in qn:
                return f'{path}: number {x} not in the quote of {r["id"]} (a converted number needs a user answer)'
    elif t == 'user':
        if s.get('answer') not in ans:
            return f'{path}: answer {s.get("answer")} not recorded in answers.yaml'
    elif t == 'config':
        if s.get('key') not in cfg:
            return f'{path}: config key {s.get("key")} not set'
    elif t == 'history':
        if not s.get('samples'):
            return f'{path}: history source without sample count'
    return ''


# ── analysis (the user approves or corrects it before anything else) ────────
ANALYSIS_KEYS = ('summary', 'scope', 'design', 'tools', 'ip', 'phases', 'deliverables', 'commercial', 'staffing',
                 'risks', 'compute')


def analysis_hash(w):
    rq = jload(os.path.join(w, 'requirements.json'))
    p = proposal(w)
    # what the user approves: the requirements and every value read from the
    # RFP; their own recorded answers (source user) do not void the approval
    rfp_vals = sorted((pth, json.dumps(leaf.get('value'), sort_keys=True, default=str))
                      for pth, leaf in sourced_leaves({k: p.get(k) for k in ANALYSIS_KEYS})
                      if isinstance(leaf.get('source'), dict) and leaf['source'].get('type') == 'rfp')
    blob = json.dumps({'req': rq.get('requirements'), 'rfp_values': rfp_vals}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def _val(x):
    return x.get('value') if isinstance(x, dict) and 'value' in x else x


def _list(x):
    """a list field: a list of items, or one sourced leaf whose value is the list"""
    if isinstance(x, dict) and 'value' in x:
        return x.get('value') or []
    return x or []


def _lsrc(x, item, field):
    """source of a list item's field: its own leaf, else the whole list's leaf"""
    v = item.get(field)
    if isinstance(v, dict) and v.get('source'):
        return v['source']
    return x.get('source') if isinstance(x, dict) else None


def _src(x):
    s = x.get('source') if isinstance(x, dict) else None
    if not s:
        return 'UNKNOWN'
    return {'rfp': f'RFP {s.get("req")}', 'user': f'answer {s.get("answer")}', 'config': f'config {s.get("key")}',
            'history': f'history n={s.get("samples")}'}.get(s.get('type'), '?')


def cmd_analysis(a):
    w = work(a)
    ctx = jload(os.path.join(w, 'ctx.json'))
    rq = jload(os.path.join(w, 'requirements.json'))
    tr = trace(w)
    p = proposal(w)
    reqs = rq.get('requirements', [])
    L = [f'# RFP analysis — {ctx["customer"]} {ctx["rfp_id"]} ({ctx["node"]})', '',
         f'For your review: approve it (`rfp.py approve`) or tell the agent what to correct. Nothing is estimated '
         f'until it is approved. Trace: **{tr["verdict"]}** — {len(reqs)} requirements from '
         f'{tr["mapped"]}/{tr["sections"]} sections (coverage {tr["coverage_pct"]}%).', '']
    if tr['issues']:
        L += ['## Trace issues (fix before approval)', ''] + [f'- {i}' for i in tr['issues']] + ['']
    summ = _val(p.get('summary'))
    if summ:
        L += ['## Understanding', '', str(summ), '']
    L += ['## Requirements', '', '| id | sec | level | discipline | category | requirement (verbatim) |', '|---|---|---|---|---|---|']
    for r in reqs:
        L.append(f'| {r["id"]} | {r["section"]} p{r.get("page", "")} | {r["level"]} | {r["discipline"]} | '
                 f'{r["category"]} | {r["quote"][:220].replace("|", "/")} |')
    L += ['']

    def table(title, rows, cols):
        if not rows:
            return
        L.extend([f'## {title}', '', '| ' + ' | '.join(cols) + ' | source |', '|' + '---|' * (len(cols) + 1)])
        for r in rows:
            L.append('| ' + ' | '.join(str(c) for c in r[:-1]) + f' | {r[-1]} |')
        L.append('')
    sc = p.get('scope') or {}
    table('Scope per discipline', [[d, _val((sc.get(d) or {}).get('in_scope')),
                                     ', '.join(_val((sc.get(d) or {}).get('flows')) or []),
                                     _src((sc.get(d) or {}).get('in_scope') or {})] for d in DISCIPLINES],
          ['discipline', 'in scope', 'flows'])
    des = p.get('design') or {}
    table('Design', [[k, _val(v), _src(v)] for k, v in des.items() if k != 'blocks'], ['item', 'value'])
    table('Blocks', [[b.get('name'), b.get('kcells'), _src(des.get('blocks') or {})] for b in _val(des.get('blocks')) or []],
          ['block', 'kcells'])
    tools = p.get('tools') or {}
    table('Tools and licences', [[d, ', '.join(_val(t.get('stack')) or []), _val(t.get('provided_by')),
                                  ' / '.join(dict.fromkeys(_src(t.get(k) or {}) for k in ('stack', 'provided_by')))]
                                 for d, t in tools.items()],
          ['discipline', 'tools', 'licences provided by'])
    table('IP', [[i.get('name'), _val(i.get('function')), _val(i.get('sourcing')), ', '.join(o.get('name', '') for o in i.get('options') or []),
                  _src(i.get('sourcing') or {})] for i in p.get('ip') or []], ['ip', 'function', 'sourcing', 'options found'])
    table('Phases', [[_val(ph.get('name')), _val(ph.get('start_month')), _val(ph.get('end_month')),
                      ', '.join(_val(ph.get('disciplines')) or []), ', '.join(_val(ph.get('exits')) or []),
                      _src(ph.get('start_month') if isinstance(ph.get('start_month'), dict) else p.get('phases') or {})]
                     for ph in _list(p.get('phases'))],
          ['phase', 'start month', 'end month', 'disciplines', 'exits'])
    table('Deliverables', [[_val(x), _src(x)] for x in p.get('deliverables') or []], ['deliverable'])
    com = p.get('commercial') or {}
    table('Commercial terms', [[k, _val(v), _src(v)] for k, v in com.items() if not isinstance(v, list)], ['term', 'value'])
    table('Staffing', [[k, _val(v), _src(v)] for k, v in (p.get('staffing') or {}).items()], ['role', 'region'])
    table('Risks (from the RFP / you)', [[_val(x), _src(x)] for x in p.get('risks') or []], ['risk'])
    qs = questions(w)
    L += ['## Not in the RFP — will be asked (no assumptions)', '']
    L += [f'- **{q["id"]}** [{q["topic"]}] {q["question"]}' for q in qs['questions']] or ['- none']
    L += ['', f'_analysis fingerprint {analysis_hash(w)} — an approval covers exactly this content_']
    md = '\n'.join(L) + '\n'
    open(os.path.join(w, 'analysis.md'), 'w').write(md)
    _md_html(md, os.path.join(w, 'analysis.html'), f'RFP analysis — {ctx["customer"]} {ctx["rfp_id"]}')
    print(f'analysis: {w}/analysis.md (+ analysis.html) — trace {tr["verdict"]}, {len(qs["questions"])} question(s)')
    return 0 if tr['verdict'] == 'PASS' else 1


def _bold(s):
    return re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', s)


def _md_html(md, out, title):
    import html as H
    rows, body, in_tab = md.splitlines(), [], False
    for ln in rows:
        if ln.startswith('|'):
            cells = [c.strip() for c in ln.strip('|').split('|')]
            if set(''.join(cells)) <= set('-'):
                continue
            if not in_tab:
                body.append('<table>')
                in_tab = True
                body.append('<tr>' + ''.join(f'<th>{H.escape(c)}</th>' for c in cells) + '</tr>')
                continue
            body.append('<tr>' + ''.join(f'<td>{H.escape(c)}</td>' for c in cells) + '</tr>')
            continue
        if in_tab:
            body.append('</table>')
            in_tab = False
        if ln.startswith('# '):
            body.append(f'<h1>{H.escape(ln[2:])}</h1>')
        elif ln.startswith('## '):
            body.append(f'<h2>{H.escape(ln[3:])}</h2>')
        elif ln.startswith('- '):
            body.append('<p class="li">' + _bold(H.escape(ln[2:])) + '</p>')
        elif ln.strip():
            body.append('<p>' + _bold(H.escape(ln)) + '</p>')
    if in_tab:
        body.append('</table>')
    css = ('body{font:15px/1.5 Calibri,system-ui,sans-serif;color:#0F141B;max-width:1200px;margin:24px auto;padding:0 16px}'
           'h1{color:#0B1F3A}h2{color:#027490;border-bottom:2px solid #0EA5E9;padding-bottom:4px;margin-top:28px}'
           'table{border-collapse:collapse;width:100%;font-size:13.5px}th{background:#0B1F3A;color:#fff;text-align:left}'
           'td,th{padding:5px 8px;border:1px solid #D4DAE5;vertical-align:top}tr:nth-child(even) td{background:#F4F6FB}'
           'p.li{margin:4px 0 4px 16px}')
    open(out, 'w').write(f'<!DOCTYPE html><html><head><meta charset="utf-8"><title>{H.escape(title)}</title>'
                         f'<style>{css}</style></head><body>{"".join(body)}</body></html>')


def cmd_approve(a):
    w = work(a)
    tr = trace(w)
    if tr['verdict'] != 'PASS':
        die('trace FAIL — the analysis cannot be approved until every requirement traces to the RFP')
    rec = {'by': whoami(), 'at': now(), 'fingerprint': analysis_hash(w), 'note': a.note or ''}
    jsave(os.path.join(w, 'approval.json'), rec)
    print(f'approved by {rec["by"]} at {rec["at"]} (fingerprint {rec["fingerprint"]})')
    return 0


def approval_ok(w):
    p = os.path.join(w, 'approval.json')
    if not os.path.isfile(p):
        return False, 'the RFP analysis is not approved (rfp.py analysis, then rfp.py approve)'
    rec = jload(p)
    if rec['fingerprint'] != analysis_hash(w):
        return False, (f'the analysis changed after approval by {rec["by"]} at {rec["at"]} — '
                       're-run rfp.py analysis and approve again')
    return True, rec


# ── questions / answers ─────────────────────────────────────────────────────
def _missing_leaves(obj, path=''):
    for pth, leaf in sourced_leaves(obj, path):
        v = leaf.get('value')
        if v is None or v == '' or v == []:
            yield pth, leaf


def questions(w):
    """everything the estimate needs that is not known -> questions.json"""
    p = proposal(w)
    cfg = load_config()
    ctx = jload(os.path.join(w, 'ctx.json'))
    node = ctx['node']
    qs = []
    clar = {x.get('path') for x in (p.get('clarifications') or [])}

    def ask(topic, question, target, kind='proposal', context=''):
        qs.append({'topic': topic, 'question': question, 'target': target, 'kind': kind, 'context': context})

    for pth, leaf in _missing_leaves({k: p.get(k) for k in ANALYSIS_KEYS + ('drivers', 'payment_milestones')}):
        if pth in clar:
            continue
        if pth == 'compute.flows' and _val((p.get('compute') or {}).get('in_scope')) is False:
            continue                                  # compute not priced: no flows to name
        ask(pth.split('.')[0].split('[')[0], (leaf.get('note') + f'  [{pth}]') if leaf.get('note') else f'value for {pth}', pth)
    sc = p.get('scope') or {}
    in_scope = [d for d in DISCIPLINES if _val((sc.get(d) or {}).get('in_scope')) is True]
    for d in in_scope:
        drivers = tcl_list(param(p, cfg, f'model,{d},drivers'))
        if not drivers:
            ask('model', f'estimate_model.tcl has no drivers for {d} (model,{d},drivers) — the owner sets the '
                f'effort model, or give it for this proposal', f'model,{d},drivers', 'config')
        for dr in drivers:
            for k in (f'model,{d},{dr},pw_per_unit', f'model,{d},{dr},unit'):
                if param(p, cfg, k) is None:
                    ask('model', f'factor {k} is not set', k, 'config')
            dv = ((p.get('drivers') or {}).get(d) or {}).get(dr)
            if dv is None or _val(dv) in (None, ''):
                ask('drivers', f'{d} driver "{dr}" — count for this design (not in the RFP analysis)',
                    f'drivers.{d}.{dr}')
        for k in [f'model,node,{node},{d}', f'model,{d},role_mix'] + [f'model,complexity,{d},{dr}' for dr in drivers]:
            if param(p, cfg, k) is None:
                ask('model', f'{k} is not set', k, 'config')
    roles = set()
    for d in in_scope:
        roles |= set(tcl_list(param(p, cfg, f'model,{d},role_mix'))[0::2])
    st = p.get('staffing') or {}
    for r in sorted(roles):
        reg = _val(st.get(r))
        if not reg:
            ask('staffing', f'region / location of role {r}', f'staffing.{r}')
        elif param(p, cfg, f'rate,{r},{reg}') is None:
            ask('rates', f'rate per person-month for {r} in {reg}', f'rate,{r},{reg}', 'config')
    for d, t in (p.get('tools') or {}).items():
        if _val(t.get('provided_by')) == 'us':
            for tool in _val(t.get('stack')) or []:
                for k in (f'license,{tool},cost_per_seat_year', f'model,seats_per_engineer,{tool}',
                          f'model,regression_seats,{tool}'):
                    if param(p, cfg, k) is None:
                        ask('licences', f'{k} is not set', k, 'config')
    for k in ('currency', 'price_mode', 'margin_pct', 'contingency_pct', 'model,weeks_per_month', 'model,spread',
              'model,complexity,thresholds', 'model,fte_step', 'model,fte_rounding'):
        if param(p, cfg, k) is None:
            ask('commercial' if '_pct' in k or k in ('currency', 'price_mode') else 'model', f'{k} is not set', k, 'config')
    # compute is priced only when in scope, and only for the flows named
    cpt = p.get('compute') or {}
    flows = set(_val(cpt.get('flows')) or []) if _val(cpt.get('in_scope')) is True else set()
    if flows and _val((p.get('design') or {}).get('blocks')):
        for f in sorted(flows):
            for k in (f'model,compute,{f},core_hours_per_kcell', f'model,compute,{f},gb_hours_per_kcell',
                      f'model,compute,{f},iterations'):
                if param(p, cfg, k) is None and k not in calibrated(w):
                    ask('compute', f'{k} is not set (and no calibration with enough samples)', k, 'config')
        for k in ('compute,cost_per_core_hour', 'compute,cost_per_gb_hour'):
            if param(p, cfg, k) is None:
                ask('compute', f'{k} is not set', k, 'config')
    for i in p.get('ip') or []:
        if _val(i.get('sourcing')) in ('buy', 'internal') and _val(i.get('cost')) in (None, ''):
            ask('ip', f'cost of IP {i.get("name")} ({_val(i.get("sourcing"))})', f'ip:{i.get("name")}.cost')
    seen, out = set(), []
    for q in qs:
        if q['target'] in seen:
            continue
        seen.add(q['target'])
        q['id'] = f'Q{len(out) + 1}'
        out.append(q)
    res = {'questions': out, 'generated': now()}
    jsave(os.path.join(w, 'questions.json'), res)
    return res


def cmd_questions(a):
    w = work(a)
    q = questions(w)
    if getattr(a, 'form', False):
        form = {'note': ('Fill "answer" for the questions you can answer (JSON / YAML values: numbers, '
                         'lists, text). Leave null to skip. kind=config: a rate-card / estimate-model key — '
                         'answering here applies to this proposal only; set it in global/config/proposal '
                         '(config-manager) to reuse it. Then: rfp.py answer --work W --form <this file>'),
                'questions': [{'id': x['id'], 'topic': x['topic'], 'kind': x['kind'], 'target': x['target'],
                               'question': x['question'], 'answer': None} for x in q['questions']]}
        fp = os.path.join(w, 'answers_form.yaml')
        ysave(fp, form)
        print(f'form: {fp} ({len(q["questions"])} question(s))')
        return 0 if not q['questions'] else 3
    by = {}
    for x in q['questions']:
        by.setdefault(x['topic'], []).append(x)
    for t, xs in by.items():
        print(f'[{t}]')
        for x in xs:
            print(f'  {x["id"]:4s} {x["question"]}' + (f'   ({x["kind"]})' if x['kind'] != 'proposal' else ''))
    print(f'{len(q["questions"])} open question(s)')
    return 0 if not q['questions'] else 3


def _set_path(obj, path, leaf):
    """set a dotted / [i] / ip:<name> path in the proposal to leaf"""
    if path.startswith('ip:'):
        name, field = path[3:].rsplit('.', 1)
        for i in obj.setdefault('ip', []):
            if i.get('name') == name:
                i[field] = leaf
                return
        die(f'no IP {name}')
    parts = re.findall(r'[^.\[\]]+|\[\d+\]', path)
    cur = obj
    for k in parts[:-1]:
        if k.startswith('['):
            cur = cur[int(k[1:-1])]
        else:
            cur = cur.setdefault(k, {})
    last = parts[-1]
    if last.startswith('['):
        cur[int(last[1:-1])] = leaf
    else:
        cur[last] = leaf


def cmd_answer(a):
    w = work(a)
    if getattr(a, 'form', None):
        form = yload(a.form) or {}
        todo = [x for x in form.get('questions', []) if x.get('answer') is not None]
        n = 0
        for x in todo:                              # by target: ids renumber as questions close
            cur = {q['target']: q for q in questions(w)['questions']}
            q = cur.get(x['target'])
            if not q:
                print(f'  skip {x["target"]}: no longer asked')
                continue
            _record(w, q, x['answer'], None, bool(x.get('default')))
            n += 1
        print(f'{n} answer(s) recorded from {a.form}; still open: {len(questions(w)["questions"])}')
        return 0
    if getattr(a, 'target', None):
        # a correction / an addition to a field already answered: recorded as a
        # new answer that supersedes the earlier one (the history is kept)
        if a.value is None:
            die('--target needs --value')
        val = a.value
        try:
            val = json.loads(val)
        except ValueError:
            pass
        kind = 'config' if ',' in a.target and '.' not in a.target else 'proposal'
        _record(w, {'question': f'correction of {a.target}', 'target': a.target, 'kind': kind}, val, None)
        return 0
    if not a.q or (a.value is None and not a.customer):
        die('give --q Q<n> with --value / --customer, --target <field> --value, or --form <answers_form.yaml>')
    qs = {q['id']: q for q in jload(os.path.join(w, 'questions.json'))['questions']}
    q = qs.get(a.q)
    if not q:
        die(f'{a.q} not in questions.json (run rfp.py questions)')
    val = a.value
    if val is not None:
        try:
            val = json.loads(val)
        except ValueError:
            pass
    _record(w, q, val, a.customer)
    return 0


def _record(w, q, val, customer, default=False):
    """record one answer (who / when) and apply it to the proposal"""
    ap = os.path.join(w, 'answers.yaml')
    d = yload(ap) or {'answers': []}
    aid = f'A{len(d["answers"]) + 1}'
    rec = {'id': aid, 'question': q['question'], 'target': q['target'], 'by': whoami(), 'at': now()}
    if default:
        rec['default'] = True                       # an assumed default the user authorised — to confirm
    p = proposal(w)
    if customer:
        rec['customer_clarification'] = customer
        p.setdefault('clarifications', []).append({'path': q['target'], 'question': customer, 'answer': aid})
    else:
        rec['answer'] = val
        leaf = {'value': val, 'source': {'type': 'user', 'answer': aid, **({'default': True} if default else {})}}
        if q['kind'] == 'config':
            p.setdefault('overrides', {})[q['target']] = leaf
        else:
            _set_path(p, q['target'], leaf)
    d['answers'].append(rec)
    ysave(ap, d)
    ysave(os.path.join(w, 'proposal.yaml'), p)
    print(f'{aid} recorded ({rec["by"]}, {rec["at"]}) for {q["target"]}')


# ── calibration (measured history only) ─────────────────────────────────────
def calibrated(w):
    c = jload(os.path.join(w, 'calibration.json'), default={})
    return {k: v for k, v in (c.get('factors') or {}).items() if v.get('usable')}


def cmd_calibrate(a):
    """core-hours / GB-hours per kcell per flow from our runs: RACE jobs +
    <log>.rusage joined to the block's synthesized size; usable only with
    enough samples of the proposal's node class and vendor."""
    w = work(a)
    cfg = load_config()
    ctx = jload(os.path.join(w, 'ctx.json'))
    p = proposal(w)
    need = cfg.get('calibration,min_samples')
    nclass = cfg.get(f'calibration,node_class,{ctx["node"]}')
    vendors = {_val(t.get('vendor')) for t in (p.get('tools') or {}).values() if isinstance(t, dict)}
    from core.db import find_race_db_from_run_dir
    samples = {}
    for env in glob.glob(os.path.join(ROOT, 'workarea', '*', '*', '.run.cbflow.env')):
        rd = os.path.dirname(env)
        e = dict(re.findall(r'^export (\w+)="?([^"\n]*)"?', open(env, errors='replace').read(), re.M))
        flow, block, proj = e.get('CBFLOW_FLOW_TYPE'), e.get('CBFLOW_DESIGN_NAME'), e.get('CBFLOW_PROJECT_NAME')
        kc = _kcells(proj, block)
        if not kc:
            continue
        cpu = gb = 0.0
        n = 0
        for ru in glob.glob(os.path.join(rd, 'work', flow or '*', '*', 'run', '*.rusage')):
            t = open(ru, errors='replace').read()
            us = re.search(r'User time \(seconds\):\s*([\d.]+)', t)
            sy = re.search(r'System time \(seconds\):\s*([\d.]+)', t)
            el = re.search(r'Elapsed \(wall clock\) time.*?:\s*([\d:.]+)', t)
            rss = re.search(r'Maximum resident set size \(kbytes\):\s*(\d+)', t)
            if us and sy:
                cpu += (float(us.group(1)) + float(sy.group(1))) / 3600
                n += 1
            if rss and el:
                secs = sum(float(x) * 60 ** i for i, x in enumerate(reversed(el.group(1).split(':'))))
                gb += int(rss.group(1)) / 1048576 * secs / 3600
        if n:
            tech = _tech(proj)
            samples.setdefault(flow, []).append({'run': os.path.basename(rd), 'project': proj, 'block': block,
                                                 'tech': tech, 'kcells': kc, 'core_h': cpu, 'gb_h': gb,
                                                 'vendor': 'opensource'})
    factors = {}
    for flow, ss in samples.items():
        match = [s for s in ss if nclass and cfg.get(f'calibration,node_class,{s["tech"]}', ('',))[0] == nclass[0]
                 and s['vendor'] in vendors]
        usable = bool(need and match and len(match) >= int(float(need[0])))
        for kind, key in (('core_h', 'core_hours_per_kcell'), ('gb_h', 'gb_hours_per_kcell')):
            vals = [s[kind] / s['kcells'] for s in match] if match else []
            factors[f'model,compute,{flow},{key}'] = {
                'value': round(sorted(vals)[len(vals) // 2], 6) if vals else None, 'samples': len(match),
                'all_samples': len(ss), 'usable': usable,
                'why': ('usable' if usable else
                        'calibration,min_samples not set' if not need else
                        f'calibration,node_class,{ctx["node"]} not set' if not nclass else
                        f'{len(match)} matching sample(s) (node class {nclass[0]}, vendors {sorted(v for v in vendors if v)})'),
                'runs': [s['run'] for s in match][:20]}
    jsave(os.path.join(w, 'calibration.json'), {'generated': now(), 'factors': factors})
    for k, v in factors.items():
        print(f'  {"USABLE" if v["usable"] else "not used":8s} {k}: median {v["value"]} ({v["samples"]}/{v["all_samples"]} samples) — {v["why"]}')
    return 0


def _kcells(project, block):
    for st in glob.glob(os.path.join(ROOT, 'workarea', block, f'*_run_SYNTH_{block}_*', 'work', 'SYNTH', '*', 'reports',
                                     'synthesis_stat.rpt')):
        m = re.search(r'^\s*(\d+)\s+\S+\s+cells\s*$', open(st, errors='replace').read(), re.M)
        if m:
            return int(m.group(1)) / 1000.0
    return None


def _tech(project):
    p = os.path.join(ROOT, 'global', 'config', 'project', project or '-', CONFIG_VER, f'{project}_config.tcl')
    if os.path.isfile(p):
        m = re.search(r'set\s+project\(technology\)\s+"?([\w.-]+)', open(p).read())
        return m.group(1) if m else ''
    return ''


# ── estimate (deterministic) ────────────────────────────────────────────────
class Missing(Exception):
    pass


def cmd_estimate(a):
    w = work(a)
    ok, rec = approval_ok(w)
    if not ok:
        die(rec, 2)
    q = questions(w)
    if q['questions']:
        die(f'{len(q["questions"])} open question(s) — rfp.py questions; nothing is estimated with unknowns', 3)
    cfg = load_config()
    p = proposal(w)
    ctx = jload(os.path.join(w, 'ctx.json'))
    cal = calibrated(w)
    ov = p.get('overrides') or {}
    lines = []

    def par(key):
        """a model / rate parameter with its source: override (user) > config > history"""
        if key in ov:
            return ov[key]['value'], ov[key]['source']
        if key in cfg:
            return cfg[key][0], {'type': 'config', 'key': key, 'file': os.path.basename(cfg[key][1])}
        if key in cal:
            return cal[key]['value'], {'type': 'history', 'key': key, 'samples': cal[key]['samples'],
                                      'runs': cal[key]['runs']}
        raise Missing(key)

    def num(key):
        v, s = par(key)
        try:
            return float(v), s
        except (TypeError, ValueError):
            die(f'{key} = {v!r} is not a number')

    def line(cat, item, value, unit, formula, inputs, **kw):
        lid = f'E{len(lines) + 1}'
        lines.append({'id': lid, 'category': cat, 'item': item, 'value': value, 'unit': unit, 'formula': formula,
                      'inputs': inputs, **kw})
        return lid

    node = ctx['node']
    sc = p['scope']
    in_scope = [d for d in DISCIPLINES if _val((sc.get(d) or {}).get('in_scope')) is True]
    wpm, wpm_s = num('model,weeks_per_month')
    step, step_s = num('model,fte_step')
    rmode, rmode_s = par('model,fte_rounding')
    if rmode != 'up':
        die(f'model,fte_rounding = {rmode!r}: only "up" is implemented')
    if step <= 0:
        die('model,fte_step must be > 0')

    def staff(x):
        """FTE rounded up to the staffing step (0 stays 0)"""
        return 0.0 if x <= 1e-9 else math.ceil(round(x / step, 9)) * step
    spread, spread_s = par('model,spread')
    if spread != 'uniform':
        die(f'model,spread = {spread!r}: only "uniform" is implemented')
    phases = _list(p.get('phases'))
    months = max(int(_val(ph['end_month'])) for ph in phases)
    effort, staffing, complexity, disc_fte, staffed = {}, {}, {}, {}, {}
    for d in in_scope:
        drivers = tcl_list(par(f'model,{d},drivers')[0])
        mult, mult_s = num(f'model,node,{node},{d}')
        pw, ins, score, sc_ins = 0.0, [], 0.0, []
        for dr in drivers:
            cnt_leaf = p['drivers'][d][dr]
            cnt = float(_val(cnt_leaf))
            f, fs = num(f'model,{d},{dr},pw_per_unit')
            unit = par(f'model,{d},{dr},unit')[0]
            pw += cnt * f
            ins += [{'name': f'{dr} ({unit})', 'value': cnt, 'source': cnt_leaf['source']},
                    {'name': f'pw per {unit}', 'value': f, 'source': fs}]
            cw, cws = num(f'model,complexity,{d},{dr}')
            score += cnt * cw
            sc_ins.append({'name': dr, 'value': cnt, 'weight': cw, 'source': cws})
        pm = pw * mult / wpm
        effort[d] = pm
        line('effort', f'{d} effort', round(pm, 2), 'person-months',
             f'sum(driver * pw_per_unit) * node multiplier / weeks_per_month',
             ins + [{'name': f'node {node} multiplier', 'value': mult, 'source': mult_s},
                    {'name': 'weeks per month', 'value': wpm, 'source': wpm_s}], discipline=d)
        lo, md = (float(x) for x in tcl_list(par('model,complexity,thresholds')[0])[:2])
        complexity[d] = {'score': round(score, 2), 'level': 'low' if score <= lo else 'medium' if score <= md else 'high',
                         'drivers': sc_ins}
        act = [ph for ph in phases if d in (_val(ph.get('disciplines')) or [])]
        span = sorted({m for ph in act for m in range(int(_val(ph['start_month'])), int(_val(ph['end_month'])) + 1)})
        if not span:
            die(f'{d} is in scope but no phase lists it as active (phases[].disciplines)')
        mix = tcl_list(par(f'model,{d},role_mix')[0])
        mix_s = par(f'model,{d},role_mix')[1]
        if abs(sum(float(x) for x in mix[1::2]) - 1) > 1e-6:
            die(f'model,{d},role_mix fractions sum to {sum(float(x) for x in mix[1::2])}, not 1')
        # each role's FTE per month rounded up to the staffing step; the staffed
        # plan (not the model effort) is what is priced and licensed
        for role, frac in zip(mix[0::2], mix[1::2]):
            for m in span:
                fte = staff(pm * float(frac) / len(span))
                staffing.setdefault(role, {}).setdefault(m, 0.0)
                staffing[role][m] += fte
                disc_fte.setdefault(d, {}).setdefault(m, 0.0)
                disc_fte[d][m] += fte
        staffed[d] = sum(disc_fte[d].values())
        line('staffing', f'{d} staffed', staffed[d], 'person-months',
             f'per role per month: effort * role share / active months, rounded up to {step:g} FTE',
             [{'name': 'active months', 'value': span, 'source': _lsrc(p.get('phases'), act[0], 'start_month')},
              {'name': 'role mix', 'value': mix, 'source': mix_s}, {'name': 'spread', 'value': spread, 'source': spread_s},
              {'name': 'model effort (person-months)', 'value': round(pm, 2), 'source': {'type': 'computed'}},
              {'name': 'FTE step', 'value': step, 'source': step_s}, {'name': 'rounding', 'value': rmode, 'source': rmode_s}])
    # licences
    lic, lic_lines = {}, {}
    for d, t in (p.get('tools') or {}).items():
        if d not in in_scope:
            continue
        mine = _val(t.get('provided_by')) == 'us'
        eng = disc_fte.get(d, {})                    # engineers of the discipline per month
        active = set(eng)
        for tool in _val(t.get('stack')) or []:
            spe, spe_s = num(f'model,seats_per_engineer,{tool}') if mine else (0, None)
            reg, reg_s = num(f'model,regression_seats,{tool}') if mine else (0, None)
            per = {m: (math.ceil(eng[m] * spe) + int(reg)) if (mine and m in active) else 0 for m in range(1, months + 1)}
            # seats: ceil(engineers * seats_per_engineer) + regression seats, active months only
            seat_months = sum(per.values())
            cost = 0.0
            ins = [{'name': 'provided by', 'value': _val(t.get('provided_by')), 'source': t['provided_by']['source']}]
            if mine:
                c, cs = num(f'license,{tool},cost_per_seat_year')
                cost = seat_months * c / 12
                ins += [{'name': 'seats per engineer', 'value': spe, 'source': spe_s},
                        {'name': 'regression seats', 'value': reg, 'source': reg_s},
                        {'name': 'cost per seat-year', 'value': c, 'source': cs}]
            key = tool if tool not in lic else f'{tool} ({d})'
            lic[key] = {'discipline': d, 'provided_by': _val(t.get('provided_by')), 'per_month': per,
                         'seat_months': seat_months, 'cost': round(cost, 2),
                         'cost_per_seat_year': c if mine else 0}
            lic_lines[key] = line('licence', f'{tool} ({d})', round(cost, 2), 'currency',
                                   'seat-months * cost_per_seat_year / 12' if mine else 'customer-provided: 0', ins,
                                   seat_months=seat_months)
    # compute
    comp = []
    bleaf = (p.get('design') or {}).get('blocks') or {}
    blocks = _val(bleaf) or []                    # [{name, kcells}] — one sourced value
    cpt = p.get('compute') or {}
    flows = sorted(_val(cpt.get('flows')) or []) if _val(cpt.get('in_scope')) is True else []
    tot_ch = tot_gh = 0.0
    if blocks:
        for f in flows:
            ch, chs = num(f'model,compute,{f},core_hours_per_kcell')
            gh, ghs = num(f'model,compute,{f},gb_hours_per_kcell')
            it, its = num(f'model,compute,{f},iterations')
            for b in blocks:
                kc = float(b['kcells'])
                comp.append({'flow': f, 'block': b['name'], 'core_hours': kc * ch * it, 'gb_hours': kc * gh * it})
                tot_ch += kc * ch * it
                tot_gh += kc * gh * it
                line('compute', f'{f} {b["name"]}', round(kc * ch * it, 2), 'core-hours',
                     'kcells * core_hours_per_kcell * iterations',
                     [{'name': 'kcells', 'value': kc, 'source': bleaf.get('source')},
                      {'name': 'core-h per kcell', 'value': ch, 'source': chs},
                      {'name': 'gb-h per kcell', 'value': gh, 'source': ghs},
                      {'name': 'iterations', 'value': it, 'source': its}], gb_hours=round(kc * gh * it, 2))
    # finances
    lab_rows = []
    for role, per in staffing.items():
        region = _val(p['staffing'][role])
        rate, rs = num(f'rate,{role},{region}')
        pmo = round(sum(per.values()), 3)            # the stated person-months price the labour
        lab_rows.append({'role': role, 'region': region, 'person_months': pmo, 'rate': rate,
                         'cost': round(pmo * rate, 2),
                         'line': line('labour', f'{role} ({region})', round(pmo * rate, 2), 'currency',
                                      'person-months * rate', [{'name': 'person-months', 'value': round(pmo, 3),
                                                                'source': {'type': 'computed', 'see': 'effort'}},
                                                               {'name': 'rate', 'value': rate, 'source': rs}])})
    cc, ccs = (num('compute,cost_per_core_hour') if comp else (0, None))
    gc, gcs = (num('compute,cost_per_gb_hour') if comp else (0, None))
    compute_cost = tot_ch * cc + tot_gh * gc
    if comp:
        line('compute_cost', 'compute', round(compute_cost, 2), 'currency', 'core-h * rate + GB-h * rate',
             [{'name': 'core-hours', 'value': round(tot_ch, 2), 'source': {'type': 'computed'}},
              {'name': 'cost per core-hour', 'value': cc, 'source': ccs},
              {'name': 'GB-hours', 'value': round(tot_gh, 2), 'source': {'type': 'computed'}},
              {'name': 'cost per GB-hour', 'value': gc, 'source': gcs}])
    ip_rows = []
    for i in p.get('ip') or []:
        srcg = _val(i.get('sourcing'))
        cost = float(_val(i.get('cost'))) if srcg in ('buy', 'internal') else 0.0
        ip_rows.append({'name': i['name'], 'sourcing': srcg, 'cost': cost,
                        'line': line('ip', i['name'], cost, 'currency', 'IP cost' if cost else f'{srcg}: no cost to us',
                                     [{'name': 'sourcing', 'value': srcg, 'source': i['sourcing']['source']}] +
                                     ([{'name': 'cost', 'value': cost, 'source': i['cost']['source']}] if cost else []))})
    labour = sum(r['cost'] for r in lab_rows)
    licences = sum(x['cost'] for x in lic.values())
    ipc = sum(r['cost'] for r in ip_rows)
    subtotal = labour + licences + compute_cost + ipc
    cont, conts = num('contingency_pct')
    cost = subtotal * (1 + cont / 100)
    mode, modes = par('price_mode')
    mg, mgs = num('margin_pct')
    if mode == 'markup':
        price = cost * (1 + mg / 100)
    elif mode == 'margin':
        price = cost / (1 - mg / 100)
    else:
        die(f'price_mode = {mode!r}: markup | margin')
    cur = par('currency')[0]
    fin = {'currency': cur, 'labour': round(labour, 2), 'licences': round(licences, 2), 'compute': round(compute_cost, 2),
           'ip': round(ipc, 2), 'subtotal': round(subtotal, 2), 'contingency_pct': cont,
           'cost': round(cost, 2), 'price_mode': mode, 'margin_pct': mg, 'price': round(price, 2)}
    line('finance', 'price', fin['price'], cur, f'(subtotal * (1 + contingency%)) {"* (1 + margin%)" if mode == "markup" else "/ (1 - margin%)"}',
         [{'name': 'subtotal', 'value': fin['subtotal'], 'source': {'type': 'computed'}},
          {'name': 'contingency %', 'value': cont, 'source': conts}, {'name': 'price mode', 'value': mode, 'source': modes},
          {'name': 'margin %', 'value': mg, 'source': mgs}])
    pay = []
    for pm in _list(p.get('payment_milestones')):
        pct = float(_val(pm['pct']))
        pay.append({'name': _val(pm['name']), 'at': _val(pm.get('at')), 'pct': pct, 'amount': round(price * pct / 100, 2),
                    'source': _lsrc(p.get('payment_milestones'), pm, 'pct')})
    if pay and abs(sum(x['pct'] for x in pay) - 100) > 1e-6:
        die(f'payment milestones sum to {sum(x["pct"] for x in pay)}%, not 100%')
    est = {'generated': now(), 'approval': rec, 'node': node, 'months': months,
           'effort_pm': {d: round(v, 2) for d, v in effort.items()},
           'staffed_pm': {d: round(v, 2) for d, v in staffed.items()}, 'fte_step': step,
           'staffing': {r: {str(m): round(v, 3) for m, v in sorted(per.items())} for r, per in staffing.items()},
           'peak_headcount': round(max((sum(per.get(m, 0) for per in staffing.values()) for m in range(1, months + 1)),
                                       default=0), 2),
           'licences': lic, 'compute': {'rows': comp, 'core_hours': round(tot_ch, 2), 'gb_hours': round(tot_gh, 2)},
           'labour': lab_rows, 'ip': ip_rows, 'finance': fin, 'payments': pay, 'complexity': complexity,
           'phases': [{'name': _val(ph['name']), 'start': int(_val(ph['start_month'])), 'end': int(_val(ph['end_month'])),
                       'disciplines': _val(ph.get('disciplines')) or [], 'exits': _val(ph.get('exits')) or []} for ph in phases],
           'lines': lines}
    jsave(os.path.join(w, 'estimates.json'), est)
    print(f'estimate: {sum(effort.values()):.1f} person-months model effort, {sum(staffed.values()):.1f} staffed '
          f'(multiples of {step:g} FTE), peak {est["peak_headcount"]} FTE, {months} months, '
          f'price {cur} {fin["price"]:,.0f} ({len(lines)} lines, each with its sources)')
    return 0


def cmd_estimate_safe(a):
    try:
        return cmd_estimate(a)
    except Missing as e:
        die(f'{e.args[0]} is not set (config / answer / calibration) — rfp.py questions', 3)


# ── verify ──────────────────────────────────────────────────────────────────
def cmd_verify(a):
    w = work(a)
    G = []

    def gate(name, ok, detail):
        G.append({'gate': name, 'status': 'PASS' if ok else 'FAIL', 'detail': detail})

    tr = trace(w)
    gate('trace', tr['verdict'] == 'PASS', f'{tr["requirements"]} requirements, coverage {tr["coverage_pct"]}%, '
         f'{len(tr["issues"])} issue(s)' + (f': {tr["issues"][:3]}' if tr['issues'] else ''))
    gate('crosscheck', bool(tr.get('crosscheck')), 'independent re-extraction diffed' if tr.get('crosscheck')
         else 'no cross-check run (rfp.py trace --crosscheck <independent extraction>)')
    ok, rec = approval_ok(w)
    gate('analysis_approved', ok, f'by {rec["by"]} at {rec["at"]}' if ok else rec)
    cfg = load_config()
    reqs = {r['id']: r for r in jload(os.path.join(w, 'requirements.json')).get('requirements', [])}
    ans = answers(w)
    p = proposal(w)
    bad = [m for pth, leaf in sourced_leaves(p) for m in [check_source(w, pth, leaf, reqs, ans, cfg)] if m]
    gate('provenance', not bad, 'every value has an allowed source' if not bad else '; '.join(bad[:5]))
    q = questions(w)
    gate('questions', not q['questions'], 'no open question' if not q['questions'] else f'{len(q["questions"])} open')
    dflt = [x for x in (yload(os.path.join(w, 'answers.yaml')) or {}).get('answers', []) if x.get('default')]
    dflt = [x for x in dflt if not _superseded(w, x)]
    gate('assumed_defaults', not dflt, 'no assumed defaults' if not dflt else
         f'{len(dflt)} assumed default(s) authorised by {dflt[0]["by"]} — confirm or replace each '
         f'(rfp.py answer --target <field> --value …) before sharing with the customer'),
    est = jload(os.path.join(w, 'estimates.json'), default={})
    if est:
        nos = [l['id'] for l in est['lines'] for i in l['inputs'] if not i.get('source')]
        gate('estimate_basis', not nos, 'every estimate input has a source' if not nos else f'lines without source {nos[:6]}')
        fresh = est.get('approval', {}).get('fingerprint') == (jload(os.path.join(w, 'approval.json'), default={}) or {}).get('fingerprint')
        cur = fresh and os.path.getmtime(os.path.join(w, 'estimates.json')) >= os.path.getmtime(os.path.join(w, 'proposal.yaml'))
        gate('estimate_current', cur, 'estimates newer than the proposal and its approval' if cur
             else 'the proposal or its approval changed after the estimate — re-run rfp.py estimate')
        f = est['finance']
        rec_ok = abs(f['labour'] + f['licences'] + f['compute'] + f['ip'] - f['subtotal']) < 0.05
        gate('totals', rec_ok, 'cost build-up adds up' if rec_ok else 'subtotal != parts')
    else:
        gate('estimate_basis', False, 'no estimates.json (rfp.py estimate)')
    cp = os.path.join(w, 'compliance.json')
    if os.path.isfile(cp):
        comp = {c['req']: c for c in jload(cp).get('items', [])}
        miss = [r for r in reqs if r not in comp]
        badm = [r for r, x in reqs.items() if x['level'] == 'must' and comp.get(r, {}).get('status') not in
                ('comply', 'exception')]
        lids = {l['id'] for l in est.get('lines', [])}
        badc = [c['req'] for c in comp.values() for k in c.get('commits', []) if k not in lids]
        gate('compliance', not miss and not badm and not badc,
             'every requirement answered; musts comply or stated exception; commitments trace to estimates'
             if not (miss or badm or badc) else f'unanswered {miss[:5]}; musts not comply/exception {badm[:5]}; '
                                                 f'commitments without estimate line {badc[:5]}')
    else:
        gate('compliance', False, 'compliance.json missing (SKILL.md step A6)')
    rm = os.path.join(w, 'out', 'render_manifest.json')
    if os.path.isfile(rm):
        sys.path.insert(0, os.path.dirname(__file__))
        import rfp_render
        try:
            probs = rfp_render.reconcile(w)
        except SystemExit:                      # the renderer refuses (e.g. approval voided) — report, don't stop
            probs = ['outputs cannot be checked: approval / estimate not current (see the gates above)']
        gate('outputs', not probs, 'html / pptx / xlsx / csv carry the estimate totals, no placeholder text'
             if not probs else '; '.join(probs[:6]))
    else:
        gate('outputs', False, 'not rendered (rfp_render.py --work W)')
    bad_g = [g for g in G if g['status'] == 'FAIL']
    jsave(os.path.join(w, 'verify.json'), {'gates': G, 'verdict': 'FAIL' if bad_g else 'PASS', 'checked': now()})
    for g in G:
        print(f'  {g["status"]:4s} {g["gate"]:18s} {g["detail"]}')
    print(f'verify: {"FAIL" if bad_g else "PASS"}')
    return 1 if bad_g else 0


def _superseded(w, rec):
    """a default answer later replaced by a non-default answer for the same target"""
    later = [x for x in (yload(os.path.join(w, 'answers.yaml')) or {}).get('answers', [])
             if x['target'] == rec['target'] and int(x['id'][1:]) > int(rec['id'][1:])]
    return any(not x.get('default') for x in later)


def assumed_defaults(w):
    return [x for x in (yload(os.path.join(w, 'answers.yaml')) or {}).get('answers', [])
            if x.get('default') and not _superseded(w, x)]


def cmd_kickoff_spec(a):
    w = work(a)
    ctx = jload(os.path.join(w, 'ctx.json'))
    p = proposal(w)
    est = jload(os.path.join(w, 'estimates.json'))
    spec = {'project': ctx['rfp_id'].lower(), 'customer': ctx['customer'], 'technology': ctx['node'],
            'phases': [ph['name'] for ph in est['phases']],
            'phase_exits': {ph['name']: ph['exits'] for ph in est['phases']},
            'hierarchy': [b['name'] for b in _val((p.get('design') or {}).get('blocks')) or []],
            'tools': {d: _val(t.get('stack')) for d, t in (p.get('tools') or {}).items()},
            'note': 'from rfp2proposal — the project-kickoff skill asks for everything else'}
    jsave(os.path.join(w, 'kickoff_spec.json'), spec)
    print(f'{w}/kickoff_spec.json')
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('intake')
    p.add_argument('--customer', required=True)
    p.add_argument('--rfp-id', required=True)
    p.add_argument('--node', required=True)
    p.add_argument('--files', nargs='+', required=True)
    p.add_argument('--work-root', help='proposals area when proposal(root) is not set (asked of the user)')
    p.add_argument('--force', action='store_true')
    p = sub.add_parser('extract')
    p.add_argument('--work', required=True)
    p.add_argument('--list', action='store_true')
    p.add_argument('--section')
    p = sub.add_parser('trace')
    p.add_argument('--work', required=True)
    p.add_argument('--crosscheck')
    for n in ('analysis', 'calibrate', 'estimate', 'verify', 'kickoff-spec'):
        sub.add_parser(n).add_argument('--work', required=True)
    p = sub.add_parser('questions')
    p.add_argument('--work', required=True)
    p.add_argument('--form', action='store_true', help='write answers_form.yaml to fill in')
    p = sub.add_parser('approve')
    p.add_argument('--work', required=True)
    p.add_argument('--note')
    p = sub.add_parser('answer')
    p.add_argument('--work', required=True)
    p.add_argument('--q')
    p.add_argument('--form', help='record every filled answer of an answers_form.yaml')
    p.add_argument('--target', help='correct a field already answered (new answer supersedes the old)')
    g = p.add_mutually_exclusive_group()
    g.add_argument('--value')
    g.add_argument('--customer', help='a clarification only the customer can answer (no value is set)')
    a = ap.parse_args()
    return {'intake': cmd_intake, 'extract': cmd_extract, 'trace': cmd_trace, 'analysis': cmd_analysis,
            'approve': cmd_approve, 'questions': cmd_questions, 'answer': cmd_answer, 'calibrate': cmd_calibrate,
            'estimate': cmd_estimate_safe, 'verify': cmd_verify, 'kickoff-spec': cmd_kickoff_spec}[a.cmd](a)


if __name__ == '__main__':
    sys.exit(main())
