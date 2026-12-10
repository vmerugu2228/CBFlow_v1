#!/usr/bin/env python3
"""Unit tests of the fullchip-explorer scripts on a small synthetic hierarchy.

    python3 -m unittest -v test_fce          (from this directory)

Fixtures (temp dir): a 2-D-table repeater library, block timing models, an SDC and
a structural top netlist (3 children, a glue flop, an assign, concatenations,
constants). Covered: liberty / SDC parsing and table lookup, connectivity and
criticality attribution, child sizing from utilization, placement in the fixed die
(rules, rail pitch, halo gaps, connectivity-driven adjacency), pin-side assignment
and non-crossing order, feedthrough detection (no channel -> feedthrough, open
channel -> channel), the repeated-wire delay, the inter-block budget and the
per-child budget SDC values (fce_budget).
The real opensky data is smoke-tested when present (read-only, nothing written).
"""
import io
import contextlib
import json
import math
import os
import shutil
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import fce_lib  # noqa: E402
import fce_connect  # noqa: E402
import fce_plan  # noqa: E402
import fce_pins  # noqa: E402
import fce_feedthrough  # noqa: E402
import fce_timing  # noqa: E402
import fce_budget  # noqa: E402
import fce_partition  # noqa: E402
import fce_fcfp  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))


def _w(path, text):
    with open(path, 'w') as f:
        f.write(text)

IDX_T = '0.01, 0.1, 1.0'
IDX_C = '0.001, 0.01, 0.1'


def _tab2(fn):
    rows = []
    for s in (0.01, 0.1, 1.0):
        rows.append('"' + ', '.join('%.6f' % fn(s, c) for c in (0.001, 0.01, 0.1)) + '"')
    return 'index_1("%s"); index_2("%s"); values(%s);' % (IDX_T, IDX_C, ', '.join(rows))


STD_LIB = '''library (synth_std) {
  time_unit : "1ns";
  capacitive_load_unit (1, pf);
  slew_lower_threshold_pct_rise : 20;
  slew_upper_threshold_pct_rise : 80;
  lu_table_template (del_3x3) { variable_1 : input_net_transition; variable_2 : total_output_net_capacitance;
    index_1("%s"); index_2("%s"); }
  cell ("BUF") {
    pin ("A") { direction : input; capacitance : 0.002; }
    pin ("X") { direction : output;
      timing () { related_pin : "A";
        cell_rise ("del_3x3") { %s }
        cell_fall ("del_3x3") { %s }
        rise_transition ("del_3x3") { %s }
        fall_transition ("del_3x3") { %s }
      }
    }
  }
  cell ("DFF") {
    pin ("CLK") { direction : input; capacitance : 0.002; }
    pin ("D") { direction : input; capacitance : 0.002; }
    pin ("Q") { direction : output; }
  }
}
''' % (IDX_T, IDX_C, _tab2(lambda s, c: 0.05 + 2.0 * c + 0.1 * s), _tab2(lambda s, c: 0.05 + 2.0 * c + 0.1 * s),
       _tab2(lambda s, c: 0.02 + 4.0 * c), _tab2(lambda s, c: 0.02 + 4.0 * c))


def _blk_lib(name, pins):
    body = []
    for p, kind, val in pins:
        if kind == 'out':
            body.append('pin("%s") { direction : output; timing() { related_pin : "clk"; timing_type : rising_edge;'
                        ' cell_rise(t1) { values("%.3f, %.3f, %.3f"); } cell_fall(t1) { values("%.3f, %.3f, %.3f"); }'
                        ' rise_transition(t1) { values("0.05, 0.1, 0.4"); } fall_transition(t1) { values("0.05, 0.1, 0.4"); } } }'
                        % (p, val, val + 0.02, val + 0.2, val, val + 0.02, val + 0.2))
        elif kind == 'in':
            body.append('pin("%s") { direction : input; capacitance : 0.003; timing() { related_pin : "clk";'
                        ' timing_type : setup_rising; rise_constraint(scalar) { values("%.3f"); }'
                        ' fall_constraint(scalar) { values("%.3f"); } } }' % (p, val, val))
    return ('library (%s) { time_unit : "1ns"; capacitive_load_unit (1,pF);\n'
            ' lu_table_template(t1) { variable_1 : total_output_net_capacitance; index_1("0.001, 0.01, 0.1"); }\n'
            ' cell (%s) { pin("clk") { direction : input; capacitance : 0.01; }\n %s\n } }\n'
            % (name, name, '\n '.join(body)))


