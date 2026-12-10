#!/usr/bin/env python3
"""Per-child timing budgets of one full-chip candidate (read-only, plan file out).

    fce_budget.py <fce_inputs.json> <connectivity.json> <plan.json> <timing_<c>.json> [--candidate C]
                  [--source-share 0.5] [-o <work>/budgets_<c>.tcl] [--json]

Turns the inter-block route timing of a candidate (fce_timing.py: per bus the
arrival `arr` and required time `req` at the sink pin, the route delay `delay`
and the slack) into setup budgets on every child port the buses touch, against
the child's own clock (the single create_clock of its SDC in the library tag):

A bus driven by a child: fce_timing's `delay` is the driver's own arc (clk->out
into the wire) plus the wire; the wire part w is the same route driven by the
repeater cell (fce_timing View.route, ideal start, the candidate's route length
from plan.json, the bus's worst view), so the arrival at the child's output pin
is arr - w.

  child -> child   the bus slack S is split: the source keeps `share` x S, the sink
                   the rest.  source output delay = T - (arr - w + share x S)
                                sink   input  delay = arr + share x S
  IO    -> child   sink input delay = arr                    (the child keeps all of S)
  child -> IO      source output delay = T - (req - w)       (the child keeps all of S)

so (sink input delay) - (T - source output delay) = w: the two budgets meet
exactly on the predicted wire. A port driven / loaded by several buses
takes the tightest budget (largest delay). Buses without launch / capture data
(false paths, reset) are listed as untimed. Setup only; clocks ideal (as fce_timing).

Output: a data-only Tcl file (`set fce_budget(...)` lines) that the open-source FCFP
timing_budget stage reads (fcfp(oss,budget,file)) to write each child's
<master>.budget.sdc and to check the budgets against the placed top's own timing.
Nothing is defaulted: a child without an SDC / with several clocks is an error.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fce_lib  # noqa: E402
import fce_timing  # noqa: E402


def _child_clock(c):
    sdc = c.get('sdc')
    if not sdc or not os.path.isfile(sdc):
        raise ValueError('fce_budget: child %s has no SDC in the library tag (tech(block,%s,sdc)) — its clock '
                         'for the budget is unknown' % (c['inst'], c['master']))
    clocks = fce_lib.sdc(sdc)['clocks']
    if len(clocks) != 1:
        raise ValueError('fce_budget: child %s SDC %s defines %d clocks (%s) — one clock per child is supported'
                         % (c['inst'], sdc, len(clocks), ', '.join(sorted(clocks)) or 'none'))
    return list(clocks)[0]


def wires(inp, conn, plan, cand_name, timing):
    """{bus id: repeater-driven wire delay (ns)} of the child-driven buses (route length of the candidate,
    the bus's view in timing)."""
    res = timing['buses'] if isinstance(timing.get('buses'), dict) else timing
    cand = next((c for c in plan['candidates'] if c['name'] == cand_name), None)
    if not cand:
        raise ValueError('fce_budget: no candidate %s in plan.json' % cand_name)
    lengths = {r['bus']: (r['length_um'] if r['length_um'] is not None else r['direct_um']) for r in cand['routes']}
    vs = {v.name: v for v in fce_timing.views(inp)}
    kids = {c['inst'] for c in inp['children']}
    out = {}
    for b in conn['buses']:
        t = res.get(b['id']) or {}
        if b['src'] not in kids or t.get('view') not in vs or lengths.get(b['id']) is None:
            continue
        out[b['id']] = vs[t['view']].route(lengths[b['id']])['delay']
    return out


def budgets(inp, conn, timing, share, candidate=None, wire=None):
    """{'candidate','period','top_clock','share','children': {inst: {...}}}; wire = wires()."""
    if not 0.0 <= share <= 1.0:
        raise ValueError('fce_budget: --source-share must be within 0..1')
    period = (inp.get('sdc') or {}).get('period')
    if not period:
        raise ValueError('fce_budget: no clock period in the top SDC (fce_inputs sdc.period)')
    tclk = list(((inp.get('sdc') or {}).get('clocks') or {}).keys())
    if len(tclk) != 1:
        raise ValueError('fce_budget: the top SDC defines %d clocks — one is supported' % len(tclk))
    kids = {c['inst']: c for c in inp['children']}
    # timing_<c>.json: {'candidate', 'buses'} (fce_timing.py) or the bare bus map (MCP timing tool)
    res = timing['buses'] if isinstance(timing.get('buses'), dict) else timing
    cand = timing.get('candidate') if isinstance(timing.get('candidate'), str) else candidate
    if not cand:
        raise ValueError('fce_budget: candidate unknown — pass --candidate')
    out = {}

    def ent(inst):
        if inst not in out:
            c = kids[inst]
            out[inst] = {'master': c['master'], 'clock': _child_clock(c), 'ports': {}, 'untimed': []}
        return out[inst]

    def put(inst, port, d, val, rec):
        e = ent(inst)
        cur = e['ports'].get(port)
        if cur is None or val > cur['delay']:
            e['ports'][port] = dict(rec, dir=d, delay=round(val, 3))

    for b in conn['buses']:
        if b['src'] not in kids and b['dst'] not in kids:
            continue
        t = res.get(b['id']) or {}
        arr, req, dl, sl = t.get('arr'), t.get('req'), t.get('delay'), t.get('slack')
        timed = None not in (arr, req, dl, sl)
        if timed and b['src'] in kids:
            if b['id'] not in (wire or {}):
                raise ValueError('fce_budget: no wire delay for child-driven bus %s (plan route / view)' % b['id'])
            dl = wire[b['id']]
        base = {'bus': b['id'], 'bits': b['bits'], 'view': t.get('view'), 'slack': sl,
                'verdict': (t.get('verdict') or '-').split()[0]}
        for inst, port, d in ((b['src'], b['src_port'], 'output'), (b['dst'], b['dst_port'], 'input')):
            if inst not in kids:
                continue
            if not timed:
                e = ent(inst)
                if port not in e['untimed']:
                    e['untimed'].append(port)
                continue
            partner = b['dst'] if d == 'output' else b['src']
            pport = b['dst_port'] if d == 'output' else b['src_port']
            rec = dict(base, partner='%s.%s' % (partner, pport))
            both = b['src'] in kids and b['dst'] in kids
            if d == 'output':
                val = period - ((arr - dl + share * sl) if both else (req - dl))
            else:
                val = arr + share * sl if both else arr
            put(inst, port, d, val, rec)
    for e in out.values():
        e['untimed'] = sorted(p for p in e['untimed'] if p not in e['ports'])
    return {'candidate': cand, 'period': period, 'top_clock': tclk[0], 'share': share,
            'children': out}


def _q(s):
    return '{%s}' % s


def to_tcl(doc):
    ln = ['# fullchip-explorer timing budgets — candidate %s (generated by fce_budget.py; data only)' % doc['candidate'],
          '# Read by the open-source FCFP timing_budget stage (fcfp(oss,budget,file)). Per child port:',
          '#   {port <p> dir input|output bits <n> delay <ns> bus <id> partner <inst.port> view <v> slack <ns> verdict <v>}',
          '# delay = set_input_delay / set_output_delay (setup) vs the child clock.',
          'set fce_budget(candidate)    %s' % _q(doc['candidate']),
          'set fce_budget(period)       %s' % doc['period'],
          'set fce_budget(top_clock)    %s' % _q(doc['top_clock']),
          'set fce_budget(source_share) %s' % doc['share'],
          'set fce_budget(insts)        %s' % _q(' '.join(sorted(doc['children'])))]
    for inst in sorted(doc['children']):
        e = doc['children'][inst]
        ln.append('set fce_budget(%s,master)  %s' % (inst, _q(e['master'])))
        ln.append('set fce_budget(%s,clock)   %s' % (inst, _q(e['clock'])))
        ln.append('set fce_budget(%s,untimed) %s' % (inst, _q(' '.join(e['untimed']))))
        ln.append('set fce_budget(%s,ports) {' % inst)
        for p in sorted(e['ports']):
            r = e['ports'][p]
            ln.append('    {port %s dir %s bits %d delay %s bus %s partner %s view %s slack %s verdict %s}'
                      % (p, r['dir'], r['bits'], r['delay'], r['bus'], r['partner'], r['view'] or '-',
                         r['slack'], r['verdict'] or '-'))
        ln.append('}')
    return '\n'.join(ln) + '\n'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('inputs')
    ap.add_argument('connectivity')
    ap.add_argument('plan')
    ap.add_argument('timing', help='timing_<c>.json of fce_timing.py / the timing tool')
    ap.add_argument('--candidate', help='candidate name when the timing file does not carry it')
    ap.add_argument('--source-share', type=float, default=0.5,
                    help='share of a child->child bus slack kept by the source child (skill knob, 0.5)')
    ap.add_argument('-o', '--output', help='budgets_<c>.tcl (default: print)')
    ap.add_argument('--json', action='store_true', help='print the budgets as JSON instead of Tcl')
    a = ap.parse_args()
    try:
        inp, conn, tm = json.load(open(a.inputs)), json.load(open(a.connectivity)), json.load(open(a.timing))
        name = tm.get('candidate') if isinstance(tm.get('candidate'), str) else a.candidate
        if not name:
            raise ValueError('candidate unknown — pass --candidate')
        doc = budgets(inp, conn, tm, a.source_share, name, wires(inp, conn, json.load(open(a.plan)), name, tm))
    except (ValueError, OSError, KeyError) as e:
        sys.exit('fce_budget: %s' % e)
    text = json.dumps(doc, indent=1) if a.json else to_tcl(doc)
    if a.output:
        with open(a.output, 'w') as f:
            f.write(text if text.endswith('\n') else text + '\n')
        print('fce_budget: %s (%d children)' % (a.output, len(doc['children'])))
    else:
        print(text)


if __name__ == '__main__':
    main()
