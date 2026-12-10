#!/usr/bin/env python3
"""Inter-block route timing estimate for the full-chip explorer (read-only).

    fce_timing.py <fce_inputs.json> <connectivity.json> <plan.json> [--candidate C] [--layer met3] [-o out.json]
    fce_timing.py <fce_inputs.json> --wire <length_um> [--layer L]     one wire's repeated delay per setup view

Per setup view (mmmc_scenario_sets(setup)): wire R / C per um of the layer
(tech(<stack>,layer_rc,<rc_corner>); layer tech(<stack>,wire_rc_signal_layer) unless
--layer), the repeater tech(<trk>,buffer_cell) from the view's stdcell library
(its delay / transition tables and input capacitance), the late derate
mmmc_config(timing_derate_late) and mmmc_config(max_transition).
Route delay: n equally spaced repeaters; each stage = table delay of its driver at
(input slew, wire C + next input C) + Elmore wire delay R (C/2 + C_next); the slew
at the far end = sqrt(s_drv^2 + (k R (C/2 + C_next))^2), k = ln((1-lo)/(1-hi)) from
the library's slew thresholds; n is chosen around L / l_opt (l_opt = the segment
with the least delay per um whose slews stay <= max_transition).
Budget (mini STA over the buses): launch = the source block's clk->out arc (its
timing model in the library tag) or the top's input delay; capture = the sink's
setup arc + clock uncertainty, or the top's output delay; pass-through ports use the
block's combinational arcs. A block without a timing model uses its SDC as a
budget (output arrives by T - output_delay, input required by input_delay).
Clocks are ideal (CTS balances them). Result per bus: delay, repeaters, slack, the
longest route that still meets timing (l_max), and the fix when it fails.
"""
import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fce_lib  # noqa: E402


