"""SmartGrid v3 auth / policy / approvals / agent-mode unit tests (stdlib unittest).

    python3 -m unittest global/utils/project_dashboard/v3/tests/test_v3_auth.py -v

Every test uses its own temporary store (CBFLOW_SG3_DB) — never the real one.
"""
import json
import os
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PD = os.path.dirname(os.path.dirname(HERE))                    # project_dashboard
ROOT = os.path.realpath(os.path.join(PD, '..', '..', '..'))
for p in (PD, os.path.join(ROOT, 'global', 'utils'), os.path.join(ROOT, 'global', 'utils', 'mcp')):
    if p not in sys.path:
        sys.path.insert(0, p)
os.environ.setdefault('CBFLOW_ROOT', ROOT)
for v in ('FLOW_CONFIG_VERSION', 'UTILITIES_VERSION', 'TECH_CONFIG_VERSION', 'PROJECT_CONFIG_VERSION'):
    os.environ.setdefault(v, 'v1.0.0')

from v3 import approvals, auth, policy, store  # noqa: E402

PW = 'correct horse battery'


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='sg3test_')
        self.db = os.path.join(self.tmp, 'sub', 'smartgrid.db')
        os.environ['CBFLOW_SG3_DB'] = self.db
        self.con = store.connect()

    def tearDown(self):
        self.con.close()
        os.environ.pop('CBFLOW_SG3_DB', None)
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def mkuser(self, email, role=None, project='opensky', discipline='', blocks=(), login=None):
        t = time.time()
        self.con.execute("INSERT INTO users(email, name, pw_hash, unix_login, status, created, updated) "
                         "VALUES (?,?,?,?,'active',?,?)", (email, email.split('@')[0], auth.hash_password(PW, iterations=1000),
                                                         login, t, t))
        u = store.user(self.con, email=email)
        if role:
            store.add_membership(self.con, u['id'], project, role, discipline)
        for b in blocks:
            store.set_block(self.con, project, b, u['id'], 'owner')
        return u

    def sc(self, u):
        return policy.scope(self.con, store.user(self.con, uid=u['id']))


class TestPasswordsSessions(Base):
    def test_hash_verify(self):
        h = auth.hash_password('s3cret-password!')
        self.assertTrue(h.startswith('pbkdf2_sha256$310000$'))
        self.assertTrue(auth.verify_password('s3cret-password!', h))
        self.assertFalse(auth.verify_password('wrong', h))
        self.assertNotEqual(h, auth.hash_password('s3cret-password!'))     # per-user salt
        self.assertFalse(auth.verify_password('x', 'garbage'))

    def test_password_rules(self):
        with self.assertRaises(auth.AuthError):
            auth.check_password_rules('short')

    def test_db_permissions(self):
        self.assertEqual(os.stat(self.db).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(os.path.dirname(self.db)).st_mode & 0o777, 0o700)

    def test_session_stored_hashed_and_expiry(self):
        u = self.mkuser('a@example.com', 'engineer')
        tok, csrf = auth.create_session(self.con, u['id'], '1.2.3.4')
        row = self.con.execute('SELECT token_hash FROM sessions').fetchone()
        self.assertNotEqual(row['token_hash'], tok)
        self.assertEqual(row['token_hash'], store.sha256(tok))
        s, uu = auth.session(self.con, tok)
        self.assertEqual(uu['email'], 'a@example.com')
        # idle 8 h
        self.con.execute('UPDATE sessions SET last_seen=?', (time.time() - store.IDLE_S - 5,))
        self.assertEqual(auth.session(self.con, tok), (None, None))
        # absolute 7 days, even when active
        tok, _ = auth.create_session(self.con, u['id'])
        self.con.execute('UPDATE sessions SET created=?, last_seen=?', (time.time() - store.ABSOLUTE_S - 5, time.time()))
        self.assertEqual(auth.session(self.con, tok), (None, None))
        # disabled user
        tok, _ = auth.create_session(self.con, u['id'])
        self.con.execute("UPDATE users SET status='disabled'")
        self.assertEqual(auth.session(self.con, tok), (None, None))

    def test_csrf(self):
        u = self.mkuser('a@example.com', 'engineer')
        tok, csrf = auth.create_session(self.con, u['id'])
        s, _ = auth.session(self.con, tok)
        self.assertTrue(auth.csrf_ok(s, csrf))
        self.assertFalse(auth.csrf_ok(s, ''))
        self.assertFalse(auth.csrf_ok(s, csrf + 'x'))
        self.assertFalse(auth.csrf_ok(None, csrf))

    def test_rate_limit(self):
        self.mkuser('a@example.com', 'engineer')
        for _ in range(auth.FAIL_MAX):
            with self.assertRaises(auth.AuthError):
                auth.login(self.con, 'a@example.com', 'wrong password!', '9.9.9.9')
        with self.assertRaises(auth.AuthError) as cm:
            auth.login(self.con, 'a@example.com', PW, '8.8.8.8')     # locked by email
        self.assertIn('too many', str(cm.exception))
        self.mkuser('b@example.com', 'engineer')
        with self.assertRaises(auth.AuthError):
            auth.login(self.con, 'b@example.com', PW, '9.9.9.9')     # locked by IP
        self.con.execute('UPDATE login_failures SET at=?', (time.time() - auth.FAIL_WINDOW_S - 1,))
        tok, csrf, u = auth.login(self.con, 'a@example.com', PW, '9.9.9.9')
        self.assertTrue(tok)


