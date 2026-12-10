#!/usr/bin/env python3
"""Compare floorplan candidates and recommend one.

    compare_fp.py <FP run dir> [<FP run dir> ...] [--inputs fp_inputs.json] [-o out.json]

Candidates live in ONE FP run: the trunk (floorplan1 -> powerplan1 -> probe1) and
one branch per other candidate (cbflow run create-branch --from floorplan1, its
floorplan values in setup/override_config.<branch>.tcl). Every probe node of a run
is a candidate; its powerplan / floorplan nodes come from the dependencies
(setup/runtime_flow_config.tcl for branch nodes). Separate runs also work.
Per candidate: die area (DEF), probe.rpt (total routing usage, total overflow, per-
layer usage, placement overflow, wirelength), and — with --inputs — the
fp_check.py verdict.

The die is FIXED by default (user, 2026-12-07): every candidate must have the fixed
die (--die x1,y1, else the trunk's); a candidate with another die is reported
DIE≠ and never recommended. Recommendation: 0 overflow + rules PASS with the
least routing usage, else the least overflow (the fix is placement / pins /
channels / density, not area). --resize (only when the user allowed resizing):
the smallest die with 0 overflow + rules PASS, else the least overflow per um2.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def candidates(run):
    """[(label, probe, powerplan, floorplan)] — every probe node with its upstream chain."""
    deps, branch, names = {}, {}, {}
    rt = os.path.join(run, 'setup', 'runtime_flow_config.tcl')
    if os.path.isfile(rt):
        t = open(rt).read()
        for m in re.finditer(r'stages,(\S+),dependencies\s+\{?([^}\n]*)\}?', t):
            deps[m.group(1)] = m.group(2).split()
        for m in re.finditer(r'stages,(\S+),branch_key\s+(\S+)', t):
            branch[m.group(1)] = m.group(2)
        for m in re.finditer(r'branch_keys,(\S+),name\s+"([^"]*)"', t):
            names[m.group(1)] = m.group(2)
    deps.setdefault('probe1', ['powerplan1']); deps.setdefault('powerplan1', ['floorplan1'])
    up = lambda n, typ: next((d for d in deps.get(n, []) if re.sub(r'\d+(_.*)?$', '', d) == typ), None)
    out = []
    for pn in sorted(os.listdir(os.path.join(run, 'work', 'FP')) if os.path.isdir(os.path.join(run, 'work', 'FP')) else [],
                     key=lambda x: (len(x), x)):
        if not re.match(r'probe\d', pn):
            continue
        pp = up(pn, 'powerplan') or pn.replace('probe', 'powerplan')
        fpn = up(pp, 'floorplan') or pp.replace('powerplan', 'floorplan')
        out.append((names.get(branch.get(pn, ''), 'trunk'), pn, pp, fpn))
    return out or [('trunk', 'probe1', 'powerplan1', 'floorplan1')]


def probe(run, node='probe1'):
    f = os.path.join(run, 'work', 'FP', node, 'reports', 'probe.rpt')
    out = {'probe': None}
    if not os.path.isfile(f):
        return out
    t = open(f).read()
    if 'disabled' in t:
        return out
    g = lambda pat, cast=float: (cast(m.group(1)) if (m := re.search(pat, t)) else None)
    out['probe'] = {'total_usage_pct': g(r'Total routing usage\s*:\s*([\d.]+)'),
                    'total_overflow': g(r'Total overflow\s*:\s*(\d+)', int),
                    'placement_overflow': g(r'Placement overflow\s*:\s*([\d.]+)'),
                    'wirelength_um': g(r'Estimated wirelength um\s*:\s*([\d.]+)'),
                    'runtime_s': g(r'Probe runtime s\s*:\s*(\d+)', int),
                    'layers': {m.group(1): float(m.group(2)) for m in re.finditer(r'Layer (\S+)\s*:.*?usage\s+([\d.]+) %', t)}}
    return out


def die(run, nodes=('*',)):
    for f in [x for n in nodes for x in glob.glob(os.path.join(run, 'work', 'FP', n, 'outputs', '*.def'))]:
        m = re.search(r'DIEAREA\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+\(\s*(-?\d+)\s+(-?\d+)', open(f, errors='replace').read(4_000_000))
        if m:
            x0, y0, x1, y1 = (int(v) / 1000 for v in m.groups())
            return [x0, y0, x1, y1]
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('runs', nargs='+')
    ap.add_argument('--inputs')
    ap.add_argument('--die', help='fixed die x1,y1 um (default: the trunk candidate\'s die)')
    ap.add_argument('--resize', action='store_true', help='the user allowed resizing: rank by die area')
    ap.add_argument('-o', '--output')
    a = ap.parse_args()
    doc = compare(a.runs, a.inputs, a.die, a.resize)
    rows, why = doc['runs'], doc['why']
    print(f"{'candidate':<50} {'die um':>20} {'area um2':>12} {'usage%':>7} {'overflow':>9} {'rules':>6}", file=sys.stderr)
    for x in rows:
        p = x['probe'] or {}
        d = x['die'] or [0, 0, 0, 0]
        print(f"{x['run'][-50:]:<50} {d[2]:>9g}x{d[3]:<10g} {x['die_area_um2'] or 0:>12} {p.get('total_usage_pct', '-'):>7} "
              f"{p.get('total_overflow', '-'):>9} {x.get('rules', '-'):>6}"
              f"{'' if a.resize or x['fixed_die_ok'] else '  DIE≠'}", file=sys.stderr)
    print(f"recommended: {doc['recommended']} — {why}", file=sys.stderr)
    s = json.dumps(doc, indent=1)
    if a.output:
        open(a.output, 'w').write(s + '\n')
    else:
        print(s)


def compare(runs, inputs=None, die_xy=None, resize=False):
    """The comparison document of every candidate of the runs (inputs = fp_inputs.json path for
    the rule check; die_xy = "x1,y1" fixed die; resize = the user allowed resizing)."""
    rows = []
    for r in runs:
        r = os.path.abspath(r)
        for lab, pn, pp, fpn in candidates(r):
            row = {'run': f'{os.path.basename(r)}:{lab}', 'path': r, 'branch': lab, 'probe_node': pn,
                   'powerplan_node': pp, 'floorplan_node': fpn, 'die': die(r, (pp, fpn)), **probe(r, pn)}
            row['die_area_um2'] = round((row['die'][2] - row['die'][0]) * (row['die'][3] - row['die'][1]), 1) if row['die'] else None
            if inputs:
                p = subprocess.run([sys.executable, os.path.join(HERE, 'fp_check.py'), r, '--inputs', inputs,
                                    '--floorplan-node', fpn, '--powerplan-node', pp], capture_output=True, text=True)
                row['rules'] = 'PASS' if p.returncode == 0 else 'FAIL'
                row['rule_violations'] = json.loads(p.stdout).get('violations', []) if p.stdout.strip().startswith('{') else []
            rows.append(row)
    fixed = None
    if not resize:
        ref = [float(v) for v in die_xy.split(',')] if die_xy else next((x['die'][2:] for x in rows if x['die']), None)
        fixed = [round(v, 2) for v in ref] if ref else None
        for x in rows:
            x['fixed_die_ok'] = bool(x['die'] and fixed and all(abs(d - f) < 0.01 for d, f in zip(x['die'][2:], fixed)))
    elig = [x for x in rows if x['probe'] and x['die_area_um2'] and (resize or x['fixed_die_ok'])]
    ok = [x for x in elig if x['probe']['total_overflow'] == 0 and x.get('rules', 'PASS') == 'PASS']
    if resize:
        if ok:
            best = min(ok, key=lambda x: x['die_area_um2'])
            why = 'smallest die with 0 global-route overflow and all floorplan rules passing (resize allowed)'
        else:
            best = min(elig, key=lambda x: x['probe']['total_overflow'] / x['die_area_um2']) if elig else None
            why = 'no candidate has 0 overflow — grow the floorplan (least overflow per um2 shown)' if best else 'no probe results'
    elif ok:
        best = min(ok, key=lambda x: x['probe']['total_usage_pct'] or 0)
        why = f'fixed die {fixed}: 0 global-route overflow, all floorplan rules passing, least routing usage'
    else:
        passing = [x for x in elig if x.get('rules', 'PASS') == 'PASS'] or elig
        best = min(passing, key=lambda x: x['probe']['total_overflow']) if passing else None
        why = (f'fixed die {fixed}: no candidate has 0 overflow — least overflow shown; move macros / pins / '
               'channels / density (the die stays unless the user allows a resize)') if best else \
              f'no probe results with the fixed die {fixed}'
    doc = {'runs': rows, 'fixed_die': fixed, 'recommended': best['run'] if best else None, 'why': why}
    return doc


if __name__ == '__main__':
    main()
