"""SmartGrid v3 process disciplines (Architecture / Design / Verification /
Integration): evidence matchers, status precedence, re-approval, domain-based
flow visibility and the routing of stage approvals (stdlib unittest).

    cd global/utils/project_dashboard && python3 -m unittest v3.tests.test_v3_lanes -v

Every test uses its own temporary store (CBFLOW_SG3_DB) and stubbed RACE /
release readers — never the real DB.
"""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
PD = os.path.dirname(os.path.dirname(HERE))                    # project_dashboard
ROOT = os.path.realpath(os.path.join(PD, '..', '..', '..'))
for p in (PD, os.path.join(ROOT, 'global', 'utils'), os.path.join(ROOT, 'global', 'utils', 'mcp')):
    if p not in sys.path:
        sys.path.insert(0, p)
os.environ.setdefault('CBFLOW_ROOT', ROOT)
for v in ('FLOW_CONFIG_VERSION', 'UTILITIES_VERSION', 'TECH_CONFIG_VERSION', 'PROJECT_CONFIG_VERSION'):
    os.environ.setdefault(v, 'v1.0.0')

from v3 import approvals, auth, data, policy, process, store, viewas  # noqa: E402

PW = 'correct horse battery'
HIER = {'top': {'parent': '', 'level': 'DL1'}, 'sub': {'parent': 'top', 'level': 'DL2'},
        'leaf': {'parent': 'sub', 'level': 'DL3'}}


def run(flow, block, phase, stages, name='r1', end='2026-12-01T10:00:00+00:00'):
    return {'flow': flow, 'block': block, 'phase': phase, 'run': f'{phase}_run_{flow}_{block}_{name}',
            'run_dir': f'/tmp/{phase}_run_{flow}_{block}_{name}', 'owner': 'eng', 'last_end': end, 'first_start': end,
            'stages': [{'stage': s, 'status': st, 'start': t or end, 'end': t or end, 'error': ''}
                       for s, st, t in stages]}


class Base(unittest.TestCase):
    RUNS = []
    RELEASES = {}

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='sg3lanes_')
        os.environ['CBFLOW_SG3_DB'] = os.path.join(self.tmp, 'smartgrid.db')
        self.con = store.connect()
        self.patches = [
            mock.patch.object(data, 'run_index', lambda p: list(self.RUNS)),
            mock.patch.object(data, 'block_releases', lambda p, b: self.RELEASES.get(b, {'phases': []})),
            mock.patch.object(data.dash_config, 'hierarchy', lambda p: HIER),
            mock.patch.object(process, '_root', lambda: self.tmp),
        ]
        for x in self.patches:
            x.start()

    def tearDown(self):
        for x in self.patches:
            x.stop()
        self.con.close()
        os.environ.pop('CBFLOW_SG3_DB', None)
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def mkuser(self, email, role=None, project='opensky', discipline='', blocks=()):
        t = time.time()
        self.con.execute("INSERT INTO users(email, name, pw_hash, status, created, updated) VALUES (?,?,?,'active',?,?)",
                         (email, email.split('@')[0], auth.hash_password(PW, iterations=1000), t, t))
        u = store.user(self.con, email=email)
        if role:
            for d in (discipline.split(',') if discipline else ['']):
                store.add_membership(self.con, u['id'], project, role, d)
        for b in blocks:
            store.set_block(self.con, project, b, u['id'], 'owner')
        return u

    def sc(self, u):
        return policy.scope(self.con, store.user(self.con, uid=u['id']))