class TestInvites(Base):
    def test_single_use_and_expiry(self):
        cl = self.mkuser('cl@example.com', 'chip_lead')
        tok = auth.create_invite(self.con, cl['id'], 'eng@example.com', 'opensky', 'engineer', 'PD', ['gcd'])
        self.assertIsNone(self.con.execute('SELECT 1 FROM invites WHERE token_hash=?', (tok,)).fetchone())
        u = auth.accept_invite(self.con, tok, 'Eng', 'a long enough password')
        self.assertEqual(u['status'], 'active')
        self.assertEqual([b['block'] for b in store.block_rows(self.con, uid=u['id'])], ['gcd'])
        with self.assertRaises(auth.AuthError):
            auth.accept_invite(self.con, tok, 'Eng', 'a long enough password')
        tok2 = auth.create_invite(self.con, cl['id'], 'eng2@example.com', 'opensky', 'engineer')
        self.con.execute('UPDATE invites SET expires=? WHERE email=?', (time.time() - 1, 'eng2@example.com'))
        self.assertIsNone(auth.invite(self.con, tok2))
        with self.assertRaises(auth.AuthError):
            auth.accept_invite(self.con, tok2, 'x', 'a long enough password')

    def test_bootstrap(self):
        tok = auth.bootstrap(self.con)
        self.assertTrue(tok)
        u = store.user(self.con, email=store.SUPER_ADMIN_EMAIL)
        self.assertEqual(u['status'], 'invited')
        self.assertIsNone(u['pw_hash'])                                # no default password
        tok2 = auth.bootstrap(self.con)                                # a restart revokes the old link
        self.assertIsNone(auth.invite(self.con, tok))
        auth.accept_invite(self.con, tok2, 'Varun', 'super admin password')
        self.assertIsNone(auth.bootstrap(self.con))
        sc = policy.scope(self.con, store.user(self.con, email=store.SUPER_ADMIN_EMAIL))
        self.assertIn('super_admin', sc['global'])


