"""CBflow databases: identity DB (web + CLI), process DB, approval gates,
stage-status history, the v3 store wrapper and the one-time migration.

    cd global/utils && python3 -m unittest core.tests.test_cbflow_dbs -v

Every test works on temporary copies (CBFLOW_IDENTITY_DB / CBFLOW_PROCESS_DB_DIR
in a temp dir); the real smartgrid.db is only READ (sqlite backup to a copy).
"""
import copy
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
UTILS = os.path.dirname(os.path.dirname(HERE))
ROOT = os.path.realpath(os.path.join(UTILS, '..', '..'))
for p in (UTILS, os.path.join(UTILS, 'commands'), os.path.join(UTILS, 'project_dashboard')):
    if p not in sys.path:
        sys.path.insert(0, p)
os.environ.setdefault('CBFLOW_ROOT', ROOT)
for v in ('FLOW_CONFIG_VERSION', 'UTILITIES_VERSION', 'TECH_CONFIG_VERSION', 'PROJECT_CONFIG_VERSION'):
    os.environ.setdefault(v, 'v1.0.0')

from core import access, approval_gate, identity_db, process_db, process_status  # noqa: E402

REAL_ROLES = os.path.join(ROOT, 'global', 'config', 'access', 'roles.json')
REAL_SG3 = os.path.join(ROOT, '.smartgrid_v3', 'smartgrid.db')

ACTIONS = ['read', 'run.create', 'run.mutate', 'release.exit:PRO_EXIT', 'release.exit:BTO', 'release.exit:MTO',
           'release.exit:BTO_ECO1', 'release.exit:FP_EXIT', 'release.lock:BTO', 'release.lock:PLACE_EXIT',
           'release.candidate:PLACE_EXIT', 'release.candidate:MTO', 'release.publish', 'release.override',
           'checklist.signoff', 'waiver.request', 'waiver.approve', 'release.cleanup', 'config.project.global',
           'flow.release.pin', 'project.manage', 'access.grant', 'config.project:PD', 'config.project:RTL',
           'config.project', 'libtag.project', 'libtag.base', 'config.framework:PD', 'config.framework:DV',
           'config.framework', 'flow.release.cut', 'project.create', 'project.lead_change', 'access.admin',
           'framework.lock']

RICH = {
    'enforce': {'default': False, 'framework': True, 'projects': {'alpha': True}},
    'cad_admin': ['root1'],
    'flow_owner': {'PD': ['fo_pd'], 'DFT': [], 'DV': ['fo_dv'], 'RTL': []},
    'projects': {
        'alpha': {'chip_lead': ['cl1'], 'discipline_lead': {'PD': ['dl_pd'], 'DFT': [], 'DV': ['dl_dv'], 'RTL': ['dl_rtl'],
                                                            'AD': ['dl_ad']},
                  'block_owner': {'gcd': ['bo1', 'eng1'], 'mac': ['bo2']}, 'engineer': ['eng1', 'eng2'],
                  'viewer': ['view1'], 'grant_read': ['gr1']},
        'beta': {'chip_lead': [], 'discipline_lead': {'PD': ['cl1']}, 'block_owner': {}, 'engineer': ['eng2'],
                 'viewer': [], 'grant_read': []},
        'empty': {'chip_lead': [], 'discipline_lead': {'PD': [], 'DFT': [], 'DV': [], 'RTL': []}, 'block_owner': {},
                  'engineer': [], 'viewer': [], 'grant_read': []},
    }}


def logins_of(d):
    out = set(d.get('cad_admin') or [])
    for v in (d.get('flow_owner') or {}).values():
        out |= set(v)
    for pr in (d.get('projects') or {}).values():
        for v in pr.values():
            if isinstance(v, list):
                out |= set(v)
            else:
                for vv in v.values():
                    out |= set(vv)
    return out


def blocks_of(d):
    return {b for pr in (d.get('projects') or {}).values() for b in (pr.get('block_owner') or {})}


