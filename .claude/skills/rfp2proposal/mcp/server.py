#!/usr/bin/env python3
"""cbflow-rfp2proposal — MCP server of the rfp2proposal skill (stdio).

Coarse tools over scripts/rfp.py and scripts/rfp_render.py (both unchanged —
called through their functions with stdout / stderr captured). Every number
is computed by rfp.py; the provenance rules hold: every value is rfp (verbatim
quote) / user (recorded answer, who + when) / config / history; anything else
is a question for the user. Results stay small; the big parts behind a handle.

  intake     (confirm) copy the RFP files (sha256) into <root>/<customer>/<rfp_id>, extract the text
  read_rfp   the section index, or sections' text paged (several sections per call)
  save       write requirements.json / proposal.yaml / compliance.json / crosscheck.json (whole file, or
             proposal leaves by path) + the check that file feeds (trace / provenance / compliance);
             user-sourced values are refused here (they go through answer)
  analysis   trace + analysis.md / .html -> compact summary, IP options from the pool; approve=true
             (confirm) records the user's approval with its fingerprint
  questions  the open questions, grouped by topic, one batch at a time
  answer     (confirm) record answers (who / when) or customer clarifications, applied to the proposal
  estimate   calibrate (measured history) + the deterministic estimate -> headline, build-up, payments
  finish     render the outputs + every verify gate (+ kickoff spec on a win)
"""
import argparse
import contextlib
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(HERE)
ROOT = os.path.realpath(os.path.join(SK, '..', '..', '..'))
sys.path[:0] = [os.path.join(ROOT, 'global', 'utils', 'mcp'), os.path.join(SK, 'scripts')]

from skill_mcp import SkillServer, ToolError, contained, short, confirm_or_preview, CONFIRM_SCHEMA  # noqa: E402
import rfp  # noqa: E402

srv = SkillServer('cbflow-rfp2proposal')
FILES = ('requirements.json', 'proposal.yaml', 'compliance.json', 'crosscheck.json')
WORK = {'work': {'type': 'string', 'description': 'proposal work dir <proposal(root)>/<customer>/<rfp_id>'}}


# ── helpers ────────────────────────────────────────────────────────────────
def _quiet(fn, *a, **k):
    """Call an rfp.py function; its prints are returned, die() / sys.exit(!=0) becomes a ToolError
    carrying what it printed to stderr."""
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rv = fn(*a, **k)
    except SystemExit as e:
        if e.code in (None, 0):
            return 0, out.getvalue()
        msg = (err.getvalue().strip() or out.getvalue().strip() or f'exit {e.code}').replace('rfp: ', '', 1)
        raise ToolError(msg[-1500:])
    return rv, out.getvalue()


def _work(w):
    d = contained(w)
    if not os.path.isfile(os.path.join(d, 'ctx.json')):
        raise ToolError(f'{d}: not a proposal work dir (intake first)')
    return d


def _ns(w, **k):
    return argparse.Namespace(work=w, **k)


def _user_leaves(p):
    """{path: value} of every user-sourced leaf (recorded answers) of a proposal"""
    return {pth: json.dumps(leaf.get('value'), sort_keys=True, default=str)
            for pth, leaf in rfp.sourced_leaves(p or {})
            if isinstance(leaf.get('source'), dict) and leaf['source'].get('type') == 'user'}


def _provenance(w):
    cfg, _ = _quiet(rfp.load_config)
    reqs = {r['id']: r for r in rfp.jload(os.path.join(w, 'requirements.json'), default={}).get('requirements', [])}
    ans = rfp.answers(w)
    p = rfp.yload(os.path.join(w, 'proposal.yaml')) or {}
    bad = [m for pth, leaf in rfp.sourced_leaves(p) for m in [rfp.check_source(w, pth, leaf, reqs, ans, cfg)] if m]
    unknown = [pth for pth, _ in rfp._missing_leaves(p)]
    return bad, unknown


