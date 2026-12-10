"""SmartGrid v3 Full Chip Lead / Engineer roles, the Full Chip Explorer permission
and the Blocks Graph (hierarchy + library-tag edges) — stdlib unittest.

    cd global/utils/project_dashboard && python3 -m unittest v3.tests.test_v3_fullchip -v

Every test uses its own temporary store (CBFLOW_SG3_DB) and a temporary release /
library-tag tree — never the real ones.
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

from core import identity_db  # noqa: E402
from v3 import auth, policy, store, taggraph  # noqa: E402

PW = 'correct horse battery'
HIER = {'chip': {'level': 'DL1', 'parent': '', 'children': ['sub'], 'description': ''},
        'sub': {'level': 'DL2', 'parent': 'chip', 'children': ['leaf'], 'description': ''},
        'leaf': {'level': 'DL3', 'parent': 'sub', 'children': [], 'description': ''}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='sg3fc_')
        os.environ['CBFLOW_SG3_DB'] = os.path.join(self.tmp, 'id', 'smartgrid.db')
        self.con = store.connect()
        self.tops = mock.patch.object(policy, 'chip_tops', lambda p: {'chip'})
        self.tops.start()

    def tearDown(self):
        self.tops.stop()
        self.con.close()
        os.environ.pop('CBFLOW_SG3_DB', None)
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def mkuser(self, email, role=None, discipline='', blocks=(), login=None):
        t = time.time()
        self.con.execute("INSERT INTO users(email, name, pw_hash, unix_login, status, created, updated) "
                         "VALUES (?,?,?,?,'active',?,?)", (email, email.split('@')[0],
                                                         auth.hash_password(PW, iterations=1000), login, t, t))
        u = store.user(self.con, email=email)
        if role:
            store.add_membership(self.con, u['id'], 'opensky', role, discipline)
        for b in blocks:
            store.set_block(self.con, 'opensky', b, u['id'], 'owner')
        return u

    def sc(self, u):
        return policy.scope(self.con, store.user(self.con, uid=u['id']))


class TestFullChipRoles(Base):
    def test_roles_declared(self):
        for r in ('full_chip_lead', 'full_chip_engineer'):
            self.assertIn(r, store.ROLES)
            self.assertIn(r, store.TECH_ROLES)                  # invited / removed by the Chip Lead
            self.assertIn(r, store.ROLE_LABEL)

    def test_chip_lead_invites_full_chip_roles(self):
        cl = self.sc(self.mkuser('cl@x.com', 'chip_lead'))
        eng = self.sc(self.mkuser('e@x.com', 'engineer', 'PD'))
        for r in ('full_chip_lead', 'full_chip_engineer'):
            self.assertTrue(policy.can(cl, 'invite', 'opensky', role=r))
            self.assertFalse(policy.can(eng, 'invite', 'opensky', role=r))

    def test_view_every_block_act_on_top(self):
        for r in ('full_chip_lead', 'full_chip_engineer'):
            sc = self.sc(self.mkuser(f'{r}@x.com', r))
            self.assertTrue(policy.wide(sc, 'opensky'))
            self.assertIsNone(policy.domains(sc, 'opensky'))          # every discipline
            self.assertTrue(policy.sees_physical(sc, 'opensky'))
            self.assertTrue(policy.can(sc, 'view', 'opensky', 'leaf'))
            self.assertTrue(policy.can(sc, 'view_files', 'opensky', 'leaf'))
            self.assertFalse(policy.can(sc, 'view_files', 'opensky', 'leaf', restricted=['leaf']))
            self.assertIn('chip', policy.own_blocks(sc, 'opensky'))
            self.assertTrue(policy.can(sc, 'request:release', 'opensky', 'chip'))
            self.assertFalse(policy.can(sc, 'request:release', 'opensky', 'leaf'))   # acts on the top only
            self.assertTrue(policy.can(sc, 'chip', 'opensky'))
            self.assertFalse(policy.can(sc, 'team', 'opensky'))

    def test_full_chip_plus_engineer_keeps_own_blocks(self):
        u = self.mkuser('fe@x.com', 'full_chip_engineer', blocks=['leaf'])
        store.add_membership(self.con, u['id'], 'opensky', 'engineer', 'PD')
        sc = self.sc(u)
        self.assertTrue(policy.can(sc, 'request:release', 'opensky', 'leaf'))
        self.assertTrue(policy.can(sc, 'request:release', 'opensky', 'chip'))

    def test_approvals_top_only(self):
        fcl = self.sc(self.mkuser('fcl@x.com', 'full_chip_lead'))
        fce = self.sc(self.mkuser('fce@x.com', 'full_chip_engineer'))
        self.assertTrue(policy.can(fcl, 'approve:release', 'opensky', 'chip'))
        self.assertFalse(policy.can(fcl, 'approve:release', 'opensky', 'leaf'))
        self.assertFalse(policy.can(fce, 'approve:release', 'opensky', 'chip'))
        self.assertFalse(policy.can(fcl, 'approve:waiver', 'opensky', 'chip'))     # waivers stay with the Chip Lead
        steps = policy.route('release', {'exit': 'PRO_EXIT'})
        self.assertIn('full_chip_lead', steps[0]['roles'])
        self.assertEqual(policy.route('release', {'exit': 'BTO'})[0]['roles'], ['chip_lead'])   # tape-out: Chip Lead
        req = {'status': 'pending', 'requester_id': -5, 'steps': steps, 'step': 0, 'project': 'opensky',
               'block': 'chip', 'discipline': 'PD'}
        self.assertEqual(policy.eligible(fcl, req), (True, 'full_chip_lead'))
        self.assertEqual(policy.eligible(fcl, dict(req, block='leaf')), (False, ''))
        self.assertEqual(policy.eligible(fce, req), (False, ''))

    def test_explorer_permission(self):
        self.assertTrue(policy.can(self.sc(self.mkuser('cl@x.com', 'chip_lead')), 'chip', 'opensky'))
        self.assertTrue(policy.can(self.sc(self.mkuser('pl@x.com', 'project_lead')), 'chip', 'opensky'))
        self.assertFalse(policy.can(self.sc(self.mkuser('pm@x.com', 'project_manager')), 'chip', 'opensky'))
        self.assertFalse(policy.can(self.sc(self.mkuser('e@x.com', 'engineer', 'PD', ['leaf'])), 'chip', 'opensky'))

    def test_cli_mapping(self):
        lead = self.mkuser('fcl@x.com', 'full_chip_lead', blocks=['chip'], login='fcl')
        eng = self.mkuser('fce@x.com', 'full_chip_engineer', login='fce')
        self.assertEqual(sorted(identity_db.cli_roles_of_user(self.con, dict(lead))),
                         [('opensky', 'block_owner.chip'), ('opensky', 'engineer')])
        self.assertEqual(identity_db.cli_roles_of_user(self.con, dict(eng)), [('opensky', 'engineer')])


class TestTagGraph(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='sg3tg_')
        self.rel = os.path.join(self.tmp, 'rel')
        self.lib = os.path.join(self.tmp, 'lib')
        vals = {'release,path': self.rel, 'lib_tag_root': self.lib, 'technology': 'tech', 'lib_config_tag': 'BASE0'}
        self.p = [mock.patch.object(taggraph.dash_config, 'project_value', lambda p, k: vals.get(k, '')),
                  mock.patch.object(taggraph.dash_config, 'hierarchy', lambda p: HIER),
                  mock.patch.object(taggraph.dash_config, 'release_name', lambda k: 'RELEASE_COMPLETE')]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def release(self, phase, block, flow, tag, t):
        d = os.path.join(self.rel, phase, block, flow, tag)
        os.makedirs(d, exist_ok=True)
        rc = os.path.join(d, 'RELEASE_COMPLETE')
        open(rc, 'w').close()
        os.utime(rc, (t, t))
        return d

    def tag(self, name, blocks):
        d = os.path.join(self.lib, 'tech', 'projects', 'p', name)
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, 'lib_config.tcl'), 'w').close()
        with open(os.path.join(d, 'blocks_config.tcl'), 'w') as fh:
            for b, (path, copied, pv) in blocks.items():
                fh.write(f'set tech(block,{b},release) "{path}"\nset tech(block,{b},pv_release) "{pv}"\n')
                os.makedirs(os.path.join(d, 'block', b), exist_ok=True)
                src = os.path.join(d, 'block', b, 'SOURCE')
                open(src, 'w').close()
                os.utime(src, (copied, copied))

    def run_dir(self, block, tag):
        rd = os.path.join(self.tmp, 'runs', block)
        os.makedirs(os.path.join(rd, 'setup'), exist_ok=True)
        with open(os.path.join(rd, 'setup', 'user_config.tcl'), 'w') as fh:
            fh.write(f'set project(lib_config_tag) "{tag}"\n')
        return {'block': block, 'phase': 'P1', 'disc': 'PD', 'run_dir': rd, 'run': f'P1_run_PNR_{block}',
                'last_end': '2026-12-01T00:00:00'}

    def test_edges(self):
        leaf = self.release('P1', 'leaf', 'PNR', 'PRO_EXIT', 1000)
        sub = self.release('P1', 'sub', 'PNR', 'PRO_EXIT', 1000)
        self.release('P1', 'sub', 'ECO', 'PRO_EXIT_ECO1', 3000)          # newer than the copy in T1
        os.utime(os.path.join(leaf, 'RELEASE_COMPLETE'), (5000, 5000))   # re-released after T1 copied it
        self.tag('T1', {'leaf': (leaf, 2000, ''), 'sub': (sub, 2000, 'PENDING')})
        runs = [self.run_dir('sub', 'T1'), self.run_dir('chip', 'T1')]
        g = taggraph.graph('p', 'P1', runs, ['PRO_EXIT'])
        e = {(x['child'], x['parent']): x for x in g['edges']}
        self.assertEqual(e[('leaf', 'sub')]['state'], 'stale')
        self.assertEqual(e[('sub', 'chip')]['state'], 'old')
        self.assertTrue(e[('sub', 'chip')]['pv_pending'])
        n = {x['name']: x for x in g['nodes']}
        self.assertEqual(n['sub']['lib_tag'], 'T1')
        self.assertEqual(n['sub']['exit'], 'PRO_EXIT')
        self.assertEqual([t['tag'] for t in g['tags']], ['T1'])
        self.assertEqual(sorted(g['tags'][0]['used_by']), ['chip', 'sub'])

    def test_ok_and_missing(self):
        leaf = self.release('P1', 'leaf', 'PNR', 'PRO_EXIT', 1000)
        self.tag('T2', {'leaf': (leaf, 2000, '')})
        g = taggraph.graph('p', 'P1', [self.run_dir('sub', 'T2'), self.run_dir('chip', 'T2')], ['PRO_EXIT'])
        e = {(x['child'], x['parent']): x for x in g['edges']}
        self.assertEqual(e[('leaf', 'sub')]['state'], 'ok')
        self.assertEqual(e[('sub', 'chip')]['state'], 'missing')

    def test_default_tag_for_parents_without_runs(self):
        g = taggraph.graph('p', 'P1', [], ['PRO_EXIT'])
        n = {x['name']: x for x in g['nodes']}
        self.assertEqual((n['chip']['lib_tag'], n['chip']['lib_tag_src']), ('BASE0', 'project default'))
        self.assertEqual(n['leaf']['lib_tag'], '')                      # a leaf reads no child


if __name__ == '__main__':
    unittest.main()