NETLIST = '''module top (clk, rst_n, din, dout);
 input clk;
 input rst_n;
 input [3:0] din;
 output [3:0] dout;
 wire rs;
 wire \\ab[0] ;
 wire \\ab[1] ;
 wire \\ab[2] ;
 wire \\ab[3] ;
 wire [3:0] bc;
 wire [1:0] ac;
 DFF _1_ (.CLK(clk), .D(rst_n), .Q(rs));
 blkA u_a (.clk(clk), .rst_n(rs), .din(din), .ab({\\ab[3] , \\ab[2] , \\ab[1] , \\ab[0] }), .ac(ac), .tie(1'b0));
 blkB u_b (.clk(clk), .rst_n(rs), .ab({\\ab[3] , \\ab[2] , \\ab[1] , \\ab[0] }), .bc(bc));
 blkC u_c (.clk(clk), .rst_n(rs), .bc(bc[3:0]), .ac(ac), .dout(dout));
endmodule
'''

SDC = '''create_clock -name core_clock -period 10.0 [get_ports clk]
set_clock_uncertainty 0.2 [get_clocks core_clock]
set_input_delay  2.0 -clock core_clock [delete_from_list [all_inputs] [get_ports {clk rst_n}]]
set_output_delay 2.0 -clock core_clock [all_outputs]
set_false_path -from [get_ports rst_n]
'''

STA_RPT = '''Startpoint: u_a/_10_ (rising edge-triggered flip-flop clocked by core_clock)
Endpoint: u_b/_20_ (rising edge-triggered flip-flop clocked by core_clock)
Path Group: core_clock
Path Type: max
          4.00   slack (MET)

Startpoint: u_b/_21_ (rising edge-triggered flip-flop clocked by core_clock)
Endpoint: dout[1] (output port clocked by core_clock)
Path Group: core_clock
Path Type: max
         -1.00   slack (VIOLATED)
'''


def _child(inst, master, w, h, dirs, names, libs=None, dl2=False, sizing='fixed (LEF)', **kw):
    c = {'inst': inst, 'master': master, 'insts': [inst], 'dl2': dl2, 'sizing': sizing, 'lef_size': [w, h],
         'port_dirs': dirs, 'port_names': names, 'libs': libs or {}, 'sdc': None, 'lef_port_sides': {},
         'core_margin': 5.0}
    c.update(kw)
    return c


