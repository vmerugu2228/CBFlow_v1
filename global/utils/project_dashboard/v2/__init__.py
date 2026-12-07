"""SmartGrid v2 — the die-plot view, served next to the current SmartGrid.

  GET /v2, /v2/flow          the die page (static, self-contained; ?embed=1: die + log)
  GET /v2/api/state          the project state as JSON (?phase=<P>&hours=<N>)

Read-only: every write (waivers, schedule edits) stays on the classic pages,
which v2 links to. Served by v2/server.py (cbflow-smartgrid-v2), next to the
classic SmartGrid, which is not modified until v2 is final.
"""
import json
import os
import re

_PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'page.html')


def handle(handler, project, path, query):
    """Serve a /v2 request; False when the path is not a v2 path."""
    if path in ('/v2', '/v2/', '/v2/index.html', '/v2/flow', '/v2/flow/'):
        with open(_PAGE, encoding='utf-8') as fh:
            page = fh.read().replace('__PROJECT__', project)
        from core import branding
        page = page.replace('__LOGO__', branding.logo_data_uri())
        handler._send(200, 'text/html; charset=utf-8', page)
        return True
    if path == '/v2/api/state':
        from . import state
        phase = (query.get('phase') or [''])[0]
        if phase and not re.match(r'^[A-Za-z0-9_]+$', phase):
            handler._send(400, 'text/plain', 'bad phase')
            return True
        try:
            hours = max(1, min(720, int((query.get('hours') or ['48'])[0])))
        except ValueError:
            handler._send(400, 'text/plain', 'bad hours')
            return True
        body = json.dumps(state.build(project, phase or None, hours))
        handler._send(200, 'application/json', body)
        return True
    return False
