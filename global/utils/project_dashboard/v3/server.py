#!/usr/bin/env python3
"""SmartGrid v3 server — its own daemon next to the classic SmartGrid and v2.

    cbflow-smartgrid-v3 start|stop|restart|status --project <p>

    cbflow-smartgrid-v3 start --project <p> --bind 0.0.0.0 --tls-cert c.pem --tls-key k.pem
    cbflow-smartgrid-v3 start --project <p> --bind 0.0.0.0 --insecure-lan     (no TLS, explicit)

Sign-in required on every page and API (v3/auth.py, store v3/store.py = identity DB + process DBs). A
non-loopback bind without TLS is refused unless --insecure-lan. On start, if
no Super Admin is set up, a one-time setup link for varun@smartsocs.com is
printed to the log (~/.cbflow/project-dashboard/<p>/v3.log, mode 0600).

Port: the classic SmartGrid port + 2 x flow(smartgrid,port_span) (v2 uses
+1 x port_span). Pages:
  /  /v3  /project/<p>     the v3 app (see v3/__init__.py for the API)
  anything else            the classic SmartGrid pages, served unchanged (so
                           /dashboard/<DISC>?run=… and the classic detail pages work)
The classic SmartGrid and v2 code are not modified; they are only imported.
"""
import argparse
import hmac
import http.cookies
import http.server
import io
import ipaddress
import json
import logging
import os
import re
import secrets
import socket
import ssl
import threading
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
import v3                            # noqa: E402
from v3 import auth, policy, store, viewas   # noqa: E402

logger = logging.getLogger('smartgrid_v3')

NAME = 'SmartGrid v3'


def port(project):
    return classic_daemon.deterministic_port(project) + 2 * int(dash_config.smartgrid('port_span'))


def _files(project):
    root = state_paths.root(project)
    return {k: os.path.join(root, f'v3.{k}') for k in ('pid', 'port', 'log')}


class _Local(threading.local):
    con = None


_LOCAL = _Local()
_TOKEN_RE = re.compile(r'(/invite/)[A-Za-z0-9_-]+|([?&](?:token|sg3_session)=)[^&\s]+')


def _con():
    if _LOCAL.con is None:
        _LOCAL.con = store.connect()
    return _LOCAL.con


def _scrub(s):
    return _TOKEN_RE.sub(lambda m: (m.group(1) or m.group(2)) + '***', s)


def test_mode():
    """CBFLOW_SG3_TEST=1 enables ?sg3_session=<token> (headless screenshots only)."""
    return os.environ.get('CBFLOW_SG3_TEST') == '1'