class Fixture(object):
    def __init__(self, d):
        self.d = d
        self.std = os.path.join(d, 'std.lib')
        _w(self.std, STD_LIB)
        self.libs = {}
        for name, pins in (('blkA', [('ab[0]', 'out', 0.8), ('ab[1]', 'out', 0.8), ('ab[2]', 'out', 0.8),
                                     ('ab[3]', 'out', 0.8), ('ac[0]', 'out', 0.5), ('ac[1]', 'out', 0.5),
                                     ('din[0]', 'in', 0.3)]),
                           ('blkB', [('ab[0]', 'in', 0.4), ('ab[1]', 'in', 0.4), ('ab[2]', 'in', 0.4), ('ab[3]', 'in', 0.4),
                                     ('bc[0]', 'out', 0.9), ('bc[1]', 'out', 0.9), ('bc[2]', 'out', 0.9), ('bc[3]', 'out', 0.9)]),
                           ('blkC', [('bc[0]', 'in', 0.4), ('bc[1]', 'in', 0.4), ('bc[2]', 'in', 0.4), ('bc[3]', 'in', 0.4),
                                     ('ac[0]', 'in', 0.4), ('ac[1]', 'in', 0.4), ('dout[0]', 'out', 0.7)])):
            p = os.path.join(d, name + '.lib')
            _w(p, _blk_lib(name, pins))
            self.libs[name] = p
        self.netlist = os.path.join(d, 'top.v')
        _w(self.netlist, NETLIST)
        self.sdc = os.path.join(d, 'top.sdc')
        _w(self.sdc, SDC)
        os.makedirs(os.path.join(d, 'sta', 'func_ss'))
        _w(os.path.join(d, 'sta', 'func_ss', 'setup.rpt'), STA_RPT)

    def inputs(self, sizes=None, die=(0, 0, 1000, 600)):
        sizes = sizes or {'u_a': (200, 200), 'u_b': (200, 200), 'u_c': (200, 200)}
        bus = lambda n, k: [f'{n}[{i}]' for i in range(k)]  # noqa: E731
        kids = [
            _child('u_a', 'blkA', *sizes['u_a'], {'clk': 'input', 'rst_n': 'input', 'din': 'input', 'ab': 'output',
                                                 'ac': 'output', 'tie': 'input'},
                   ['clk', 'rst_n', 'tie'] + bus('din', 4) + bus('ab', 4) + bus('ac', 2), {'ss': self.libs['blkA']}),
            _child('u_b', 'blkB', *sizes['u_b'], {'clk': 'input', 'rst_n': 'input', 'ab': 'input', 'bc': 'output'},
                   ['clk', 'rst_n'] + bus('ab', 4) + bus('bc', 4), {'ss': self.libs['blkB']}),
            _child('u_c', 'blkC', *sizes['u_c'], {'clk': 'input', 'rst_n': 'input', 'bc': 'input', 'ac': 'input',
                                                 'dout': 'output'},
                   ['clk', 'rst_n'] + bus('bc', 4) + bus('ac', 2) + bus('dout', 4), {'ss': self.libs['blkC']}),
        ]
        ins, outs = ['clk', 'rst_n', 'din'], ['dout']
        sd = fce_lib.sdc(self.sdc, ins, outs)
        sd['period'] = 10.0
        m = 2.0
        return {'project': 't', 'phase': 'P1', 'top': 'top', 'netlist': self.netlist, 'die': list(die),
                'core': [die[0] + m, die[1] + m, die[2] - m, die[3] - m], 'halo': 4.0, 'macro_channel': 20.0,
                'top_logic_um2': 100.0, 'current_placement': None,
                'tech': {'site': 0.5, 'row': 2.0, 'grid': 0.005, 'rail_pitch': 10.0, 'stack': 'M', 'track': 'hd',
                         'routing_layers': [{'layer': 'm1', 'dir': 'H', 'pitch_um': 0.5},
                                            {'layer': 'm2', 'dir': 'V', 'pitch_um': 0.5}],
                         'pin_layers': {'h': 'm1', 'v': 'm2'}},
                'children': kids,
                'timing': {'views': [{'view': 'func_ss', 'lib_set': 'ss', 'rc_corner': 'rc_max', 'stdcell_lib': self.std,
                                      'layer_rc': {'m2': [2e-4, 1e-3]}}],
                           'buffer_cell': 'BUF/A/X', 'wire_layer': 'm2', 'derate_late': 1.05, 'max_transition': 1.5},
                'stdcell_lib': self.std, 'sdc': sd, 'sta_reports': os.path.join(self.d, 'sta')}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='fce_test_')
        self.fx = Fixture(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestLib(Base):
    def test_std_cell_and_lookup(self):
        b = fce_lib.std_cell(self.fx.std, 'BUF')
        self.assertAlmostEqual(b['pins']['A']['cap'], 0.002)
        self.assertAlmostEqual(b['slew_factor'], math.log(4), places=6)
        d, s = fce_lib.arc_eval(b['arcs']['X'][0], 0.1, 0.01)
        self.assertAlmostEqual(d, 0.05 + 0.02 + 0.01, places=4)
        # interpolation between index points and linear extrapolation beyond
        d2, _ = fce_lib.arc_eval(b['arcs']['X'][0], 0.1, 0.055)
        self.assertAlmostEqual(d2, 0.05 + 0.11 + 0.01, places=4)
        d3, _ = fce_lib.arc_eval(b['arcs']['X'][0], 0.1, 0.2)
        self.assertAlmostEqual(d3, 0.05 + 0.4 + 0.01, places=4)

    def test_units_ps_ff(self):
        lib = fce_lib.parse('library (x) { time_unit : "1ps"; capacitive_load_unit (1, ff); }')
        self.assertEqual(fce_lib.units(lib), (1e-3, 1e-3))

    def test_block_model(self):
        m = fce_lib.block_model(self.fx.libs['blkA'])
        self.assertEqual(m['ports']['ab']['bits'], 4)
        self.assertEqual(len(m['ports']['ab']['launch']), 4)
        self.assertAlmostEqual(m['ports']['din']['setup'], 0.3)
        self.assertEqual(m['clocks'], ['clk'])

    def test_sdc(self):
        s = fce_lib.sdc(self.fx.sdc, ['clk', 'rst_n', 'din'], ['dout'])
        self.assertEqual(s['clocks']['core_clock']['period'], 10.0)
        self.assertEqual(s['input_delay'], {'din': 2.0})
        self.assertEqual(s['output_delay'], {'dout': 2.0})
        self.assertEqual(s['false_from'], ['rst_n'])
        self.assertAlmostEqual(s['uncertainty'], 0.2)

    def test_missing_units_is_an_error(self):
        with self.assertRaises(ValueError):
            fce_lib.units(fce_lib.parse('library (x) { }'))


class TestConnect(Base):
    def test_buses_glue_clock_constants(self):
        inp = self.fx.inputs()
        doc = fce_connect.connect(inp, None, 4.0)
        bus = {(b['src'], b['src_port'], b['dst'], b['dst_port']): b for b in doc['buses']}
        self.assertEqual(bus[('u_a', 'ab', 'u_b', 'ab')]['bits'], 4)
        self.assertEqual(bus[('u_b', 'bc', 'u_c', 'bc')]['bits'], 4)
        self.assertEqual(bus[('u_a', 'ac', 'u_c', 'ac')]['bits'], 2)
        self.assertEqual(bus[('IO:din', 'din', 'u_a', 'din')]['bits'], 4)
        self.assertEqual(bus[('u_c', 'dout', 'IO:dout', 'dout')]['bits'], 4)
        # reset through the glue flop: traced, flagged; the flop's clock is not a data source
        rs = bus[('IO:rst_n', 'rst_n', 'u_a', 'rst_n')]
        self.assertTrue(rs['via_glue'])
        self.assertFalse(any(k[0] == 'IO:clk' for k in bus))
        self.assertEqual(sorted(doc['clocks']['IO:clk']), ['u_a', 'u_b', 'u_c'])
        self.assertEqual(doc['matrix']['u_a|u_b']['bits'], 4)

    def test_criticality(self):
        inp = self.fx.inputs()
        doc = fce_connect.connect(inp, os.path.join(self.tmp, 'sta'), 4.0)
        bus = {(b['src'], b['dst']): b for b in doc['buses']}
        ab = bus[('u_a', 'u_b')]
        self.assertAlmostEqual(ab['slack'], 4.0)
        self.assertAlmostEqual(ab['weight'], 4 * (1 + 4 * 0.6), places=3)
        # u_b -> IO:dout has no direct bus: the 2-hop chain u_b -> u_c -> IO:dout gets the slack
        self.assertAlmostEqual(bus[('u_b', 'u_c')]['slack'], -1.0)
        self.assertAlmostEqual(bus[('u_c', 'IO:dout')]['slack'], -1.0)
        self.assertAlmostEqual(bus[('u_b', 'u_c')]['crit'], 1.0)


class TestPlan(Base):
    def _plan(self, inp, **kw):
        conn = fce_connect.connect(inp, None, 4.0)
        with contextlib.redirect_stderr(io.StringIO()):
            return fce_plan.plan(inp, conn, **kw), conn

    def test_sizing_from_utilization(self):
        inp = self.fx.inputs()
        c = inp['children'][0]
        c.update({'sizing': 'planned (from utilization)', 'required_core_um2': 30000.0, 'core_margin': 5.0})
        for ar in (0.5, 1.0, 2.0):
            b = [x for x in fce_plan.block_sizes(inp, ar) if x['inst'] == 'u_a'][0]
            self.assertGreaterEqual((b['w'] - 10) * (b['h'] - 10), 30000.0 - 1e-6)
            self.assertAlmostEqual((b['h'] - 10) / (b['w'] - 10), ar, delta=0.02)
        c['required_core_um2'] = None
        with self.assertRaises(ValueError):
            fce_plan.block_sizes(inp, 1.0)

    def test_placement_rules_and_adjacency(self):
        inp = self.fx.inputs()
        doc, conn = self._plan(inp, n=3)
        best = doc['candidates'][0]
        rects = {k: [v['x'], v['y'], v['x'] + v['w'], v['y'] + v['h']] for k, v in best['placement'].items()}
        core, halo = inp['core'], inp['halo']
        for k, r in rects.items():
            self.assertTrue(core[0] - 1e-6 <= r[0] and r[2] <= core[2] + 1e-6 and core[1] - 1e-6 <= r[1]
                            and r[3] <= core[3] + 1e-6, k)
            self.assertAlmostEqual((r[0] - core[0]) / 0.5, round((r[0] - core[0]) / 0.5), places=6)
        for a in rects:
            for b in rects:
                if a < b:
                    self.assertGreaterEqual(max(fce_plan.gap_xy(rects[a], rects[b])), halo - 1e-6)
        # the chain u_a - u_b - u_c: u_b sits between its two partners
        xs = sorted(rects, key=lambda k: rects[k][0])
        self.assertEqual(xs[1], 'u_b')
        self.assertTrue(best['valid'])
        self.assertEqual(best['timing']['fails'], 0)

    def test_dl2_rail_pitch(self):
        inp = self.fx.inputs()
        for c in inp['children']:
            c['dl2'] = True
        doc, _ = self._plan(inp, n=2)
        for v in doc['candidates'][0]['placement'].values():
            self.assertAlmostEqual(v['y'] / 10.0, round(v['y'] / 10.0), places=6)
            self.assertEqual(v['orient'], 'R0')

    def test_over_full_child_fails_rule(self):
        inp = self.fx.inputs()
        inp['children'][1].update({'achieved_util_pct': 80.0, 'target_util_pct': 60.0})
        doc, _ = self._plan(inp, n=1)
        self.assertFalse(doc['candidates'][0]['valid'])
        self.assertTrue(any('utilization' in r['rule'] for r in doc['candidates'][0]['rules']))

    def test_no_die_and_too_small_die(self):
        inp = self.fx.inputs()
        inp['die'] = None
        with self.assertRaises(ValueError):
            self._plan(inp)
        inp = self.fx.inputs(die=(0, 0, 300, 300))
        with self.assertRaises(ValueError):
            self._plan(inp)

    def test_placement_lines(self):
        inp = self.fx.inputs()
        doc, _ = self._plan(inp, n=1)
        lines = fce_plan.placement_lines(doc['candidates'][0])
        self.assertEqual(len(lines), 3)
        for ln in lines:
            self.assertRegex(ln, r'^place_macro -macro_name u_[abc] -location \{[\d.]+ [\d.]+\} -orientation R0 -exact$')


class TestPins(Base):
    def test_sides_face_partners_and_no_crossing(self):
        inp = self.fx.inputs()
        conn = fce_connect.connect(inp, None, 4.0)
        with contextlib.redirect_stderr(io.StringIO()):
            doc = fce_plan.plan(inp, conn, n=1)
        cand = doc['candidates'][0]
        pins = fce_pins.assign(inp, conn, cand)
        x = {k: v['x'] for k, v in cand['placement'].items()}
        a = {g['port']: g['region'].split(':')[0] for g in pins['blocks']['u_a']['groups']}
        b = {g['port']: g['region'].split(':')[0] for g in pins['blocks']['u_b']['groups']}
        self.assertEqual(a['ab'], 'right' if x['u_b'] > x['u_a'] else 'left')
        self.assertEqual(b['ab'], 'left' if x['u_b'] > x['u_a'] else 'right')
        for blk in pins['blocks'].values():                 # spans on one side never overlap
            by = {}
            for g in blk['groups']:
                side, rng = g['region'].split(':')
                lo, hi = (int(v) for v in rng.split('-'))
                by.setdefault(side, []).append((lo, hi))
            for iv in by.values():
                iv.sort()
                for p, q in zip(iv, iv[1:]):
                    self.assertLessEqual(p[1], q[0])
        self.assertIn('ab?[0-9]*', pins['blocks']['u_a']['value'])

    def test_spread_keeps_order(self):
        out = fce_pins.spread([(10, 4), (10, 4), (11, 6)], 0, 100)
        self.assertEqual([a for a, _ in out], sorted(a for a, _ in out))
        for p, q in zip(out, out[1:]):
            self.assertLessEqual(p[1], q[0])
        out = fce_pins.spread([(98, 6), (99, 6)], 0, 100)
        self.assertLessEqual(out[-1][1], 100)

    def test_glob_collision_falls_back_per_bit(self):
        names = ['d[0]', 'd[1]', 'd_0x', 'q']
        self.assertEqual(fce_pins._glob('d', names, 2), ['d?0?', 'd?1?'])
        self.assertEqual(fce_pins._glob('q', names, 1), ['q'])
        self.assertEqual(fce_pins._glob('d', ['d[0]', 'd[1]', 'q'], 2), ['d?[0-9]*'])


class TestFeedthrough(Base):
    def _cand(self, inp, place):
        conn = fce_connect.connect(inp, None, 4.0)
        rects = {k: [v[0], v[1], v[0] + v[2], v[1] + v[3]] for k, v in place.items()}
        routes, G = fce_plan.route(inp, conn, rects, 60)
        cand = {'placement': {k: {'x': v[0], 'y': v[1], 'w': v[2], 'h': v[3], 'orient': 'R0'} for k, v in place.items()},
                'routes': [{k: x for k, x in r.items() if k != 'path'} for r in routes]}
        return conn, cand

    def test_no_channel_means_feedthrough(self):
        inp = self.fx.inputs(sizes={'u_a': (200, 200), 'u_b': (200, 596), 'u_c': (200, 200)})
        # u_b spans the whole core height between u_a and u_c: u_a -> u_c (ac) has no way around
        conn, cand = self._cand(inp, {'u_a': (2, 200, 200, 200), 'u_b': (400, 2, 200, 596), 'u_c': (798, 200, 200, 200)})
        r = [x for x in cand['routes'] if x['src'] == 'u_a' and x['dst'] == 'u_c'][0]
        self.assertEqual(r['crossing'], ['u_b'])
        self.assertIsNone(r['length_um'])
        props = fce_feedthrough.propose(inp, conn, cand, 0.5)
        p = [x for x in props if x['from'] == 'u_a.ac'][0]
        self.assertEqual(p['choice'], 'feedthrough')
        port = p['ports'][0]
        self.assertEqual(port['block'], 'u_b')
        self.assertEqual((port['in_port'], port['out_port'], port['bits']), ('ac_ft_in', 'ac_ft_out', 2))
        self.assertEqual(port['in_at'].split(':')[0], 'left')
        self.assertEqual(port['out_at'].split(':')[0], 'right')
        self.assertAlmostEqual(port['inside_um'], 200.0, delta=1)

    def test_open_channel_prefers_channel(self):
        inp = self.fx.inputs(sizes={'u_a': (200, 200), 'u_b': (200, 200), 'u_c': (200, 200)})
        conn, cand = self._cand(inp, {'u_a': (2, 200, 200, 200), 'u_b': (400, 200, 200, 200), 'u_c': (798, 200, 200, 200)})
        r = [x for x in cand['routes'] if x['src'] == 'u_a' and x['dst'] == 'u_c'][0]
        self.assertEqual(r['crossing'], ['u_b'])
        self.assertIsNotNone(r['length_um'])
        props = fce_feedthrough.propose(inp, conn, cand, 5.0)
        p = [x for x in props if x['from'] == 'u_a.ac'][0]
        self.assertEqual(p['choice'], 'channel')
        props = fce_feedthrough.propose(inp, conn, cand, 0.0)      # any detour too long -> feedthrough
        self.assertEqual([x for x in props if x['from'] == 'u_a.ac'][0]['choice'], 'feedthrough')


class TestTiming(Base):
    def test_route_delay(self):
        inp = self.fx.inputs()
        v = fce_timing.views(inp)[0]
        d = [v.route(L)['delay'] for L in (0, 100, 1000, 4000)]
        self.assertEqual(d, sorted(d))
        self.assertGreater(v.route(4000)['n'], v.route(100)['n'])
        # repeated delay grows ~linearly: unrepeated would grow with L^2
        self.assertLess(v.route(4000)['delay'] / v.route(2000)['delay'], 2.6)
        lm = fce_timing.l_max(v, 0.5, 1000.0)
        self.assertAlmostEqual(v.route(lm)['delay'], v.route(1000.0)['delay'] + 0.5, delta=0.02)

    def test_budget_and_fail(self):
        inp = self.fx.inputs()
        conn = fce_connect.connect(inp, None, 4.0)
        vs = fce_timing.views(inp)
        ab = [b for b in conn['buses'] if b['src'] == 'u_a' and b['dst'] == 'u_b'][0]
        lengths = {b['id']: 50.0 for b in conn['buses']}
        r = fce_timing.evaluate(inp, conn, lengths, vs)[ab['id']]
        # required = period - uncertainty - setup(u_b.ab)
        self.assertAlmostEqual(r['req'], 10.0 - 0.2 - 0.4, places=3)
        self.assertAlmostEqual(r['slack'], r['req'] - r['arr'], places=3)
        self.assertEqual(r['verdict'], 'ok')
        rst = [b for b in conn['buses'] if b['src'] == 'IO:rst_n'][0]
        self.assertEqual(fce_timing.evaluate(inp, conn, lengths, vs)[rst['id']]['verdict'], 'untimed')
        lengths[ab['id']] = 200000.0                              # far too long: fails, with a fix
        r = fce_timing.evaluate(inp, conn, lengths, vs)[ab['id']]
        self.assertEqual(r['verdict'], 'FAIL')
        self.assertIn('fix', r)
        self.assertLess(r['l_max_um'], 200000.0)


class TestBudget(Base):
    def _setup(self):
        inp = self.fx.inputs()
        csdc = os.path.join(self.tmp, 'child.sdc')
        _w(csdc, 'create_clock -name blk_clk -period 10.0 [get_ports clk]\n')
        for c in inp['children']:
            c['sdc'] = csdc
        conn = fce_connect.connect(inp, None, 4.0)
        vs = fce_timing.views(inp)
        lengths = {b['id']: 50.0 for b in conn['buses']}
        tm = {'candidate': 'X', 'buses': fce_timing.evaluate(inp, conn, lengths, vs)}
        plan = {'candidates': [{'name': 'X', 'routes': [{'bus': k, 'length_um': v, 'direct_um': v}
                                                         for k, v in lengths.items()]}]}
        return inp, conn, plan, tm

    def test_split_meets_on_the_wire(self):
        inp, conn, plan, tm = self._setup()
        w = fce_budget.wires(inp, conn, plan, 'X', tm)
        doc = fce_budget.budgets(inp, conn, tm, 0.5, 'X', w)
        ab = [b for b in conn['buses'] if b['src'] == 'u_a' and b['dst'] == 'u_b'][0]
        src = doc['children']['u_a']['ports'][ab['src_port']]
        dst = doc['children']['u_b']['ports'][ab['dst_port']]
        self.assertEqual((src['dir'], dst['dir']), ('output', 'input'))
        self.assertEqual(doc['children']['u_a']['clock'], 'blk_clk')
        # sink input delay - (T - source output delay) = the repeater-driven wire delay
        self.assertAlmostEqual(dst['delay'] - (10.0 - src['delay']), w[ab['id']], places=2)
        t = tm['buses'][ab['id']]
        self.assertAlmostEqual(dst['delay'], t['arr'] + 0.5 * t['slack'], places=2)
        # share 1.0: the sink gets no slack, the source all of it
        d1 = fce_budget.budgets(inp, conn, tm, 1.0, 'X', w)
        self.assertAlmostEqual(d1['children']['u_b']['ports'][ab['dst_port']]['delay'], t['arr'] + t['slack'], places=2)
        self.assertIn('rst_n', doc['children']['u_a']['untimed'])
        txt = fce_budget.to_tcl(doc)
        self.assertIn('set fce_budget(u_a,ports) {', txt)
        if shutil.which('tclsh'):
            import subprocess
            f = os.path.join(self.tmp, 'b.tcl')
            _w(f, txt)
            out = subprocess.run(['tclsh'], input='source %s\nputs [llength $fce_budget(u_b,ports)]\n' % f,
                                 stdout=subprocess.PIPE, universal_newlines=True).stdout.strip()
            self.assertEqual(int(out), len(doc['children']['u_b']['ports']))

    def test_child_without_sdc_is_an_error(self):
        inp, conn, plan, tm = self._setup()
        inp['children'][0]['sdc'] = None
        with self.assertRaises(ValueError):
            fce_budget.budgets(inp, conn, tm, 0.5, 'X', fce_budget.wires(inp, conn, plan, 'X', tm))
        with self.assertRaises(ValueError):
            fce_budget.budgets(inp, conn, tm, 1.5, 'X', {})


def _part(p, child, cells, std, macro, req, lef):
    return {'part': p, 'child': child, 'cells': cells, 'std_um2': std, 'macro_um2': macro, 'macros': [],
            'target_util': 10, 'req_core_um2': req, 'lef_um2': lef}


class TestPartition(unittest.TestCase):
    def rec(self, tp_cut, tp_req=(90.0, 90.0), d_req=(80.0, 80.0)):
        return {'design': 'top', 'children': ['a', 'b'], 'glue_cells': 2, 'balance_pct': 10, 'seed': 1,
                'commit': 'declared',
                'declared': {'cut_nets': 100, 'cut_nets_io': 1, 'nets': 1000,
                             'parts': [_part('a', 'a', 10, 1, 0, d_req[0], 100.0), _part('b', 'b', 10, 1, 0, d_req[1], 100.0)]},
                'tritonpart': {'cut_nets': tp_cut, 'cut_nets_io': 0, 'nets': 1000,
                               'parts': [_part('0', 'a', 10, 1, 0, tp_req[0], 100.0), _part('1', 'b', 10, 1, 0, tp_req[1], 100.0)]},
                'overlap': {'a': {'0': 90.0, '1': 10.0}, 'b': {'1': 100.0}}}

    def test_keep_declared_unless_much_better_and_fits(self):
        d = fce_partition.decide(self.rec(95))
        self.assertEqual(d['recommend'], 'declared')
        self.assertTrue(d['hierarchy']['unchanged'])
        self.assertAlmostEqual(d['similarity']['a'], 0.9)
        d = fce_partition.decide(self.rec(50))
        self.assertEqual(d['recommend'], 'tritonpart')
        self.assertFalse(d['hierarchy']['unchanged'])
        d = fce_partition.decide(self.rec(50, tp_req=(150.0, 90.0)))       # better cut but a part does not fit
        self.assertEqual(d['recommend'], 'declared')
        d = fce_partition.decide(self.rec(300, d_req=(120.0, 80.0)))       # declared child over its LEF: flagged
        self.assertTrue(any('over their LEF' in w for w in d['why']))
        self.assertIn('| declared', fce_partition.to_md(d))
        with self.assertRaises(ValueError):
            fce_partition.decide(self.rec(50), 1.5)

    def test_find_in_run(self):
        tmp = tempfile.mkdtemp(prefix='fce_part_')
        try:
            with self.assertRaises(ValueError):
                fce_partition.find(tmp)
            d = os.path.join(tmp, 'work', 'FCFP', 'commit_blocks1', 'outputs')
            os.makedirs(d)
            _w(os.path.join(d, 'partition.json'), json.dumps(self.rec(95)))
            self.assertTrue(fce_partition.find(tmp).endswith('partition.json'))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


PROBE_RPT = """# FCFP probe — top
Probe : enabled
Total routing usage : %s %%
Total overflow : %d
Estimated wirelength um : %s
func_ss Setup R2R WNS : %s
func_ss Setup R2R TNS : %s
Setup WNS : %s
Setup TNS : %s
"""


class TestFcfpCompare(unittest.TestCase):
    def test_rank_branches(self):
        tmp = tempfile.mkdtemp(prefix='fce_fcfp_')
        try:
            os.makedirs(os.path.join(tmp, 'setup'))
            _w(os.path.join(tmp, 'setup', 'runtime_flow_config.tcl'),
               'array set fcfp {\n    stages,shaping2,branch_key k1\n    stages,probe2,branch_key k1\n'
               '    stages,shaping3,branch_key k2\n    stages,probe3,branch_key k2\n'
               '    branch_keys,k1,name "fce_B"\n    branch_keys,k2,name "fce_C"\n}\n')
            for n, txt in (('probe1', PROBE_RPT % (5, 0, 1000, -0.5, -2, -0.5, -2)),
                           ('probe2', PROBE_RPT % (5, 0, 900, 0.3, 0, 0.3, 0)),
                           ('probe3', PROBE_RPT % (5, 12, 800, 1.0, 0, 1.0, 0))):
                d = os.path.join(tmp, 'work', 'FCFP', n, 'reports')
                os.makedirs(d)
                _w(os.path.join(d, 'probe.rpt'), txt)
            for n in ('shaping1', 'shaping2', 'shaping3'):
                d = os.path.join(tmp, 'work', 'FCFP', n, 'reports')
                os.makedirs(d)
                _w(os.path.join(d, 'shaping.rpt'), '# FCFP shaping — from fce/1/macro_placement_X.tcl\nShaping violations : 0\n')
            doc = fce_fcfp.compare(tmp)
            labs = {r['candidate']: r for r in doc['candidates']}
            self.assertEqual(sorted(labs), ['fce_B', 'fce_C', 'trunk'])
            self.assertEqual(labs['trunk']['probe']['groups']['R2R']['wns'], -0.5)
            self.assertEqual(doc['recommended'], 'fce_B')                   # fce_C has overflow
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestRealOpensky(unittest.TestCase):
    """Read-only smoke on the repo's opensky data (skipped when absent)."""

    def test_opensky_inputs_connect(self):
        uc = os.path.join(ROOT, 'workarea', 'opensky_chip', 'uc_FP_openroad_P1.tcl')
        if not os.path.isfile(uc) or not shutil.which('tclsh'):
            self.skipTest('opensky P1 data not present')
        import fce_inputs
        try:
            doc, _ = fce_inputs.collect('opensky', 'P1')
        except ValueError as e:
            self.skipTest(f'opensky inputs incomplete: {e}')
        self.assertEqual(doc['top'], 'opensky_chip')
        self.assertEqual(sorted(c['inst'] for c in doc['children']), ['u_ai_subsys', 'u_ctrl_subsys'])
        conn = fce_connect.connect(doc, None, 4.0)
        pair = conn['matrix'].get('u_ai_subsys|u_ctrl_subsys')
        self.assertTrue(pair and pair['bits'] >= 70)
        json.dumps(conn)


if __name__ == '__main__':
    unittest.main()