def _trace_res(tr):
    return {'verdict': tr['verdict'], 'requirements': tr['requirements'],
            'sections_mapped': f"{tr['mapped']}/{tr['sections']}", 'coverage_pct': tr['coverage_pct'],
            'issues': tr['issues'][:15], 'more_issues': max(0, len(tr['issues']) - 15),
            'crosscheck': ({'missing_in_primary': len(tr['crosscheck'].get('missing_in_primary', [])),
                            'level_differences': len(tr['crosscheck'].get('level_differences', []))}
                           if tr.get('crosscheck') else 'not run')}


def _approval(w):
    ok, rec = rfp.approval_ok(w)
    return {'approved': True, 'by': rec['by'], 'at': rec['at'], 'fingerprint': rec['fingerprint']} if ok else \
        {'approved': False, 'why': rec}


# ── intake ─────────────────────────────────────────────────────────────────
@srv.tool('intake', 'Copy the RFP file(s) (sha256) into <proposal(root)>/<customer>/<rfp_id> and extract the text; '
          'returns the section index. Without confirm: the preview. Confirm the NDA allows sending the RFP first.',
          dict({'customer': {'type': 'string'}, 'rfp_id': {'type': 'string'}, 'node': {'type': 'string'},
                'files': {'type': 'array', 'items': {'type': 'string'}},
                'work_root': {'type': 'string', 'description': 'only when proposal(root) is not set (the user names it)'},
                'force': {'type': 'boolean', 'description': 're-intake an existing work dir (keeps answers.yaml)'}},
               **CONFIRM_SCHEMA), required=['customer', 'rfp_id', 'node', 'files'])
def intake(a):
    files = [contained(f) for f in a['files']]
    cfg, _ = _quiet(rfp.load_config)
    root = a.get('work_root') or (cfg['root'][0] if 'root' in cfg else None)
    if not root:
        raise ToolError('proposal(root) is not set in rate_card.tcl — ask the user where proposals live '
                        '(config-manager sets it, or pass work_root)')
    w = os.path.join(contained(root, must_exist=False), a['customer'], a['rfp_id'])
    node = a['node']
    pv = confirm_or_preview(a, {
        'work_dir': w, 'exists': os.path.isfile(os.path.join(w, 'ctx.json')),
        'files': [{'file': f, 'bytes': os.path.getsize(f)} for f in files],
        'node': node, 'cbflow_tech': os.path.isdir(os.path.join(ROOT, 'global', 'config', 'tech', node)),
        'estimate_model_node': any(k.startswith(f'model,node,{node},') for k in cfg),
        'then': 'extract the text per page / section (rfp_text.json)',
        'confidentiality': 'the RFP is customer data sent to the model — the user confirms the NDA allows it'})
    if pv:
        return pv
    ns = argparse.Namespace(customer=a['customer'], rfp_id=a['rfp_id'], node=node, files=files,
                            work_root=a.get('work_root'), force=bool(a.get('force')))
    _, out = _quiet(rfp.cmd_intake, ns)
    _quiet(rfp.cmd_extract, _ns(w, list=False, section=None))
    idx = rfp.jload(os.path.join(w, 'rfp_text.json'))['sections']
    return {'work': w, 'intake': [l.strip() for l in out.splitlines() if l.strip() and not l.startswith('next:')],
            'sections': [f"{s['id']} p{s['page']} {s['words']}w {s['title'][:70]}" for s in idx],
            'next': 'read_rfp(work, sections=[...]) every section, then save requirements.json'}


# ── read_rfp ───────────────────────────────────────────────────────────────
@srv.tool('read_rfp', 'The RFP section index, or the text of sections (verbatim, paged by characters). Read every '
          'section before writing requirements.json.',
          dict(WORK, sections={'type': 'array', 'items': {'type': 'string'}, 'description': 'e.g. ["S3","S4"]; omit for the index'},
               offset={'type': 'integer', 'description': 'character offset into the joined text (paging)'},
               limit={'type': 'integer', 'description': 'characters (default 4500)'}),
          required=['work'])