class TestConfig(unittest.TestCase):
    def test_boards_and_recorded_stages(self):
        ids = [b['id'] for b in process.all_boards()]
        self.assertEqual(ids[:4], ['ARCH', 'RTL', 'DV', 'INT'])
        self.assertEqual([s['label'] for s in process.board_def('ARCH')['stages']],
                         ['Generate Spec', 'Requirements', 'Microarch'])
        self.assertEqual(len(process.board_def('DV')['stages']), 16)
        self.assertEqual(len(process.board_def('RTL')['stages']), 11)
        self.assertTrue(all(s.get('source') == 'slide' for s in process.board_def('INT')['stages']))
        for b in process.config()['boards']:                       # a linear chain, as on the board
            for i, s in enumerate(b['stages']):
                self.assertEqual(s['after'], [b['stages'][i - 1]['id']] if i else [])

    def test_no_lane_wording(self):
        for f in ('app.js', 'page.html'):
            with open(os.path.join(PD, 'v3', f), encoding='utf-8') as fh:
                txt = fh.read()
            for bad in ('your lane', 'Change lane', '>Lane', 'Lane<', 'stages approved in lane'):
                self.assertNotIn(bad, txt, f'{f}: user-visible "lane"')


class TestEvidence(Base):
    def test_node_matcher_latest_non_pending(self):
        self.RUNS = [run('RTL_LINT', 'leaf', 'P1', [('lint1', 'PENDING', None)], 'new', '2026-12-03T00:00:00+00:00'),
                     run('RTL_LINT', 'leaf', 'P1', [('lint1', 'FAIL', '2026-12-02T00:00:00+00:00')], 'mid'),
                     run('RTL_LINT', 'leaf', 'P1', [('lint1', 'DONE', '2026-12-01T00:00:00+00:00')], 'old'),
                     run('RTL_LINT', 'leaf', 'P0', [('lint1', 'DONE', '2026-12-05T00:00:00+00:00')], 'p0')]
        ev, tried = process.stage_evidence('opensky', 'leaf', 'P1', {'evidence': [{'flow': 'RTL_LINT', 'node': ['lint1']}]})
        self.assertEqual((ev['status'], ev['run']), ('stopped', 'P1_run_RTL_LINT_leaf_mid'))   # newest that ran
        self.assertEqual(tried, ['RTL_LINT · lint1'])
        ev, _ = process.stage_evidence('opensky', 'leaf', 'P2', {'evidence': [{'flow': 'RTL_LINT', 'node': ['lint1']}]})
        self.assertIsNone(ev)

    def test_first_matcher_wins_and_node_order(self):
        self.RUNS = [run('RTL_CDC', 'leaf', 'P1', [('cdc_analyze1', 'DONE', None), ('signoff1', 'RUNNING', None)])]
        st = {'evidence': [{'flow': 'RTL_CDC', 'node': ['signoff1', 'cdc_analyze1']}, {'exit': 'CDC_SIGNOFF'}]}
        ev, _ = process.stage_evidence('opensky', 'leaf', 'P1', st)
        self.assertEqual((ev['node'], ev['status']), ('signoff1', 'running'))

    def test_exit_matcher(self):
        self.RELEASES = {'leaf': {'phases': [{'phase': 'P1', 'releases': [
            {'tag': 'LINT_SIGNOFF', 'flow': 'RTL_LINT', 'exit': '', 'complete': True, 'verdict': '',
             'timestamp': '2026-12-01T10:00:00', 'variant': '', 'path': '/r/LINT_SIGNOFF'},
            {'tag': 'BTO', 'flow': 'STA', 'exit': 'BTO', 'complete': True, 'verdict': 'FAIL',
             'timestamp': '2026-12-02T10:00:00', 'variant': '', 'path': '/r/BTO'}]}]}}
        ev, _ = process.stage_evidence('opensky', 'leaf', 'P1', {'evidence': [{'exit': 'LINT_SIGNOFF'}]})
        self.assertEqual((ev['kind'], ev['status'], ev['tag']), ('release', 'done', 'LINT_SIGNOFF'))
        ev, _ = process.stage_evidence('opensky', 'leaf', 'P1', {'evidence': [{'exit': 'BTO'}]})
        self.assertEqual(ev['status'], 'stopped')
        ev, _ = process.stage_evidence('opensky', 'leaf', 'P1', {'evidence': [{'exit': 'SPEC_EXIT'}]})
        self.assertIsNone(ev)

    def test_artifact_matcher_and_parent_scope(self):
        os.makedirs(os.path.join(self.tmp, 'inputs/opensky/leaf/P1/spec'))
        open(os.path.join(self.tmp, 'inputs/opensky/leaf/P1/spec/uarch.md'), 'w').write('x')
        m = {'artifact': ['inputs/{project}/{block}/{phase}/spec/uarch.md']}
        ev, _ = process.stage_evidence('opensky', 'leaf', 'P1', {'evidence': [m]})
        self.assertEqual((ev['kind'], ev['path']), ('artifact', 'inputs/opensky/leaf/P1/spec/uarch.md'))
        self.assertIsNone(process.stage_evidence('opensky', 'leaf', 'P2', {'evidence': [m]})[0])
        # parent_or_self + contains: the parent's filelist must name the block
        os.makedirs(os.path.join(self.tmp, 'inputs/opensky/sub/P1'))
        f = os.path.join(self.tmp, 'inputs/opensky/sub/P1/sub.f')
        open(f, 'w').write('rtl/other.sv\n')
        pm = {'scope': 'parent_or_self', 'contains': '{block}', 'artifact': ['inputs/{project}/{scope_block}/{phase}/{scope_block}.f']}
        self.assertIsNone(process.stage_evidence('opensky', 'leaf', 'P1', {'evidence': [pm]})[0])
        open(f, 'w').write('rtl/leaf.sv\n')
        ev, _ = process.stage_evidence('opensky', 'leaf', 'P1', {'evidence': [pm]})
        self.assertEqual(ev['block'], 'sub')
        # a top block reads its own data
        self.RUNS = [run('RTL_LINT', 'top', 'P1', [('compile1', 'DONE', None)])]
        ev, _ = process.stage_evidence('opensky', 'top', 'P1', {'evidence': [
            {'scope': 'parent_or_self', 'flow': 'RTL_LINT', 'node': ['compile1']}]})
        self.assertEqual(ev['block'], 'top')

    def test_unmapped_stage_is_not_run(self):
        b = process.evaluate(self.con, 'opensky', 'leaf', 'P1', 'DV')
        co = next(s for s in b['stages'] if s['id'] == 'co_simulation')
        self.assertEqual((co['status'], co['evidence'], co['mapped']), ('not_run', None, False))
        self.assertIn('Co-simulation', b['unmapped'])
        self.assertTrue(all(s['status'] == 'not_run' for s in b['stages']))      # no runs -> nothing invented