class TestPolicy(Base):
    def setUp(self):
        super().setUp()
        self.u = {
            'super_admin': self.mkuser('sa@example.com', 'super_admin'),
            'cad_manager': self.mkuser('cm@example.com', 'cad_manager'),
            'cad_member': self.mkuser('cmem@example.com', 'cad_member'),
            'project_manager': self.mkuser('pm@example.com', 'project_manager'),
            'chip_lead': self.mkuser('cl@example.com', 'chip_lead'),
            'project_lead': self.mkuser('pl@example.com', 'project_lead'),
            'domain_lead': self.mkuser('dl@example.com', 'domain_lead', discipline='PD'),
            'engineer': self.mkuser('ea@example.com', 'engineer', discipline='PD', blocks=['gcd']),
            'full_chip_lead': self.mkuser('fcl@example.com', 'full_chip_lead'),
            'full_chip_engineer': self.mkuser('fce@example.com', 'full_chip_engineer'),
        }
        self.engb = self.mkuser('eb@example.com', 'engineer', discipline='DV', blocks=['mac_array'])

    def test_truth_table(self):
        R = list(store.ROLES)
        exp = {  # action -> roles allowed (project opensky, block None unless noted)
            ('view', None): set(R),
            ('view', 'gcd'): set(R),                                   # dl via its PD engineer's block
            ('view', 'mac_array'): set(R) - {'engineer', 'domain_lead'},
            ('classic', None): {'super_admin', 'cad_manager', 'cad_member', 'project_manager', 'chip_lead', 'project_lead',
                                'full_chip_lead', 'full_chip_engineer'},
            ('view_files', 'gcd'): set(R) - {'project_manager'},
            ('view_files', 'mac_array'): set(R) - {'project_manager', 'engineer', 'domain_lead'},
            ('assign_block', None): {'chip_lead'},
            ('set_agent_mode', None): {'chip_lead'},
            ('admin', None): {'super_admin'},
            ('request:release', 'gcd'): {'chip_lead', 'project_lead', 'domain_lead', 'engineer'},
            ('request:release', 'mac_array'): {'chip_lead', 'project_lead'},
            ('request:signoff', 'gcd'): {'chip_lead', 'project_lead', 'domain_lead', 'engineer', 'project_manager'},
            ('approve:release', 'gcd'): {'chip_lead', 'project_lead', 'domain_lead'},
            ('approve:waiver', 'gcd'): {'chip_lead'},
            ('approve:access', None): {'chip_lead'},
            ('approve:framework', None): {'cad_manager'},
        }
        for (action, block), allowed in exp.items():
            for role in R:
                got = policy.can(self.sc(self.u[role]), action, 'opensky', block, 'PD' if 'approve' in action else None)
                self.assertEqual(got, role in allowed, f'{role} {action} {block}: got {got}')
        # outside the project: nothing (global roles excepted)
        for role in ('project_manager', 'chip_lead', 'project_lead', 'domain_lead', 'engineer'):
            self.assertFalse(policy.can(self.sc(self.u[role]), 'view', 'bumblebee'))
        self.assertTrue(policy.can(self.sc(self.u['cad_member']), 'view', 'bumblebee'))

    def test_invite_matrix(self):
        who = {r: self.sc(self.u[r]) for r in store.ROLES}
        for target in store.ROLES:
            allowed = {r for r in store.ROLES if policy.can(who[r], 'invite', 'opensky', role=target)}
            want = {'chip_lead': {'super_admin'}, 'project_manager': {'super_admin'}, 'cad_manager': {'super_admin'},
                    'cad_member': {'super_admin', 'cad_manager'}, 'project_lead': {'chip_lead'},
                    'domain_lead': {'chip_lead'}, 'engineer': {'chip_lead'}, 'super_admin': set(),
                    'full_chip_lead': {'chip_lead'}, 'full_chip_engineer': {'chip_lead'}}[target]
            self.assertEqual(allowed, want, target)

    def test_visibility_filters(self):
        import v3
        blocks = ['opensky_chip', 'ctrl_subsys', 'gcd', 'mac_array']
        self.assertEqual(policy.visible_blocks(self.sc(self.u['engineer']), 'opensky', blocks), ['gcd'])
        self.assertEqual(policy.visible_blocks(self.sc(self.engb), 'opensky', blocks), ['mac_array'])
        self.assertEqual(policy.visible_blocks(self.sc(self.u['domain_lead']), 'opensky', blocks), ['gcd'])
        self.assertEqual(policy.visible_blocks(self.sc(self.u['project_manager']), 'opensky', blocks), blocks)
        self.assertFalse(policy.can(self.sc(self.u['project_manager']), 'view_files', 'opensky', 'gcd'))
        jobs = {'jobs': [{'block': b, 'flow': 'PNR', 'needs_you': False, 'kind': 'done', 'error': 'E1'} for b in blocks],
                'counts': {}}
        j = v3._filter_jobs(self.sc(self.u['engineer']), 'opensky', jobs)
        self.assertEqual([x['block'] for x in j['jobs']], ['gcd'])
        self.assertEqual(j['counts']['all'], 1)
        j = v3._filter_jobs(self.sc(self.u['project_manager']), 'opensky', jobs)
        self.assertEqual(len(j['jobs']), 4)
        self.assertTrue(all(x['error'] == '' for x in j['jobs']))     # PM: no logs
        rel = {'order': blocks, 'depth': {b: 0 for b in blocks}, 'phases': [{'phase': 'P1', 'tags': 3, 'by_exit': [
            {'exit': 'FP_EXIT', 'released': 4, 'full': 4, 'out_of_order': 0}], 'blocks': {
            b: {'highest': 'FP_EXIT', 'exits': {'FP_EXIT': {'state': 'full', 'order_ok': True}}} for b in blocks}}]}
        r = v3._filter_releases(self.sc(self.u['engineer']), 'opensky', rel)
        self.assertEqual(r['order'], ['gcd'])
        self.assertEqual(list(r['phases'][0]['blocks']), ['gcd'])
        self.assertEqual(r['phases'][0]['by_exit'][0]['released'], 1)
        home = {'projects': [{'project': 'opensky', 'bucket': 'in_progress', 'blocks': [{'name': b} for b in blocks]},
                             {'project': 'bumblebee', 'bucket': 'in_progress', 'blocks': []}]}
        h = v3._filter_home(self.sc(self.u['engineer']), home)
        self.assertEqual([p['project'] for p in h['projects']], ['opensky'])
        self.assertEqual([b['name'] for b in h['projects'][0]['blocks']], ['gcd'])

    def test_routing(self):
        T = {'BTO', 'MTO'}
        lead3 = ['domain_lead', 'project_lead', 'chip_lead']
        self.assertEqual(policy.route('release', {'exit': 'PRO_EXIT'}, T)[0]['roles'],
                         ['domain_lead', 'full_chip_lead', 'project_lead', 'chip_lead'])
        for pl in ({'exit': 'BTO'}, {'exit': 'MTO'}, {'exit': 'PRO_EXIT', 'publish': True},
                   {'exit': 'PRO_EXIT', 'override': True}, {'exit': 'PRO_EXIT', 'to_phase': 'P2'}):
            self.assertEqual(policy.route('release', pl, T)[0]['roles'], ['chip_lead'], pl)
        self.assertEqual(policy.route('waiver', {'exit': 'PRO_EXIT'}, T)[0]['roles'], ['chip_lead'])
        with self.assertRaises(policy.PolicyError):
            policy.route('waiver', {'exit': 'BTO'}, T, {'allow_bto_waivers': 'false'})
        with self.assertRaises(policy.PolicyError):
            policy.route('waiver', {'exit': 'MTO_ECO1'}, T, {})
        self.assertEqual(policy.route('access', {'role': 'engineer'}, T)[0]['roles'], ['chip_lead'])
        self.assertEqual(policy.route('access', {'role': 'chip_lead'}, T)[0]['roles'], ['super_admin'])
        self.assertEqual(policy.route('ownership', {}, T)[0]['roles'], ['chip_lead'])
        s = policy.route('signoff', {}, T)
        self.assertEqual([x['roles'] for x in s], [['domain_lead', 'full_chip_lead'], ['chip_lead']])
        self.assertEqual(policy.route('agent_action', {'class': 'framework'}, T)[0]['roles'], ['cad_manager'])
        self.assertEqual(policy.route('agent_action', {'class': 'tapeout'}, T)[0]['roles'], ['chip_lead'])
        self.assertEqual(policy.route('agent_action', {'class': 'run_launch'}, T)[0]['roles'], lead3)

    def test_workflow(self):
        ctx = {'blocks': ['gcd', 'mac_array']}
        sc_e = self.sc(self.u['engineer'])
        rid = approvals.create(self.con, sc_e, 'release', 'opensky', 'gcd', 'PD', '', {'exit': 'PRO_EXIT'}, ctx,
                               tapeout={'BTO', 'MTO'})
        with self.assertRaises(PermissionError):                         # own request
            approvals.decide(self.con, sc_e, rid, 'approve', '')
        with self.assertRaises((PermissionError, LookupError)):          # DV engineer: not an approver (404)
            approvals.decide(self.con, self.sc(self.engb), rid, 'approve', '')
        r = approvals.decide(self.con, self.sc(self.u['domain_lead']), rid, 'approve', 'ok')
        self.assertEqual(r['status'], 'approved')
        self.assertIn('cbflow run release', r['payload']['command'])
        # BTO -> Chip Lead only
        rid = approvals.create(self.con, sc_e, 'release', 'opensky', 'gcd', 'PD', '', {'exit': 'BTO'}, ctx,
                               tapeout={'BTO', 'MTO'})
        for role in ('domain_lead', 'project_lead'):
            with self.assertRaises(PermissionError):
                approvals.decide(self.con, self.sc(self.u[role]), rid, 'approve', '')
        self.assertEqual(approvals.decide(self.con, self.sc(self.u['chip_lead']), rid, 'approve', '')['status'],
                         'approved')
        # sign-off: Domain Lead then Chip Lead
        rid = approvals.create(self.con, sc_e, 'signoff', 'opensky', 'gcd', 'PD', '', {'exit': 'PRO_EXIT'}, ctx)
        with self.assertRaises(PermissionError):
            approvals.decide(self.con, self.sc(self.u['chip_lead']), rid, 'approve', '')
        r = approvals.decide(self.con, self.sc(self.u['domain_lead']), rid, 'approve', 'step 1')
        self.assertEqual((r['status'], r['step']), ('pending', 1))
        r = approvals.decide(self.con, self.sc(self.u['chip_lead']), rid, 'approve', 'step 2')
        self.assertEqual(r['status'], 'approved')
        # reject needs a reason
        rid = approvals.create(self.con, sc_e, 'release', 'opensky', 'gcd', 'PD', '', {'exit': 'FP_EXIT'}, ctx)
        with self.assertRaises(ValueError):
            approvals.decide(self.con, self.sc(self.u['chip_lead']), rid, 'reject', '')
        # access request applied on approval
        rid = approvals.create(self.con, sc_e, 'access', 'opensky', '', '', '',
                               {'role': 'project_lead', 'email': 'eb@example.com'}, ctx)
        approvals.decide(self.con, self.sc(self.u['chip_lead']), rid, 'approve', '')
        self.assertIn('project_lead', policy.roles_in(self.sc(self.engb), 'opensky'))
        # an engineer cannot request on a block outside their scope
        with self.assertRaises(PermissionError):
            approvals.create(self.con, sc_e, 'release', 'opensky', 'mac_array', 'PD', '', {'exit': 'FP_EXIT'}, ctx)


