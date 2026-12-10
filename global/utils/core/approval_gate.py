"""CBflow Core — approval gates on CBflow commands.

An approved SmartGrid v3 request (project process DB, core/process_db.py) is
what a gated command looks for:

  kind      command(s)
  release   cbflow run release (--tag / --publish / --override / --to-phase),
            the release_data node (release_utils.tcl), candidate set, release lock
  signoff   cbflow flow checklist sign-off      (both steps approved)
  waiver    cbflow flow checklist waiver --action add

Mode per project and kind (process-DB settings gate_mode.<kind>, edited by the
Chip Lead on SmartGrid Settings -> Approvals):
  off       no check
  warn      (default) proceed; without an approved request print where to ask
  enforce   refuse without an approved request

A matching request: same project / kind / block, payload exit == the exit,
payload phase empty or == the phase; for a release, a --publish / --override /
--to-phase command needs a request that asked for it (a request that asked
for more covers less); for a waiver the check id must match. Approved by an
eligible approver of its last step, not older than 7 days, not used: a release
/ publish approval is single-use — consume() records the release it produced
(payload.release) and the release metadata gets APPROVAL_ID / APPROVED_BY.

Test mode (flow(test_mode) of the run) is exempt, like check_exit_order —
except with CBFLOW_APPROVAL_GATE_TEST=1 (the framework's own gate tests).
"""
import os

from core import process_db

TEST_ENV = 'CBFLOW_APPROVAL_GATE_TEST'


def smartgrid_url(project):
    """The project's SmartGrid v3 Approvals page when its server runs, else how to start it."""
    try:
        from core import identity_db
        base = os.path.expanduser(identity_db.registry_value('smartgrid,state_dir'))
        with open(os.path.join(base, project, 'v3.port')) as fh:
            port = int(fh.read().strip())
        return f'http://127.0.0.1:{port}/#/p/{project}/approvals'
    except Exception:                                      # noqa: BLE001
        return f'SmartGrid v3 of {project} (cbflow-smartgrid-v3 start --project {project}) -> Approvals'


def mode(project, kind, con=None):
    """off | warn | enforce for the project and kind (warn when nothing is set)."""
    own = con is None
    try:
        con = con or process_db.connect(project, create=False)
    except process_db.ProcessDBError:
        con = None
    try:
        return process_db.gate_modes(con, project).get(kind, process_db.GATE_DEFAULT)
    finally:
        if own and con is not None:
            con.close()


def _matches(r, kind, block, phase, exit_, publish, override, to_phase, check):
    pl = r['payload'] or {}
    if block and (r.get('block') or '') != block:
        return False
    if exit_ and pl.get('exit', '') != exit_:
        return False
    if phase and pl.get('phase') and pl['phase'] != phase:
        return False
    if kind == 'release':
        if publish and not pl.get('publish'):
            return False
        if override and not pl.get('override'):
            return False
        if to_phase and pl.get('to_phase') != to_phase:
            return False
    if kind == 'waiver' and check and pl.get('check') != check:
        return False
    return True


def find(con, project, kind, block='', phase='', exit_='', publish=False, override=False, to_phase='', check=''):
    """The oldest usable approved request that matches, or None."""
    for r in process_db.requests_where(con, project=project, kind=kind, status='approved', order='created'):
        if not _matches(r, kind, block, phase, exit_, publish, override, to_phase, check):
            continue
        ok, _ = process_db._approval_ok(r)
        if ok:
            return r
    return None


def describe(kind, block, phase, exit_, publish=False, override=False, to_phase='', check=''):
    what = {'release': 'release', 'signoff': 'sign-off', 'waiver': 'waiver'}.get(kind, kind)
    s = f'{what} of {exit_ or "?"} for {block or "?"}' + (f' ({phase})' if phase else '')
    flags = [f for f, on in (('publish', publish), ('override', override)) if on]
    if to_phase:
        flags.append(f'to phase {to_phase}')
    if check:
        flags.append(f'check {check}')
    return s + (f' [{", ".join(flags)}]' if flags else '')