def golden(a, b, extra_projects=()):
    """[(case, decision a, decision b)] where the two roles dicts disagree."""
    users = sorted(logins_of(a) | logins_of(b) | {'nobody'})
    projects = sorted(set(a.get('projects') or {}) | set(b.get('projects') or {}) | set(extra_projects)) + [None]
    discs = [None] + list(access.DISCIPLINES)
    blocks = [None] + sorted(blocks_of(a) | blocks_of(b) | {'other_block'})
    bad, n = [], 0
    for u in users:
        for p in projects:
            for act in ACTIONS:
                for d in discs:
                    for bl in blocks:
                        n += 1
                        x = access.can(act, p, d, bl, u, a)[0]
                        y = access.can(act, p, d, bl, u, b)[0]
                        if x != y:
                            bad.append(((u, p, act, d, bl), x, y))
        for p in projects:
            if access.enforced(p, a) != access.enforced(p, b):
                bad.append((('enforced', p), access.enforced(p, a), access.enforced(p, b)))
    return bad, n


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='cbflowdbs_')
        self.idb = os.path.join(self.tmp, 'identity', 'cbflow_identity.db')
        self.pdir = os.path.join(self.tmp, 'race')
        self.env = {k: os.environ.get(k) for k in ('CBFLOW_IDENTITY_DB', 'CBFLOW_PROCESS_DB_DIR', 'CBFLOW_SG3_DB',
                                                   'CBFLOW_ACCESS_ROLES', 'CBFLOW_APPROVAL_GATE_TEST')}
        os.environ['CBFLOW_IDENTITY_DB'] = self.idb
        os.environ['CBFLOW_PROCESS_DB_DIR'] = self.pdir
        for k in ('CBFLOW_SG3_DB', 'CBFLOW_ACCESS_ROLES', 'CBFLOW_APPROVAL_GATE_TEST'):
            os.environ.pop(k, None)

    def tearDown(self):
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def mkuser(self, con, email, login=None, status='active'):
        t = time.time()
        con.execute('INSERT INTO users(email, name, unix_login, status, created, updated) VALUES (?,?,?,?,?,?)',
                    (email, email, login, status, t, t))
        return identity_db.user(con, email=email)


