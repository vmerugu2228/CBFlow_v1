#!/usr/bin/env python3
"""cbflow flow db — the CBflow databases.

    cbflow flow db status                           locations, sizes, row counts, latest backup
    cbflow flow db backup [--project P | --all]     SQLite online backup -> <db dir>/backup/<name>.<ts>.db
                                                    (identity DB always; the project's / every process DB)
    cbflow flow db migrate-v3 [--source F] [--dry-run] [--keep-source] [--link LOGIN=EMAIL ...]
                                                    one-time split of the SmartGrid v3 store

Identity DB (site-wide): flow(identity,db) (~/.cbflow/identity/cbflow_identity.db),
  $CBFLOW_IDENTITY_DB overrides. Users, memberships, block ownership, invites,
  sessions, audit + the CLI roles / enforcement (core/access.py).
Process DB (per project): <project(race,db_path)>/<project>_process.db,
  $CBFLOW_PROCESS_DB_DIR overrides the directory. Approval requests + events,
  settings (agent mode, approval-gate modes), discipline-stage status history.

migrate-v3 (idempotent): copies users / memberships / blocks / invites /
sessions / login failures / audit of <CBFLOW_ROOT>/.smartgrid_v3/smartgrid.db
into the identity DB (ids kept, so sessions stay valid), requests / events /
settings into each project's process DB, links the Super Admin
varun@smartsocs.com to the unix login vmerugu (--link adds more), imports
global/config/access/roles.json as memberships (logins with no account become
CLI-only placeholder users), then renames the source to
smartgrid.db.migrated-<ts> (unless --keep-source).
"""
import argparse
import datetime
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import identity_db, process_db  # noqa: E402

DEFAULT_LINKS = {'vmerugu': identity_db.SUPER_ADMIN_EMAIL}
ID_COPY = ('users', 'memberships', 'block_owners', 'invites', 'sessions', 'login_failures', 'audit')
PROC_COPY = ('requests', 'request_events', 'settings')


def die(msg):
    print(f'ERROR: {msg}', file=sys.stderr)
    sys.exit(1)


def default_source():
    return os.path.join(identity_db.cbflow_root(), '.smartgrid_v3', 'smartgrid.db')


def _cols(con, schema, table):
    return [r[1] for r in con.execute(f'PRAGMA {schema}.table_info({table})')]


def migrate(source, identity_path=None, roles=None, links=None, dry_run=False, keep_source=False, log=print):
    """Split the v3 store. Returns {'identity': path, 'process': {project: path}, 'renamed': path|'', 'report': [...]}."""
    if not os.path.isfile(source):
        raise FileNotFoundError(f'{source}: no SmartGrid v3 store to migrate')
    identity_path = identity_path or identity_db.db_path()
    links = dict(DEFAULT_LINKS if links is None else links)
    out = {'identity': identity_path, 'process': {}, 'renamed': '', 'report': []}
    src = sqlite3.connect(f'file:{source}?mode=ro', uri=True)
    src.row_factory = sqlite3.Row
    have = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    counts = {t: src.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in ID_COPY + PROC_COPY if t in have}
    projects = sorted({r[0] for t in ('requests', 'settings') if t in have
                       for r in src.execute(f'SELECT DISTINCT project FROM {t}')})
    for p in projects:
        out['process'][p] = process_db.db_path(p)            # ProcessDBError: no location -> abort first
    log(f'source   {source}  ' + ', '.join(f'{t} {n}' for t, n in counts.items()))
    log(f'identity {identity_path}')
    for p, path in out['process'].items():
        log(f'process  {p}: {path}')
    if dry_run:
        src.close()
        log('dry run — nothing written')
        return out
    # identity: same ids (sessions / memberships keep pointing at the right user)
    con = identity_db.connect(identity_path)
    try:
        for u in src.execute('SELECT id, email FROM users'):
            cur = con.execute('SELECT email FROM users WHERE id=?', (u['id'],)).fetchone()
            if cur and cur['email'] != u['email']:
                raise RuntimeError(f'identity DB user id {u["id"]} is {cur["email"]}, the source has {u["email"]} '
                                   '— not the DB this store was migrated to; refusing to merge')
        con.execute('BEGIN')
        try:
            for t in ID_COPY:
                if t not in have:
                    continue
                cols = [c for c in _cols(src, 'main', t) if c in _cols(con, 'main', t)]
                rows = src.execute(f'SELECT {",".join(cols)} FROM {t}').fetchall()
                con.executemany(f'INSERT OR IGNORE INTO {t}({",".join(cols)}) VALUES ({",".join("?" * len(cols))})',
                                [tuple(r) for r in rows])
            con.execute('COMMIT')
        except Exception:
            con.execute('ROLLBACK')
            raise
        rj = roles
        if rj is None:
            rp = os.path.join(identity_db.cbflow_root(), 'global', 'config', 'access', 'roles.json')
            rj = json.load(open(rp)) if os.path.isfile(rp) else {}
        out['report'] = identity_db.import_roles_json(con, rj, links, by='migrate-v3')
        identity_db.audit(con, 'system', 'migrate_v3', source, {'counts': counts, 'links': links})
        con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('migrated_from', ?)", (source,))
        con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('migrated_at', ?)",
                    (datetime.datetime.now().isoformat(timespec='seconds'),))
    finally:
        con.close()
    # process DBs, one per project
    for p, path in out['process'].items():
        pc = process_db.connect(path=path)
        try:
            pc.execute('BEGIN')
            for t in PROC_COPY:
                if t not in have:
                    continue
                cols = [c for c in _cols(src, 'main', t) if c in _cols(pc, 'main', t)]
                if t == 'request_events':
                    q = (f'SELECT {",".join("e." + c for c in cols)} FROM request_events e JOIN requests r '
                         'ON r.id=e.request_id WHERE r.project=?')
                else:
                    q = f'SELECT {",".join(cols)} FROM {t} WHERE project=?'
                rows = src.execute(q, (p,)).fetchall()
                pc.executemany(f'INSERT OR IGNORE INTO {t}({",".join(cols)}) VALUES ({",".join("?" * len(cols))})',
                               [tuple(r) for r in rows])
            pc.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('migrated_from', ?)", (source,))
            pc.execute('COMMIT')
        except Exception:
            pc.execute('ROLLBACK')
            raise
        finally:
            pc.close()
    src.close()
    for line in out['report']:
        log(f'  {line}')
    if not keep_source:
        dst = f'{source}.migrated-{datetime.datetime.now():%Y%m%d-%H%M%S}'
        os.replace(source, dst)
        for ext in ('-wal', '-shm'):
            if os.path.exists(source + ext):
                os.replace(source + ext, dst + ext)
        out['renamed'] = dst
        log(f'source kept as {dst}')
    return out


