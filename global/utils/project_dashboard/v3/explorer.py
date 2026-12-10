"""Full chip · Explorer tab: the fullchip-explorer skill's plans, read-only.

The skill (.claude/skills/fullchip-explorer) writes one work dir per exploration,
<project(workarea_path)>/<top>/fce/<n>/:
  plan.json               die / core, ranked candidates (placement, scores, rules), recommended
  connectivity.json       buses between children / top IO (bits, weight, criticality)
  pins_<c>.json           per-block pin groups + re-pin list of candidate c
  timing_<c>.json         per-bus route length / delay / slack / verdict of candidate c
  feedthroughs_<c>.json   feedthrough proposals of candidate c
Nothing here writes or launches: applying a plan is the skill's gated `apply` / `probe_run`.
"""
import glob
import json
import os
import re

import dash_config

_N = re.compile(r'^\d{1,6}$')


def _root(project, top):
    wa = dash_config.project_value(project, 'workarea_path') or ''
    return os.path.join(wa, top, 'fce') if wa and top else ''


def _load(path):
    try:
        with open(path) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def runs(project, top):
    """[{n, at, recommended, candidates}] newest first — work dirs holding a plan.json."""
    root = _root(project, top)
    out = []
    for d in glob.glob(os.path.join(root, '*')):
        n = os.path.basename(d)
        pj = os.path.join(d, 'plan.json')
        if not _N.match(n) or not os.path.isfile(pj):
            continue
        plan = _load(pj) or {}
        out.append({'n': n, 'at': os.path.getmtime(pj), 'recommended': plan.get('recommended', ''),
                    'candidates': len(plan.get('candidates') or [])})
    return sorted(out, key=lambda r: r['at'], reverse=True)


def _cand_id(c, i):
    return c.get('id') or c.get('name') or (chr(ord('A') + i) if c.get('family') != 'current' else 'current')


def view(project, top, n=None, cand=None):
    """The selected exploration and candidate, trimmed for the page; None when there is none."""
    rs = runs(project, top)
    if not rs:
        return {'runs': [], 'dir': _root(project, top)}
    n = n if any(r['n'] == n for r in rs) else rs[0]['n']
    d = os.path.join(_root(project, top), n)
    plan = _load(os.path.join(d, 'plan.json')) or {}
    cands = []
    for i, c in enumerate(plan.get('candidates') or []):
        t = c.get('timing') or {}
        cands.append({'id': _cand_id(c, i), 'family': c.get('family', ''), 'variant': c.get('variant', ''),
                      'order': c.get('order', []), 'placement': c.get('placement', {}), 'wwl': c.get('wwl'),
                      'fails': t.get('fails'), 'worst_slack': t.get('worst_slack'), 'failing': t.get('failing', []),
                      'overflow': c.get('overflow_cells'), 'free_logic_um2': c.get('free_logic_um2'),
                      'rules': c.get('rules', [])})
    rec = plan.get('recommended', '')
    ids = [c['id'] for c in cands]
    cand = cand if cand in ids else (rec if rec in ids else (ids[0] if ids else ''))
    con = _load(os.path.join(d, 'connectivity.json')) or {}
    pins = _load(os.path.join(d, f'pins_{cand}.json')) if cand else None
    tim = _load(os.path.join(d, f'timing_{cand}.json')) if cand else None
    ft = _load(os.path.join(d, f'feedthroughs_{cand}.json')) if cand else None
    buses = [{k: b.get(k) for k in ('id', 'src', 'src_port', 'dst', 'dst_port', 'bits', 'weight', 'crit', 'via_glue')}
             for b in con.get('buses') or []]
    return {'runs': rs, 'n': n, 'dir': d, 'top': plan.get('top', top), 'die': plan.get('die'), 'core': plan.get('core'),
            'wire_layer': plan.get('wire_layer', ''), 'rank': plan.get('rank', ''), 'recommended': rec,
            'candidates': cands, 'cand': cand, 'period_ns': con.get('period_ns'), 'buses': buses,
            'pins': pins, 'timing': (tim or {}).get('buses', {}),
            'feedthroughs': (ft or {}).get('proposals', []), 'has': {
                'pins': pins is not None, 'timing': tim is not None, 'feedthroughs': ft is not None}}