class TestIdentity(Tmp):
    def test_location_and_permissions(self):
        con = identity_db.connect()
        con.close()
        self.assertTrue(os.path.isfile(self.idb))
        self.assertEqual(os.stat(self.idb).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(os.path.dirname(self.idb)).st_mode & 0o777, 0o700)
        os.environ.pop('CBFLOW_IDENTITY_DB')
        self.assertEqual(identity_db.db_path(), os.path.expanduser('~/.cbflow/identity/cbflow_identity.db'))
        self.assertEqual(identity_db.keep_backups(), 14)

    def test_mapping_every_role(self):
        con = identity_db.connect()
        discs = access.DISCIPLINES
        cases = {
            'super_admin': ('*', '', {'cad_admin'}),
            'cad_manager': ('*', '', {'cad_admin'}),
            'cad_member': ('*', '', {'viewer'}),
            'project_manager': ('alpha', '', {'viewer'}),
            'chip_lead': ('alpha', '', {'chip_lead'}),
            'project_lead': ('alpha', '', {f'discipline_lead.{d}' for d in discs}),
            'engineer': ('alpha', '', {'engineer'}),
        }
        for role, (proj, d, want) in cases.items():
            u = self.mkuser(con, f'{role}@x.com', role)
            identity_db.add_membership(con, u['id'], proj, role, d)
        for dom, cli in (('ARCH', 'RTL'), ('RTL', 'RTL'), ('INT', 'RTL'), ('DV', 'DV'), ('DFT', 'DFT'), ('PD', 'PD'),
                         ('AD', 'AD'), ('AL', 'AL')):
            u = self.mkuser(con, f'dl_{dom.lower()}@x.com', f'dl_{dom.lower()}')
            identity_db.add_membership(con, u['id'], 'alpha', 'domain_lead', dom)
            cases[f'dl_{dom.lower()}'] = ('alpha', dom, {f'discipline_lead.{cli}'})
        u = self.mkuser(con, 'bo@x.com', 'bo')
        identity_db.add_membership(con, u['id'], 'alpha', 'engineer', 'PD')
        identity_db.set_block(con, 'alpha', 'gcd', u['id'], 'owner')
        identity_db.set_block(con, 'alpha', 'mac', u['id'], 'member')
        cases['bo'] = ('alpha', '', {'engineer', 'block_owner.gcd'})
        u = self.mkuser(con, 'fo@x.com', 'fo')
        identity_db.add_cli_membership(con, u['id'], 'flow_owner', '*', 'PD')
        cases['fo'] = ('alpha', '', {'flow_owner.PD'})
        u = self.mkuser(con, 'off@x.com', 'off', status='disabled')
        identity_db.add_membership(con, u['id'], 'alpha', 'chip_lead')
        cases['off'] = ('alpha', '', set())
        d = identity_db.to_roles_dict(con)
        for login, (proj, _, want) in cases.items():
            p = 'alpha' if proj == '*' else proj
            self.assertEqual(access.roles_of(login, p, d), want, login)
        # CAD Member: viewer on every project
        self.assertIn('cad_member', d['projects']['alpha']['viewer'])
        con.close()

    def test_golden_rich_roles(self):
        """A rich roles.json round-trips through the identity DB with identical decisions."""
        con = identity_db.connect()
        rep = identity_db.import_roles_json(con, copy.deepcopy(RICH), {})
        self.assertTrue(rep)
        d = identity_db.to_roles_dict(con)
        bad, n = golden(RICH, d)
        self.assertGreater(n, 10000)
        for u in logins_of(RICH) | {'nobody'}:
            for p in list(RICH['projects']) + [None]:
                self.assertEqual(access.roles_of(u, p, RICH), access.roles_of(u, p, d), (u, p))
        self.assertEqual(bad[:5], [], f'{len(bad)} of {n} decisions differ')
        # placeholders are CLI-only, invited, no password
        u = identity_db.user_by_login_any(con, 'eng1')
        self.assertTrue(identity_db.is_placeholder(u))
        self.assertEqual(u['status'], 'invited')
        self.assertIsNone(u['pw_hash'])
        # idempotent
        identity_db.import_roles_json(con, copy.deepcopy(RICH), {})
        self.assertEqual(identity_db.to_roles_dict(con), d)
        con.close()

    def test_grant_revoke_cli(self):
        con = identity_db.connect()
        sa = self.mkuser(con, 'sa@x.com', 'sa')
        identity_db.add_membership(con, sa['id'], '*', 'super_admin')
        self.assertEqual(identity_db.grant_cli_role(con, 'sa', 'cad_admin')[0], False)          # already via SA
        self.assertTrue(identity_db.grant_cli_role(con, 'neo', 'discipline_lead', 'alpha', 'PD')[0])
        self.assertIn('neo', identity_db.to_roles_dict(con)['projects']['alpha']['discipline_lead']['PD'])
        self.assertTrue(identity_db.revoke_cli_role(con, 'neo', 'discipline_lead', 'alpha', 'PD')[0])
        self.assertNotIn('discipline_lead.PD', access.roles_of('neo', 'alpha', identity_db.to_roles_dict(con)))
        with self.assertRaises(ValueError):
            identity_db.revoke_cli_role(con, 'sa', 'cad_admin')
        con.close()

    def test_access_reads_identity_db_else_roles_json(self):
        rj = os.path.join(self.tmp, 'roles.json')
        json.dump(RICH, open(rj, 'w'))
        self.assertEqual(access.roles_source()[0], 'roles.json')            # no identity DB yet
        con = identity_db.connect()
        identity_db.import_roles_json(con, copy.deepcopy(RICH), {})
        con.close()
        self.assertEqual(access.roles_source(), ('identity', self.idb))
        self.assertEqual(access.roles_of('cl1', 'alpha'), {'chip_lead'})
        os.environ['CBFLOW_ACCESS_ROLES'] = rj                              # explicit file wins
        self.assertEqual(access.roles_source(), ('roles.json', rj))


