#!/usr/bin/env python3
"""cbflow flow process — discipline-stage status (the per-block process boards).

    cbflow flow process status  --project P --block B [--phase PH] [--discipline D] [--no-record] [--json]
        evaluate the block's process boards (Architecture / Design / Verification /
        Integration; core/config/process_disciplines.json) from CBflow evidence +
        stage approvals, print them and record the changes in the project's
        process DB (stage_status, change-only)
    cbflow flow process history --project P [--block B] [--phase PH] [--board D] [--stage S] [--limit N] [--json]
        the recorded stage-status history, newest first

Writers of the history: SmartGrid v3 (on evaluation), the RACE engine (job
finish, background) and `process status`. The process DB is
<project(race,db_path)>/<project>_process.db ($CBFLOW_PROCESS_DB_DIR overrides).
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import process_db  # noqa: E402

MARK = {'approved': '[A]', 'reapprove': '[R]', 'running': '[~]', 'stopped': '[X]', 'done': '[D]', 'skipped': '[-]',
        'not_run': '[ ]'}


def die(msg):
    print(f'ERROR: {msg}', file=sys.stderr)
    sys.exit(1)


def cmd_status(a):
    from core import access, process_status
    access.require_cli('read', a.project, None, a.block, f'process status {a.block}')
    boards = None
    if a.discipline:
        boards = [b['id'] for b in process_status.config()['boards'] if b['domain'] == a.discipline.upper()]
        if not boards:
            die(f'no process board for discipline {a.discipline} '
                f'({", ".join(b["domain"] for b in process_status.config()["boards"])})')
    try:
        con = process_db.connect(a.project, create=not a.no_record)
    except process_db.ProcessDBError as e:
        die(str(e))
    try:
        res = process_status.evaluate_block(con, a.project, a.block, a.phase, boards,
                                            record=not a.no_record and con is not None, source='cli')
        if a.json:
            print(json.dumps(res, default=str, indent=1))
            return 0
        for b in res:
            print(f'\n{b["label"]} ({b["domain"]}) — {a.block} {b["phase"]}: {b["approved"]}/{b["total"]} approved'
                  + (f', {b["stopped"]} stopped' if b['stopped'] else '') + (f'; next: {b["next"]}' if b['next'] else ''))
            for s in b['stages']:
                at, _ = process_status.since(con, a.project, a.block, b['phase'], b['id'], s['id']) if con else ('', [])
                ev = (s.get('evidence') or {}).get('label', '') or ('no CBflow evidence' if s['mapped'] else
                                                                    'no CBflow node mapped')
                ap = f' approved by {s["approval"]["by"]}' if s.get('approval') else ''
                pend = f' pending {s["pending"]}' if s.get('pending') else ''
                print(f'  {MARK.get(s["status"], "[?]")} {s["label"]:24s} {s["status_label"]:20s} {ev}{ap}{pend}'
                      + (f'  since {at}' if at else ''))
        print('\n[A] approved  [R] re-approval needed  [~] running  [X] stopped  [D] done  [-] skipped  [ ] not run'
              + ('' if a.no_record else f'\nrecorded (change-only) in {process_db.db_path(a.project)}'))
    finally:
        if con is not None:
            con.close()
    return 0


def cmd_history(a):
    from core import access
    access.require_cli('read', a.project, None, a.block, 'process history')
    try:
        con = process_db.connect(a.project, create=False)
    except process_db.ProcessDBError as e:
        die(str(e))
    if con is None:
        print(f'no process DB for {a.project} yet ({process_db.db_path(a.project)})')
        return 0
    try:
        rows = process_db.stage_history(con, a.project, a.block, a.phase, a.board, a.stage, a.limit)
    finally:
        con.close()
    if a.json:
        print(json.dumps(rows, default=str, indent=1))
        return 0
    for r in rows:
        ev = r['evidence'] or {}
        evs = ' '.join(str(x) for x in (ev.get('flow'), ev.get('node'), ev.get('tag'), ev.get('path')) if x)
        print(f'{r["at"]}  {r["block"]:12s} {r["phase"]:4s} {r["board"]}/{r["stage"]:22s} {r["status"]:10s} '
              f'{evs}' + (f'  approval {r["approval_id"]}' if r['approval_id'] else '') + f'  ({r["source"]})')
    print(f'{len(rows)} row(s)')
    return 0


def main():
    ap = argparse.ArgumentParser(prog='cbflow flow process', description=__doc__.split('\n')[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('status')
    p.add_argument('--project', required=True)
    p.add_argument('--block', required=True)
    p.add_argument('--phase')
    p.add_argument('--discipline')
    p.add_argument('--no-record', action='store_true')
    p.add_argument('--json', action='store_true')
    p = sub.add_parser('history')
    p.add_argument('--project', required=True)
    for k in ('--block', '--phase', '--board', '--stage'):
        p.add_argument(k)
    p.add_argument('--limit', type=int, default=100)
    p.add_argument('--json', action='store_true')
    a = ap.parse_args()
    return {'status': cmd_status, 'history': cmd_history}[a.cmd](a)


if __name__ == '__main__':
    sys.exit(main())