class TestStatus(unittest.TestCase):
    def test_precedence(self):
        appr = {'payload': {'evidence': {'at_ts': 100.0}}, 'decided_at': 200.0}
        self.assertEqual(process.combine('done', 100.0, appr), 'approved')
        self.assertEqual(process.combine('done', 150.0, appr), 'reapprove')     # newer run than the approval saw
        self.assertEqual(process.combine('running', 300.0, appr), 'reapprove')
        self.assertEqual(process.combine('running', 300.0, None), 'running')
        self.assertEqual(process.combine('stopped', 1.0, None), 'stopped')
        self.assertEqual(process.combine(None, None, None), 'not_run')
        self.assertEqual(process.STATUSES, ('approved', 'reapprove', 'running', 'stopped', 'done', 'skipped', 'not_run'))


class TestVisibility(Base):
    def test_domains_and_flows(self):
        rtl = self.sc(self.mkuser('rtl@x.com', 'engineer', discipline='RTL', blocks=['leaf']))
        dv = self.sc(self.mkuser('dv@x.com', 'engineer', discipline='DV', blocks=['leaf']))
        pd = self.sc(self.mkuser('pd@x.com', 'engineer', discipline='PD', blocks=['leaf']))
        arch = self.sc(self.mkuser('ar@x.com', 'domain_lead', discipline='ARCH', blocks=['leaf']))
        both = self.sc(self.mkuser('rd@x.com', 'engineer', discipline='RTL,DV', blocks=['leaf']))
        legacy = self.sc(self.mkuser('old@x.com', 'engineer', blocks=['leaf']))
        cl = self.sc(self.mkuser('cl@x.com', 'chip_lead'))
        self.assertEqual(policy.domains(rtl, 'opensky'), {'RTL'})
        self.assertIsNone(policy.domains(cl, 'opensky'))
        self.assertIsNone(policy.domains(legacy, 'opensky'))                     # old rows keep working
        vr = policy.visible_flows(rtl, 'opensky')
        self.assertIn('RTL_LINT', vr)
        self.assertFalse(vr & {'TB_SETUP', 'M1_EXEC', 'DV_SIGNOFF', 'PNR', 'STA', 'SYNTH', 'FP'})
        vd = policy.visible_flows(dv, 'opensky')
        self.assertTrue({'TB_SETUP', 'M1_EXEC', 'DV_SIGNOFF'} <= vd)
        self.assertFalse(vd & {'RTL_LINT', 'PNR', 'SYNTH', 'STA'})
        self.assertEqual(policy.visible_flows(arch, 'opensky'), {'RTL_SPEC'})   # ARCH owns no flows: its board's
        self.assertTrue({'RTL_LINT', 'TB_SETUP'} <= policy.visible_flows(both, 'opensky'))
        self.assertIsNone(policy.visible_flows(cl, 'opensky'))
        self.assertIn('PNR', policy.visible_flows(pd, 'opensky'))
        self.assertTrue(policy.sees_physical(pd, 'opensky'))
        self.assertFalse(policy.sees_physical(rtl, 'opensky'))
        self.assertFalse(policy.sees_physical(dv, 'opensky'))
        self.assertTrue(policy.sees_physical(cl, 'opensky'))
        self.assertEqual(policy.process_boards(rtl, 'opensky'), [('RTL', True)])
        self.assertEqual(policy.process_boards(dv, 'opensky'), [('DV', True)])
        self.assertEqual([b for b, _ in policy.process_boards(cl, 'opensky')][:6],
                         ['ARCH', 'RTL', 'DV', 'INT', 'DFT', 'PD'])
        # jobs filter
        import v3
        jobs = {'jobs': [{'block': 'leaf', 'flow': f, 'needs_you': False, 'kind': 'done', 'error': ''}
                         for f in ('RTL_LINT', 'TB_SETUP', 'PNR')], 'counts': {}}
        self.assertEqual([x['flow'] for x in v3._filter_jobs(rtl, 'opensky', jobs)['jobs']], ['RTL_LINT'])
        self.assertEqual([x['flow'] for x in v3._filter_jobs(dv, 'opensky', jobs)['jobs']], ['TB_SETUP'])

    def test_invite_several_disciplines(self):
        cl = self.mkuser('cl@x.com', 'chip_lead')
        tok = auth.create_invite(self.con, cl['id'], 'n@x.com', 'opensky', 'engineer', 'RTL,DV', ['leaf'])
        u = auth.accept_invite(self.con, tok, 'N', 'a long enough password')
        self.assertEqual(sorted(m['discipline'] for m in store.memberships(self.con, u['id'])), ['DV', 'RTL'])
        with self.assertRaises(auth.AuthError):
            auth.create_invite(self.con, cl['id'], 'z@x.com', 'opensky', 'domain_lead', '')
        with self.assertRaises(auth.AuthError):
            auth.create_invite(self.con, cl['id'], 'z@x.com', 'opensky', 'engineer', 'XYZ')

    def test_view_as_rtl_engineer(self):
        admin = self.mkuser('sa@x.com')
        store.add_membership(self.con, admin['id'], '*', 'super_admin')
        real = self.sc(admin)
        sess = {'token_hash': 'h' * 64}
        viewas.start(self.con, sess, real, {'mode': 'role', 'role': 'engineer', 'project': 'opensky',
                                            'discipline': 'RTL', 'blocks': ['leaf']}, ['opensky'], lambda p: list(HIER))
        sc = viewas.apply(self.con, sess, real)
        self.assertEqual(policy.domains(sc, 'opensky'), {'RTL'})
        self.assertEqual(policy.process_boards(sc, 'opensky'), [('RTL', True)])
        viewas.stop(self.con, sess, real)