def read_rfp(a):
    w = _work(a['work'])
    tp = os.path.join(w, 'rfp_text.json')
    if not os.path.isfile(tp):
        _quiet(rfp.cmd_extract, _ns(w, list=False, section=None))
    d = rfp.jload(tp)
    secs = {s['id']: s for s in d['sections']}
    if not a.get('sections'):
        return {'files': [f['name'] for f in d['files']], 'pages': sum(len(f['pages']) for f in d['files']),
                'n_sections': len(d['sections']), 'words': sum(s['words'] for s in d['sections']),
                'sections': [f"{s['id']} p{s['page']} {s['words']}w {s['title'][:70]}" for s in d['sections']]}
    bad = [s for s in a['sections'] if s not in secs]
    if bad:
        raise ToolError(f'no section {bad}; sections S1..S{len(secs)}')
    text = '\n\n'.join(f"== {secs[s]['id']} {secs[s]['title']} ({secs[s]['file']} p{secs[s]['page']})\n{secs[s]['text']}"
                       for s in a['sections'])
    off, lim = int(a.get('offset') or 0), int(a.get('limit') or 4500)
    return {'text': text[off:off + lim], 'offset': off, 'chars': len(text),
            'more': off + lim < len(text), 'next_offset': off + lim if off + lim < len(text) else None}


# ── save ───────────────────────────────────────────────────────────────────
@srv.tool('save', 'Write requirements.json / proposal.yaml / compliance.json / crosscheck.json (whole content, or '
          'proposal leaves via set) and run the check it feeds. User-sourced values are refused (use answer).',
          dict(WORK, file={'type': 'string', 'enum': list(FILES)},
               content={'type': 'string', 'description': 'the whole file (JSON / YAML text)'},
               set={'type': 'object', 'description': 'proposal.yaml only: {"design.target_frequency_mhz": {"value":…, "source":{…}}}'}),
          required=['work', 'file'])
