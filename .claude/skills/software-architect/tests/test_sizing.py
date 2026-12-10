#!/usr/bin/env python3
"""Unit tests of the software-architect engine (scripts/sa.py) and its MCP server.

    python3 -m unittest -v test_sizing        (from this directory)

The sizing tests use the real hosting model with synthetic measurements (no host
scan), so they are deterministic; the rusage parser runs on a temp fixture; the
report gate is checked through the MCP server (stdio) with the SmartGrid v3
approval store disabled.
"""
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SK, 'scripts'))
import sa  # noqa: E402

MODEL = sa.load_model()

RUSAGE = '''\tCommand being timed: "openroad -exit route.tcl"
\tUser time (seconds): 100.0
\tPercent of CPU this job got: 431%
\tElapsed (wall clock) time (h:mm:ss or m:ss): 1:02:03
\tMaximum resident set size (kbytes): 8818688
\tExit status: 0
'''


def meas(*peaks):
    """Synthetic measure() result: (flow, stage, rss_gb, cpu_pct, wall_h)."""
    return {'stages': [{'flow': f, 'stage': s, 'rss_gb': [g, g, g], 'cpu_pct': [c, c, c], 'wall_h': [w, w, w]}
                       for f, s, g, c, w in peaks]}


MEAS = meas(('PV', 'lvs', 10.13, 73, 11.85), ('PNR', 'route', 8.41, 431, 4.68), ('ECO', 'eco', 6.07, 379, 2.35))
INV = {'storage': [{'kind': 'pdks', 'gb': 1.15}, {'kind': 'tools', 'gb': 7.77}, {'kind': 'race', 'gb': 0.2}],
       'project_sizes': [{'project': 'p', 'gb': 40.5}], 'container_image_gb': 16.7,
       'container_image_src': 'measured (docker image inspect)', 'risks': []}


def plan(**kw):
    inp = dict(users=10, projects=3, concurrent_runs=6, gui_users=8, target='aws', ha=False, lsf='yes',
               storage_growth_gb_per_month=0, email='no')
    inp.update(kw)
    return sa.size_plan(inp, MODEL, MEAS, INV)


def roles(p):
    return {r['role']: r for r in p['plan']}


