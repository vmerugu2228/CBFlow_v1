#!/usr/bin/env python3
"""Structural CDC completeness check — RTL_CDC cdc_complete node (open-source flow).

opencdc stops its path traversal at 10000 paths per register (CDC010 / CDC-INCOMPLETE),
so its findings may not list every crossing. This check enumerates every crossing
exactly, from yosys's JSON of the flat CDC netlist (cdc_setup design_sv2v.v, IP /
memory stubs as black boxes):

  * every flop gets a clock signature: the set of clock roots reached back through
    its clock net's buffers / inverters / muxes / gates (a port, a flop output such
    as a divider, a black-box output, or an undriven net);
  * for every flop outside the majority signature, the combinational fan-in (D / EN /
    resets) is traced back to source flops / black boxes and its fan-out forward to
    majority flops; every edge between different signatures is a crossing;
  * a crossing is data, or reset when it lands on an asynchronous pin
    (ARST / SET / CLR / AD / ALOAD);
  * it is covered by a CDC waiver group — a waiver of the CDC waiver file
    (<arr>(oss,waivers)) whose rule starts with CDC0 and that has a `message`
    regex — when the regex matches a flop name of the crossing (data: either end;
    reset: both ends, a top-level reset into an IP is ours and needs a
    synchroniser), or by a synchroniser pattern (--sync <kind>:<regex>, kind data |
    reset | any) matching the destination flop. Expired / malformed waivers cover
    nothing (the waive step lists them).

Uncovered crossings -> rows CDC-STRUCT (error) in the violations CSV, which the
waiver / sign-off steps of RTL_CDC count like the opencdc findings.

usage: cdc_complete.py --json <design.json> --design <d> --file <netlist path for the CSV>
                       [--waivers <yaml>] [--sync <kind>:<regex> ...] [--today YYYY-MM-DD]
                       --report <completeness.rpt> -o <violations.csv>
"""
import argparse
import collections
import csv
import datetime
import json
import re
import sys

COLS = ['rule', 'severity', 'file', 'line', 'message', 'tool', 'status']
FF = {'$dff', '$dffe', '$adff', '$adffe', '$sdff', '$sdffe', '$sdffce', '$aldff', '$aldffe',
      '$dffsr', '$dffsre', '$dlatch', '$adlatch', '$dlatchsr'}
LATCH = {'$dlatch', '$adlatch', '$dlatchsr'}
RSTPIN = {'ARST', 'SET', 'CLR', 'AD', 'ALOAD'}   # asynchronous reset / set / load pins
PASS = {'$not', '$pos', '$buf', '$mux', '$pmux', '$and', '$or', '$xor', '$xnor', '$logic_not',
        '$logic_and', '$logic_or', '$reduce_or', '$reduce_and', '$bmux'}


def _die(msg):
    print(f'ERROR: {msg}', file=sys.stderr)
    sys.exit(1)


def _groups(path, today):
    """CDC waiver groups: (label, regex) of the active CDC0* waivers with a message."""
    if not path:
        return []
    import yaml
    w = yaml.safe_load(open(path)) or {}
    lst = w.get('waivers', w) if isinstance(w, dict) else w
    out = []
    for x in lst or []:
        if not (str(x.get('rule', '')).startswith('CDC0') and x.get('message')):
            continue
        if any(not x.get(k) for k in ('reason', 'owner', 'expires')):
            continue
        exp = x['expires'] if isinstance(x['expires'], datetime.date) else datetime.date.fromisoformat(str(x['expires']))
        if exp < today:
            continue
        out.append((str(x['reason']).split(':')[0].strip(), re.compile(x['message'])))
    return out


def _syncs(specs):
    out = []
    for s in specs or []:
        kind, sep, rx = s.partition(':')
        if not sep or kind not in ('data', 'reset', 'any') or not rx:
            _die(f'--sync {s!r}: expected <data|reset|any>:<regex>')
        out.append((kind, re.compile(rx)))
    return out