def save(a):
    w = _work(a['work'])
    f = a['file']
    path = os.path.join(w, f)
    if bool(a.get('content')) == bool(a.get('set')):
        raise ToolError('give exactly one of content / set')
    if a.get('set') and f != 'proposal.yaml':
        raise ToolError('set applies to proposal.yaml only')
    import yaml
    if f == 'proposal.yaml':
        cur = rfp.yload(path) or {}
        if a.get('set'):
            new = json.loads(json.dumps(cur))
            for pth, leaf in a['set'].items():
                if pth.split('.')[0].split('[')[0] in ('overrides', 'clarifications'):
                    raise ToolError(f'{pth}: written only by answer (recorded user answers)')
                if not isinstance(leaf, dict) or 'value' not in leaf:
                    raise ToolError(f'{pth}: a leaf is {{value, source}} (or {{value: null, note}})')
                try:
                    _quiet(rfp._set_path, new, pth, leaf)
                except (KeyError, IndexError, TypeError) as e:
                    raise ToolError(f'{pth}: cannot set ({type(e).__name__} {e})')
        else:
            try:
                new = yaml.safe_load(a['content'])
            except yaml.YAMLError as e:
                raise ToolError(f'proposal.yaml does not parse: {str(e)[:300]}')
            if not isinstance(new, dict):
                raise ToolError('proposal.yaml must be a mapping')
        before, after = _user_leaves(cur), _user_leaves(new)
        forged = sorted(k for k in after if before.get(k) != after[k])
        if forged or (cur.get('overrides') or {}) != (new.get('overrides') or {}) or \
                (cur.get('clarifications') or []) != (new.get('clarifications') or []):
            raise ToolError('user-sourced values, overrides and clarifications change only through answer '
                            f'(recorded who / when): {forged[:8] or "overrides / clarifications"}')
        voids = os.path.isfile(os.path.join(w, 'approval.json'))
        rfp.ysave(path, new)
        bad, unknown = _provenance(w)
        out = {'saved': f, 'provenance_problems': bad[:12], 'more': max(0, len(bad) - 12),
               'unknown_values': len(unknown), 'unknown_sample': unknown[:10]}
        if voids:
            out['approval'] = _approval(w)
        out['next'] = 'analysis(work) for the user to approve or correct' if not bad else 'fix the provenance problems'
        return out
    try:
        obj = json.loads(a['content'])
    except ValueError as e:
        raise ToolError(f'{f} does not parse as JSON: {e}')
    if f == 'requirements.json' and not isinstance(obj.get('requirements'), list):
        raise ToolError('requirements.json needs requirements[] (id, section, page, quote, category, discipline, level, quantities)')
    if f == 'compliance.json' and not isinstance(obj.get('items'), list):
        raise ToolError('compliance.json needs items[] ({req, status, response, section, commits})')
    if f == 'crosscheck.json' and not isinstance(obj.get('requirements'), list):
        raise ToolError('crosscheck.json needs requirements[] ({id, section, quote, level})')
    if f == 'requirements.json' and os.path.isfile(path):
        old = rfp.jload(path)
        for k in ('crosscheck', 'crosscheck_dismissed'):       # trace / the user's decisions stay
            if k in old and k not in obj:
                obj[k] = old[k]
    rfp.jsave(path, obj)
    if f in ('requirements.json', 'crosscheck.json'):
        tr, _ = _quiet(rfp.trace, w, 'crosscheck.json' if f == 'crosscheck.json' else None)
        return {'saved': f, 'trace': _trace_res(tr),
                'next': 'fix and save again until PASS (a missed item: add it, or the user dismisses it)'
                if tr['verdict'] != 'PASS' else 'write proposal.yaml from requirements.json only (save)'}
    # compliance: the verify gate's checks
    reqs = {r['id']: r for r in rfp.jload(os.path.join(w, 'requirements.json'), default={}).get('requirements', [])}
    comp = {c['req']: c for c in obj['items']}
    lids = {l['id'] for l in rfp.jload(os.path.join(w, 'estimates.json'), default={}).get('lines', [])}
    miss = [r for r in reqs if r not in comp]
    badm = [r for r, x in reqs.items() if x['level'] == 'must' and comp.get(r, {}).get('status') not in ('comply', 'exception')]
    badc = [c['req'] for c in comp.values() for k in c.get('commits', []) if k not in lids]
    return {'saved': f, 'compliance': 'PASS' if not (miss or badm or badc) else 'FAIL',
            'unanswered': miss[:10], 'musts_not_comply_or_exception': badm[:10],
            'commits_without_estimate_line': badc[:10]}


# ── analysis (+ approval) ──────────────────────────────────────────────────
def _ip_options(p):
    """open-pool candidates for IP needs that list no options yet (top 3 by the pool's own search)"""
    out = {}
    try:
        sys.path.insert(0, os.path.join(ROOT, 'RTL', 'utils', 'oss'))
        import ip_pool
    except Exception:
        return {}
    stop = {'controller', 'core', 'interface', 'ip', 'block', 'the', 'and', 'with', 'a'}
    for i in p.get('ip') or []:
        if i.get('options'):
            continue
        fn = str(rfp._val(i.get('function')) or i.get('name') or '')
        terms = [t for t in re.findall(r'[a-z0-9]+', fn.lower()) if t not in stop][:4]
        if not terms:
            continue
        ns = argparse.Namespace(terms=terms, category=None, status=None, tier=None, protocol=None, role=None)
        try:
            _, txt = _quiet(ip_pool.cmd_search, ns)
        except (ToolError, Exception):
            continue
        rows = [l.split() for l in txt.splitlines()[1:4] if l.strip() and l != '(none)']
        out[i.get('name')] = [{'name': r[0], 'tier': r[5], 'licence': r[6]} for r in rows if len(r) > 6]
    return out


@srv.tool('analysis', 'Trace + the RFP analysis (analysis.md / .html) as a compact summary for the user to approve '
          'or correct, with open-pool IP options. approve=true + confirm records the user\'s approval (fingerprint).',
          dict(WORK, approve={'type': 'boolean'}, **CONFIRM_SCHEMA), required=['work'])