class TestRusage(unittest.TestCase):
    def test_parse(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, 'route1.log.rusage')
            with open(f, 'w') as fh:
                fh.write(RUSAGE)
            r = sa.parse_rusage(f)
        self.assertAlmostEqual(r['rss_gb'], 8.41, places=2)
        self.assertAlmostEqual(r['wall_h'], 1 + 2 / 60 + 3 / 3600, places=4)
        self.assertEqual(r['cpu_pct'], 431)
        self.assertEqual(r['exit'], 0)
        self.assertEqual(r['tool'], 'openroad')

    def test_measure_layout(self):
        with tempfile.TemporaryDirectory() as d:
            for sub in ('blk/run1/work/PNR/route1/run', 'blk/run1/work/PNR/route2/run',
                        'blk/run2/work/STA/timing1/func_ss/run'):
                os.makedirs(os.path.join(d, sub))
                with open(os.path.join(d, sub, 'x.log.rusage'), 'w') as fh:
                    fh.write(RUSAGE)
            m = sa.measure([d])
        self.assertEqual(m['files'], 3)
        st = {(s['flow'], s['stage']): s for s in m['stages']}
        self.assertEqual(st[('PNR', 'route')]['n'], 2)
        self.assertIn(('STA', 'timing'), st)

    def test_percentile(self):
        self.assertEqual(sa.pct([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 90), 9)
        self.assertEqual(sa.pct([5], 50), 5)
        self.assertIsNone(sa.pct([], 50))


class TestDeterministic(unittest.TestCase):
    def test_same_inputs_same_plan(self):
        a, b = plan(), plan()
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def test_model_not_mutated(self):
        before = copy.deepcopy(MODEL)
        plan(ha=True, target='onprem', lsf='no')
        self.assertEqual(before, MODEL)

    def test_every_role_has_reasoning(self):
        for p in (plan(), plan(target='onprem'), plan(users=2, projects=1, concurrent_runs=1, gui_users=1, lsf='no')):
            for r in p['plan']:
                self.assertTrue(r['why'], r['role'])

    def test_prices_never(self):
        self.assertIn('NOT INCLUDED', plan()['prices'])


class TestThresholds(unittest.TestCase):
    def test_small_team_single_box(self):
        p = plan(users=3, projects=1, concurrent_runs=2, gui_users=2, lsf='no')
        self.assertTrue(p['single_box']['feasible'], p['single_box']['why_not'])
        self.assertIn('single box (all roles)', roles(p))
        self.assertEqual(roles(p)['single box (all roles)']['count'], 1)

    def test_users_over_limit_multi(self):
        p = plan(users=MODEL['single_box']['max_users'] + 1, projects=1, concurrent_runs=1, gui_users=1)
        self.assertFalse(p['single_box']['feasible'])
        self.assertNotIn('single box (all roles)', roles(p))

    def test_ha_never_single(self):
        p = plan(users=2, projects=1, concurrent_runs=1, gui_users=1, ha=True)
        self.assertFalse(p['single_box']['feasible'])
        self.assertEqual(roles(p)['service host (web/app + run control + SQLite DBs)']['count'], 2)

    def test_compute_scales_with_runs(self):
        def cpu(p):
            r = [x for x in p['plan'] if x['role'].startswith('compute')][0]
            return r['count'] * r['vcpu']
        self.assertLessEqual(cpu(plan(concurrent_runs=4)), cpu(plan(concurrent_runs=12)))

    def test_compute_node_holds_biggest_job(self):
        r = [x for x in plan()['plan'] if x['role'].startswith('compute')][0]
        usable = r['ram_gb'] * MODEL['margins']['host_ram_usable'] - MODEL['os_reserve_gb']
        self.assertGreaterEqual(usable, (10.13 + 8.41) * MODEL['margins']['job_mem'])   # one whole run

    def test_no_lsf_combines_service_and_compute(self):
        p = plan(lsf='no')
        rs = roles(p)
        self.assertIn('run host (web/app + run control + SQLite + docker jobs)', rs)
        self.assertFalse(any(k.startswith('compute') for k in rs))

    def test_db_never_separate(self):
        db = roles(plan())['database']
        self.assertEqual(db['count'], 0)

    def test_gui_hosts(self):
        per = None
        p = plan(gui_users=17)
        rd = roles(p)['remote desktop (VNC / DCV)']
        per = int(rd['why'][0].split('/ ')[1].split()[0])
        self.assertEqual(rd['count'], -(-17 // per))

    def test_assumed_inputs_listed(self):
        p = sa.size_plan({'users': 4, 'projects': 1, 'concurrent_runs': 1}, MODEL, MEAS, INV)
        asked = {a['input'] for a in p['assumed']}
        self.assertTrue({'gui_users', 'target', 'lsf', 'storage_growth_gb_per_month', 'email'} <= asked)

    def test_fallback_flags_no_measure(self):
        p = sa.size_plan({'users': 10, 'projects': 3, 'concurrent_runs': 6, 'gui_users': 8, 'target': 'aws'},
                         MODEL, None, None)
        self.assertIn('NO-MEASURE', {r['id'] for r in p['risks']})
        self.assertEqual(p['job_demand']['source'], 'model')

    def test_storage(self):
        s = [x for x in plan(storage_growth_gb_per_month=10)['plan'] if x['role'].startswith('shared file')][0]
        exp = -(-((3 * 40.5 + 1.15 + 7.77) * MODEL['margins']['storage_headroom'] +
                  10 * MODEL['storage']['horizon_months']) // 1)
        self.assertEqual(s['disk_gb'], int(exp))


class TestAwsSelection(unittest.TestCase):
    CAT = MODEL['aws_catalog']

    def test_pick_smallest(self):
        self.assertEqual(sa.pick(self.CAT, ['m7i'], 5, 14)['type'], 'm7i.2xlarge')
        self.assertEqual(sa.pick(self.CAT, ['m7i', 'r7i'], 16, 64)['type'], 'm7i.4xlarge')
        self.assertEqual(sa.pick(self.CAT, ['r7i'], 2, 16)['type'], 'r7i.large')
        self.assertIsNone(sa.pick(self.CAT, ['t3'], 64, 512))

    def test_pick_compute_fits(self):
        t, n, usable = sa.pick_compute(self.CAT, ['r7i', 'm7i', 'c7i'], 144.6, 48, 13.2, 6, MODEL)
        self.assertGreaterEqual(n * usable, 144.6)
        self.assertGreaterEqual(n * t['vcpu'], 48)
        self.assertIn(t['family'], ('r7i', 'm7i', 'c7i'))

    def test_memory_heavy_prefers_r7i(self):
        t, n, _ = sa.pick_compute(self.CAT, ['r7i', 'm7i', 'c7i'], 700, 16, 13.2, 4, MODEL)
        self.assertEqual(t['family'], 'r7i')

    def test_aws_types_in_catalog(self):
        names = {c['type'] for c in self.CAT}
        for r in plan()['plan']:
            if r['vcpu'] and r['instance']:
                self.assertIn(r['instance'], names, r['role'])

    def test_onprem_classes(self):
        names = {c['type'] for c in MODEL['onprem_classes']}
        for r in plan(target='onprem')['plan']:
            if r['vcpu'] and r['role'] not in ('SMTP relay', 'backup'):
                self.assertIn(r['instance'], names, r['role'])

    def test_smtp_ses_on_aws(self):
        s = roles(plan())['SMTP relay']
        self.assertEqual(s['count'], 0)
        self.assertIn('SES', s['instance'])


class TestReportGate(unittest.TestCase):
    def _call(self, args):
        msgs = [{'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {}},
                {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call', 'params': {'name': 'report', 'arguments': args}}]
        env = dict(os.environ, CBFLOW_SG3_DISABLE='1')
        p = subprocess.run([sys.executable, os.path.join(SK, 'mcp', 'server.py')],
                           input='\n'.join(json.dumps(m) for m in msgs) + '\n', capture_output=True, text=True,
                           timeout=120, env=env)
        out = {r['id']: r for r in (json.loads(x) for x in p.stdout.splitlines() if x.strip())}
        return out[2]['result']

    def test_preview_then_write(self):
        root = os.path.realpath(os.path.join(SK, '..', '..', '..'))
        d = tempfile.mkdtemp(dir=os.path.join(root, '.mcp_cache') if os.path.isdir(os.path.join(root, '.mcp_cache'))
                             else root)
        out = os.path.join(d, 'hosting.md')
        base = {'users': 3, 'projects': 1, 'concurrent_runs': 1, 'gui_users': 1, 'target': 'aws', 'scan': False,
                'out': out}
        try:
            r = self._call(dict(base))
            self.assertNotIn('isError', r)
            res = json.loads(r['content'][0]['text'])
            self.assertTrue(res['status'].startswith('PREVIEW'))
            self.assertFalse(os.path.exists(out))
            r = self._call(dict(base, confirm=True, reason='user: write it'))
            res = json.loads(r['content'][0]['text'])
            self.assertEqual(res['status'], 'written')
            with open(out) as fh:
                self.assertTrue(fh.read().startswith('# CBflow hosting architecture'))
            r = self._call(dict(base, confirm=True, reason='again'))
            self.assertTrue(r.get('isError'))            # exists, no overwrite
        finally:
            if os.path.exists(out):
                os.remove(out)
            os.rmdir(d)

    def test_outside_roots_refused(self):
        r = self._call({'users': 1, 'projects': 1, 'concurrent_runs': 1, 'scan': False,
                        'out': '/etc/cbflow_hosting.md', 'confirm': True, 'reason': 'x'})
        self.assertTrue(r.get('isError'))


if __name__ == '__main__':
    unittest.main()
