#!/usr/bin/env python3
"""Unit tests of the timing-analysis engine (scripts/ta.py, ta_parse.py, ta_rules.py).

    python3 -m unittest -v test_engine        (from this directory)

Synthetic fixtures (temp dirs) cover the parsers, target discovery, degradation on
missing reports, every classify rule, trend and compare; the real runs of the repo
are smoke-tested (skipped when absent) for shape, JSON-serialisability, runtime and
read-only behaviour.
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import ta  # noqa: E402
import ta_parse as P  # noqa: E402
from ta_rules import classify  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
REAL = {
    'gcd_sta': os.path.join(ROOT, 'workarea/gcd/P3_run_STA_gcd_p3_pathgroups'),
    'gcd_pnr': os.path.join(ROOT, 'workarea/gcd/P3_run_PNR_gcd_p3_pathgroups'),
    'gcd_opts': os.path.join(ROOT, 'workarea/gcd/P3_run_PNR_gcd_p3_opts'),
    'mac_pnr': os.path.join(ROOT, 'workarea/mac_array/P1_run_PNR_mac_array_p1_b1'),
    'riscv2_sta': os.path.join(os.path.dirname(ROOT), 'opensky_riscv2/workarea/opensky_riscv2_top/'
                               'P2_run_STA_opensky_riscv2_top_p2_synth_pathgroups'),
    'sta_rel': os.path.join(ROOT, 'test_releases/P3/gcd/STA/BTO'),
    'pnr_rel': os.path.join(ROOT, 'test_releases/P3/gcd/PNR/BTO'),
}

# ── report snippets ─────────────────────────────────────────────────────────
R2R_PROP = """Startpoint: _10_ (rising edge-triggered flip-flop clocked by clk)
Endpoint: _20_ (rising edge-triggered flip-flop clocked by clk)
Path Group: R2R
Path Type: max

  Delay    Time   Description
---------------------------------------------------------
   0.00    0.00   clock clk (rise edge)
   0.00    0.00   clock source latency
   0.00    0.00 ^ clk (in)
   0.50    0.50 ^ clkbuf_0/X (sky130_fd_sc_hd__clkbuf_16)
   0.01    0.51 ^ _10_/CLK (sky130_fd_sc_hd__dfxtp_1)
   0.40    0.91 ^ _10_/Q (sky130_fd_sc_hd__dfxtp_1)
   1.00    1.91 v _11_/X (sky130_fd_sc_hd__maj3_1)
   1.00    2.91 v _12_/X (sky130_fd_sc_hd__maj3_1)
   1.00    3.91 v _13_/X (sky130_fd_sc_hd__maj3_1)
   0.05    3.96 v _20_/D (sky130_fd_sc_hd__dfxtp_1)
           3.96   data arrival time

   4.00    4.00   clock clk (rise edge)
   0.00    4.00   clock source latency
   0.00    4.00 ^ clk (in)
   0.30    4.30 ^ clkbuf_1/X (sky130_fd_sc_hd__clkbuf_16)
   0.00    4.30 ^ _20_/CLK (sky130_fd_sc_hd__dfxtp_1)
  -0.25    4.05   clock uncertainty
   0.00    4.05   clock reconvergence pessimism
  -0.20    3.85   library setup time
           3.85   data required time
---------------------------------------------------------
           3.85   data required time
          -3.96   data arrival time
---------------------------------------------------------
          -0.11   slack (VIOLATED)
"""

IDEAL_FANOUT = """Startpoint: _1_ (rising edge-triggered flip-flop clocked by clk)
Endpoint: _2_ (rising clock gating-check end-point clocked by clk)
Path Group: CG
Path Type: max

Fanout   Delay    Time   Description
---------------------------------------------------------------
          0.00    0.00   clock clk (rise edge)
          0.00    0.00   clock network delay (ideal)
          0.00    0.00 ^ _1_/CLK (sky130_fd_sc_hd__dfrtp_1)
     1    0.50    0.50 ^ _1_/Q (sky130_fd_sc_hd__dfrtp_1)
     2    0.30    0.80 v _3_/Y (sky130_fd_sc_hd__nand2_1)
   900   20.00   20.80 ^ _4_/Y (sky130_fd_sc_hd__nor4_4)
     1    0.20   21.00 v _5_/X (sky130_fd_sc_hd__buf_2)
          0.00   21.00 v _2_/GATE (sky130_fd_sc_hd__dlclkp_1)
                 21.00   data arrival time

         10.00   10.00   clock clk (rise edge)
          0.00   10.00   clock network delay (ideal)
         -0.25    9.75   clock uncertainty
          0.00    9.75   clock reconvergence pessimism
                  9.75 ^ _2_/CLK (sky130_fd_sc_hd__dlclkp_1)
         -0.30    9.45   library setup time
                  9.45   data required time
---------------------------------------------------------------
                  9.45   data required time
                -21.00   data arrival time