class View(object):
    """Everything one setup view needs to time a route."""

    def __init__(self, inp, view, layer=None, model_cache=None):
        t = inp['timing']
        self.name = view['view']
        layer = layer or t['wire_layer']
        rc = view['layer_rc'].get(layer)
        if not rc:
            raise ValueError(f'fce_timing: no layer_rc for {layer} at {view["rc_corner"]} '
                             f'(tech(<stack>,layer_rc,{view["rc_corner"]}))')
        self.layer = layer
        self.c, self.r = rc[0], rc[1]                    # pF / um, kohm / um  ->  kohm x pF = ns
        cell, pin_in, pin_out = t['buffer_cell'].split('/')
        b = fce_lib.std_cell(view['stdcell_lib'], cell)
        self.buf_cell = cell
        self.buf_cin = b['pins'][pin_in]['cap']
        arcs = [a for a in b['arcs'].get(pin_out, []) if a['related'] == pin_in]
        if not arcs or self.buf_cin is None:
            raise ValueError(f'fce_timing: {cell} has no {pin_in}->{pin_out} arc / input capacitance')
        self.buf_arc = arcs[0]
        self.k = b['slew_factor']
        self.derate = t['derate_late']
        self.max_tr = t['max_transition']
        if self.derate is None or self.max_tr is None:
            raise ValueError('fce_timing: mmmc_config(timing_derate_late) / mmmc_config(max_transition) not set')
        self.models = {}
        cache = model_cache if model_cache is not None else {}
        for ch in inp['children']:
            lib = (ch.get('libs') or {}).get(view['lib_set'])
            if lib and os.path.isfile(lib):
                if lib not in cache:
                    cache[lib] = fce_lib.block_model(lib)
                self.models[ch['inst']] = cache[lib]
            elif ch.get('sdc') and os.path.isfile(ch['sdc']):
                self.models[ch['inst']] = {'sdc': fce_lib.sdc(ch['sdc'], [p for p, d in ch['port_dirs'].items() if d == 'input'],
                                                              [p for p, d in ch['port_dirs'].items() if d != 'input'])}
        self.slew0 = self._steady_slew()
        self.l_opt = self._l_opt()

    def buf(self, load, slew):
        return fce_lib.arc_eval(self.buf_arc, slew, load)

    def _steady_slew(self, seg=None):
        s = self.buf(self.buf_cin, 0.0)[1]
        for _ in range(8):
            if seg:
                cw, rw = self.c * seg, self.r * seg
                d, so = self.buf(cw + self.buf_cin, s)
                s = math.sqrt(so ** 2 + (self.k * rw * (cw / 2 + self.buf_cin)) ** 2)
            else:
                s = self.buf(self.buf_cin, s)[1]
        return s

    def _l_opt(self):
        best = None
        seg = 10.0
        while seg < 20000:
            s = self._steady_slew(seg)
            cw, rw = self.c * seg, self.r * seg
            d, so = self.buf(cw + self.buf_cin, s)
            far = math.sqrt(so ** 2 + (self.k * rw * (cw / 2 + self.buf_cin)) ** 2)
            if so <= self.max_tr and far <= self.max_tr:
                per = (d + rw * (cw / 2 + self.buf_cin)) / seg
                if best is None or per < best[0]:
                    best = (per, seg)
            seg *= 1.1
        if best is None:
            raise ValueError(f'fce_timing: no repeater segment of {self.buf_cell} keeps the slew <= max_transition')
        return best[1]

    def chain(self, L, n, drv, c_end):
        """(delay ns, ok) of a route of L um with n repeaters; drv(load, slew) -> (delay, slew)."""
        seg = L / (n + 1)
        cw, rw = self.c * seg, self.r * seg
        tot, ok, slew = 0.0, True, self.slew0
        for i in range(n + 1):
            cl = c_end if i == n else self.buf_cin
            d, so = (drv if i == 0 else self.buf)(cw + cl, slew)
            tau = rw * (cw / 2 + cl)
            far = math.sqrt(so ** 2 + (self.k * tau) ** 2)
            ok = ok and so <= self.max_tr and far <= self.max_tr
            tot += (d + tau) * self.derate
            slew = far
        return tot, ok

    def route(self, L, drv=None, c_end=None):
        """Best repeated route: {'delay','n','ok'} (drv default = the repeater cell)."""
        drv = drv or self.buf
        c_end = self.buf_cin if c_end is None else c_end
        if L <= 0:
            return {'delay': drv(c_end, self.slew0)[0] * self.derate, 'n': 0, 'ok': True}
        n0 = max(int(round(L / self.l_opt)) - 1, 0)
        best = None
        for n in sorted({0, max(n0 - 2, 0), max(n0 - 1, 0), n0, n0 + 1, n0 + 2}):
            d, ok = self.chain(L, n, drv, c_end)
            key = (not ok, d)
            if best is None or key < best[0]:
                best = (key, {'delay': round(d, 4), 'n': n, 'ok': ok})
        return best[1]


def _drv_arcs(v, model, port):
    """Driver arcs of an output port of a block timing model: [('launch'|in_base, arc)]."""
    p = (model.get('ports') or {}).get(port) or {}
    out = [('launch', a) for a in p.get('launch', [])]
    for inb, arcs in (p.get('comb') or {}).items():
        out += [(inb, a) for a in arcs]
    return out