class TestAgentMode(Base):
    """skill_mcp.confirm_or_preview with a v3 store."""

    def setUp(self):
        super().setUp()
        import skill_mcp
        self.m = skill_mcp
        self.dl = self.mkuser('dl@example.com', 'domain_lead', discipline='PD')
        self.mkuser('ea@example.com', 'engineer', discipline='PD', blocks=['gcd'])
        self.cl = self.mkuser('cl@example.com', 'chip_lead')

    def call(self, server, tool, args):
        self.m._CALL.server, self.m._CALL.tool = server, tool
        return self.m.confirm_or_preview(args, {'would': 'x'})

    def test_no_db_behaves_as_today(self):
        os.environ['CBFLOW_SG3_DB'] = os.path.join(self.tmp, 'nope', 'x.db')
        r = self.call('cbflow-checklist', 'apply_override', {'project': 'opensky', 'snippet': 'set a 1'})
        self.assertEqual(set(r), {'status', 'needs', 'would'})
        self.assertIsNone(self.call('cbflow-checklist', 'apply_override', {'snippet': 's', 'confirm': True, 'reason': 'ok'}))
        self.assertFalse(os.path.exists(os.environ['CBFLOW_SG3_DB']))

    def test_human_then_approval(self):
        args = {'project': 'opensky', 'block': 'gcd', 'snippet': 'set x 1'}
        r = self.call('cbflow-checklist', 'apply_override', dict(args))
        rid = r['approval_id']
        self.assertEqual(self.call('cbflow-checklist', 'apply_override', dict(args))['approval_id'], rid)  # dedupe
        self.assertIn('PREVIEW', self.call('cbflow-checklist', 'apply_override', dict(args, approval_id=rid))['status'])
        req = store.request(self.con, rid)
        self.assertEqual(req['action_class'], 'override_snippet')
        self.con.execute("UPDATE requests SET discipline='PD' WHERE id=?", (rid,))
        approvals.decide(self.con, self.sc(self.dl), rid, 'approve', 'go')
        bad = self.call('cbflow-checklist', 'apply_override', dict(args, snippet='set y 2', approval_id=rid))
        self.assertIn('hash mismatch', bad['approval'])
        a = dict(args, approval_id=rid)
        self.assertIsNone(self.call('cbflow-checklist', 'apply_override', a))
        self.assertIn('approved in SmartGrid v3', a['reason'])
        again = self.call('cbflow-checklist', 'apply_override', dict(args, approval_id=rid))
        self.assertIn('already used', again['approval'])

    def test_auto_allowed_and_forbidden(self):
        store.set_setting(self.con, 'opensky', 'agent_mode', 'auto')
        store.set_setting(self.con, 'opensky', 'agent_auto_classes', ['override_snippet', 'run_launch', 'release'])
        self.assertEqual(store.agent_settings(self.con, 'opensky')['classes'], ['override_snippet', 'run_launch'])
        a = {'project': 'opensky', 'snippet': 'set x 1'}
        self.assertIsNone(self.call('cbflow-checklist', 'apply_override', a))
        self.assertIn('auto-approved', a['reason'])
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM requests WHERE status='auto-approved'").fetchone()[0], 1)
        for server, tool, args in (('cbflow-rtl2gds', 'launch', {'project': 'opensky'}),
                                   ('cbflow-user-manager', 'grant', {'project': 'opensky'}),
                                   ('cbflow-cmd-manager', 'edit', {'project': 'opensky'}),
                                   ('cbflow-library-manager', 'tag_op', {'project': 'opensky', 'action': 'freeze'}),
                                   ('cbflow-checklist', 'apply_override', {'project': 'opensky', 'snippet': 'set exit BTO'}),
                                   ('cbflow-mmmc-manager', 'validate_run', {'project': 'opensky', 'tag': 'MTO'}),
                                   ('cbflow-floorplan', 'probe_run', {'project': 'opensky', 'publish': True})):
            r = self.call(server, tool, dict(args))
            self.assertIsNotNone(r, f'{server}.{tool} must never be auto')
            self.assertIn('approval_id', r)
        # chat confirm still works and is recorded
        self.assertIsNone(self.call('cbflow-rtl2gds', 'launch', {'project': 'opensky', 'confirm': True, 'reason': 'yes'}))
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM requests WHERE decided_role='chat'").fetchone()[0], 1)

    def test_approver_role_checked(self):
        args = {'project': 'opensky', 'block': 'gcd'}
        rid = self.call('cbflow-user-manager', 'grant', dict(args))['approval_id']      # access -> Chip Lead
        self.con.execute("UPDATE requests SET discipline='PD' WHERE id=?", (rid,))
        with self.assertRaises(PermissionError):
            approvals.decide(self.con, self.sc(self.dl), rid, 'approve', '')
        # a forged approval by a non-eligible role is refused by the tool
        self.con.execute("UPDATE requests SET status='approved', decided_role='domain_lead', decided_at=? WHERE id=?",
                         (time.time(), rid))
        r = self.call('cbflow-user-manager', 'grant', dict(args, approval_id=rid))
        self.assertIn('not an eligible approver', r['approval'])