def make_handler(project):
    Base = router.make_handler(project)

    class Handler(Base):
        server_version = 'CBflow-SmartGrid-v3/0.2'

        def log_message(self, fmt, *args):            # never log tokens
            logger.debug(_scrub(f'{self.address_string()} - {fmt % args}'))

        def _send(self, code, ctype, body, headers=()):
            data = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            if ctype.startswith('text/html'):
                self.send_header('X-Frame-Options', 'DENY')
                self.send_header('Cache-Control', 'no-store')
            elif ctype.startswith('application/json'):
                self.send_header('Cache-Control', 'no-store')
            elif ctype.startswith('text/javascript'):
                # the page links it as app.js?v=<content hash>; revalidate anyway
                self.send_header('Cache-Control', 'no-cache')
            for k, v in list(headers) + list(getattr(self, '_extra', [])):
                self.send_header(k, v)
            self.end_headers()
            if self.command != 'HEAD':
                self.wfile.write(data)

        # cookies
        def _cookies(self):
            # Parsed pair by pair: cookies are shared by every app on this host
            # (any port), and http.cookies.SimpleCookie silently drops every
            # cookie after one it cannot parse (e.g. another app's JSON value) —
            # which lost the session cookie and signed the user out on every call.
            out = {}
            for part in (self.headers.get('Cookie') or '').split(';'):
                name, sep, value = part.strip().partition('=')
                if sep and name and name not in out:
                    out[name] = value.strip().strip('"')
            return out

        def _set_cookie(self, name, value, max_age=None):
            parts = [f'{name}={value}', 'Path=/', 'HttpOnly', 'SameSite=Strict']
            if getattr(self.server, 'tls', False):
                parts.append('Secure')
            if max_age is not None:
                parts.append(f'Max-Age={max_age}')
            self._extra = getattr(self, '_extra', []) + [('Set-Cookie', '; '.join(parts))]

        def _ip(self):
            return self.client_address[0]

        def _session(self, query=None):
            tok = self._cookies().get(auth.COOKIE, '')
            if query is not None and test_mode() and query.get('sg3_session'):
                tok = query['sg3_session'][0]
                self._set_cookie(auth.COOKIE, tok)
            sess, u = auth.session(_con(), tok)
            return sess, u, tok

        def _pre(self):
            pre = self._cookies().get(auth.PRE_COOKIE, '')
            if not re.match(r'^[A-Za-z0-9_-]{20,80}$', pre):
                pre = secrets.token_urlsafe(24)
                self._set_cookie(auth.PRE_COOKIE, pre)
            return pre

        # GET
        def _route(self):
            from urllib.parse import parse_qs
            self._extra = []
            path = self.path.split('?', 1)[0]
            query = parse_qs(self.path.split('?', 1)[1]) if '?' in self.path else {}
            con = _con()
            if path == '/v3/app.js' or (path == '/favicon.ico'):
                return v3.handle(self, project, path, query, {'con': con, 'sc': None}) or \
                    self._send(404, 'text/plain', 'not found')
            if path == '/v3/api/auth/invite':
                inv = auth.invite(con, (query.get('token') or [''])[0])
                if not inv:
                    return self._send(404, 'application/json', json.dumps({'error': 'invalid, used or expired invite'}))
                u = store.user(con, email=inv['email'])
                return self._send(200, 'application/json', json.dumps({
                    'email': inv['email'], 'role': store.ROLE_LABEL.get(inv['role'], inv['role']), 'project': inv['project'],
                    'discipline': inv['discipline'], 'blocks': json.loads(inv['blocks']), 'purpose': inv['purpose'],
                    'existing': bool(u and u['status'] == 'active')}))
            sess, u, _ = self._session(query)
            if v3.is_page(project, path) and (not sess or path == '/login' or path.startswith('/invite/')):
                # the shell renders the login / invite view itself; no data in it
                return self._send(200, 'text/html; charset=utf-8', v3.page(project, self._pre()))
            if not sess:
                if path.startswith('/v3/api/') or path.startswith('/api/'):
                    return self._send(401, 'application/json', json.dumps({'error': 'sign in required'}))
                return self._send(302, 'text/plain', 'sign in required', [('Location', '/login')])
            sc = policy.scope(con, u)
            if path == '/v3/api/auth/view_as/options':
                if 'super_admin' not in (sc or {}).get('global', ()):
                    return self._send(403, 'application/json', json.dumps({'error': 'Super Admin only'}))
                return self._send(200, 'application/json', json.dumps(
                    viewas.options(con, sc, v3._all_projects(), v3._blocks_of)))
            sc = viewas.apply(con, sess, sc)
            ctx = {'con': con, 'sc': sc, 'sess': sess, 'ip': self._ip(), 'pre': self._pre()}
            if v3.handle(self, project, path, query, ctx):
                return
            if not policy.can(sc, 'classic', project):
                return self._send(403, 'text/plain', 'the classic pages need project-wide visibility')
            return super()._route()            # every classic page, unchanged

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            try:
                self._route()
            except Exception as e:                     # scrubbed: the path may carry a token
                logger.error(f'HTTP 500 on {_scrub(self.path)!r}: {type(e).__name__}: {e}', exc_info=True)
                msg = (f'server error ({type(e).__name__}) — the traceback is in the SmartGrid v3 log '
                       f'({_files(project)["log"]})')
                if self.path.startswith('/v3/api/') or self.path.startswith('/api/'):
                    self._send(500, 'application/json', json.dumps({'error': msg}))
                else:
                    self._send(500, 'text/plain; charset=utf-8', msg)

        def do_POST(self):
            try:
                self._route_post()
            except Exception as e:
                logger.error(f'HTTP 500 on POST {_scrub(self.path)!r}: {type(e).__name__}: {e}', exc_info=True)
                self._send(500, 'application/json', json.dumps({
                    'ok': False, 'error': f'server error ({type(e).__name__}) — the traceback is in the SmartGrid v3 log'}))

        # POST
        def _route_post(self):
            self._extra = []
            path = self.path.split('?', 1)[0]
            origin = self.headers.get('Origin')
            if origin and origin.split('://', 1)[-1] != self.headers.get('Host', ''):
                return self._send(403, 'text/plain', 'cross-origin request refused')
            if (self.headers.get('Sec-Fetch-Site') or 'same-origin') not in ('same-origin', 'none'):
                return self._send(403, 'text/plain', 'cross-site request refused')
            if not (self.headers.get('Content-Type') or '').startswith('application/json'):
                return self._send(415, 'text/plain', 'expected application/json')
            n = int(self.headers.get('Content-Length') or 0)
            if n <= 0 or n > 64 * 1024:
                return self._send(400, 'text/plain', 'bad body size')
            body = self.rfile.read(n)
            con, ip = _con(), self._ip()
            hdr = self.headers.get('X-CSRF-Token') or ''
            J = lambda code, obj: self._send(code, 'application/json', json.dumps(obj))  # noqa: E731
            if path in ('/v3/api/auth/login', '/v3/api/auth/accept'):
                pre = self._cookies().get(auth.PRE_COOKIE, '')
                if not pre or not hdr or not hmac.compare_digest(pre, hdr):
                    return J(403, {'ok': False, 'error': 'missing or bad CSRF token — reload the page'})
                try:
                    req = json.loads(body)
                    if path.endswith('/login'):
                        tok, csrf, u = auth.login(con, req.get('email', ''), req.get('password', ''), ip)
                    else:
                        u = auth.accept_invite(con, req.get('token', ''), req.get('name', ''),
                                               req.get('password', ''), ip)
                        tok, csrf = auth.create_session(con, u['id'], ip)
                except (ValueError, AttributeError):
                    return J(400, {'ok': False, 'error': 'bad request'})
                except auth.AuthError as e:
                    return J(400 if path.endswith('/accept') else 401, {'ok': False, 'error': str(e)})
                self._set_cookie(auth.COOKIE, tok)
                return J(200, {'ok': True, 'csrf': csrf, 'email': u['email']})
            sess, u, tok = self._session()
            if not sess:
                return J(401, {'ok': False, 'error': 'sign in required'})
            if not auth.csrf_ok(sess, hdr):
                return J(403, {'ok': False, 'error': 'missing or bad CSRF token'})
            if path == '/v3/api/auth/logout':
                viewas.end(sess)
                auth.end_session(con, tok)
                store.audit(con, u['email'], 'logout', u['email'], {}, ip)
                self._set_cookie(auth.COOKIE, '', 0)
                return J(200, {'ok': True})
            sc = policy.scope(con, u)
            # Super Admin "View as": start / stop on the real scope; while a
            # preview is active the session is read-only
            if path in ('/v3/api/auth/view_as', '/v3/api/auth/view_as/stop'):
                try:
                    if path.endswith('/stop'):
                        viewas.stop(con, sess, sc, ip)
                        return J(200, {'ok': True})
                    spec = viewas.start(con, sess, sc, json.loads(body or b'{}'), v3._all_projects(),
                                        v3._blocks_of, ip)
                    return J(200, {'ok': True, 'view_as': spec})
                except PermissionError as e:
                    return J(403, {'ok': False, 'error': str(e)})
                except (ValueError, AttributeError) as e:
                    return J(400, {'ok': False, 'error': str(e) or 'bad request'})
            if viewas.active(sess):
                return J(403, {'ok': False, 'error': 'read-only while viewing as another role — exit the preview first'})
            if path.startswith('/v3/'):
                if not v3.handle_post(self, project, path, body, {'con': con, 'sc': sc, 'ip': ip}):
                    return J(404, {'ok': False, 'error': 'not found'})
                return
            if not policy.can(sc, 'classic', project):
                return self._send(403, 'text/plain', 'the classic pages need project-wide visibility')
            self.rfile = io.BytesIO(body)
            return super()._route_post()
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