---------------------------------------------------------------
                -11.55   slack (VIOLATED)
"""

MACRO_OUT = """Startpoint: u_ram (falling edge-triggered flip-flop clocked by clk)
Endpoint: dout[3] (output port clocked by clk)
Path Group: MEM_OUT
Path Type: max

  Delay    Time   Description
---------------------------------------------------------
   5.00    5.00   clock clk (fall edge)
   0.00    5.00   clock network delay (ideal)
   0.00    5.00 v u_ram/clk1 (sky130_sram_1kbyte_1rw1r_32x256_8)
   3.00    8.00 v u_ram/dout1[3] (sky130_sram_1kbyte_1rw1r_32x256_8)
   0.50    8.50 v _7_/X (sky130_fd_sc_hd__buf_2)
   0.00    8.50 v dout[3] (out)
           8.50   data arrival time

  10.00   10.00   clock clk (rise edge)
   0.00   10.00   clock network delay (ideal)
  -0.25    9.75   clock uncertainty
   0.00    9.75   clock reconvergence pessimism
  -2.00    7.75   output external delay
           7.75   data required time
---------------------------------------------------------
           7.75   data required time
          -8.50   data arrival time
---------------------------------------------------------
          -0.75   slack (VIOLATED)
"""

INPUT_WIRE = """Startpoint: din (input port clocked by clk)
Endpoint: _9_ (rising edge-triggered flip-flop clocked by clk)
Path Group: I2R
Path Type: max
Corner: func_ss

  Delay    Time   Description
---------------------------------------------------------
   0.00    0.00   clock clk (rise edge)
   0.00    0.00   clock network delay (ideal)
   2.00    2.00 ^ input external delay
   0.00    2.00 ^ din (in)
   1.00    3.00 ^ wire1/X (sky130_fd_sc_hd__buf_4)
   1.00    4.00 ^ wire2/X (sky130_fd_sc_hd__buf_4)
   1.00    5.00 ^ wire3/X (sky130_fd_sc_hd__buf_4)
   0.30    5.30 v _8_/Y (sky130_fd_sc_hd__nand2_1)
   0.00    5.30 v _9_/D (sky130_fd_sc_hd__dfxtp_1)
           5.30   data arrival time

  10.00   10.00   clock clk (rise edge)
   0.00   10.00   clock network delay (ideal)
  -0.25    9.75   clock uncertainty
   0.00    9.75   clock reconvergence pessimism
                  9.75 ^ _9_/CLK (sky130_fd_sc_hd__dfxtp_1)
  -0.10    9.65   library setup time
           9.65   data required time
---------------------------------------------------------
           9.65   data required time
          -5.30   data arrival time
---------------------------------------------------------
           4.35   slack (MET)