class TestViewAs(Base):
    """Super Admin preview: only the Super Admin, read-only scope swap, audited."""
    def setUp(self):
        super().setUp()
        from v3 import viewas
        self.va = viewas
        self.admin = self.mkuser('admin@x.com', 'super_admin', project='*')
        self.eng = self.mkuser('eng@x.com', 'engineer', discipline='PD', blocks=('gcd',))
        self.sess = {'token_hash': 'h-admin'}
        self.blocks = lambda p: ['opensky_chip', 'gcd', 'mac_array']

    def tearDown(self):
        self.va.end(self.sess)
        super().tearDown()

    def test_only_super_admin(self):
        with self.assertRaises(PermissionError):
            self.va.start(self.con, {'token_hash': 'h-eng'}, self.sc(self.eng),
                          {'mode': 'role', 'role': 'chip_lead', 'project': 'opensky'}, ['opensky'], self.blocks)

    def test_role_engineer_scope(self):
        real = self.sc(self.admin)
        self.va.start(self.con, self.sess, real, {'mode': 'role', 'role': 'engineer', 'project': 'opensky',
                                                  'blocks': ['mac_array', 'not_a_block']}, ['opensky'], self.blocks)
        sc = self.va.apply(self.con, self.sess, self.sc(self.admin))
        self.assertTrue(sc['viewing_as'])
        self.assertNotIn('super_admin', sc['global'])
        self.assertEqual(policy.own_blocks(sc, 'opensky'), {'mac_array'})     # unknown block dropped
        self.assertFalse(policy.wide(sc, 'opensky'))
        self.assertFalse(policy.can(sc, 'admin'))

    def test_person_mode_is_their_scope(self):
        real = self.sc(self.admin)
        self.va.start(self.con, self.sess, real, {'mode': 'user', 'user_id': self.eng['id']}, ['opensky'], self.blocks)
        sc = self.va.apply(self.con, self.sess, self.sc(self.admin))
        self.assertEqual(sc['uid'], self.eng['id'])
        self.assertEqual(policy.own_blocks(sc, 'opensky'), {'gcd'})

    def test_validation_and_stop_and_audit(self):
        real = self.sc(self.admin)
        for bad in ({'mode': 'role', 'role': 'super_admin'}, {'mode': 'role', 'role': 'chip_lead', 'project': 'zzz'},
                    {'mode': 'role', 'role': 'domain_lead', 'project': 'opensky'},
                    {'mode': 'user', 'user_id': self.admin['id']}, {'mode': 'x'}):
            with self.assertRaises(ValueError):
                self.va.start(self.con, self.sess, real, bad, ['opensky'], self.blocks)
        self.va.start(self.con, self.sess, real, {'mode': 'role', 'role': 'cad_member'}, ['opensky'], self.blocks)
        self.assertIn('cad_member', self.va.apply(self.con, self.sess, self.sc(self.admin))['global'])
        self.va.stop(self.con, self.sess, real)
        back = self.va.apply(self.con, self.sess, self.sc(self.admin))
        self.assertNotIn('viewing_as', back)
        self.assertIn('super_admin', back['global'])
        acts = [r['action'] for r in self.con.execute('SELECT action FROM audit').fetchall()]
        self.assertIn('view_as.start', acts)
        self.assertIn('view_as.stop', acts)

if __name__ == '__main__':
    unittest.main()