def sta(inp, conn, lengths, v):
    """Per-bus {arr, req, slack, delay, n} for one view; lengths = {bus id: um} (None = unrouted)."""
    period = inp['sdc'].get('period')
    unc = inp['sdc'].get('uncertainty') or 0.0
    if not period:
        raise ValueError('fce_timing: no clock period (top SDC create_clock)')
    sd = inp['sdc']
    buses = [b for b in conn['buses'] if lengths.get(b['id']) is not None]
    # receiver capacitance of a bus end
    def c_end(b):
        m = v.models.get(b['dst'])
        p = ((m or {}).get('ports') or {}).get(b['dst_port'])
        return p['cap'] if p and p.get('cap') else v.buf_cin

    arr_in = {}                                     # (node, port) -> arrival at a block input pin
    res = {}

    def source_terms(b):
        """[(start arrival, arc or None)] driving bus b; None arc = an ideal start (IO / SDC budget)."""
        if b['src'].startswith('IO:'):
            p = b['src'][3:]
            if p in sd.get('false_from', []) or p not in sd.get('input_delay', {}):
                return None
            return [(sd['input_delay'][p], None)]
        m = v.models.get(b['src'])
        if not m:
            return None
        if 'sdc' in m:
            od = m['sdc']['output_delay'].get(b['src_port'])
            return [(period - od, None)] if od is not None else None
        terms = []
        for kind, a in _drv_arcs(v, m, b['src_port']):
            if kind == 'launch':
                terms.append((0.0, a))
            elif (b['src'], kind) in arr_in:
                terms.append((arr_in[(b['src'], kind)], a))
        return terms or None

    def arrival(b):
        terms = source_terms(b)
        if terms is None:
            return None
        L = lengths[b['id']]
        best = None
        for t0, a in terms:
            if a is None:
                r = v.route(L, None, c_end(b))          # an ideal start: the repeater cell drives
                d = t0 + r['delay']
            else:
                r = v.route(L, (lambda arc: (lambda load, slew: fce_lib.arc_eval(arc, slew, load)))(a), c_end(b))
                d = t0 + r['delay']
            if best is None or d > best[0]:
                best = (d, r)
        return best

    for _ in range(len(buses) + 2):                   # longest-path relaxation (a DAG in practice)
        changed = False
        for b in buses:
            a = arrival(b)
            if a is None:
                continue
            key = (b['dst'], b['dst_port'])
            if not b['dst'].startswith('IO:') and arr_in.get(key, -1e9) < a[0] - 1e-9:
                arr_in[key] = a[0]
                changed = True
            res[b['id']] = {'arr': round(a[0], 3), 'delay': a[1]['delay'], 'n': a[1]['n'], 'ok_slew': a[1]['ok']}
        if not changed:
            break
    # required times (backward)
    req_pin = {}

    def own_req(node, port):
        if node.startswith('IO:'):
            p = node[3:]
            od = sd.get('output_delay', {}).get(p)
            return None if od is None else period - unc - od
        m = v.models.get(node)
        if not m:
            return None
        if 'sdc' in m:
            idl = m['sdc']['input_delay'].get(port)
            return idl
        p = (m.get('ports') or {}).get(port) or {}
        return None if p.get('setup') is None else period - unc - p['setup']

    out_req = {}
    for _ in range(len(buses) + 2):
        changed = False
        for b in buses:
            r = own_req(b['dst'], b['dst_port'])
            cand = [r] if r is not None else []
            m = v.models.get(b['dst'])
            if m and 'ports' in m:                    # pass-through: dst input -> comb -> dst outputs
                for op, p in m['ports'].items():
                    for a in (p.get('comb') or {}).get(b['dst_port'], []):
                        if (b['dst'], op) in out_req:
                            load = v.buf_cin + v.c * v.l_opt
                            cand.append(out_req[(b['dst'], op)] - fce_lib.arc_eval(a, v.slew0, load)[0] * v.derate)
            if not cand:
                continue
            rq = min(cand)
            if req_pin.get(b['id'], 1e9) > rq + 1e-9:
                req_pin[b['id']] = rq
                changed = True
            if b['id'] in res and not b['src'].startswith('IO:'):
                k = (b['src'], b['src_port'])
                cur = out_req.get(k)
                val = rq - res[b['id']]['delay']        # required at the driver's output pin
                if cur is None or val < cur - 1e-9:
                    out_req[k] = val
                    changed = True
        if not changed:
            break
    for bid, r in res.items():
        if bid in req_pin:
            r['req'] = round(req_pin[bid], 3)
            r['slack'] = round(req_pin[bid] - r['arr'], 3)
    return res


def l_max(v, budget_extra, L, drv=None, c_end=None):
    """Longest route (um) with route delay <= (delay at L + budget_extra); None if even 0 um fails."""
    base = v.route(L, drv, c_end)['delay']
    target = base + budget_extra
    if v.route(0.0, drv, c_end)['delay'] > target:
        return None
    lo, hi = 0.0, max(L, 1.0)
    while v.route(hi, drv, c_end)['delay'] <= target and hi < 1e6:
        lo, hi = hi, hi * 2
    for _ in range(40):
        mid = (lo + hi) / 2
        if v.route(mid, drv, c_end)['delay'] <= target:
            lo = mid
        else:
            hi = mid
    return round(lo, 1)


