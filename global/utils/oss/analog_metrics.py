#!/usr/bin/env python3
"""analog_metrics.py — SmartGrid metrics of an AD / AL release (metrics.rpt).

Called by every AD_* / AL_* release_data command file after the reports are copied:

    python3 analog_metrics.py --flow AL_PV --release <release dir> --design <d>

Reads the released reports ("Key : value" lines; CACE results JSON) and writes
<release dir>/metrics.rpt in the publish format: "# category: <c>" headers, then
"Name : value" lines; the "# category: signoff" Status is the release verdict
(SmartGrid client.py). Metric names are the ones flow(dashboard,top_metrics,AD|AL)
lists.
"""
import argparse
import json
import os
import re
import sys

# flow -> [(report under reports/, category, {report key: metric name})]
REPORTS = {
    'AD_SPEC': [('spec_check.rpt', 'spec', {'Pins': 'Spec pins', 'Supplies': 'Spec supplies',
                                             'Specs': 'Specs', 'Corners': 'PVT corners',
                                             'Model checks': 'Model checks', 'Errors': 'Spec errors',
                                             'Warnings': 'Spec warnings'})],
    'AD_SCHEMATIC': [('erc.rpt', 'schematic', {'Symbol pins': 'Symbol pins', 'Spec pins': 'Spec pins',
                                               'Mismatches': 'Pin mismatches', 'Errors': 'ERC errors',
                                               'Warnings': 'ERC warnings'})],
    'AD_MODEL': [('model_compare.rpt', 'model', {'Checks': 'Model checks', 'Passed': 'Model checks passed',
                                                 'Failed': 'Model checks failed',
                                                 'Compared to SPICE': 'Compared to SPICE',
                                                 'Errors': 'Model errors'})],
    'AL_LAYOUT': [('layout_check.rpt', 'layout', {'GDS cells': 'GDS cells', 'Width (um)': 'Width um',
                                                  'Height (um)': 'Height um', 'Area (um2)': 'Area um2',
                                                  'Pin mismatches': 'Pin mismatches', 'Status': 'Status'})],
    'AL_PV': [('al_pv_signoff.rpt', 'drc', {'KLayout DRC': 'KLayout DRC', 'Magic DRC': 'Magic DRC',
                                            'Open DRC': 'Open DRC', 'Waived DRC': 'Waived DRC'}),
              ('al_pv_signoff.rpt', 'lvs', {'LVS result': 'LVS result', 'LVS mismatch': 'LVS mismatch',
                                            'Status': 'Status'})],
    'AL_PEX': [('pex.rpt', 'pex', {'Devices (X/M)': 'PEX devices', 'Resistors': 'PEX resistors',
                                   'Capacitors': 'PEX capacitors', 'Pin mismatches': 'Pin mismatches',
                                   'Status': 'Status'})],
    'AL_ABSTRACT': [('abstract.rpt', 'abstract', {'Size (um)': 'Macro size um', 'Area (um2)': 'Area um2',
                                                  'Pin mismatches': 'Pin mismatches', 'Model present': 'Model present',
                                                  'Liberty': 'Liberty', 'Status': 'Status'})],
}
CACE_FLOWS = ('AD_SIM', 'AD_PEX_SIM')


def kv(path):
    out = {}
    if not os.path.exists(path):
        return out
    for line in open(path, errors='replace'):
        m = re.match(r'\s*([^:#][^:]*?)\s*:\s*(.*\S)\s*$', line)
        if m and m.group(1) not in out:
            out[m.group(1)] = m.group(2)
    return out


def first_int(v):
    m = re.match(r'\s*(-?\d+)', str(v))
    return int(m.group(1)) if m else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--flow', required=True)
    ap.add_argument('--release', required=True)
    ap.add_argument('--design', required=True)
    a = ap.parse_args()
    rep = os.path.join(a.release, 'reports')
    lines, ok = [], True
    if a.flow in CACE_FLOWS:
        res = os.path.join(rep, f'{a.design}_cace_results.json')
        if not os.path.exists(res):
            sys.exit(f'analog_metrics: {res} missing')
        params = json.load(open(res)).get('params', [])
        npass = sum(1 for p in params if p.get('status') == 'PASS')
        nerr = sum(1 for p in params if 'ERROR' in str(p.get('status', '')).upper())
        lines += ['# category: cace', f'Specs : {len(params)}', f'Specs passed : {npass}',
                  f'Specs failed : {len(params) - npass - nerr}', f'CACE sim errors : {nerr}']
        for p in params:
            for k in ('min', 'typ', 'max'):
                if p.get(f'{k}_value') not in (None, '', '-'):
                    lines.append(f'{p["param"]} {k} : {p[f"{k}_value"]}')
        ok = bool(params) and npass == len(params)
    else:
        if a.flow not in REPORTS:
            sys.exit(f'analog_metrics: unknown flow {a.flow}')
        for fname, cat, keys in REPORTS[a.flow]:
            d = kv(os.path.join(rep, fname))
            if not d:
                sys.exit(f'analog_metrics: {os.path.join(rep, fname)} missing or empty')
            lines.append(f'# category: {cat}')
            for k, name in keys.items():
                if k in d and name != 'Status':
                    v = re.sub(r'^(-?[\d.]+)\s+\(.*\)$', r'\1', d[k])     # "0  (open 0)" -> "0"
                    lines.append(f'{name} : {v}')
            if 'Status' in d:
                ok = ok and d['Status'].upper().startswith('PASS')
            errs = [first_int(d[k]) for k in ('Errors', 'Mismatches', 'Failed', 'Pin mismatches') if k in d]
            ok = ok and not any(e for e in errs if e)
    lines += ['# category: signoff', f'Status : {"PASS" if ok else "FAIL"}']
    with open(os.path.join(a.release, 'metrics.rpt'), 'w') as fh:
        fh.write('\n'.join(lines) + '\n')
    print(f'analog_metrics: {a.flow} -> {os.path.join(a.release, "metrics.rpt")} ({len(lines)} lines, '
          f'{"PASS" if ok else "FAIL"})')


if __name__ == '__main__':
    main()