def analysis(a):
    w = _work(a['work'])
    if a.get('approve'):
        tr = rfp.jload(os.path.join(w, 'trace.json'), default={})      # the preview reads; approve re-traces
        fp, _ = _quiet(rfp.analysis_hash, w)
        pv = confirm_or_preview(a, {'approve': f'the RFP analysis, fingerprint {fp}', 'by': rfp.whoami(),
                                    'trace': f"{tr.get('verdict', 'not run')} (last trace {tr.get('checked', '-')})", 'note': 'the user\'s words go in the approval note',
                                    'effect': 'estimating is allowed; any later change to the requirements or '
                                              'RFP-sourced values voids it'})
        if pv:
            return pv
        _, out = _quiet(rfp.cmd_approve, _ns(w, note=a['reason']))
        return {'approved': out.strip(), 'next': 'questions(work)'}
    try:
        rc, out = _quiet(rfp.cmd_analysis, _ns(w))
    except ToolError as e:
        raise ToolError(str(e))
    tr = rfp.jload(os.path.join(w, 'trace.json'))
    rq = rfp.jload(os.path.join(w, 'requirements.json')).get('requirements', [])
    p = rfp.proposal(w)
    qs = rfp.jload(os.path.join(w, 'questions.json'))['questions']
    by = lambda k: {v: sum(1 for r in rq if r.get(k) == v) for v in sorted({r.get(k) for r in rq})}  # noqa: E731
    sc = p.get('scope') or {}
    design = {k: rfp._val(v) for k, v in (p.get('design') or {}).items() if k != 'blocks'}
    md = open(os.path.join(w, 'analysis.md')).read()
    h, secs = srv.store({'requirements': [f"{r['id']} {r['section']} {r['level']} {r['discipline']} {r['category']}: "
                                          f"{r['quote'][:200]}" for r in rq],
                         'analysis_md': md.splitlines(), 'questions': qs}, ['requirements', 'analysis_md', 'questions'])
    return {'trace': _trace_res(tr), 'work': w, 'files': 'analysis.md, analysis.html',
            'requirements': {'total': len(rq), 'by_level': by('level'), 'by_discipline': by('discipline'),
                             'by_category': by('category')},
            'summary': str(rfp._val(p.get('summary')) or '')[:600],
            'scope': {d: [rfp._val((sc.get(d) or {}).get('in_scope')), rfp._val((sc.get(d) or {}).get('flows'))]
                      for d in rfp.DISCIPLINES},
            'design': {k: (str(v)[:80] if v is not None else None) for k, v in list(design.items())[:15]},
            'blocks': len(rfp._val((p.get('design') or {}).get('blocks')) or []),
            'ip': {i.get('name'): rfp._val(i.get('sourcing')) for i in p.get('ip') or []},
            'ip_options_found': _ip_options(p),
            'phases': [f"{rfp._val(ph.get('name'))} m{rfp._val(ph.get('start_month'))}-{rfp._val(ph.get('end_month'))}"
                       for ph in rfp._list(p.get('phases'))],
            'not_in_rfp_questions': len(qs), 'fingerprint': rfp.analysis_hash(w), 'approval': _approval(w),
            'handle': h, 'sections': secs,
            'next': 'show the user this summary + the analysis.html path; they approve (analysis approve=true, '
                    'confirm) or correct (save / answer, then analysis again)'}


# ── questions ──────────────────────────────────────────────────────────────
@srv.tool('questions', 'Open questions (everything the RFP / configs do not state), grouped by topic; returns one '
          'batch. Ask the user in batches by topic, quoting the RFP context.',
          dict(WORK, topic={'type': 'string', 'description': 'only this topic (default: the first topic with questions)'},
               limit={'type': 'integer', 'description': 'questions in the batch (default 12)'}), required=['work'])