def analyse(d):
    """(flop signatures, majority signature, crossings) of the top module."""
    mods = d['modules']
    tops = [m for m, v in mods.items() if v.get('attributes', {}).get('top')]
    if len(tops) != 1:
        _die(f'netlist JSON: expected one top module, found {len(tops)}')
    M = mods[tops[0]]
    names = {}
    for n, v in M['netnames'].items():
        for b in v['bits']:
            if isinstance(b, int) and (b not in names or (names[b].startswith('$') and not n.startswith('$'))):
                names[b] = n
    ports = {b: p for p, v in M['ports'].items() for b in v['bits'] if isinstance(b, int)}
    drv = {}
    loads = collections.defaultdict(list)
    cells = M['cells']
    for cn, c in cells.items():
        dirs = c.get('port_directions', {})
        for p, bits in c['connections'].items():
            out = dirs.get(p) == 'output'
            for b in bits:
                if not isinstance(b, int):
                    continue
                if out:
                    drv[b] = cn
                else:
                    loads[b].append((cn, p))

    def is_ff(c):
        return c['type'] in FF

    def clkpin(c):
        return 'EN' if c['type'] in LATCH else 'CLK'

    memo = {}

    def roots(b, depth=0):
        if b in memo:
            return memo[b]
        memo[b] = frozenset()
        if b in ports:
            r = frozenset([ports[b]])
        elif b not in drv:
            r = frozenset(['undriven:' + names.get(b, str(b))])
        else:
            c = cells[drv[b]]
            if c['type'] in PASS and depth < 200:
                s = set()
                for p, bits in c['connections'].items():
                    if c['port_directions'].get(p) == 'input':
                        for x in bits:
                            if isinstance(x, int):
                                s |= roots(x, depth + 1)
                r = frozenset(s)
            else:   # flop output (divider), black box output (oscillator, PLL) ...
                r = frozenset([names.get(b, drv[b])])
        memo[b] = r
        return r

    ffs = {}
    for cn, c in cells.items():
        if not is_ff(c):
            continue
        sig = frozenset()
        for b in c['connections'].get(clkpin(c), []):
            if isinstance(b, int):
                sig |= roots(b)
        ffs[cn] = sig
    cnt = collections.Counter(ffs.values())
    major = cnt.most_common(1)[0][0] if cnt else None

    def ffname(cn):
        for b in cells[cn]['connections'].get('Q', []):
            if isinstance(b, int) and b in names:
                return names[b]
        return cn

    def back(b):
        out, seen, st = set(), set(), [b]
        while st:
            x = st.pop()
            if x in seen:
                continue
            seen.add(x)
            if x not in drv:
                continue
            cn = drv[x]
            c = cells[cn]
            if is_ff(c):
                out.add(cn)
                continue
            if c['type'].startswith('$'):
                for p, bits in c['connections'].items():
                    if c['port_directions'].get(p) == 'input':
                        st.extend(y for y in bits if isinstance(y, int))
            else:
                out.add(cn)          # black box output
        return out

    def fwd(bits_in):
        out, seen, st = set(), set(), list(bits_in)
        while st:
            x = st.pop()
            if x in seen:
                continue
            seen.add(x)
            for cn, p in loads.get(x, []):
                c = cells[cn]
                if is_ff(c):
                    if p != 'CLK':
                        out.add((cn, p))
                    continue
                if c['type'].startswith('$'):
                    for q, bits in c['connections'].items():
                        if c['port_directions'].get(q) == 'output':
                            st.extend(y for y in bits if isinstance(y, int))
                else:
                    out.add((cn, p))
        return out

    def sig_of(cn):
        return ffs.get(cn, frozenset(['blackbox:' + cells[cn]['type']]))

    crossings = set()
    for cn, s in ffs.items():
        if s == major:
            continue
        c = cells[cn]
        cp = clkpin(c)
        for p, bits in c['connections'].items():
            if c['port_directions'].get(p) != 'input' or p == cp:
                continue
            kind = 'reset' if p in RSTPIN else 'data'
            srcs = set()
            for b in bits:
                if isinstance(b, int):
                    srcs |= back(b)
            for sc in srcs:
                ss = sig_of(sc)
                if ss != s:
                    crossings.add((ffname(sc), signame(ss), ffname(cn), signame(s), kind))
        qb = [b for b in c['connections'].get('Q', []) if isinstance(b, int)]
        for dc, p in fwd(qb):
            ds = sig_of(dc)
            if ds != s and ds == major:
                crossings.add((ffname(cn), signame(s), ffname(dc), signame(ds),
                               'reset' if p in RSTPIN else 'data'))
    return ffs, cnt, major, crossings