def check(project, kind, block='', phase='', flow='', exit_='', user=None, publish=False, override=False,
          to_phase='', check_id='', test_mode=False):
    """{'status': exempt | off | approved | warn | refused, 'mode', 'request', 'message'}."""
    out = {'status': 'off', 'mode': 'off', 'request': None, 'message': ''}
    if not project:
        return out
    if test_mode and os.environ.get(TEST_ENV) != '1':
        out.update(status='exempt', message='test mode — no approval gate')
        return out
    try:
        con = process_db.connect(project, create=False)
    except process_db.ProcessDBError as e:
        con = None
        out['message'] = str(e)
    try:
        m = process_db.gate_modes(con, project).get(kind, process_db.GATE_DEFAULT)
        out['mode'] = m
        if m == 'off':
            out['status'] = 'off'
            return out
        r = find(con, project, kind, block, phase, exit_, publish, override, to_phase, check_id) if con else None
        what = describe(kind, block, phase, exit_, publish, override, to_phase, check_id)
        if r:
            out.update(status='approved', request=r,
                       message=f'approved request {r["id"]} ({r["decided_label"]}, {r["decided_role"]}) for {what}')
            return out
        hint = f'no approved request for {what} — request it in SmartGrid: {smartgrid_url(project)}'
        out.update(status='refused' if m == 'enforce' else 'warn',
                   message=(f'approval gate ({kind}: enforce) refused — {hint}' if m == 'enforce'
                            else f'approval gate ({kind}: warn) — {hint}'))
        return out
    finally:
        if con is not None:
            con.close()


def consume(project, rid, release=None, label=''):
    """Mark an approved request used and record what it produced (payload.release).
    Returns the request or None."""
    con = process_db.connect(project, create=False)
    if con is None:
        return None
    try:
        r = process_db.request(con, rid)
        if not r or r['consumed_at']:
            return r
        pl = dict(r['payload'] or {})
        if release:
            pl['release'] = release
        process_db.update_payload(con, rid, pl)
        text = ', '.join(f'{k}={v}' for k, v in (release or {}).items())
        process_db.consume(con, rid, label=label or 'cbflow', text=text)
        return process_db.request(con, rid)
    finally:
        con.close()


def run_test_mode(run_dir, env=None):
    """flow(test_mode) of a run: CBFLOW_TEST_MODE in the run env / environment,
    else a `set flow(test_mode) <truthy>` line in setup/user_config.tcl (the
    RACE engine's own test, race_engine.py)."""
    import re
    truthy = lambda v: str(v).strip().strip('"').lower() in ('true', '1', 'yes', 'on', 'y', 't')  # noqa: E731
    if truthy((env or {}).get('CBFLOW_TEST_MODE', '')) or truthy(os.environ.get('CBFLOW_TEST_MODE', '')):
        return True
    uc = os.path.join(run_dir or '', 'setup', 'user_config.tcl')
    try:
        with open(uc, encoding='utf-8') as fh:
            for line in fh:
                m = re.match(r'^[ \t]*set\s+flow\(test_mode\)\s+"?([a-zA-Z0-9]+)"?', line)
                if m and truthy(m.group(1)):
                    return True
    except (OSError, UnicodeDecodeError):
        pass
    return False


def cli(project, kind, block='', phase='', flow='', exit_='', run_dir=None, publish=False, override=False,
        to_phase='', check_id=''):
    """check() for a command-line entry point: prints the warning / refusal
    (exit 1 when refused) and returns the result (r['request'] when approved)."""
    import sys
    env = {}
    if run_dir:
        try:
            from core.env import load_run_env
            env = load_run_env(run_dir)
        except Exception:                                  # noqa: BLE001
            env = {}
    r = check(project, kind, block or env.get('CBFLOW_DESIGN_NAME', ''), phase or env.get('CBFLOW_PROJECT_PHASE', ''),
              flow or env.get('CBFLOW_FLOW_TYPE', ''), exit_, publish=publish, override=override, to_phase=to_phase,
              check_id=check_id, test_mode=run_test_mode(run_dir, env) if run_dir else False)
    if r['status'] == 'refused':
        print(f'ERROR: {r["message"]}', file=sys.stderr)
        sys.exit(1)
    if r['status'] in ('warn', 'approved'):
        print(f'{"WARNING" if r["status"] == "warn" else "INFO"}: {r["message"]}', file=sys.stderr)
    r['project'] = project
    return r


def cli_consume(r, what=None):
    """After the gated command succeeded: consume the approval it used."""
    if r and r.get('status') == 'approved' and r.get('request'):
        try:
            consume(r['project'], r['request']['id'], what or {}, label='cbflow')
        except Exception as e:                             # noqa: BLE001
            import sys
            print(f'WARNING: could not mark approval {r["request"]["id"]} used: {e}', file=sys.stderr)