def questions(a):
    w = _work(a['work'])
    q, _ = _quiet(rfp.questions, w)
    qs = q['questions']
    by = {}
    for x in qs:
        by.setdefault(x['topic'], []).append(x)
    if not qs:
        return {'open': 0, 'next': 'estimate(work)'}
    t = a.get('topic') or next(iter(by))
    if t not in by:
        raise ToolError(f'no open question in topic {t}; topics {list(by)}')
    lim = int(a.get('limit') or 12)
    reqs = {r['id']: r for r in rfp.jload(os.path.join(w, 'requirements.json')).get('requirements', [])}
    batch = []
    for x in by[t][:lim]:
        it = {'id': x['id'], 'q': x['question'], 'target': x['target']}
        if x['kind'] != 'proposal':
            it['kind'] = x['kind']           # config: owner key, or a one-off value for this proposal
        if x.get('context'):
            it['context'] = x['context']
        batch.append(it)
    return {'open': len(qs), 'topics': {k: len(v) for k, v in by.items()}, 'topic': t, 'batch': batch,
            'more_in_topic': max(0, len(by[t]) - lim),
            'rule': 'no guesses: every value comes from the user (answer) or an owner-set config key; '
                    'kind=config: the owner sets it (config-manager) or the user gives a one-off value'}


# ── answer ─────────────────────────────────────────────────────────────────
@srv.tool('answer', 'Record the user\'s answers (who / when) and apply them to the proposal: per item q (a question '
          'id) or target (a correction), with value or customer (a clarification only the customer can give).',
          dict(WORK, answers={'type': 'array', 'items': {'type': 'object', 'properties': {
              'q': {'type': 'string'}, 'target': {'type': 'string'}, 'value': {},
              'customer': {'type': 'string'}, 'default': {'type': 'boolean',
                                                          'description': 'an assumed default the user authorised (flagged until confirmed)'}}}},
               **CONFIRM_SCHEMA), required=['work', 'answers'])
def answer(a):
    w = _work(a['work'])
    qp = os.path.join(w, 'questions.json')
    qs = {q['id']: q for q in rfp.jload(qp, default={'questions': []})['questions']}
    todo = []
    for x in a['answers']:
        if x.get('q'):
            q = qs.get(x['q'])
            if not q:
                raise ToolError(f'{x["q"]} not in questions.json — call questions(work) first')
        elif x.get('target'):
            if 'value' not in x:
                raise ToolError('a target correction needs value')
            t = x['target']
            q = {'question': f'correction of {t}', 'target': t, 'kind': 'config' if ',' in t and '.' not in t else 'proposal'}
        else:
            raise ToolError('each answer needs q or target')
        if ('value' in x) == bool(x.get('customer')):
            raise ToolError(f'{x.get("q") or x.get("target")}: give exactly one of value / customer')
        val = x.get('value')
        if isinstance(val, str):
            try:
                val = json.loads(val)
            except ValueError:
                pass
        todo.append((q, val, x.get('customer'), bool(x.get('default'))))
    pv = confirm_or_preview(a, {'by': rfp.whoami(), 'record': [
        {'target': q['target'], 'question': q['question'][:160], 'kind': q['kind'],
         **({'customer_clarification': c} if c else {'value': v}), **({'ASSUMED_DEFAULT': True} if d else {})}
        for q, v, c, d in todo],
        'note': 'answers.yaml + proposal.yaml; a customer clarification leaves the question open; an assumed '
                'default fails verify (assumed_defaults) until confirmed or replaced'})
    if pv:
        return pv
    done = []
    for q, v, c, d in todo:
        _, out = _quiet(rfp._record, w, q, v, c, d)
        done.append(out.strip())
    left, _ = _quiet(rfp.questions, w)
    return {'recorded': done, 'still_open': len(left['questions']),
            'approval': _approval(w) if os.path.isfile(os.path.join(w, 'approval.json')) else 'not approved yet'}