class TestStageApprovals(Base):
    def setUp(self):
        super().setUp()
        self.RUNS = [run('RTL_LINT', 'leaf', 'P1', [('compile1', 'DONE', '2026-12-01T10:00:00+00:00'),
                                                    ('lint1', 'FAIL', '2026-12-01T10:05:00+00:00')])]
        self.eng = self.mkuser('eng@x.com', 'engineer', discipline='RTL', blocks=['leaf'])
        self.dvlead = self.mkuser('dvl@x.com', 'domain_lead', discipline='DV', blocks=['leaf'])
        self.lead = self.mkuser('rl@x.com', 'domain_lead', discipline='RTL', blocks=['leaf'])

    def ctx(self):
        import v3
        return {'blocks': list(HIER), 'phases': ['P0', 'P1'],
                'stage_eval': lambda bid, sid, ph: v3._stage_eval(self.con, 'opensky', 'leaf', bid, sid, ph)}

    def file(self, user, stage='compile', board='RTL'):
        return approvals.create(self.con, self.sc(user), 'stage', 'opensky', 'leaf', '', '',
                                {'board': board, 'stage': stage, 'phase': 'P1'}, self.ctx())

    def test_routing_and_decision(self):
        rid = self.file(self.eng)
        r = store.request(self.con, rid)
        self.assertEqual((r['kind'], r['discipline']), ('stage', 'RTL'))
        self.assertEqual(r['steps'][0]['roles'], ['domain_lead', 'full_chip_lead', 'project_lead', 'chip_lead'])
        self.assertEqual(r['payload']['evidence']['node'], 'compile1')          # the server's snapshot
        self.assertFalse(policy.eligible(self.sc(self.eng), r)[0])               # no self-approval
        self.assertFalse(policy.eligible(self.sc(self.dvlead), r)[0])            # another domain's lead
        self.assertEqual(policy.eligible(self.sc(self.lead), r), (True, 'domain_lead'))
        self.assertIn(rid, [x['id'] for x in approvals.listing(self.con, self.sc(self.lead), 'opensky', 'needs')])
        with self.assertRaises(ValueError):                                      # one pending at a time
            self.file(self.eng)
        b = process.evaluate(self.con, 'opensky', 'leaf', 'P1', 'RTL')
        self.assertEqual(next(s for s in b['stages'] if s['id'] == 'compile')['pending'], rid)
        approvals.decide(self.con, self.sc(self.lead), rid, 'approve', '')
        b = process.evaluate(self.con, 'opensky', 'leaf', 'P1', 'RTL')
        st = next(s for s in b['stages'] if s['id'] == 'compile')
        self.assertEqual((st['status'], st['approval']['by']), ('approved', 'rl@x.com'))
        self.assertEqual(b['approved'], 1)
        self.assertTrue(self.con.execute("SELECT 1 FROM audit WHERE action='request_approved' AND target=?",
                                         (rid,)).fetchone())
        # a newer run of the node -> re-approval needed
        self.RUNS = [run('RTL_LINT', 'leaf', 'P1', [('compile1', 'DONE', '2026-12-04T10:00:00+00:00')], 'r2')] + self.RUNS
        st = process.stage_status(self.con, 'opensky', 'leaf', 'P1', 'RTL', 'compile')
        self.assertEqual(st['status'], 'reapprove')
        rid2 = self.file(self.eng)
        self.assertTrue(store.request(self.con, rid2)['payload']['reapproval'])

    def test_refusals(self):
        with self.assertRaises(ValueError):                                      # stopped: not approvable
            self.file(self.eng, 'lint')
        with self.assertRaises(ValueError):                                      # not run
            self.file(self.eng, 'cdc')
        with self.assertRaises(PermissionError):                                 # an RTL engineer, DV board
            self.file(self.eng, 'tb_architecture', 'DV')
        with self.assertRaises(ValueError):
            self.file(self.eng, 'nope')


if __name__ == '__main__':
    unittest.main()