class TestGoldenReal(Tmp):
    """The current roles.json + a copy of the real v3 store: identical decisions."""

    def test_golden_real(self):
        if not os.path.isfile(REAL_ROLES):
            self.skipTest('no roles.json')
        roles = json.load(open(REAL_ROLES))
        src = os.path.join(self.tmp, 'smartgrid.db')
        if os.path.isfile(REAL_SG3):
            s, d = sqlite3.connect(f'file:{REAL_SG3}?mode=ro', uri=True), sqlite3.connect(src)
            s.backup(d)
            s.close()
            d.close()
        else:
            con = identity_db.connect(src)
            con.close()
        import db_cmd
        out = db_cmd.migrate(src, self.idb, roles=copy.deepcopy(roles), keep_source=True, log=lambda *_: None)
        self.assertTrue(os.path.isfile(src))
        d = identity_db.load_roles_dict(self.idb)
        bad, n = golden(roles, d)
        self.assertEqual(bad[:5], [], f'{len(bad)} of {n} decisions differ')
        self.assertEqual(set(d['projects']), set(roles['projects']))
        for u in logins_of(roles) | {'nobody'}:                 # the exact role sets, per project
            for p in list(roles['projects']) + [None]:
                self.assertEqual(access.roles_of(u, p, roles), access.roles_of(u, p, d), (u, p))
        con = identity_db.connect(self.idb)
        u = identity_db.user_by_login_any(con, 'vmerugu')
        if u and os.path.isfile(REAL_SG3):
            self.assertEqual(u['email'], identity_db.SUPER_ADMIN_EMAIL)
        con.close()
        # idempotent
        db_cmd.migrate(src, self.idb, roles=copy.deepcopy(roles), keep_source=True, log=lambda *_: None)
        self.assertEqual(identity_db.load_roles_dict(self.idb), d)
        self.assertIn('report', out)


