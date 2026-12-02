#!/usr/bin/env python3
"""SmartGrid v2 server — its own daemon next to the classic SmartGrid.

    cbflow-smartgrid-v2 start|stop|restart|status --project <p>

Port: the classic SmartGrid port + flow(smartgrid,port_span) (the band right
above the classic one). Pages:
  /  and /project/<p>     v2 project page (classic layout + live project flow)
  /v2, /v2/flow           the full die view;  /v2/flow?embed=1  die + log only
  /v2/api/state           project state (JSON)
  anything else           the classic SmartGrid pages, served unchanged
The classic SmartGrid code is not modified; it is only imported.
"""
import argparse
import http.server
import os
import signal
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PD_DIR = os.path.dirname(HERE)
for p in (PD_DIR, os.path.dirname(PD_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import daemon as classic_daemon      # noqa: E402  (classic: port function only)
import dash_config                   # noqa: E402
import router                        # noqa: E402
import state_paths                   # noqa: E402
import v2                            # noqa: E402
from v2 import project_page          # noqa: E402


def port(project):
    return classic_daemon.deterministic_port(project) + int(dash_config.smartgrid('port_span'))


def _files(project):
    root = state_paths.root(project)
    return {k: os.path.join(root, f'v2.{k}') for k in ('pid', 'port', 'log')}


def make_handler(project):
    Base = router.make_handler(project)

    class Handler(Base):
        server_version = 'CBflow-SmartGrid-v2/0.1'

        def _route(self):
            from urllib.parse import parse_qs
            path = self.path.split('?', 1)[0]
            query = parse_qs(self.path.split('?', 1)[1]) if '?' in self.path else {}
            if path in ('/', '/index.html', f'/project/{project}', f'/project/{project}/'):
                host = (self.headers.get('Host') or '127.0.0.1').rsplit(':', 1)[0]
                classic = f'http://{host}:{classic_daemon.deterministic_port(project)}/project/{project}'
                return self._send(200, 'text/html; charset=utf-8', project_page.render(project, classic))
            if v2.handle(self, project, path, query):
                return
            return super()._route()            # every classic page, unchanged
    return Handler


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ValueError):
        return False


def _running(project):
    f = _files(project)
    try:
        pid = int(open(f['pid']).read().strip())
    except (OSError, ValueError):
        return None
    return pid if _alive(pid) else None


def cmd_serve(a):
    srv = http.server.ThreadingHTTPServer((a.bind, port(a.project)), make_handler(a.project))
    f = _files(a.project)
    open(f['pid'], 'w').write(str(os.getpid()))
    open(f['port'], 'w').write(str(port(a.project)))
    srv.serve_forever()


def cmd_start(a):
    pid = _running(a.project)
    url = f'http://127.0.0.1:{port(a.project)}/project/{a.project}'
    if pid:
        print(f'SmartGrid v2 already running (pid {pid}): {url}')
        return 0
    f = _files(a.project)
    log = open(f['log'], 'a')
    subprocess.Popen([sys.executable, os.path.abspath(__file__), 'serve', '--project', a.project, '--bind', a.bind],
                     stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True)
    for _ in range(40):
        time.sleep(0.25)
        try:
            urllib.request.urlopen(f'http://127.0.0.1:{port(a.project)}/v2/api/state?hours=1', timeout=5)
            print(f'SmartGrid v2 started: {url}\n  stop with: cbflow-smartgrid-v2 stop --project {a.project}')
            return 0
        except Exception:
            continue
    print(f'SmartGrid v2 did not come up — see {f["log"]}', file=sys.stderr)
    return 1


def cmd_stop(a):
    pid = _running(a.project)
    if not pid:
        print('SmartGrid v2 is not running')
        return 0
    os.kill(pid, signal.SIGTERM)
    for _ in range(20):
        if not _alive(pid):
            break
        time.sleep(0.1)
    print(f'SmartGrid v2 stopped (pid {pid})')
    return 0


def cmd_status(a):
    pid = _running(a.project)
    url = f'http://127.0.0.1:{port(a.project)}/project/{a.project}'
    print(f'SmartGrid v2 {"running (pid %d)" % pid if pid else "not running"}: {url}')
    return 0 if pid else 1


def main():
    ap = argparse.ArgumentParser(description='SmartGrid v2 (preview) server')
    ap.add_argument('action', choices=['start', 'stop', 'restart', 'status', 'serve'])
    ap.add_argument('--project', required=True)
    ap.add_argument('--bind', default='127.0.0.1', help='bind address (default loopback, as the classic SmartGrid)')
    a = ap.parse_args()
    if a.action == 'restart':
        cmd_stop(a)
        return cmd_start(a)
    return {'start': cmd_start, 'stop': cmd_stop, 'status': cmd_status, 'serve': cmd_serve}[a.action](a)


if __name__ == '__main__':
    sys.exit(main())