def signame(s):
    return '+'.join(sorted(s)) or '-'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--json', required=True, help='yosys write_json of the flat CDC netlist')
    ap.add_argument('--design', required=True)
    ap.add_argument('--file', required=True, help='netlist path written in the CSV file column')
    ap.add_argument('--waivers', help='CDC waiver YAML (<arr>(oss,waivers)); its CDC0* message waivers are the groups')
    ap.add_argument('--sync', action='append', default=[], help='<data|reset|any>:<regex> on the destination flop')
    ap.add_argument('--today')
    ap.add_argument('--report', required=True)
    ap.add_argument('-o', '--output', required=True)
    a = ap.parse_args()
    today = datetime.date.fromisoformat(a.today) if a.today else datetime.date.today()
    groups = _groups(a.waivers, today)
    syncs = _syncs(a.sync)

    ffs, cnt, major, crossings = analyse(json.load(open(a.json)))

    rows, viol, unc = [], [], 0
    for src, ss, dst, ds, kind in sorted(crossings, key=lambda r: (r[4], r[0], r[2])):
        # flop names only: a clock signature (e.g. the majority's clock-generator roots) is no evidence
        if kind == 'reset':
            g = next((n for n, rx in groups if rx.search(src) and rx.search(dst)), None)
        else:
            g = next((n for n, rx in groups if rx.search(src) or rx.search(dst)), None)
        if g is None:
            if next((1 for k, rx in syncs if k in (kind, 'any') and rx.search(dst)), None):
                g = 'RSTSYNC' if kind == 'reset' else 'SYNC'
        if g is None:
            unc += 1
            viol.append({'rule': 'CDC-STRUCT', 'severity': 'error', 'file': a.file, 'line': '',
                         'message': f'{kind} crossing {src} [{ss[:60]}] -> {dst} [{ds[:60]}] not covered '
                                    f'by a CDC waiver group or synchroniser',
                         'tool': 'cdc_complete', 'status': 'open'})
        rows.append(f'  {kind:5s} {g or "UNCOVERED":12s} {ss[:40]} -> {ds[:40]}  {src} -> {dst}')

    hdr = [f'Structural CDC completeness — {a.design} (flat CDC netlist)',
           f'  Flops            : {len(ffs)}',
           '  Clock signatures :']
    for s, n in cnt.most_common():
        hdr.append(f'    {n:7d}  {signame(s)}{"   (majority)" if s == major else ""}')
    hdr += [f'  Waiver groups    : {len(groups)}  ({a.waivers or "no waiver file"})',
            f'  Synchronisers    : {len(syncs)}  {" ".join(a.sync)}',
            f'  Crossings        : {len(crossings)}',
            f'  Uncovered        : {unc}',
            f'  Status           : {"PASS" if unc == 0 else "FAIL"}']
    with open(a.report, 'w') as f:
        f.write('\n'.join(hdr) + '\n\n' + '\n'.join(rows) + ('\n' if rows else ''))
    with open(a.output, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        for r in viol:
            w.writerow(r)
    print('\n'.join(hdr))


if __name__ == '__main__':
    main()