def views(inp, layer=None):
    cache = {}
    return [View(inp, vw, layer, cache) for vw in inp['timing']['views']]


def evaluate(inp, conn, lengths, vs, gaps=None):
    """Worst over the setup views per bus: delay, repeaters, slack, l_max, verdict, fix."""
    out = {}
    period = inp['sdc'].get('period')
    for v in vs:
        r = sta(inp, conn, lengths, v)
        for bid, x in r.items():
            o = out.get(bid)
            if o is None or (x.get('slack') is not None and (o.get('slack') is None or x['slack'] < o['slack'])):
                x['view'] = v.name
                x['_v'] = v
                out[bid] = x
    for bid in lengths:                              # buses without launch / capture data
        if bid not in out and lengths[bid] is not None:
            out[bid] = {'arr': None, 'delay': None, 'n': None, 'ok_slew': True, 'view': None}
    byid = {b['id']: b for b in conn['buses']}
    for bid, x in out.items():
        if x.get('_v') is None and x.get('view') is None:
            x['length_um'] = round(lengths[bid], 1)
            x['verdict'] = 'untimed'
            x['why'] = 'no launch / capture data (false path, SDC exception, or no timing model)'
            continue
        v = x.pop('_v')
        b = byid[bid]
        L = lengths[bid]
        x['length_um'] = round(L, 1)
        if x.get('slack') is None:
            x['verdict'] = 'untimed'
            x['why'] = 'no launch / capture data (false path, SDC exception, or no timing model)'
            continue
        lm = l_max(v, x['slack'], L)
        x['l_max_um'] = lm
        if x['slack'] >= 0:
            x['verdict'] = 'ok' if x['ok_slew'] else 'ok (slew limit hit: more repeaters)'
            continue
        x['verdict'] = 'FAIL'
        gmin = (gaps or {}).get(bid)
        if lm is not None and (gmin is None or gmin <= lm):
            x['fix'] = (f'route must be <= {lm:g} um (now {L:.0f}): move {b["src"]} / {b["dst"]} closer or re-pin '
                        'so the bus pins face each other')
        else:
            stages = int(math.ceil(x['delay'] / max(period - (inp['sdc'].get('uncertainty') or 0.0), 1e-6)))
            x['fix'] = (f'even the shortest route fails: pipeline the bus (>= {max(stages, 1)} register stage(s) at the '
                        f'top or inside {b["dst"]}) or move the endpoint logic (budget is spent inside the blocks)')
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('inputs')
    ap.add_argument('connectivity', nargs='?')
    ap.add_argument('plan', nargs='?')
    ap.add_argument('--candidate', help='plan candidate name (default: the recommended one)')
    ap.add_argument('--layer', help='wire RC layer (default tech(<stack>,wire_rc_signal_layer))')
    ap.add_argument('--wire', type=float, help='time one repeated wire of this length (um) and exit')
    ap.add_argument('-o', '--output')
    a = ap.parse_args()
    try:
        inp = json.load(open(a.inputs))
        vs = views(inp, a.layer)
        if a.wire is not None:
            doc = {v.name: dict(v.route(a.wire), layer=v.layer, l_opt_um=round(v.l_opt, 1), repeater=v.buf_cell)
                   for v in vs}
        else:
            if not a.connectivity or not a.plan:
                ap.error('connectivity.json and plan.json are needed (or --wire)')
            conn, plan = json.load(open(a.connectivity)), json.load(open(a.plan))
            name = a.candidate or plan['recommended']
            cand = next((c for c in plan['candidates'] if c['name'] == name), None)
            if not cand:
                raise ValueError(f'fce_timing: no candidate {name}')
            lengths = {r['bus']: r['length_um'] for r in cand['routes']}
            doc = {'candidate': name, 'buses': evaluate(inp, conn, lengths, vs)}
    except (ValueError, OSError, KeyError) as e:
        sys.exit(f'fce_timing: {e}')
    s = json.dumps(doc, indent=1)
    if a.output:
        open(a.output, 'w').write(s + '\n')
    else:
        print(s)


if __name__ == '__main__':
    main()