def _loopback(bind):
    try:
        return ipaddress.ip_address(bind).is_loopback
    except ValueError:
        return bind == 'localhost'


def _scheme(a):
    return 'https' if getattr(a, 'tls_cert', None) else 'http'


def _url(project, a=None):
    host = '127.0.0.1'
    if a is not None and not _loopback(a.bind):
        host = a.bind if a.bind not in ('0.0.0.0', '::') else socket.gethostname()
    return f'{_scheme(a) if a else "http"}://{host}:{port(project)}/#/p/{project}'


def check_bind(a):
    """None when the bind / TLS flags are acceptable, else the refusal message."""
    if bool(a.tls_cert) != bool(a.tls_key):
        return '--tls-cert and --tls-key go together'
    if a.tls_cert and not (os.path.isfile(a.tls_cert) and os.path.isfile(a.tls_key)):
        return 'the TLS cert / key file does not exist'
    if not _loopback(a.bind) and not a.tls_cert and not a.insecure_lan:
        return (f'refusing to serve {a.bind} without TLS: pass --tls-cert/--tls-key, or --insecure-lan to accept '
                'passwords and session cookies in clear text on the LAN')
    if a.require_tls and not a.tls_cert:
        return '--require-tls: pass --tls-cert/--tls-key'
    return None