"""

SDC = """create_clock -name clk -period 4.0 [get_ports clk]
set_clock_uncertainty 0.25 [get_clocks clk]
create_clock -period 100 [get_ports tck]
set_clock_uncertainty -hold 0.1 [get_clocks clk]
"""


def _w(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write(text)


def qor_tcl(scen, ws, ts, ns, wh, th, nh, tran=0, cap=0, groups=None):
    g = groups or {}
    pg = []
    for chk in ('Setup', 'Hold'):
        for G in P.GROUPS:
            v = g.get((chk, G))
            for k, x in zip(('WNS', 'TNS', 'NVP'), v if v else ('N/A',) * 3):
                pg.append('{%s %s %s : %s}' % (chk, G, k, x))
        pg.append('{%s ungrouped endpoints : 0}' % chk)
    return (f'set qor(scenario) "{scen}"\nset qor(wns_setup) {ws}\nset qor(wns_hold) {wh}\n'
            f'set qor(tns_setup) {ts}\nset qor(tns_hold) {th}\nset qor(nvp_setup) {ns}\nset qor(nvp_hold) {nh}\n'
            f'set qor(max_tran_violations) {tran}\nset qor(max_cap_violations) {cap}\n'
            f'set qor(max_fanout_violations) 0\nset qor(parasitic_unannotated) 0\n'
            f'set qor(path_groups) {{{" ".join(pg)}}}\n')


def make_sta_run(root, with_qor=True):
    run = os.path.join(root, 'P1_run_STA_blk_t')
    _w(os.path.join(run, 'setup', 'user_config.tcl'),
       'set flow(design_name) "blk"\nset project(phase) "P1"\nset sta(input,release_tag) "BTO"\n')
    _w(os.path.join(root, 'blk.sdc'), SDC)
    _w(os.path.join(run, 'setup', 'resolved_inputs.tcl'), f'set sta(input,sdc) "{os.path.join(root, "blk.sdc")}"\n')
    for scen, ws, wh in (('func_ss_1p60v_rc_max_100c', -0.11, 0.2), ('func_ff_1p95v_rc_min_m40c', 1.5, -0.02)):
        d = os.path.join(run, 'work', 'STA', 'timing1', scen, 'reports')
        os.makedirs(d, exist_ok=True)
        if with_qor:
            groups = {('Setup', 'R2R'): (ws, min(ws, 0), 1 if ws < 0 else 0),
                      ('Hold', 'R2R'): (wh, min(wh, 0), 2 if wh < 0 else 0)}
            _w(os.path.join(d, 'qor.tcl'), qor_tcl(scen, ws, min(ws, 0), 1 if ws < 0 else 0,
                                                   wh, min(wh, 0), 2 if wh < 0 else 0, tran=3, groups=groups))
        _w(os.path.join(d, 'setup.rpt'), R2R_PROP.replace('-0.11   slack', f'{ws:.2f}   slack'))
        _w(os.path.join(d, 'timing_setup_R2R.rpt'), R2R_PROP.replace('-0.11   slack', f'{ws:.2f}   slack'))
    return run


def metrics_section(stage, scen_vals, tran=10, skew_ps=200.0):
    """checklist_metrics.rpt body; scen_vals {scen: {(chk, G): (wns, tns, nvp)}}."""
    allw = [v[0] for sv in scen_vals.values() for (c, _g), v in sv.items()
            if c == 'Setup' and not isinstance(v[0], str)]
    lines = ['# category: timing', f'Setup WNS : {min(allw):.3f}', 'Setup TNS : 0.000', 'Setup NVP : 0',
             'Hold WNS : 0.100', 'Hold TNS : 0.000', 'Hold NVP : 0', f'Max slew violations : {tran}',
             'Max cap violations : 0', 'Max fanout violations : 0', '# category: clock',
             f'Clock skew ps : {skew_ps}', '# category: scenario']
    for scen, sv in scen_vals.items():
        lines.append(f'# scenario: {scen}')
        for (chk, g), (w, t, n) in sv.items():
            lines += [f'{chk} {g} WNS : {w}', f'{chk} {g} TNS : {t}', f'{chk} {g} NVP : {n}']
    return '\n'.join(lines) + '\n'


def make_pnr_run(root, stages):
    """stages: {stage: R2R setup wns} (one scenario)."""
    run = os.path.join(root, 'P1_run_PNR_blk_t')
    _w(os.path.join(run, 'setup', 'user_config.tcl'), 'set flow(design_name) "blk"\nset project(phase) "P1"\n')
    for st, w in stages.items():
        sv = {'func_ss_1p60v_rc_max_100c': {('Setup', 'R2R'): (w, min(w, 0), 3 if w < 0 else 0),
                                            ('Hold', 'R2R'): (0.1, 0.0, 0),
                                            ('Setup', 'MEM_OUT'): ('N/A', 'N/A', 'N/A')}}
        rep = os.path.join(run, 'work', 'PNR', f'{st}1', 'reports')
        _w(os.path.join(rep, 'checklist_metrics.rpt'), metrics_section(st, sv))
        _w(os.path.join(rep, f'{st}_setup_R2R_func_ss_1p60v_rc_max_100c.rpt'),
           R2R_PROP.replace('-0.11   slack', f'{w:.2f}   slack'))
        _w(os.path.join(rep, 'check_timing.rpt'), '# Checklist report\nRecovery Violations : 2\n'
                                                  'Case Analysis Constants : 1\nUnconstrained Endpoints : 4\n')
        if st != 'place':
            _w(os.path.join(rep, 'clock_skew.rpt'), 'Clock clk\n   0.80 source latency a/CLK ^\n'
                                                    '  -0.30 target latency b/CLK ^\n   0.25 clock uncertainty\n'
                                                    '   0.00 CRPR\n--------------\n   0.75 setup skew\n')
    return run


# ── parser tests ────────────────────────────────────────────────────────────
class TestPathParser(unittest.TestCase):
    def test_propagated_register_path(self):
        p = P.parse_path_block(R2R_PROP, 's', 'setup')
        self.assertEqual((p['startpoint'], p['endpoint'], p['group']), ('_10_', '_20_', 'R2R'))
        self.assertEqual(p['slack'], -0.11)
        self.assertEqual((p['arrival'], p['required']), (3.96, 3.85))
        self.assertEqual(p['launch_latency'], 0.51)
        self.assertEqual(p['capture_latency'], 0.3)
        self.assertEqual(p['clock_skew'], -0.21)
        self.assertEqual(p['data_delay'], 3.45)
        self.assertEqual(p['levels'], 3)
        self.assertEqual([s['inst'] for s in p['stages']], ['_10_', '_11_', '_12_', '_13_'])
        self.assertFalse(p['ideal_clock'])
        self.assertEqual(p['dominant'], 'cell')
        self.assertEqual(p['edge_period'], 4.0)

    def test_ideal_with_fanout_column(self):
        p = P.parse_path_block(IDEAL_FANOUT, 's', 'setup')
        self.assertTrue(p['ideal_clock'])
        self.assertEqual(p['slack'], -11.55)
        self.assertEqual(p['capture_latency'], 0.0)
        self.assertEqual(p['stages'][2]['fanout'], 900)
        self.assertEqual(p['dominant'], 'fanout')

    def test_macro_start_output_port_end(self):
        p = P.parse_path_block(MACRO_OUT, 's', 'setup')
        self.assertEqual(p['stages'][0]['inst'], 'u_ram')
        self.assertEqual(p['stages'][0]['pin'], 'dout1[3]')
        self.assertEqual(p['data_delay'], 3.5)
        self.assertEqual(p['dominant'], 'macro')
        self.assertIsNone(p['edge_period'])   # fall launch / rise capture: not a period

    def test_input_port_wire_chain(self):
        p = P.parse_path_block(INPUT_WIRE, None, 'setup')
        self.assertEqual(p['scenario'], 'func_ss')          # from the Corner: line
        self.assertEqual(p['data_delay'], 3.3)
        self.assertEqual(p['levels'], 4)
        self.assertEqual(p['dominant'], 'wire')
        self.assertEqual(p['clock_skew'], 0.0)

    def test_parse_paths_file_and_limit(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, 'x.rpt')
            _w(f, R2R_PROP + '\n\n' + IDEAL_FANOUT)
            self.assertEqual(len(P.parse_paths(f, 's', 'setup')), 2)
            self.assertEqual(len(P.parse_paths(f, 's', 'setup', limit=1)), 1)
            self.assertEqual(P.parse_paths(os.path.join(d, 'missing.rpt'), 's', 'setup'), [])

    def test_sdc_clocks(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, 'a.sdc')
            _w(f, SDC)
            c = P.sdc_clocks(f)
            self.assertEqual(c['clk'], {'period': 4.0, 'uncertainty': 0.25})
            self.assertEqual(c['tck']['period'], 100.0)
        self.assertEqual(P.sdc_clocks(None), {})

    def test_r3_num(self):
        self.assertEqual(P.r3(1.23456), 1.235)
        self.assertIsNone(P.r3(None))
        self.assertIsNone(P.num('N/A'))


# ── discovery + analyze on fixtures ─────────────────────────────────────────
class TestFixtures(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_locate_unknown(self):
        with self.assertRaises(ValueError):
            P.locate(self.tmp)
        with self.assertRaises(ValueError):
            P.locate(os.path.join(self.tmp, 'nope'))

    def test_sta_run_analyze(self):
        run = make_sta_run(self.tmp)
        an = ta.analyze(run)
        json.dumps(an)
        self.assertEqual(an['source']['kind'], 'sta_run')
        self.assertEqual(an['source']['design'], 'blk')
        self.assertEqual(an['source']['release_tag'], 'BTO')
        self.assertEqual(an['worst']['setup'], {'wns': -0.11, 'scenario': 'func_ss_1p60v_rc_max_100c'})
        self.assertEqual(an['worst']['hold'], {'wns': -0.02, 'scenario': 'func_ff_1p95v_rc_min_m40c'})
        self.assertEqual(an['groups']['setup']['R2R']['scenario'], 'func_ss_1p60v_rc_max_100c')
        self.assertEqual(an['groups']['setup']['CG'],
                         {'wns': None, 'tns': None, 'nvp': None, 'scenario': None})
        self.assertEqual(an['clocks']['clk']['period'], 4.0)
        self.assertEqual(an['clocks']['clk']['uncertainty'], 0.25)
        self.assertEqual(an['clocks']['clk']['skew'], 0.21)
        self.assertEqual(an['drv']['max_tran'], 3)
        for s in an['scenarios']:
            self.assertEqual(set(s), {'name', 'setup', 'hold', 'drv', 'groups'})
        routes = {f['id']: f['route_to'] for f in an['findings']}
        self.assertEqual(routes.get('TA-SETUP-R2R-LOCAL'), 'timing-eco')
        self.assertEqual(routes.get('TA-HOLD-FAST'), 'timing-eco')
        for f in an['findings']:
            self.assertEqual(set(f), {'id', 'severity', 'title', 'evidence', 'cause', 'route_to', 'action'})

    def test_sta_run_missing_qor_degrades(self):
        run = make_sta_run(self.tmp, with_qor=False)
        an = ta.analyze(run)
        self.assertEqual(an['worst']['setup']['wns'], -0.11)
        self.assertIsNone(an['scenarios'][0]['setup']['tns'])
        self.assertTrue(any('no qor.tcl' in w for w in an['constraints']['warnings']))

    def test_sta_run_no_sdc_infers_period(self):
        run = make_sta_run(self.tmp)
        os.remove(os.path.join(self.tmp, 'blk.sdc'))
        an = ta.analyze(run)
        self.assertEqual(an['clocks']['clk']['period'], 4.0)
        self.assertTrue(any('inferred' in w for w in an['constraints']['warnings']))

    def test_paths_api(self):
        run = make_sta_run(self.tmp)
        ps = ta.paths(run, 'setup', n=5)
        self.assertEqual(len(ps), 2)
        self.assertEqual(ps[0]['slack'], -0.11)
        self.assertEqual(ta.paths(run, 'setup', group='R2R', scenario='func_ss_1p60v_rc_max_100c', n=1)[0]['group'],
                         'R2R')
        self.assertEqual(ta.paths(run, 'hold'), [])
        with self.assertRaises(ValueError):
            ta.paths(run, 'bogus')
        for k in ('slack', 'scenario', 'group', 'startpoint', 'endpoint', 'launch_clock', 'capture_clock',
                  'required', 'arrival', 'data_delay', 'clock_skew', 'levels', 'stages', 'dominant'):
            self.assertIn(k, ps[0])

    def test_pnr_trend_and_constraints(self):
        run = make_pnr_run(self.tmp, {'place': 0.5, 'cts': 0.4, 'cts_opt': -0.3, 'route': -0.3, 'signoff': -0.35})
        tr = ta.trend(run)
        self.assertEqual([s['stage'] for s in tr['stages']], ['place', 'cts', 'cts_opt', 'route', 'signoff'])
        self.assertEqual(len(tr['deltas']), 4)
        regs = {(r['to'], r['group']) for r in tr['regressions']}
        self.assertIn(('cts', 'R2R'), regs)           # 0.5 -> 0.4: worse by > 0.05
        self.assertIn(('cts_opt', 'R2R'), regs)
        self.assertNotIn(('route', 'R2R'), regs)
        self.assertNotIn(('signoff', 'R2R'), regs)     # -0.30 -> -0.35: exactly 0.05, NVP equal
        an = ta.analyze(run)
        self.assertEqual(an['source']['stage'], 'signoff')
        self.assertEqual(an['constraints']['unconstrained_endpoints'], 4)
        self.assertIn({'check': 'Recovery Violations', 'count': 2, 'problem': True}, an['constraints']['check_timing'])
        self.assertEqual(an['clocks']['clk']['skew'], 0.5)
        self.assertEqual(an['drv'], {'max_tran': 10, 'max_cap': 0, 'max_fanout': 0})
        ids = [f['id'] for f in an['findings']]
        self.assertIn('TA-SDC-UNCONSTRAINED', ids)
        self.assertIn('TA-SDC-CHECK-TIMING', ids)
        self.assertIn('TA-TREND-cts_opt-setup-R2R', ids)
        self.assertNotIn('TA-TREND-cts-setup-R2R', ids)   # met slack shrinking: trend only
        self.assertEqual(ta.analyze(run, stage='place')['source']['stage'], 'place')
        self.assertEqual(ta.analyze(run + ':cts1')['source']['stage'], 'cts')
        self.assertEqual(ta.analyze(os.path.join(run, 'work', 'PNR', 'route1'))['source']['stage'], 'route')
        with self.assertRaises(ValueError):
            ta.analyze(run, stage='pro')
        with self.assertRaises(ValueError):
            ta.trend(make_sta_run(self.tmp))

    def test_compare(self):
        a = make_pnr_run(os.path.join(self.tmp, 'a'), {'signoff': -0.30})
        b = make_pnr_run(os.path.join(self.tmp, 'b'), {'signoff': 0.20})
        c = ta.compare(a, b)
        json.dumps(c)
        self.assertEqual(c['worst']['setup']['status'], 'improved')
        self.assertEqual(c['worst']['setup']['delta'], 0.5)
        row = [r for r in c['scenarios'] if r['check'] == 'setup' and r['group'] == 'R2R'][0]
        self.assertEqual((row['before']['wns'], row['after']['wns'], row['status']), (-0.3, 0.2, 'improved'))
        mem = [r for r in c['scenarios'] if r['group'] == 'MEM_OUT'][0]
        self.assertEqual(mem['status'], 'unchanged')        # nothing in design on both sides
        self.assertEqual([e['endpoint'] for e in c['endpoints']['setup']['fixed']], ['_20_'])
        self.assertEqual(c['endpoints']['setup']['new'], [])
        back = ta.compare(b, a)
        self.assertEqual(back['worst']['setup']['status'], 'regressed')
        self.assertEqual(len(back['endpoints']['setup']['new']), 1)

    def test_status(self):
        self.assertEqual(ta._status(None, None), 'unchanged')
        self.assertEqual(ta._status(None, -1.0), 'n/a')
        self.assertEqual(ta._status(1.0, 1.003), 'unchanged')
        self.assertEqual(ta._status(1.0, 1.003, 0, 2), 'regressed')
        self.assertEqual(ta._status(-1.0, -0.5), 'improved')

    def test_release_kinds(self):
        rel = os.path.join(self.tmp, 'rel', 'P1', 'blk', 'PNR', 'BTO')
        sv = {'func_ss_1p60v_rc_max_100c': {('Setup', 'R2R'): (-0.2, -0.2, 1), ('Hold', 'R2R'): (0.1, 0.0, 0)}}
        _w(os.path.join(rel, 'metrics.rpt'), '# stage: place\n' + metrics_section('place', sv) +
           '# stage: signoff\n' + metrics_section('signoff', sv))
        an = ta.analyze(rel)
        self.assertEqual(an['source'], {'kind': 'pnr_release', 'dir': rel, 'design': 'blk', 'phase': 'P1',
                                        'release_tag': 'BTO', 'stage': 'signoff'})
        self.assertTrue(any('no per-stage reports' in w for w in an['constraints']['warnings']))
        self.assertEqual(ta.paths(rel), [])
        self.assertEqual([s['stage'] for s in ta.trend(rel)['stages']], ['place', 'signoff'])
        vrel = os.path.join(self.tmp, 'rel', 'P1', 'blk', 'STA', '.versions', 'BTO', 'v2')
        _w(os.path.join(vrel, 'reports', 'sta', 'func_ss', 'setup.rpt'), R2R_PROP)
        an = ta.analyze(vrel)
        self.assertEqual((an['source']['kind'], an['source']['release_tag'], an['source']['design']),
                         ('sta_release', 'BTO', 'blk'))
        self.assertEqual(an['worst']['setup']['wns'], -0.11)

    def test_cli_json_and_text(self):
        run = make_sta_run(self.tmp)
        for argv in (['analyze', run, '--json'], ['paths', run, '-n', '1', '--json']):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                ta.main(argv)
            json.loads(buf.getvalue())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ta.main(['analyze', run])
        self.assertIn('findings:', buf.getvalue())
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stderr(io.StringIO()):
                ta.main(['analyze', self.tmp])


# ── classify rules on hand-made analyses ────────────────────────────────────
def A(groups=None, scen=None, ws=None, wh=None, period=10.0, skew=0.1, stage='signoff', kind='sta_run', **kw):
    groups = groups or {}
    g = {'setup': {}, 'hold': {}}
    for (chk, G), (w, n) in groups.items():
        g[chk][G] = {'wns': w, 'tns': (min(w, 0) * n) if w is not None else None, 'nvp': n, 'scenario': 'func_ss'}
    scen = scen or [{'name': 'func_ss', 'setup': {'wns': ws, 'tns': None, 'nvp': sum(n for (c, _), (_w, n) in
                                                                                  groups.items() if c == 'setup')},
                     'hold': {'wns': wh, 'tns': None, 'nvp': 0}, 'drv': {}, 'groups': {}}]
    an = {'source': {'kind': kind, 'stage': stage}, 'scenarios': scen, 'groups': g,
          'worst': {'setup': {'wns': ws, 'scenario': 'func_ss'}, 'hold': {'wns': wh, 'scenario': 'func_ss'}},
          'clocks': {'clk': {'period': period, 'skew': skew, 'latency_max': 1.0, 'uncertainty': 0.1}},
          'constraints': {'unconstrained_endpoints': None, 'check_timing': [], 'warnings': []},
          'drv': {'max_tran': 0, 'max_cap': 0, 'max_fanout': 0}}
    an.update(kw)
    return an


def path(group, dom, check='setup', slack=-1.0):
    return {'group': group, 'dominant': dom, 'check': check, 'slack': slack, 'startpoint': 'a', 'endpoint': 'b',
            'scenario': 'func_ss', 'data_delay': 5.0, 'levels': 3}


def routes(fs):
    return {f['id']: (f['route_to'], f['severity']) for f in fs}


class TestClassify(unittest.TestCase):
    def test_systemic_by_nvp_and_by_period(self):
        r = routes(classify(A({('setup', 'R2R'): (-0.5, 400)}, ws=-0.5)))
        self.assertEqual(r['TA-SETUP-SYSTEMIC'], ('rtl-timing', 'blocker'))
        self.assertNotIn('TA-SETUP-R2R-LOCAL', r)
        r = routes(classify(A({('setup', 'R2R'): (-3.0, 5)}, ws=-3.0, period=10.0)))
        self.assertIn('TA-SETUP-SYSTEMIC', r)

    def test_local_r2r(self):
        r = routes(classify(A({('setup', 'R2R'): (-0.5, 5)}, ws=-0.5)))
        self.assertEqual(r['TA-SETUP-R2R-LOCAL'][0], 'timing-eco')
        self.assertNotIn('TA-SETUP-SYSTEMIC', r)

    def test_cg_with_clean_r2r(self):
        r = routes(classify(A({('setup', 'R2R'): (0.3, 0), ('setup', 'CG'): (-0.4, 3)}, ws=-0.4)))
        self.assertEqual(r['TA-SETUP-CG'][0], 'cts')

    def test_mem_macro_and_wire(self):
        g = {('setup', 'MEM_OUT'): (-0.6, 4), ('setup', 'R2R'): (1.0, 0)}
        r = routes(classify(A(g, ws=-0.6), {'setup': {'MEM_OUT': [path('MEM_OUT', 'macro')]}}))
        self.assertEqual(r['TA-SETUP-MEM_OUT-MACRO'][0], 'rtl-timing')
        r = routes(classify(A(g, ws=-0.6), {'MEM_OUT': [path('MEM_OUT', 'wire')]}))   # flat {G: paths} form
        self.assertEqual(r['TA-SETUP-MEM_OUT-ROUTE'][0], 'floorplan')
        r = routes(classify(A(g, ws=-0.6, group_paths={'setup': {'MEM_OUT': [path('MEM_OUT', 'cell')]}})))
        self.assertEqual(r['TA-SETUP-MEM_OUT'][0], 'timing-eco')

    def test_io_groups_go_to_sdc(self):
        r = routes(classify(A({('setup', 'I2R'): (-0.6, 4)}, ws=-0.6)))
        self.assertEqual(r['TA-SETUP-I2R-IO'][0], 'sdc')

    def test_clock_dominated_group(self):
        r = routes(classify(A({('setup', 'R2R'): (-0.4, 3)}, ws=-0.4), {'setup': {'R2R': [path('R2R', 'clock')]}}))
        self.assertEqual(r['TA-SETUP-R2R-CLOCK'][0], 'cts')

    def test_hold_fast_vs_slow_vs_prects(self):
        scen = [{'name': 'func_ff_1p95v_rc_min_m40c', 'setup': {'wns': 1, 'tns': 0, 'nvp': 0},
                 'hold': {'wns': -0.02, 'tns': -0.1, 'nvp': 5}, 'drv': {}, 'groups': {}},
                {'name': 'func_ss_1p60v_rc_max_100c', 'setup': {'wns': 1, 'tns': 0, 'nvp': 0},
                 'hold': {'wns': 0.3, 'tns': 0, 'nvp': 0}, 'drv': {}, 'groups': {}}]
        r = routes(classify(A({('hold', 'MEM_IN'): (-0.02, 5)}, scen=scen, ws=1.0, wh=-0.02)))
        self.assertEqual(r['TA-HOLD-FAST'], ('timing-eco', 'major'))
        scen[1]['hold']['wns'] = -0.01
        r = routes(classify(A({}, scen=scen, ws=1.0, wh=-0.02)))
        self.assertIn('TA-HOLD', r)
        r = routes(classify(A({}, scen=scen, ws=1.0, wh=-0.02, stage='place', kind='pnr_run')))
        self.assertEqual(r['TA-HOLD-PRECTS'][1], 'info')

    def test_skew(self):
        r = routes(classify(A({}, ws=1.0, wh=0.1, skew=1.5, period=10.0)))
        self.assertEqual(r['TA-SKEW-clk'][0], 'cts')
        r = routes(classify(A({}, ws=1.0, wh=0.1, skew=0.5, period=10.0)))
        self.assertNotIn('TA-SKEW-clk', r)

    def test_constraints(self):
        cons = {'unconstrained_endpoints': 7, 'warnings': ['memory macros timed at tt — PVT mismatch'],
                'check_timing': [{'check': 'Recovery Violations', 'count': 1, 'problem': True},
                                 {'check': 'Case Analysis Constants', 'count': 1, 'problem': False}],
                'ideal_post_cts': 'pnr_run signoff: ideal'}
        r = routes(classify(A({}, ws=1.0, wh=0.1, constraints=cons)))
        self.assertEqual(r['TA-SDC-UNCONSTRAINED'][0], 'sdc')
        self.assertEqual(r['TA-SDC-CHECK-TIMING'][0], 'sdc')
        self.assertEqual(r['TA-SDC-IDEAL-CLOCK'][0], 'sdc')
        self.assertEqual(r['TA-MMMC-LIBSET'][0], 'mmmc-manager')

    def test_drv(self):
        r = routes(classify(A({}, ws=1.0, wh=0.1, drv={'max_tran': 500, 'max_cap': 2, 'max_fanout': 0})))
        self.assertEqual(r['TA-DRV'], ('timing-eco', 'major'))
        r = routes(classify(A({}, ws=1.0, wh=0.1, drv={'max_tran': 5, 'max_cap': 0, 'max_fanout': 0})))
        self.assertEqual(r['TA-DRV'], ('timing-eco', 'minor'))

    def test_mmmc_dominance(self):
        mm = {'dominant_setup': 'ss_m40c', 'dominant_hold': 'ff_m40c', 'redundant': {'ss_100c': {'setup': 1.0}},
              'dominates_all': False}
        scen = [{'name': n, 'setup': {'wns': 1}, 'hold': {'wns': 1}, 'drv': {}, 'groups': {}} for n in 'abc']
        r = routes(classify(A({}, scen=scen, ws=1.0, wh=0.1, mmmc=mm)))
        self.assertEqual(r['TA-MMMC-DOMINANT'][0], 'mmmc-manager')

    def test_trend_regression_routes_to_stage(self):
        tr = {'regressions': [{'from': 'route', 'to': 'pro', 'check': 'setup', 'group': 'R2R', 'wns_from': 0.1,
                               'wns_to': -0.8, 'delta': -0.9, 'nvp_from': 0, 'nvp_to': 9},
                              {'from': 'place', 'to': 'cts', 'check': 'setup', 'group': 'MEM_OUT', 'wns_from': 0.5,
                               'wns_to': -0.1, 'delta': -0.6, 'nvp_from': 0, 'nvp_to': 2}]}
        r = routes(classify(A({}, ws=-0.8, wh=0.1, trend=tr)))
        self.assertEqual(r['TA-TREND-pro-setup-R2R'], ('timing-eco', 'major'))
        self.assertEqual(r['TA-TREND-cts-setup-MEM_OUT'][0], 'cts')

    def test_clean_and_order(self):
        fs = classify(A({}, ws=1.0, wh=0.1))
        self.assertEqual([f['id'] for f in fs], ['TA-CLEAN'])
        fs = classify(A({('setup', 'R2R'): (-0.5, 400)}, ws=-0.5, drv={'max_tran': 5, 'max_cap': 0}))
        sev = [f['severity'] for f in fs]
        self.assertEqual(sev, sorted(sev, key=lambda s: ['blocker', 'major', 'minor', 'info'].index(s)))
        self.assertEqual(classify({}), [f for f in classify({}) if f['id'] == 'TA-CLEAN'])


# ── real runs (skipped when absent) ─────────────────────────────────────────
def _listing(d):
    out = set()
    for sub in ('', 'setup', 'work'):
        p = os.path.join(d, sub)
        if os.path.isdir(p):
            out |= {(sub, n, os.path.getmtime(os.path.join(p, n))) for n in os.listdir(p)}
    return out


class TestRealRuns(unittest.TestCase):
    EXPECT = {   # target -> (kind, a finding id that must be present)
        'gcd_sta': ('sta_run', 'TA-SETUP-R2R-LOCAL'),
        'gcd_pnr': ('pnr_run', 'TA-SETUP-MEM_OUT-ROUTE'),
        'gcd_opts': ('pnr_run', 'TA-SETUP-R2R-LOCAL'),
        'mac_pnr': ('pnr_run', 'TA-SETUP-SYSTEMIC'),
        'riscv2_sta': ('sta_run', 'TA-SETUP-SYSTEMIC'),
        'sta_rel': ('sta_release', 'TA-SETUP-R2R-LOCAL'),
        'pnr_rel': ('pnr_release', 'TA-SETUP-R2R-LOCAL'),
    }

    def test_analyze_real(self):
        for name, (kind, fid) in self.EXPECT.items():
            t = REAL[name]
            if not os.path.isdir(t):
                continue
            with self.subTest(target=name):
                before = _listing(t)
                t0 = time.time()
                an = ta.analyze(t)
                dt = time.time() - t0
                json.dumps(an)
                self.assertLess(dt, 10.0)
                self.assertEqual(an['source']['kind'], kind)
                self.assertIn(fid, [f['id'] for f in an['findings']])
                for k in ('source', 'scenarios', 'groups', 'worst', 'clocks', 'constraints', 'findings'):
                    self.assertIn(k, an)
                self.assertEqual(before, _listing(t), 'analyze wrote into the target')

    def test_riscv2_systemic_not_eco(self):
        t = REAL['riscv2_sta']
        if not os.path.isdir(t):
            self.skipTest('riscv2 run absent')
        an = ta.analyze(t)
        self.assertEqual(an['groups']['setup']['CG']['wns'], -155.206)
        self.assertEqual(an['clocks']['clk_core']['period'], 25.0)
        self.assertFalse([f for f in an['findings'] if f['id'].startswith('TA-SETUP-R2R')])
        ps = ta.paths(t, group='CG', n=2)
        self.assertEqual(ps[0]['group'], 'CG')

    def test_gcd_pnr_trend_and_compare(self):
        t, o = REAL['gcd_pnr'], REAL['gcd_opts']
        if not (os.path.isdir(t) and os.path.isdir(o)):
            self.skipTest('gcd PNR runs absent')
        tr = ta.trend(t)
        regs = {(r['to'], r['check'], r['group']) for r in tr['regressions']}
        self.assertIn(('cts_opt', 'setup', 'MEM_OUT'), regs)
        self.assertIn(('pro', 'setup', 'MEM_OUT'), regs)
        self.assertNotIn(('pro', 'setup', 'R2R'), regs)
        c = ta.compare(o, t)
        self.assertEqual(c['groups']['setup']['R2R']['status'], 'improved')
        self.assertEqual(c['groups']['setup']['MEM_OUT']['status'], 'n/a')
        s = ta.compare(t + ':route1', t + ':signoff1')
        self.assertEqual(s['groups']['setup']['MEM_OUT']['status'], 'regressed')


if __name__ == '__main__':
    unittest.main(verbosity=2)