class TestProcessAndGate(Tmp):
    def req(self, con, kind='release', block='gcd', status='approved', role='chip_lead', **pl):
        steps = [{'roles': ['chip_lead'], 'label': 'Chip Lead'}]
        rid = process_db.insert_request(con, kind, 'alpha', 't', steps, pl, block, 'PD', 1, 'a@x.com', 'pending')
        if status == 'approved':
            con.execute("UPDATE requests SET status='approved', decided_label='cl@x.com', decided_role=?, "
                        'decided_at=? WHERE id=?', (role, time.time(), rid))
        return rid

    def test_location(self):
        self.assertEqual(process_db.db_path('alpha'), os.path.join(self.pdir, 'alpha_process.db'))
        os.environ.pop('CBFLOW_PROCESS_DB_DIR')
        self.assertEqual(process_db.db_path('opensky'),
                         os.path.join(process_db.race_dir('opensky'), 'opensky_process.db'))
        os.environ['CBFLOW_PROCESS_DB_DIR'] = self.pdir

    def test_gate_modes(self):
        # no process DB: warn (default), never created
        r = approval_gate.check('alpha', 'release', 'gcd', 'P1', 'PNR', 'PRO_EXIT')
        self.assertEqual(r['status'], 'warn')
        self.assertIn('request it in SmartGrid', r['message'])
        self.assertFalse(os.path.exists(process_db.db_path('alpha')))
        con = process_db.connect('alpha')
        process_db.set_gate_mode(con, 'alpha', 'release', 'enforce')
        self.assertEqual(approval_gate.check('alpha', 'release', 'gcd', 'P1', 'PNR', 'PRO_EXIT')['status'], 'refused')
        self.assertEqual(approval_gate.check('alpha', 'release', 'gcd', 'P1', 'PNR', 'PRO_EXIT',
                                             test_mode=True)['status'], 'exempt')
        os.environ['CBFLOW_APPROVAL_GATE_TEST'] = '1'
        self.assertEqual(approval_gate.check('alpha', 'release', 'gcd', 'P1', 'PNR', 'PRO_EXIT',
                                             test_mode=True)['status'], 'refused')
        rid = self.req(con, exit='PRO_EXIT', phase='P1')
        self.req(con, exit='PRO_EXIT', status='pending')
        self.assertEqual(approval_gate.check('alpha', 'release', 'other', 'P1', 'PNR', 'PRO_EXIT')['status'], 'refused')
        self.assertEqual(approval_gate.check('alpha', 'release', 'gcd', 'P2', 'PNR', 'PRO_EXIT')['status'], 'refused')
        self.assertEqual(approval_gate.check('alpha', 'release', 'gcd', 'P1', 'PNR', 'PRO_EXIT',
                                             publish=True)['status'], 'refused')       # asked without publish
        r = approval_gate.check('alpha', 'release', 'gcd', 'P1', 'PNR', 'PRO_EXIT')
        self.assertEqual((r['status'], r['request']['id']), ('approved', rid))
        approval_gate.consume('alpha', rid, {'release': '/rel/P1/gcd/PNR/PRO_EXIT', 'version': 'v3'})
        self.assertEqual(approval_gate.check('alpha', 'release', 'gcd', 'P1', 'PNR', 'PRO_EXIT')['status'], 'refused')
        q = process_db.request(con, rid)
        self.assertEqual(q['payload']['release']['version'], 'v3')
        self.assertTrue(q['consumed_at'])
        # a non-eligible decider does not count; off turns the gate off
        self.req(con, exit='PRO_EXIT', role='engineer')
        self.assertEqual(approval_gate.check('alpha', 'release', 'gcd', 'P1', 'PNR', 'PRO_EXIT')['status'], 'refused')
        process_db.set_gate_mode(con, 'alpha', 'release', 'off')
        self.assertEqual(approval_gate.check('alpha', 'release', 'gcd', 'P1', 'PNR', 'PRO_EXIT')['status'], 'off')
        process_db.set_gate_mode(con, 'alpha', 'waiver', 'enforce')
        self.req(con, 'waiver', exit='BTO', check='TMG-010')
        self.assertEqual(approval_gate.check('alpha', 'waiver', 'gcd', exit_='BTO', check_id='TMG-001')['status'],
                         'refused')
        self.assertEqual(approval_gate.check('alpha', 'waiver', 'gcd', exit_='BTO', check_id='TMG-010')['status'],
                         'approved')
        with self.assertRaises(ValueError):
            process_db.set_gate_mode(con, 'alpha', 'release', 'strict')
        con.close()

    def test_stage_status_change_only(self):
        con = process_db.connect('alpha')
        ev = {'kind': 'node', 'status': 'done', 'flow': 'RTL_LINT', 'node': 'lint1', 'run': 'r1', 'at': 'x'}
        w = lambda st, e, a='': process_db.record_stage_status(con, 'alpha', 'gcd', 'P1', 'RTL', 'lint', st, e, a)  # noqa
        self.assertTrue(w('done', ev))
        self.assertFalse(w('done', dict(ev, label='ignored', at_ts=1)))
        self.assertTrue(w('approved', ev, 'R1'))
        self.assertFalse(w('approved', ev, 'R1'))
        self.assertTrue(w('reapprove', dict(ev, run='r2'), 'R1'))
        rows = process_db.stage_history(con, 'alpha', 'gcd')
        self.assertEqual([r['status'] for r in rows], ['reapprove', 'approved', 'done'])
        con.close()

    def test_race_hook_noop_without_db(self):
        t0 = time.time()
        self.assertIsNone(process_status.record_after_job('alpha', 'gcd', 'P1', 'RTL_LINT', 'lint1'))
        self.assertFalse(os.path.exists(process_db.db_path('alpha')))
        process_db.connect('alpha').close()
        self.assertIsNone(process_status.record_after_job('alpha', 'gcd', 'P1', 'NOFLOW', 'x'))   # feeds no board
        self.assertLess(time.time() - t0, 1.0)
        os.environ['CBFLOW_PROCESS_HOOK'] = '0'
        self.assertIsNone(process_status.record_after_job('alpha', 'gcd', 'P1', 'RTL_LINT', 'lint1'))
        os.environ.pop('CBFLOW_PROCESS_HOOK')

    def test_race_hook_records(self):
        process_db.connect('alpha').close()
        from unittest import mock
        b = {'phase': 'P1', 'stages': [{'id': 'lint', 'status': 'done', 'evidence': {'kind': 'node', 'flow': 'RTL_LINT',
                                                                                    'node': 'lint1'}}]}
        with mock.patch.object(process_status, 'evaluate', lambda *a, **k: b), \
                mock.patch.object(process_status, 'default_phase', lambda p, bl, ph=None: ph or 'P1'):
            t = process_status.record_after_job('alpha', 'gcd', 'P1', 'RTL_LINT', 'lint1', wait=True)
        self.assertIsNotNone(t)
        con = process_db.connect('alpha')
        rows = process_db.stage_history(con, 'alpha', 'gcd')
        want = process_status.boards_for('RTL_LINT', 'lint1')
        self.assertTrue(want)
        self.assertEqual(sorted((r['board'], r['stage'], r['status'], r['source']) for r in rows),
                         sorted((bid, 'lint', 'done', 'race:RTL_LINT/lint1') for bid in want))
        con.close()
        # an exception inside the thread is swallowed
        with mock.patch.object(process_status, 'evaluate', side_effect=RuntimeError('boom')):
            process_status.record_after_job('alpha', 'gcd', 'P1', 'RTL_LINT', 'lint1', wait=True)