def _bootstrap(project=None):
    con = store.connect()
    tok = auth.bootstrap(con)
    con.close()
    _daily_backups(project)
    return tok


def _daily_backups(project):
    """One backup per day of the identity DB and the project's process DB
    (<db dir>/backup/, flow(identity,keep_backups) kept); never blocks the start."""
    from core import identity_db, process_db
    try:
        keep = identity_db.keep_backups()
        paths = [store.db_path()] + ([process_db.db_path(project)] if project else [])
        for pth in paths:
            b = identity_db.daily_backup(pth, keep)
            if b:
                print(f'{NAME}: backup {b}', flush=True)
    except Exception as e:  # noqa: BLE001
        print(f'{NAME}: daily backup skipped: {e}', file=sys.stderr, flush=True)


def cmd_serve(a):
    logging.basicConfig(stream=sys.stderr, level=logging.INFO,
                        format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    why = check_bind(a)
    if why:
        print(f'{NAME}: {why}', file=sys.stderr)
        return 2
    state_paths.set_project(a.project)
    fam = socket.AF_INET6 if ':' in a.bind else socket.AF_INET

    class Srv(http.server.ThreadingHTTPServer):
        address_family = fam
        daemon_threads = True
    srv = Srv((a.bind, port(a.project)), make_handler(a.project))
    srv.tls = bool(a.tls_cert)
    if a.tls_cert:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(a.tls_cert, a.tls_key)
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    tok = _bootstrap(a.project)
    if tok:
        host = '127.0.0.1' if _loopback(a.bind) else (a.bind if a.bind not in ('0.0.0.0', '::') else socket.gethostname())
        # the ONE place a secret is printed, by design: the one-time Super Admin setup link
        print(f'{NAME}: Super Admin {store.SUPER_ADMIN_EMAIL} is not set up. One-time setup link (7 days):\n'
              f'  {_scheme(a)}://{host}:{port(a.project)}/invite/{tok}', flush=True)
    print(f'{NAME} serving {a.project} on {_scheme(a)}://{a.bind}:{port(a.project)} (store {store.db_path()})',
          flush=True)
    f = _files(a.project)
    open(f['pid'], 'w').write(str(os.getpid()))
    open(f['port'], 'w').write(str(port(a.project)))
    srv.serve_forever()


def _serve_args(a):
    out = ['--bind', a.bind]
    if a.tls_cert:
        out += ['--tls-cert', os.path.abspath(a.tls_cert), '--tls-key', os.path.abspath(a.tls_key)]
    if a.insecure_lan:
        out.append('--insecure-lan')
    if a.require_tls:
        out.append('--require-tls')
    return out


def cmd_start(a):
    pid = _running(a.project)
    if pid:
        print(f'{NAME} already running (pid {pid}): {_url(a.project, a)}')
        return 0
    why = check_bind(a)
    if why:
        print(f'{NAME}: {why}', file=sys.stderr)
        return 2
    f = _files(a.project)
    log = open(f['log'], 'a')
    os.chmod(f['log'], 0o600)                 # it holds the one-time setup link
    subprocess.Popen([sys.executable, os.path.abspath(__file__), 'serve', '--project', a.project] + _serve_args(a),
                     stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True)
    probe_host = '127.0.0.1' if _loopback(a.bind) or a.bind in ('0.0.0.0',) else ('::1' if a.bind == '::' else a.bind)
    if ':' in probe_host:
        probe_host = f'[{probe_host}]'
    sslctx = ssl._create_unverified_context() if a.tls_cert else None
    for _ in range(80):
        time.sleep(0.25)
        try:
            urllib.request.urlopen(f'{_scheme(a)}://{probe_host}:{port(a.project)}/v3/app.js', timeout=10,
                                   context=sslctx)
            print(f'{NAME} started: {_url(a.project, a)}\n  sign in required; log (incl. a one-time Super Admin '
                  f'setup link when not set up yet): {f["log"]}\n  stop with: cbflow-smartgrid-v3 stop --project '
                  f'{a.project}')
            return 0
        except Exception:
            continue
    print(f'{NAME} did not come up — see {f["log"]}', file=sys.stderr)
    return 1


def cmd_stop(a):
    pid = _running(a.project)
    if not pid:
        print(f'{NAME} is not running')
        return 0
    os.kill(pid, signal.SIGTERM)
    for _ in range(20):
        if not _alive(pid):
            break
        time.sleep(0.1)
    print(f'{NAME} stopped (pid {pid})')
    return 0


def cmd_status(a):
    pid = _running(a.project)
    print(f'{NAME} {"running (pid %d)" % pid if pid else "not running"}: {_url(a.project, a)}')
    return 0 if pid else 1


def main():
    ap = argparse.ArgumentParser(description=f'{NAME} server')
    ap.add_argument('action', choices=['start', 'stop', 'restart', 'status', 'serve'])
    ap.add_argument('--project', required=True)
    ap.add_argument('--bind', default='127.0.0.1', help='bind address (default loopback; 0.0.0.0 or an IP for the LAN)')
    ap.add_argument('--tls-cert', default='', help='PEM certificate (serve https)')
    ap.add_argument('--tls-key', default='', help='PEM private key')
    ap.add_argument('--require-tls', action='store_true', help='refuse to start without --tls-cert/--tls-key')
    ap.add_argument('--insecure-lan', action='store_true',
                    help='allow a non-loopback bind without TLS (passwords in clear text on the LAN)')
    a = ap.parse_args()
    if a.action == 'restart':
        cmd_stop(a)
        return cmd_start(a)
    return {'start': cmd_start, 'stop': cmd_stop, 'status': cmd_status, 'serve': cmd_serve}[a.action](a)


if __name__ == '__main__':
    sys.exit(main())