def _dbs(project=None, every=False):
    out = []
    try:
        out.append(('identity', identity_db.db_path()))
    except identity_db.IdentityError as e:
        print(f'identity: {e}', file=sys.stderr)
    projs = [project] if project else (process_db.known_projects() if every else [])
    for p in projs:
        try:
            out.append((f'process {p}', process_db.db_path(p)))
        except process_db.ProcessDBError as e:
            out.append((f'process {p}', f'(no location: {e})'))
    return out


def cmd_status(a):
    rows = _dbs(a.project, every=not a.project)
    for name, path in rows:
        if not os.path.isfile(path):
            print(f'{name:22s} {path}  (not created)')
            continue
        con = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
        tabs = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE "
                                          "'sqlite_%' ORDER BY name")]
        cnt = ', '.join(f'{t} {con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]}' for t in tabs if t != 'meta')
        con.close()
        bdir = os.path.join(os.path.dirname(path), 'backup')
        base = os.path.splitext(os.path.basename(path))[0]
        bks = sorted(f for f in (os.listdir(bdir) if os.path.isdir(bdir) else []) if f.startswith(base + '.'))
        print(f'{name:22s} {path}  {os.path.getsize(path) // 1024} KB')
        print(f'{"":22s} {cnt}')
        print(f'{"":22s} backups: {len(bks)}' + (f' (latest {bks[-1]})' if bks else ''))
    return 0


def cmd_backup(a):
    keep = identity_db.keep_backups()
    for name, path in _dbs(a.project, every=a.all):
        if not os.path.isfile(path):
            print(f'{name}: {path} does not exist — skipped')
            continue
        print(f'{name}: {identity_db.backup_file(path, keep)}')
    return 0


def cmd_migrate(a):
    links = dict(DEFAULT_LINKS)
    for x in a.link or []:
        if '=' not in x:
            die(f'--link {x}: LOGIN=EMAIL')
        k, v = x.split('=', 1)
        links[k] = v
    try:
        migrate(a.source or default_source(), links=links, dry_run=a.dry_run, keep_source=a.keep_source)
    except (FileNotFoundError, RuntimeError, process_db.ProcessDBError, identity_db.IdentityError) as e:
        die(str(e))
    return 0


def main():
    ap = argparse.ArgumentParser(prog='cbflow flow db', description=__doc__.split('\n')[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('status').add_argument('--project')
    p = sub.add_parser('backup')
    p.add_argument('--project')
    p.add_argument('--all', action='store_true')
    p = sub.add_parser('migrate-v3')
    p.add_argument('--source')
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--keep-source', action='store_true')
    p.add_argument('--link', nargs='*')
    a = ap.parse_args()
    return {'status': cmd_status, 'backup': cmd_backup, 'migrate-v3': cmd_migrate}[a.cmd](a)


if __name__ == '__main__':
    sys.exit(main())
