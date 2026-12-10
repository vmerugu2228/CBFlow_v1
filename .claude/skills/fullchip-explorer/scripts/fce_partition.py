#!/usr/bin/env python3
"""Partition decision of a hierarchy top: TritonPart vs the declared hierarchy (read-only).

    fce_partition.py <FCFP run dir | partition.json> [--cut-gain 0.2] [-o <work>/partition.json] [--md <work>/partition.md]

Input: the FCFP commit_blocks stage's record (work/FCFP/commit_blocks*/outputs/partition.json
of the run — the run produced it: the top netlist flattened with every child's
netlist view, TritonPart into one part per declared child, both partitions measured
the same way). Per partition: cut nets (signal nets spanning > 1 part), cells,
std / macro area per part, required core at the child's target utilization
(std / util + macros with halo) against the child's LEF area, and the overlap of
every TritonPart part with the declared children.

Decision (method knob --cut-gain, skill default 0.2):
  keep the declared hierarchy      when every declared child fits (req / LEF <= 1)
                                    and TritonPart does not cut >= cut_gain fewer nets;
  propose TritonPart's cut          only when it cuts >= cut_gain fewer nets AND every
                                    part fits — a proposal: it needs the children
                                    re-hardened (project(design_hierarchy) is the user's);
  flag                              a declared child that does not fit its LEF.
The chosen value is fcfp(oss,partition,commit) (declared | tritonpart).
"""
import argparse
import glob
import json
import os
import sys


def find(path):
    if os.path.isfile(path):
        return path
    hits = sorted(glob.glob(os.path.join(path, 'work', 'FCFP', 'commit_blocks*', 'outputs', 'partition.json')))
    if not hits:
        raise ValueError('fce_partition: no work/FCFP/commit_blocks*/outputs/partition.json under %s '
                         '(run the FCFP commit_blocks stage first)' % path)
    return hits[0]


def _parts(sol):
    out = []
    for p in sol['parts']:
        lef = p.get('lef_um2') or 0.0
        out.append(dict(p, fill=round(p['req_core_um2'] / lef, 3) if lef else None))
    return out


def decide(rec, cut_gain=0.2):
    if not 0.0 <= cut_gain < 1.0:
        raise ValueError('fce_partition: --cut-gain must be within 0..1')
    d, t = rec['declared'], rec['tritonpart']
    dp, tp = _parts(d), _parts(t)
    gain = (d['cut_nets'] - t['cut_nets']) / float(d['cut_nets']) if d['cut_nets'] else 0.0
    unfit = [p['child'] for p in dp if p['fill'] is not None and p['fill'] > 1.0]
    t_fit = all(p['fill'] is not None and p['fill'] <= 1.0 for p in tp)
    # similarity: share of each declared child's area that TritonPart keeps in one part
    sim = {}
    for ch, row in (rec.get('overlap') or {}).items():
        tot = sum(row.values())
        sim[ch] = round(max(row.values()) / tot, 3) if tot else None
    why = []
    if gain >= cut_gain and t_fit:
        choice = 'tritonpart'
        why.append('TritonPart cuts %d nets vs %d declared (-%.0f %% >= %.0f %%) and every part fits'
                   % (t['cut_nets'], d['cut_nets'], 100 * gain, 100 * cut_gain))
        why.append('PROPOSAL only: needs the children re-hardened along the new cut '
                   '(project(design_hierarchy) change — the user\'s call)')
    else:
        choice = 'declared'
        if gain < cut_gain:
            why.append('TritonPart cuts %d nets vs %d declared (%s; a re-harden needs >= %.0f %% fewer)'
                       % (t['cut_nets'], d['cut_nets'], ('%.0f %% fewer' % (100 * gain)) if gain >= 0
                          else ('%.0f %% more' % (-100 * gain)), 100 * cut_gain))
        if not t_fit:
            why.append('a TritonPart part does not fit the matched child\'s LEF at its target utilization')
    if unfit:
        why.append('declared child(ren) over their LEF at the target utilization: %s (resize is the user\'s)'
                   % ', '.join(unfit))
    return {'source': rec.get('_path'), 'design': rec['design'], 'children': rec['children'],
            'glue_cells': rec.get('glue_cells'), 'balance_pct': rec.get('balance_pct'), 'seed': rec.get('seed'),
            'declared': {'cut_nets': d['cut_nets'], 'cut_nets_io': d['cut_nets_io'], 'parts': dp},
            'tritonpart': {'cut_nets': t['cut_nets'], 'cut_nets_io': t['cut_nets_io'], 'parts': tp},
            'cut_gain': round(gain, 3), 'similarity': sim, 'committed': rec.get('commit'),
            'recommend': choice, 'why': why,
            'hierarchy': _hier(rec, choice)}


def _hier(rec, choice):
    """design_hierarchy body of the recommendation (declared = unchanged)."""
    if choice == 'declared':
        return {'unchanged': True, 'top': rec['design'], 'children': rec['children']}
    return {'unchanged': False, 'top': rec['design'],
            'children': ['%s_p%s' % (rec['design'], p['part']) for p in rec['tritonpart']['parts']],
            'note': 'new blocks need RTL / netlist split + their own SYNTH -> PNR before the top can use them'}


def to_md(doc):
    L = ['# Partition of %s — declared hierarchy vs TritonPart' % doc['design'], '',
         'Source: `%s` (FCFP commit_blocks); TritonPart balance %s %%, seed %s; top glue cells %s.'
         % (doc['source'], doc['balance_pct'], doc['seed'], doc['glue_cells']), '',
         '| partition | part | child | cells | std um2 | macro um2 | req core um2 | LEF um2 | req/LEF |',
         '|---|---|---|---|---|---|---|---|---|']
    for lab in ('declared', 'tritonpart'):
        for p in doc[lab]['parts']:
            L.append('| %s (cut %d) | %s | %s | %d | %.0f | %.0f | %.0f | %.0f | %s |'
                     % (lab, doc[lab]['cut_nets'], p['part'], p['child'], p['cells'], p['std_um2'], p['macro_um2'],
                        p['req_core_um2'], p['lef_um2'], p['fill']))
    L += ['', 'Similarity (share of each declared child TritonPart keeps together): %s'
          % ', '.join('%s %s' % kv for kv in sorted(doc['similarity'].items())), '',
          '**Recommendation: %s** (fcfp(oss,partition,commit) `%s`)' % (doc['recommend'], doc['recommend'])]
    L += ['- ' + w for w in doc['why']]
    return '\n'.join(L) + '\n'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('source', help='FCFP run dir or its partition.json')
    ap.add_argument('--cut-gain', type=float, default=0.2, help='cut reduction that justifies re-hardening (0.2)')
    ap.add_argument('-o', '--output')
    ap.add_argument('--md')
    a = ap.parse_args()
    try:
        p = find(a.source)
        rec = json.load(open(p))
        rec['_path'] = p
        doc = decide(rec, a.cut_gain)
    except (ValueError, OSError, KeyError) as e:
        sys.exit('fce_partition: %s' % e)
    s = json.dumps(doc, indent=1)
    if a.output:
        open(a.output, 'w').write(s + '\n')
    if a.md:
        open(a.md, 'w').write(to_md(doc))
    print(s if not a.output else 'fce_partition: %s -> %s' % (doc['recommend'], a.output))


if __name__ == '__main__':
    main()
