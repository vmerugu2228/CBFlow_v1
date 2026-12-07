"""SmartGrid v2 project page: the classic project page (header, discipline
tiles, project tiles — rendered by the classic router helpers, unchanged)
with the live project flow (die) and the project log on top.

The classic SmartGrid is not modified; this page is served by the v2 server
only (v2/server.py).
"""
import html

import router
import state_paths
import tracker_db

_RESIZE = ('<script>addEventListener("message",function(e){if(e.origin===location.origin&&e.data&&'
           'e.data.sgv2Height){document.getElementById("sgv2").style.height=e.data.sgv2Height+"px";}});</script>')


def _logo():
    from core import branding
    return branding.logo_img(30, 'margin-right:10px')


def render(project, classic_url):
    db = state_paths.tracker_db(project)
    info = tracker_db.get_project_info(db, project) or {}
    pubs = tracker_db.list_published(db, project)
    hdr = router._project_header(project)
    tapeout_str, _ = router._tapeout_info_safe(hdr.get('tapeout_date') or '')
    tech = hdr.get('technology') or 'project(technology) not set'
    phase_now = hdr.get('current_phase') or 'project(current_phase) not set'
    pill = ('<span style="margin-left:14px;font-size:12px;font-weight:700;padding:3px 10px;border-radius:999px;'
            'background:#2557e8;color:#fff;vertical-align:middle">v2 preview</span>'
            f'<a href="{html.escape(classic_url, quote=True)}" style="margin-left:10px;font-size:12px;'
            'font-weight:600;color:#2557e8;vertical-align:middle">classic SmartGrid ↗</a>')
    return ''.join([
        '<!DOCTYPE html><html><head>',
        '<meta charset="utf-8">',
        f'<title>CBflow-SmartGrid v2 — {html.escape(project)}</title>',
        router._style(),
        router._SCRIPT_RELOAD_ON_FOCUS,
        '</head><body>',
        '<header class="bar">',
        router._brand_html(project, 'SmartGrid').replace('<div class="brand">', '<div class="brand">' + _logo(), 1)
        .replace('</div>', pill + '</div>', 1),
        '  <nav class="crumbs">',
        f'    <strong>{html.escape(project)}</strong>',
        '  </nav>',
        f'  <div class="kv">Phase <b>{html.escape(phase_now)}</b></div>',
        f'  <div class="kv">Tapeout <b>{html.escape(tapeout_str)}</b></div>',
        f'  <div class="kv">Tech <b>{html.escape(tech)}</b></div>',
        router._byline_html(project),
        '</header>',
        '<div class="sg-section-h">Project flow · live'
        ' <a href="/v2" style="font-size:12px;font-weight:600;margin-left:8px">full view ↗</a></div>',
        '<section style="padding:12px 20px 0"><iframe id="sgv2" src="/v2/flow?embed=1" title="Project flow" '
        'style="width:100%;height:760px;border:0;display:block"></iframe></section>',
        _RESIZE,
        '<div class="sg-section-h">Disciplines</div>',
        '<section class="sg-tile-grid">',
        router._render_discipline_cards(project),
        '</section>',
        '<div class="sg-section-h">Project</div>',
        '<section class="sg-tile-grid">',
        router._render_releases_card(project, router._release_stats_safe(project)),
        router._render_checklist_card(project, pubs or []),
        router._render_chain_card(project, router._chain_stats_safe(project)),
        router._render_schedule_card(project, info),
        router._render_team_card(project),
        '</section>',
        '</body></html>',
    ])
