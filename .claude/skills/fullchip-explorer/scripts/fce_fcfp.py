#!/usr/bin/env python3
"""Compare the candidates of ONE open-source FCFP run (read-only).

    fce_fcfp.py <FCFP run dir> [--plan <work>/plan.json] [-o out.json]

Candidates = the trunk + every branch (cbflow run create-branch --from shaping1,
values in setup/override_config.<branch>.tcl), each with its own probe node
(probe1 / probe<n>: quick global placement + global route + setup timing on the
global-route parasitics). Per candidate, from its own nodes' reports:
  probe.rpt              total routing usage, total overflow, wirelength, setup
                         WNS / TNS overall and per path group / view
  shaping.rpt            plan violations (inside core, halo, rail pitch)
  child_pins.rpt         child pins whose LEF side differs from the plan (re-pin)
  budget_check.rpt       budget ports the placed top misses (only when the
                         branch ran timing_budget)
Pick: 0 GRT overflow and 0 shaping violations, then the best setup WNS, TNS,
fewest budget failures, then wirelength; when no candidate routes clean, the least
overflow (flagged — not an acceptable floorplan as is).
"""
import argparse
import json
import os
import re
import sys


def _nodes(run):
    """{label: {type: node}} — the trunk ('trunk') and each branch by its name."""
    branch, names = {}, {}
    rt = os.path.join(run, 'setup', 'runtime_flow_config.tcl')
    if os.path.isfile(rt):
        t = open(rt).read()
        for m in re.finditer(r'stages,(\S+),branch_key\s+(\S+)', t):
            branch[m.group(1)] = m.group(2)
        for m in re.finditer(r'branch_keys,(\S+),name\s+"([^"]*)"', t):
            names[m.group(1)] = m.group(2)
    wd = os.path.join(run, 'work', 'FCFP')
    if not os.path.isdir(wd):
        raise ValueError('fce_fcfp: %s has no work/FCFP (not an FCFP run?)' % run)
    out = {}
    for n in sorted(os.listdir(wd), key=lambda x: (len(x), x)):
        typ = re.sub(r'\d+(_.*)?$', '', n)
        lab = names.get(branch.get(n, ''), branch.get(n, 'trunk')) if n in branch else 'trunk'
        out.setdefault(lab, {}).setdefault(typ, n)
    return out


def _read(run, node, rpt):
    f = os.path.join(run, 'work', 'FCFP', node or '-', 'reports', rpt)
    return open(f).read() if node and os.path.isfile(f) else None


def _num(pat, t, cast=float):
    m = re.search(pat, t or '')
    return cast(m.group(1)) if m else None


def probe(t):
    if not t or 'disabled' in t:
        return None
    groups = {}
    for m in re.finditer(r'^(?:(\S+) )?Setup (\S+) (WNS|TNS) : (\S+)$', t, re.M):
        try:
            v = float(m.group(4))
        except ValueError:
            continue
        g = groups.setdefault(m.group(2), {})
        k = m.group(3).lower()
        g[k] = min(g.get(k, v), v)                    # worst over the views
    return {'usage_pct': _num(r'Total routing usage\s*:\s*([\d.]+)', t),
            'overflow': _num(r'Total overflow\s*:\s*(\d+)', t, int),
            'wirelength_um': _num(r'Estimated wirelength um\s*:\s*([\d.]+)', t),
            'wns': _num(r'(?m)^Setup WNS\s*:\s*(-?[\d.]+)', t),
            'tns': _num(r'(?m)^Setup TNS\s*:\s*(-?[\d.]+)', t),
            'groups': groups}


def compare(run, plan=None):
    rows = []
    for lab, nd in sorted(_nodes(run).items(), key=lambda kv: (kv[0] != 'trunk', kv[0])):
        if 'probe' not in nd:
            continue
        p = probe(_read(run, nd['probe'], 'probe.rpt'))
        sh = _read(run, nd.get('shaping'), 'shaping.rpt')
        cp = _read(run, nd.get('place_pins'), 'child_pins.rpt')
        bc = _read(run, nd.get('timing_budget'), 'budget_check.rpt')
        pl = re.search(r'from (\S+)', sh or '')
        rows.append({'candidate': lab, 'probe_node': nd['probe'], 'placement': pl.group(1) if pl else None,
                     'probe': p, 'shaping_violations': _num(r'Shaping violations\s*:\s*(\d+)', sh, int),
                     'child_repins': _num(r'Child re-pin needed\s*:\s*(\d+)', cp, int),
                     'budget_fails': _num(r'Budget ports failing in the top\s*:\s*(\d+)', bc, int)})
    if plan:
        pred = {c['name']: c for c in plan.get('candidates', [])}
        for r in rows:
            m = re.search(r'macro_placement_(\w+)\.tcl', r['placement'] or '')
            c = pred.get(m.group(1)) if m else None
            if c:
                r['plan'] = {'name': c['name'], 'wwl': c.get('wwl'), 'timing_fails': (c.get('timing') or {}).get('fails')}
    ok = [r for r in rows if r['probe'] and r['probe']['overflow'] == 0 and not r['shaping_violations']]
    key = lambda r: (-(r['probe']['wns'] if r['probe']['wns'] is not None else -1e9),
                     -(r['probe']['tns'] if r['probe']['tns'] is not None else -1e9),
                     r['budget_fails'] or 0, r['probe']['wirelength_um'] or 0)
    best = min(ok, key=key) if ok else None
    why = ('0 overflow + 0 shaping violations; best setup WNS / TNS, then budget fails, then wirelength'
           if best else 'no probe nodes in the run')
    if not best:
        clean = [r for r in rows if r['probe'] and r['probe']['overflow'] is not None and not r['shaping_violations']]
        if clean:                                   # nothing routes clean: least overflow, then timing
            best = min(clean, key=lambda r: (r['probe']['overflow'],) + key(r))
            why = ('NO candidate has 0 overflow — least overflow shown (%d); fix the cause (child re-pins: %s) before '
                   'accepting any' % (best['probe']['overflow'], best['child_repins']))
    return {'run': run, 'candidates': rows, 'recommended': best['candidate'] if best else None, 'why': why}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('run')
    ap.add_argument('--plan')
    ap.add_argument('-o', '--output')
    a = ap.parse_args()
    try:
        doc = compare(a.run, json.load(open(a.plan)) if a.plan else None)
    except (ValueError, OSError) as e:
        sys.exit('fce_fcfp: %s' % e)
    s = json.dumps(doc, indent=1)
    if a.output:
        open(a.output, 'w').write(s + '\n')
    print(s)


if __name__ == '__main__':
    main()