class TestStoreWrapper(Tmp):
    def test_routing(self):
        from v3 import store
        con = store.connect()
        rid_a = store.insert_request(con, 'release', 'opensky', 'a', [], {'exit': 'X'}, 'gcd')
        rid_b = store.insert_request(con, 'waiver', 'denali', 'b', [], {'exit': 'Y'}, 'blk')
        self.assertTrue(os.path.isfile(os.path.join(self.pdir, 'opensky_process.db')))
        self.assertTrue(os.path.isfile(os.path.join(self.pdir, 'denali_process.db')))
        self.assertEqual(con.execute('SELECT COUNT(*) FROM requests').fetchone()[0], 2)
        con.execute("UPDATE requests SET status='approved' WHERE id=?", (rid_b,))
        self.assertEqual(store.request(con, rid_b)['status'], 'approved')
        self.assertEqual(store.request(con, rid_a)['status'], 'pending')
        store.add_event(con, rid_b, 'comment', 'hi')
        p = process_db.connect('denali')
        self.assertEqual([e['event'] for e in process_db.events(p, rid_b)], ['created', 'comment'])
        self.assertIsNone(process_db.request(p, rid_a))
        p.close()
        store.set_setting(con, 'opensky', 'agent_mode', 'auto')
        store.set_setting(con, 'opensky', 'agent_mode', 'human')
        self.assertEqual(store.setting(con, 'opensky', 'agent_mode'), 'human')
        # a second connection sees a process DB created by the first
        con2 = store.connect()
        store.insert_request(con2, 'release', 'phoenix', 'c', [], {}, 'b')
        self.assertEqual(con.execute("SELECT COUNT(*) FROM requests WHERE project='phoenix'").fetchone()[0], 1)
        # identity tables stay in the identity DB
        con.execute("INSERT INTO users(email, name, status, created, updated) VALUES ('u@x.com','u','active',1,1)")
        self.assertEqual(identity_db.connect().execute('SELECT COUNT(*) FROM users').fetchone()[0], 1)
        con.close()
        con2.close()

    def test_backup(self):
        con = identity_db.connect()
        con.close()
        b = identity_db.backup_file(self.idb, keep=2)
        self.assertTrue(os.path.isfile(b))
        for i in range(3):
            identity_db.backup_file(self.idb, keep=2, tag=f'2026010{i}-000000')
        self.assertEqual(len(os.listdir(os.path.dirname(b))), 2)


if __name__ == '__main__':
    unittest.main()