# ── estimate ───────────────────────────────────────────────────────────────
@srv.tool('estimate', 'Calibrate compute from measured runs, then the deterministic estimate (refused while the '
          'analysis is unapproved or a question is open): headline, cost build-up, licences, payments.',
          dict(WORK, calibrate={'type': 'boolean', 'description': 'run calibrate first (default true)'}), required=['work'])
def estimate(a):
    w = _work(a['work'])
    cal = []
    if a.get('calibrate', True):
        _, out = _quiet(rfp.cmd_calibrate, _ns(w))
        cal = [l.strip() for l in out.splitlines() if l.strip()]
    _, out = _quiet(rfp.cmd_estimate_safe, _ns(w))
    e = rfp.jload(os.path.join(w, 'estimates.json'))
    f = e['finance']
    h, secs = srv.store({'lines': e['lines'], 'staffing': e['staffing'], 'licences': e['licences'],
                         'compute_rows': e['compute']['rows'], 'labour': e['labour'], 'calibration': cal},
                        ['lines', 'staffing', 'licences', 'compute_rows', 'labour', 'calibration'])
    return {'estimate': out.strip(), 'months': e['months'], 'effort_pm': e['effort_pm'], 'staffed_pm': e['staffed_pm'],
            'peak_fte': e['peak_headcount'], 'finance': f,
            'licences': {k: [v['seat_months'], v['cost']] for k, v in list(e['licences'].items())[:12]},
            'compute': {'core_hours': e['compute']['core_hours'], 'gb_hours': e['compute']['gb_hours']},
            'ip': {r['name']: [r['sourcing'], r['cost']] for r in e['ip']},
            'payments': [f"{p['name']} {p['pct']}% {f['currency']} {p['amount']:,.0f}" for p in e['payments']],
            'complexity': {d: c['level'] for d, c in e['complexity'].items()},
            'calibration_usable': [l for l in cal if l.startswith('USABLE')][:6], 'calibration_lines': len(cal),
            'handle': h, 'sections': secs,
            'next': 'write compliance.json (save) — every requirement answered, commitments cite estimate lines'}


# ── finish ─────────────────────────────────────────────────────────────────
@srv.tool('finish', 'Render the outputs (HTML internal / customer, SmartSoC decks, workbook, compliance CSV), then '
          'every verify gate -> PASS / FAIL table. kickoff=true also writes the kickoff spec (on a win).',
          dict(WORK, render={'type': 'boolean', 'description': 'default true'},
               kickoff={'type': 'boolean'}), required=['work'])
def finish(a):
    w = _work(a['work'])
    out = {}
    if a.get('render', True):
        import rfp_render
        files, _ = _quiet(rfp_render.render, w)
        probs, _ = _quiet(rfp_render.reconcile, w)
        out['outputs'] = {k: (os.path.relpath(v, w) if isinstance(v, str) else v) for k, v in files.items()}
        out['reconcile'] = 'PASS' if not probs else probs[:8]
    try:
        _quiet(rfp.cmd_verify, _ns(w))
    except ToolError:
        pass                                         # verify exits 1 on FAIL; the table is in verify.json
    v = rfp.jload(os.path.join(w, 'verify.json'))
    out['verify'] = v['verdict']
    out['gates'] = [f"{g['status']} {g['gate']}: {g['detail'][:220]}" for g in v['gates']]
    dflt = rfp.assumed_defaults(w)
    if dflt:
        out['assumed_defaults'] = {'count': len(dflt), 'targets': [x['target'] for x in dflt[:15]],
                                   'fix': 'answer(target=<field>, value=…) with the user\'s confirmed value'}
    if a.get('kickoff'):
        _quiet(rfp.cmd_kickoff_spec, _ns(w))
        out['kickoff_spec'] = short(os.path.join(w, 'kickoff_spec.json'))
    out['next'] = ('chip lead reviews the internal page / deck; sending to the customer is the user\'s action'
                   if v['verdict'] == 'PASS' else 'fix the FAIL gates (at most 3 rounds), never edit output numbers by hand')
    return out


if __name__ == '__main__':
    srv.serve()
