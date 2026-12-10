// SmartGrid v3 front end — vanilla JS module, hash routed, data from /v3/api.
// Every value shown comes from the API; a missing source renders an honest
// empty state. Charts are inline SVG.

const $ = (s, el = document) => el.querySelector(s);
const view = $('#view');
const BOUND = window.SG3.bound;
let NAV = {};
let ME = null;
const CLASSIC = () => !!(NAV.perms && NAV.perms.classic);
const cache = new Map();

// ── utils ─────────────────────────────────────────────────────────────────
const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const enc = encodeURIComponent;
const fmt = (v, d = 3) => (v === null || v === undefined || v === '' || Number.isNaN(v)) ? '—' : (typeof v === 'number' ? (Number.isInteger(v) ? v.toLocaleString() : v.toFixed(d)) : esc(v));
const pct = (v) => v === null || v === undefined ? '—' : `${Math.round(v)}%`;
function ago(iso) {
  if (!iso) return '—';
  const t = Date.parse(iso); if (Number.isNaN(t)) return esc(iso);
  const s = (Date.now() - t) / 1000;
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 86400 * 30) return `${Math.floor(s / 86400)} d ago`;
  return new Date(t).toLocaleDateString();
}
const when = (iso) => iso ? new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '—';
function dur(sec) {
  if (sec === null || sec === undefined) return '—';
  sec = Math.round(sec);
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  return h ? `${h}h ${String(m).padStart(2, '0')}m` : m ? `${m}m ${String(s).padStart(2, '0')}s` : `${s}s`;
}
const mem = (mb) => !mb ? '—' : mb >= 1024 ? `${(mb / 1024).toFixed(1)} GB` : `${Math.round(mb)} MB`;
const size = (b) => b >= 1 << 20 ? `${(b / (1 << 20)).toFixed(1)} MB` : b >= 1024 ? `${Math.round(b / 1024)} KB` : `${b} B`;

async function api(path, { ttl = 15000, force = false } = {}) {
  const hit = cache.get(path);
  if (!force && hit && Date.now() - hit.t < ttl) return hit.v;
  const r = await fetch(path, { headers: { Accept: 'application/json' }, credentials: 'same-origin' });
  const v = await r.json().catch(() => ({ error: r.status >= 500 ? `server error (HTTP ${r.status}) — the details are in the SmartGrid v3 log` : `HTTP ${r.status}` }));
  if (r.status === 401 && ME) { ME = null; pageLogin('Your session ended — please sign in again.'); }
  if (!r.ok) { const e = new Error(r.status === 404 ? (v.error || 'not found') + ' (or outside your scope)' : v.error || `HTTP ${r.status}`); e.status = r.status; throw e; }
  cache.set(path, { t: Date.now(), v });
  return v;
}
async function post(path, body, pre = false) {
  const r = await fetch(path, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': pre || !ME ? window.SG3.pre : ME.csrf }, body: JSON.stringify(body || {}) });
  const j = await r.json().catch(() => ({ error: r.status >= 500 ? `server error (HTTP ${r.status}) — see the SmartGrid v3 log` : `HTTP ${r.status}` }));
  if (!r.ok || j.ok === false) { const e = new Error(j.error || `HTTP ${r.status}`); e.status = r.status; throw e; }
  cache.clear();
  return j;
}
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* per-viewer convenience only */ } },
};

const STATE_LABEL = { passed: 'Passed', advisory: 'Passed with advisory', failed: 'Failed', running: 'Running', blocked: 'Blocked', stale: 'Out of date', skipped: 'Skipped', notrun: 'Not run' };
const STATE_ICON = { passed: '✓', advisory: '!', failed: '✕', running: '•', blocked: '–', stale: '↺', skipped: '»', notrun: '' };
const STATE_ORDER = ['passed', 'advisory', 'running', 'failed', 'stale', 'blocked', 'skipped', 'notrun'];
const CSSVAR = { passed: 'var(--ok)', advisory: 'var(--warn)', failed: 'var(--bad)', running: 'var(--run)', blocked: 'var(--line-2)', stale: 'color-mix(in srgb,var(--warn) 55%,var(--surface-3))', skipped: 'color-mix(in srgb,var(--idle) 45%,var(--surface-3))', notrun: 'var(--surface-3)' };

function chipVerdict(v) {
  v = (v || '').toUpperCase();
  const cls = v === 'PASS' ? 'ok' : (v === 'BLOCKED' || v === 'FAIL') ? 'bad' : v ? 'warn' : 'idle';
  return `<span class="chip sm ${cls}"><span class="dot"></span>${esc(v || '—')}</span>`;
}
function stateChip(s) { return `<span class="chip sm s-${s}" style="background:var(--ss);color:var(--sc);border-color:color-mix(in srgb,var(--sc) 35%,transparent)">${esc(STATE_LABEL[s] || s)}</span>`; }
function empty(title, text) { return `<div class="empty"><b>${esc(title)}</b>${text || ''}</div>`; }
function legend(states) { return `<div class="legend">${states.map((s) => `<span><i class="fill-${s}"></i>${STATE_LABEL[s]}</span>`).join('')}</div>`; }
function stageTitle(s) { const n = (s.node_type || s.stage || '').replace(/_/g, ' '); return n.charAt(0).toUpperCase() + n.slice(1); }

// ── SVG charts ────────────────────────────────────────────────────────────
function ring(p, { size = 116, stroke = 11, color = 'var(--ok)', label = '', sub = '' } = {}) {
  const r = (size - stroke) / 2, c = 2 * Math.PI * r, v = p === null || p === undefined ? 0 : Math.max(0, Math.min(100, p));
  return `<svg class="ring" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" role="img" aria-label="${esc(label)} ${p === null || p === undefined ? 'no data' : Math.round(v) + '%'}">
    <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="var(--surface-3)" stroke-width="${stroke}"/>
    <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${color}" stroke-width="${stroke}" stroke-linecap="round"
      stroke-dasharray="${(c * v) / 100} ${c}" transform="rotate(-90 ${size / 2} ${size / 2})"/>
    <text x="50%" y="${sub ? '47%' : '53%'}" text-anchor="middle" dominant-baseline="middle" font-size="${size / 4.6}" font-weight="700" fill="var(--ink)">${p === null || p === undefined ? '—' : Math.round(v) + '%'}</text>
    ${sub ? `<text x="50%" y="66%" text-anchor="middle" font-size="${size / 10.5}" fill="var(--mute)">${esc(sub)}</text>` : ''}</svg>`;
}
function donut(segs, { size = 130, stroke = 18, center = '', sub = '' } = {}) {
  const tot = segs.reduce((a, s) => a + s.v, 0); const r = (size - stroke) / 2, c = 2 * Math.PI * r;
  let off = 0;
  const arcs = tot ? segs.filter((s) => s.v).map((s) => { const len = (c * s.v) / tot; const a = `<circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${s.color}" stroke-width="${stroke}" stroke-dasharray="${Math.max(0, len - 1.5)} ${c}" stroke-dashoffset="${-off}" transform="rotate(-90 ${size / 2} ${size / 2})"><title>${esc(s.label)}: ${s.v}</title></circle>`; off += len; return a; }).join('') : '';
  return `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" role="img" aria-label="${esc(sub)}"><circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="var(--surface-3)" stroke-width="${stroke}"/>${arcs}
    <text x="50%" y="47%" text-anchor="middle" dominant-baseline="middle" font-size="22" font-weight="700" fill="var(--ink)">${esc(center)}</text>
    <text x="50%" y="64%" text-anchor="middle" font-size="11" fill="var(--mute)">${esc(sub)}</text></svg>`;
}
function barList(rows, { color = 'var(--brand)', fmtV = (v) => v } = {}) {
  const max = Math.max(1, ...rows.map((r) => r.v || 0));
  return `<div class="blist">${rows.map((r) => `<div class="r"><span class="lbl" title="${esc(r.label)}">${esc(r.label)}</span>
    <span class="track2"><i style="width:${Math.max(1.5, (100 * (r.v || 0)) / max)}%;background:${r.color || color}"></i></span><span class="v">${fmtV(r.v, r)}</span></div>`).join('')}</div>`;
}
function miniBar(counts) {
  const tot = STATE_ORDER.reduce((a, s) => a + (counts[s] || 0), 0);
  if (!tot) return '<div class="mini" title="no stages run"></div>';
  return `<div class="mini" role="img" aria-label="${STATE_ORDER.filter((s) => counts[s]).map((s) => `${counts[s]} ${STATE_LABEL[s]}`).join(', ')}">${STATE_ORDER.filter((s) => counts[s]).map((s) => `<i class="fill-${s}" style="width:${(100 * counts[s]) / tot}%" title="${counts[s]} ${STATE_LABEL[s]}"></i>`).join('')}</div>`;
}

// ── nav / shell ───────────────────────────────────────────────────────────
const ICONS = {
  home: '<path d="M4 11l8-6 8 6v8a1 1 0 0 1-1 1h-4v-6H9v6H5a1 1 0 0 1-1-1z"/>',
  overview: '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>',
  jobs: '<path d="M5 6h14M5 12h14M5 18h9"/>',
  pin: '<path d="M9 4h6l-1 5 3 3H7l3-3zM12 15v5"/>',
  blocks: '<rect x="3.5" y="3.5" width="17" height="17" rx="2"/><path d="M3.5 10h17M10 10v10.5"/>',
  releases: '<path d="M12 3l8 4v10l-8 4-8-4V7z"/><path d="M4 7l8 4 8-4M12 11v10"/>',
  checklists: '<path d="M9 6h11M9 12h11M9 18h11M4 6l1 1 2-2M4 12l1 1 2-2M4 18l1 1 2-2"/>',
  ask: '<path d="M5 18l-1 3 4-2h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v9"/>',
  skills: '<path d="M12 3l2.5 5 5.5.8-4 3.9 1 5.5-5-2.7-5 2.7 1-5.5-4-3.9 5.5-.8z"/>',
  activity: '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
  approvals: '<path d="M5 12l4 4 10-10"/>',
  team: '<circle cx="9" cy="8" r="3.2"/><path d="M3.5 19a5.5 5.5 0 0 1 11 0M16 5.5a3 3 0 0 1 0 5.6M17.5 14a5 5 0 0 1 3 5"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M12 2.8v3M12 18.2v3M2.8 12h3M18.2 12h3M5.5 5.5l2.1 2.1M16.4 16.4l2.1 2.1M5.5 18.5l2.1-2.1M16.4 7.6l2.1-2.1"/>',
  admin: '<path d="M12 3l7 3v5c0 4.5-3 8-7 10-4-2-7-5.5-7-10V6z"/>',
  compute: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
  chip: '<rect x="3.5" y="3.5" width="17" height="17" rx="2"/><rect x="6.5" y="6.5" width="5" height="5" rx="1"/><rect x="13" y="6.5" width="4.5" height="11" rx="1"/><rect x="6.5" y="13.5" width="5" height="4" rx="1"/>',
};
const svgI = (k) => `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONS[k] || ''}</svg>`;

function renderNav(p, active) {
  const L = (href, key, label, badge = '') => `<a class="navlink ${active === key ? 'on' : ''}" href="${href}" title="${esc(label)}">${svgI(key)}<span>${esc(label)}</span>${badge}</a>`;
  const b = (n, cls = '') => n ? `<span class="badge ${cls}">${n}</span>` : '';
  const P = `#/p/${enc(p)}`;
  const pm = NAV.perms || {};
  const cad = ME && (ME.admin || ME.global_roles.includes('cad_manager'));
  const links = [L('#/', 'home', ME && ME.projects.length > 1 ? 'All projects' : 'Projects')];
  if (p && pm.view) {
    links.push(L(P, 'overview', 'Overview'), L(`${P}/jobs?f=needs_you`, 'jobs', 'Jobs', b(NAV.needs_you)),
      L(`${P}/pins`, 'pin', 'Pin board', b(store.get(`sg3.pins.${p}`, []).length, 'soft')),
      '<div class="navsec">Engineering</div>',
      L(`${P}/blocks`, 'blocks', pm.wide ? 'Blocks' : 'My blocks', b(NAV.running, 'run')),
      ...(pm.chip ? [L(`${P}/chip`, 'chip', 'Full chip')] : []),
      L(`${P}/releases`, 'releases', 'Releases'), L(`${P}/checklists`, 'checklists', 'Checklists'),
      '<div class="navsec">Operations</div>',
      L(`${P}/approvals`, 'approvals', 'Approvals', b(NAV.approvals)));
    if (pm.wide) links.push(L(`${P}/compute`, 'compute', 'Compute'));
    links.push('<div class="navsec">Project</div>');
    if (pm.team) links.push(L(`${P}/team`, 'team', 'Team'));
    links.push(L(`${P}/settings`, 'settings', 'Settings · Agents'));
  }
  if (cad) links.push('<div class="navsec">System</div>', L(`${p ? P : '#'}/admin`.replace('#/admin', '#/admin'), 'admin', ME.admin ? 'Admin' : 'CAD team'));
  $('#navlinks').innerHTML = links.join('');
}

let PROJECTS = null;
async function loadProjects() {
  if (!PROJECTS) PROJECTS = await api('/v3/api/projects', { ttl: 30000 });
  return PROJECTS;
}
async function shell(p, active, crumbs) {
  const sel = $('#projsel');
  try {
    const home = await loadProjects();
    const opts = home.projects.filter((x) => x.configured);
    sel.innerHTML = opts.map((x) => `<option value="${esc(x.project)}" ${x.project === p ? 'selected' : ''}>${esc(x.project)}</option>`).join('');
    if (!p) sel.insertAdjacentHTML('afterbegin', '<option value="" selected>Choose a project…</option>');
  } catch { /* keep the old list */ }
  $('#projav').textContent = (p || '·').slice(0, 2).toUpperCase();
  if (p) {
    try { NAV = await api(`/v3/api/p/${enc(p)}/nav`, { ttl: 20000 }); } catch { NAV = {}; }
    const host = location.hostname;
    $('#lnk-classic').hidden = !NAV.classic_port; $('#lnk-v2').hidden = !NAV.v2_port;
    $('#lnk-classic').href = NAV.classic_port ? `${location.protocol}//${host}:${NAV.classic_port}/project/${enc(p)}` : '#';
    $('#lnk-v2').href = NAV.v2_port ? `${location.protocol}//${host}:${NAV.v2_port}/project/${enc(p)}` : '#';
  } else { NAV = {}; $('#lnk-classic').hidden = true; $('#lnk-v2').hidden = true; }
  renderNav(p || BOUND, active);
  $('#crumbs').innerHTML = crumbs.map((c, i) => (i ? '<span class="sep">/</span>' : '') + (c.href ? `<a href="${c.href}">${esc(c.t)}</a>` : `<b>${esc(c.t)}</b>`)).join('');
  document.title = `SmartGrid v3 · ${crumbs.map((c) => c.t).join(' / ')}`;
}

$('#projsel').addEventListener('change', (e) => { if (e.target.value) location.hash = `#/p/${enc(e.target.value)}`; });
$('#theme').addEventListener('click', () => {
  const root = document.documentElement;
  const dark = root.dataset.theme ? root.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
  root.dataset.theme = dark ? 'light' : 'dark';
  try { localStorage.setItem('sg3.theme', root.dataset.theme); } catch { /* */ }
});
$('#collapse').addEventListener('click', () => {
  const on = document.documentElement.classList.toggle('nav-min');
  try { localStorage.setItem('sg3.nav', on ? 'min' : ''); } catch { /* */ }
});
$('#burger').addEventListener('click', () => document.documentElement.classList.toggle('navopen'));
$('#refresh').addEventListener('click', () => { cache.clear(); PROJECTS = null; route(); });
$('#scrim').addEventListener('click', closeDrawer);
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeDrawer(); });

// ── router ────────────────────────────────────────────────────────────────
function parseHash() {
  const h = location.hash.replace(/^#/, '') || '/';
  const [path, qs] = h.split('?');
  return { parts: path.split('/').filter(Boolean).map(decodeURIComponent), q: new URLSearchParams(qs || '') };
}
function setQuery(upd) {
  const { parts, q } = parseHash();
  for (const [k, v] of Object.entries(upd)) { if (v === null || v === undefined || v === '') q.delete(k); else q.set(k, v); }
  const s = q.toString();
  location.hash = `#/${parts.map(enc).join('/')}${s ? '?' + s : ''}`;
}
let routeSeq = 0;
async function route() {
  const seq = ++routeSeq;
  document.documentElement.classList.remove('navopen');
  const { parts, q } = parseHash();
  view.innerHTML = '<div class="skel"></div>';
  try {
    if (!parts.length) return await pageHome(q);
    if (parts[0] === 'admin') return await pageAdmin('');
    if (parts[0] === 'p' && parts[1]) {
      const p = parts[1], sub = parts[2] || '';
      const pages = { '': pageOverview, jobs: pageJobs, pins: pagePins, blocks: pageBlocks, releases: pageReleases, checklists: pageChecklists, chip: pageChip, approvals: pageApprovals, compute: pageCompute, team: pageTeam, settings: pageSettings, admin: pageAdmin,
        ask: pageApprovals, activity: pageApprovals, skills: pageSettings };   // old AI-menu links land on their new homes
      if (sub === 'block' && parts[3]) return await pageBlock(p, parts[3], q, seq);
      if (sub === 'approvals' && parts[3]) return await pageRequest(p, parts[3]);
      if (pages[sub]) return await pages[sub](p, q, seq);
    }
    view.innerHTML = empty('Page not found', `<a href="#/">Back to all projects</a>`);
  } catch (e) {
    if (seq === routeSeq) view.innerHTML = `<div class="err"><b>Could not load this page.</b> ${esc(e.message)}</div>`;
  }
}
window.addEventListener('hashchange', route);

// ── projects home ─────────────────────────────────────────────────────────
async function pageHome(q) {
  await shell('', 'home', [{ t: 'All projects' }]);
  const d = await loadProjects();
  const f = q.get('f') || 'all';
  const tiles = [['all', 'All projects', ''], ['in_progress', 'In progress', 'run'], ['completed', 'Completed', 'ok'], ['on_hold', 'On hold', 'warn']];
  const list = d.projects.filter((p) => f === 'all' || p.bucket === f);
  view.innerHTML = `
    <div class="head"><div><h1>Projects</h1><p class="sub">${esc(window.SG3.company)} · every project of the CBflow registry (master_projects.json)</p></div></div>
    <div class="tiles" role="group" aria-label="Filter projects">${tiles.map(([k, l, c]) => `<button class="tile ${c}" aria-pressed="${f === k}" data-f="${k}"><span class="n">${d.counts[k] ?? 0}</span><span class="l">${l}</span></button>`).join('')}</div>
    <div class="grid g3">${list.map(projectCard).join('') || empty('No projects in this state')}</div>`;
  view.querySelectorAll('.tile').forEach((b) => b.addEventListener('click', () => setQuery({ f: b.dataset.f === 'all' ? null : b.dataset.f })));
}
function projectCard(p) {
  const open = p.configured ? `<a class="btn primary" href="#/p/${enc(p.project)}">Open →</a>` : '<span class="mute" style="font-size:12px">no project config yet</span>';
  const days = p.days_to_tapeout;
  const tape = p.tapeout_date ? `${esc(p.tapeout_date)} ${p.overdue ? '<span class="chip sm bad">overdue</span>' : days !== null && days !== undefined ? `<span class="mute" style="font-size:12px">· ${days} d</span>` : ''}` : '—';
  const order = { fail: 0, part: 1, pass: 2, none: 3 };
  const bl = [...(p.blocks || [])].sort((a, b) => order[a.state] - order[b.state]);
  const shown = bl.slice(0, 10);
  const st = { in_progress: 'run', completed: 'ok', on_hold: 'warn' }[p.bucket];
  return `<article class="card pcard">
    <h2>${esc(p.project)} <span class="chip sm ${st}">${esc((p.status || p.bucket).replace(/_/g, ' '))}</span></h2>
    <p class="sub">${esc(p.description || '')}</p>
    <div class="meta">
      <div class="kv"><small>Phase</small><b>${esc(p.current_phase || '—')}</b>${p.phases ? `<span class="mute" style="font-size:12px"> of ${esc(p.phases.join(' · '))}</span>` : ''}</div>
      <div class="kv"><small>Tapeout</small><b>${tape}</b></div>
      <div class="kv"><small>Technology</small><b>${esc(p.technology || '—')}</b></div>
    </div>
    ${p.error ? `<div class="err" style="font-size:12px">${esc(p.error)}</div>` : ''}
    <div class="kv" style="margin-bottom:6px"><small>Blocks · ${esc(p.current_phase || '')}</small></div>
    <div class="bchips">${shown.map((b) => `<span class="bchip ${b.state}" title="${esc(b.milestone ? `latest publish ${b.milestone}` : 'nothing published in this phase')}"><i></i>${esc(b.name)}</span>`).join('') || '<span class="mute" style="font-size:12px">no hierarchy declared</span>'}${bl.length > shown.length ? `<span class="bchip">+${bl.length - shown.length}</span>` : ''}</div>
    <div class="foot"><span class="mute" style="font-size:12px">${p.published ? `${p.published} published runs` : 'nothing published yet'}</span>${open}</div>
  </article>`;
}

// ── overview ──────────────────────────────────────────────────────────────
async function pageOverview(p) {
  await shell(p, 'overview', [{ t: p }]);
  const d = await api(`/v3/api/p/${enc(p)}/overview`);
  const h = d.header;
  const ci = h.phases.indexOf(h.current_phase);
  view.innerHTML = `
    <section class="card hero">
      <div><h1>${esc(p)}</h1><p class="sub">${esc(h.description || '')}</p>
        <div class="chips" style="margin-top:12px">
          <span class="chip">Tech <b>&nbsp;${esc(h.technology || '—')}</b></span><span class="chip">Metal <b>&nbsp;${esc(h.metal_stack || '—')}</b></span>
          <span class="chip">Library tag <b>&nbsp;${esc(h.lib_config_tag || '—')}</b></span><span class="chip">Flow release <b>&nbsp;${esc(h.cbflow_release || '—')}</b></span>
          ${h.org ? `<span class="chip">${esc(h.org)}</span>` : ''}</div></div>
      <div style="text-align:right">
        <div class="kv"><small>Tapeout</small><b style="font-size:18px">${esc(h.tapeout_date || '—')}</b> ${h.overdue ? '<span class="chip sm bad">overdue</span>' : h.days_to_tapeout !== null ? `<span class="chip sm brand">${h.days_to_tapeout} days</span>` : ''}</div>
        <div class="phases" style="justify-content:flex-end;margin-top:10px" aria-label="Phases">${h.phases.map((x, i) => `<span class="phase ${x === h.current_phase ? 'cur' : i < ci ? 'past' : ''}">${esc(x)}</span>`).join('')}</div>
      </div>
    </section>
    <div class="tiles" style="margin-top:16px">
      <a class="tile" href="#/p/${enc(p)}/blocks"><span class="n">${d.blocks}</span><span class="l">Blocks</span></a>
      <a class="tile" href="#/p/${enc(p)}/jobs"><span class="n">${d.runs}</span><span class="l">Runs (RACE DBs)</span></a>
      <a class="tile run" href="#/p/${enc(p)}/jobs?f=running"><span class="n">${d.running.length}</span><span class="l">Running now</span></a>
      <a class="tile" href="#/p/${enc(p)}/checklists"><span class="n">${d.published}</span><span class="l">Published runs</span></a>
      <a class="tile bad" href="#/p/${enc(p)}/jobs?f=needs_you"><span class="n">${NAV.needs_you ?? 0}</span><span class="l">Needs you</span></a>
    </div>
    <div class="sechead"><h2>Disciplines</h2><span class="mute">exits released per phase · blocks × exits of the phase plan · release tree</span></div>
    <div class="grid g3">${d.disciplines.map((x) => discCard(x, h)).join('') || empty('No disciplines enabled', 'enabled_flows_by_discipline in master_projects.json is empty.')}</div>
    <div class="grid g2" style="margin-top:14px;align-items:start">
      <section class="card"><div class="sechead" style="margin-top:0"><h2>Exit gates · ${esc(h.current_phase)}</h2><span class="mute">released / blocks</span></div>
        <div class="gates">${d.gates.map((g) => `<div class="gate ${g.state}" title="${esc(g.blocked.length ? 'blocked: ' + g.blocked.join(', ') : '')}"><b>${esc(g.exit)}</b><small>${esc(g.discipline)} · ${g.released.length}/${d.blocks} released${g.blocked.length ? ` · ${g.blocked.length} blocked` : ''}${g.waivers ? ` · ${g.waivers} waived` : ''}</small></div>`).join('') || '<span class="mute">No exits planned for this phase.</span>'}</div>
        ${d.running.length ? `<div class="sechead"><h2>Running now</h2></div><div class="list">${d.running.map((r) => `<a href="#/p/${enc(p)}/block/${enc(r.block)}?phase=${enc(r.phase)}"><span><b>${esc(r.block)}</b> · ${esc(r.flow)} · <span class="mono">${esc(r.run)}</span></span><span class="chip sm run">running</span></a>`).join('')}</div>` : ''}
      </section>
      <section class="card"><div class="sechead" style="margin-top:0"><h2>Latest activity</h2><span class="mute">publishes + RACE stage events, 7 days</span></div>
        ${d.events.length ? `<ul class="feed">${d.events.slice(0, 18).map((e) => feedItem(p, e)).join('')}</ul>` : empty('No activity in the last 7 days')}
      </section>
    </div>`;
}
function discCard(x, h) {
  const cur = x.phases.find((ph) => ph.phase === h.current_phase);
  return `<article class="card disc" style="--dc:${esc(x.color)}">
    <div class="dh"><span><span class="tag">${esc(x.discipline)}</span></span><span class="mute" style="font-size:12px">${x.flows.length} flows</span></div>
    <div class="chips" style="margin-bottom:10px">${x.flows.map((f) => `<span class="chip sm">${esc(f)}</span>`).join('')}</div>
    ${x.phases.map((ph) => `<div class="prow"><b>${esc(ph.phase)}</b>${ph.total ? `<div class="bar" title="${ph.done}/${ph.total} block-exits released"><i style="width:${ph.pct}%;background:var(--dc)"></i></div><span class="num" style="text-align:right;font-weight:600">${ph.pct}%</span>` : '<span class="mute" style="font-size:12px">no exits planned</span><span></span>'}</div>
      ${ph.phase === h.current_phase && ph.exits.length ? `<div class="exits">${ph.exits.map((e) => `<span class="chip sm ${e.released ? 'ok' : 'idle'}" title="${esc(e.blocks.join(', ') || 'no block released')}">${esc(e.exit)} ${e.released}</span>`).join('')}</div>` : ''}`).join('')}
    ${!cur || !cur.total ? '' : ''}
  </article>`;
}
function feedItem(p, e) {
  const k = e.kind;
  const ic = { publish: 'P', fail: '✕', done: '✓', bypass: '»' }[k] || '•';
  const what = k === 'publish' ? `published <b>${esc(e.milestone)}</b> ${esc(e.flow)} ${chipVerdict(e.verdict)}` : `${esc(e.flow)} · <span class="mono">${esc(e.stage)}</span> ${k === 'fail' ? '<span class="chip sm bad">failed</span>' : k === 'bypass' ? '<span class="chip sm idle">bypassed</span>' : '<span class="chip sm ok">done</span>'}`;
  return `<li><span class="ic ${k}">${ic}</span><span><a href="#/p/${enc(p)}/block/${enc(e.block)}${e.phase ? '?phase=' + enc(e.phase) : ''}"><b>${esc(e.block || '—')}</b></a> ${what}<br><span class="mute" style="font-size:12px">${esc(e.phase || '')}${e.by || e.user ? ' · ' + esc(e.by || e.user) : ''}${e.run ? ' · ' + esc(e.run) : ''}</span></span><span class="t" title="${esc(when(e.t))}">${ago(e.t)}</span></li>`;
}

// ── blocks grid ───────────────────────────────────────────────────────────
async function pageBlocks(p, q) {
  const phase = q.get('phase') || '';
  const tab = q.get('view') === 'graph' ? 'graph' : 'grid';
  await shell(p, 'blocks', [{ t: p, href: `#/p/${enc(p)}` }, { t: 'Blocks' }]);
  const d = await api(`/v3/api/p/${enc(p)}/blocks${phase ? '?phase=' + enc(phase) : ''}`);
  const tabHref = (t) => { const x = new URLSearchParams(q); if (t === 'grid') x.delete('view'); else x.set('view', t); return `#/p/${enc(p)}/blocks${x.toString() ? '?' + x : ''}`; };
  view.innerHTML = `
    <div class="head"><div><h1>Blocks</h1><p class="sub">${d.blocks.length} blocks in the design hierarchy · ${tab === 'graph' ? 'releases and library tags along the hierarchy' : 'latest run of each flow'} in ${esc(d.phase)}</p></div>
      <div class="seg" role="group" aria-label="Phase">${d.phases.map((x) => `<button aria-pressed="${x === d.phase}" data-ph="${esc(x)}">${esc(x)}</button>`).join('')}</div></div>
    <nav class="tabs" aria-label="Blocks views" style="margin-top:0">${[['grid', 'Grid'], ['graph', 'Graph']].map(([k, l]) => `<a href="${tabHref(k)}" class="${tab === k ? 'on' : ''}">${l}</a>`).join('')}</nav>
    <div id="blkbody"></div>`;
  view.querySelectorAll('[data-ph]').forEach((b) => b.addEventListener('click', () => setQuery({ phase: b.dataset.ph })));
  const body = $('#blkbody');
  if (tab === 'graph') { await blocksGraph(p, d, q, body); return; }
  const pins = store.get(`sg3.pins.${p}`, []);
  body.innerHTML = `<div style="margin-bottom:14px">${legend(['passed', 'advisory', 'running', 'failed', 'stale', 'blocked', 'skipped', 'notrun'])}</div>
    <div class="grid g4">${d.blocks.map((b) => blockCard(p, b, d.phase, pins.includes(b.name))).join('') || empty('No hierarchy', 'project(design_hierarchy) declares no blocks.')}</div>`;
  bindPins(p);
}
function blockCard(p, b, phase, pinned) {
  const fl = (b.flows || []).map((f) => { const s = f.states; const cls = f.running ? 'running' : f.failed ? 'failed' : s.every((x) => ['passed', 'advisory', 'skipped'].includes(x)) ? 'passed' : 'partial'; return `<span class="${cls}" title="${esc(f.run)}">${esc(f.flow)}</span>`; }).join('');
  return `<article class="card click bcard" data-href="#/p/${enc(p)}/block/${enc(b.name)}?phase=${enc(phase)}" tabindex="0" role="link" aria-label="Open ${esc(b.name)}">
    <div class="row1"><div><h2 style="display:inline">${esc(b.name)}</h2><span class="lvl">${esc(b.level || '')}</span></div>
      <button class="iconbtn pinbtn ${pinned ? 'on' : ''}" data-pin="${esc(b.name)}" aria-pressed="${pinned}" title="${pinned ? 'Unpin' : 'Pin to the pin board'}" style="height:28px;min-width:28px;padding:0 6px">${svgI('pin')}</button></div>
    <div class="desc">${esc(b.description || (b.parent ? 'child of ' + b.parent : 'top of the hierarchy'))}</div>
    <div class="chips" style="margin-bottom:10px">
      ${b.exit ? `<span class="chip sm ok">✓ ${esc(b.exit)}</span>` : '<span class="chip sm idle">no exit released</span>'}
      ${b.next_exit ? `<span class="chip sm outline">next ${esc(b.next_exit)}</span>` : ''}
      ${b.active ? `<span class="chip sm run"><span class="dot" style="animation:pulse .9s infinite alternate"></span>${b.active} running</span>` : ''}
      ${b.failing ? `<span class="chip sm bad">${b.failing} failing</span>` : ''}</div>
    ${miniBar(b.bar)}
    <div class="flowstrip">${fl || '<span>no runs in this phase</span>'}</div>
    <div class="bstats"><span><b>${b.runs}</b> runs</span><span><b>${b.exits_done}</b>/${b.exits_total} exits</span><span title="${esc(when(b.last))}">${b.last ? ago(b.last) : 'never run'}</span></div>
  </article>`;
}
function bindPins(p) {
  view.querySelectorAll('[data-href]').forEach((el) => {
    el.addEventListener('click', (e) => { if (!e.target.closest('button,a')) location.hash = el.dataset.href; });
    el.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target === el) location.hash = el.dataset.href; });
  });
  view.querySelectorAll('[data-pin]').forEach((btn) => btn.addEventListener('click', (e) => {
    e.stopPropagation();
    const k = `sg3.pins.${p}`; const pins = store.get(k, []); const n = btn.dataset.pin;
    const on = !pins.includes(n); store.set(k, on ? [...pins, n] : pins.filter((x) => x !== n));
    btn.classList.toggle('on', on); btn.setAttribute('aria-pressed', on); renderNav(p, parseHash().parts[2] || 'overview');
  }));
}

// ── Blocks · Graph: the hierarchy with its release / library-tag edges + the run graph ──
const EDGE_COL = { ok: 'var(--ok)', old: 'var(--warn)', stale: 'var(--bad)', missing: 'var(--bad)' };
const EDGE_LABEL = { ok: 'current', old: 'older release', stale: 'stale copy', missing: 'missing' };
function hierGraph(g, sel) {
  const by = Object.fromEntries(g.nodes.map((n) => [n.name, n]));
  const X = {}, D = {}; let next = 0;
  const place = (n, d) => { D[n] = d; const kids = (by[n].children || []).filter((c) => by[c]);
    if (!kids.length) return (X[n] = next++); const xs = kids.map((c) => place(c, d + 1)); return (X[n] = (Math.min(...xs) + Math.max(...xs)) / 2); };
  g.nodes.filter((n) => !n.parent || !by[n.parent]).forEach((n) => place(n.name, 0));
  const W = 252, H = 100, gx = 40, gy = 104, pad = 22;
  const cols = Math.max(1, next), rows = Math.max(1, ...Object.values(D).map((d) => d + 1));
  const width = pad * 2 + cols * W + (cols - 1) * gx, height = pad * 2 + rows * H + (rows - 1) * gy;
  const px = (n) => pad + X[n] * (W + gx), py = (n) => pad + D[n] * (H + gy);
  let edges = '', labels = '';
  for (const e of g.edges) {
    if (!by[e.child] || !by[e.parent]) continue;
    const x1 = px(e.child) + W / 2, y1 = py(e.child), x2 = px(e.parent) + W / 2, y2 = py(e.parent) + H;
    const col = EDGE_COL[e.state] || 'var(--line-2)';
    edges += `<path d="M${x1} ${y1} C${x1} ${y1 - gy / 2}, ${x2} ${y2 + gy / 2}, ${x2} ${y2 + 4}" stroke="${col}" stroke-width="2" fill="none" ${e.state === 'missing' ? 'stroke-dasharray="5 4"' : ''} marker-end="url(#hga-${e.state})"><title>${esc(`${e.child} → ${e.parent} · ${e.tag || 'no tag'} · ${EDGE_LABEL[e.state]}${e.carries ? '\ncarries ' + e.carries : ''}${e.note ? '\n' + e.note : ''}${e.pv_pending ? '\ngds / cdl from PNR (PV pending)' : ''}`)}</title></path>`;
    const t = `${e.tag || 'no tag'} · ${EDGE_LABEL[e.state]}${e.pv_pending ? ' · PV pending' : ''}`;
    const mx = x1 + (x2 - x1) * 0.12, my = y1 - gy * 0.3, tw = t.length * 6.2 + 14;   // near the child: siblings never collide
    labels += `<g><rect x="${mx - tw / 2}" y="${my - 10}" width="${tw}" height="20" rx="10" fill="var(--surface)" stroke="${col}"/><text x="${mx}" y="${my + 4}" font-size="11" text-anchor="middle" fill="${col}" font-weight="600">${esc(t)}</text></g>`;
  }
  let nodes = '';
  for (const n of g.nodes) {
    if (X[n.name] === undefined) continue;
    const x = px(n.name), y = py(n.name), on = n.name === sel;
    const stroke = on ? 'var(--brand)' : n.exit ? 'var(--ok)' : 'var(--line-2)';
    const rel = (n.releases || []).filter((r) => r.complete).length;
    nodes += `<g class="hn" data-blk="${esc(n.name)}" tabindex="0" role="button" aria-label="${esc(n.name)}${n.exit ? ', ' + esc(n.exit) + ' released' : ''}">
      <rect x="${x}" y="${y}" width="${W}" height="${H}" rx="12" fill="var(--surface)" stroke="${stroke}" stroke-width="${on ? 3 : 1.6}" ${n.hidden ? 'stroke-dasharray="5 4"' : ''}/>
      <text x="${x + 14}" y="${y + 24}" font-size="14.5" font-weight="700">${esc(n.name)}</text><text x="${x + W - 14}" y="${y + 24}" font-size="11.5" text-anchor="end" fill="var(--mute)">${esc(n.level || '')}</text>
      ${n.hidden ? `<text x="${x + 14}" y="${y + 50}" font-size="11.5" fill="var(--mute)">not one of your blocks</text>` : `
      <text x="${x + 14}" y="${y + 46}" font-size="12" fill="${n.exit ? 'var(--ok)' : 'var(--mute)'}" font-weight="600">${n.exit ? '✓ ' + esc(n.exit) : 'no exit released'}<tspan fill="var(--mute)" font-weight="400">  ${n.exits_done}/${n.exits_total} exits</tspan></text>
      <text x="${x + 14}" y="${y + 66}" font-size="11.5" fill="var(--mute)">${rel} release${rel === 1 ? '' : 's'}${n.newest_impl ? ' · newest ' + esc(n.newest_impl.split('/').slice(2).join('/').slice(0, 24)) : ''}</text>
      <text x="${x + 14}" y="${y + 86}" font-size="11.5" fill="var(--ink)">${n.lib_tag ? 'lib ' + esc(n.lib_tag) : n.children.length ? 'no library tag' : ''}<title>${esc(n.lib_tag_src || '')}</title></text>`}</g>`;
  }
  const mk = Object.entries(EDGE_COL).map(([k, c]) => `<marker id="hga-${k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="${c}"/></marker>`).join('');
  return `<div class="fmap hgraph"><svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-label="Block hierarchy and library tags"><defs>${mk}</defs>${edges}${nodes}${labels}</svg></div>`;
}

let DAG_SEQ = 0;
function runDag(l, sel = '') {
  // the CBflow run dashboard's canvas: stages top-down by dependency level, edges = stage deps
  const st = l.stages || []; if (!st.length) return '<p class="mute" style="padding:8px 0">No stages in this run.</p>';
  const by = Object.fromEntries(st.map((s) => [s.stage, s])); const names = new Set(Object.keys(by));
  const deps = (s) => (s.deps || []).filter((x) => names.has(x) && x !== s.stage);
  const lvl = {}; const L = (n, seen = new Set()) => { if (lvl[n] !== undefined) return lvl[n]; if (seen.has(n)) return 0; seen.add(n);
    const ds = deps(by[n]); return (lvl[n] = ds.length ? Math.max(...ds.map((x) => L(x, seen))) + 1 : 0); };
  st.forEach((s) => L(s.stage));
  const layers = []; st.forEach((s) => (layers[lvl[s.stage]] ||= []).push(s.stage));
  const pos = {};
  layers.forEach((ly, i) => {
    if (i) { const bc = (n) => { const ds = deps(by[n]); return ds.length ? ds.reduce((a, x) => a + (pos[x] ?? 0), 0) / ds.length : 1e9; }; ly.sort((a, b) => bc(a) - bc(b)); }
    ly.forEach((n, j) => { pos[n] = j; });
  });
  const W = 178, H = 58, gx = 26, gy = 44, pad = 18;
  const maxN = Math.max(...layers.filter(Boolean).map((x) => x.length));
  const width = pad * 2 + maxN * W + (maxN - 1) * gx, height = pad * 2 + layers.length * H + (layers.length - 1) * gy;
  const xy = {};
  layers.forEach((ly, i) => { const off = (width - 2 * pad - (ly.length * W + (ly.length - 1) * gx)) / 2; ly.forEach((n, j) => { xy[n] = [pad + off + j * (W + gx), pad + i * (H + gy)]; }); });
  const id = `dga${++DAG_SEQ}`;
  let edges = '', nodes = '';
  for (const s of st) for (const d of deps(s)) {
    const [ax, ay] = xy[d], [bx, by2] = xy[s.stage];
    const x1 = ax + W / 2, y1 = ay + H, x2 = bx + W / 2, y2 = by2;
    edges += Math.abs(x1 - x2) < 2 ? `<path d="M${x1} ${y1} L${x2} ${y2 - 3}" stroke="var(--line-2)" stroke-width="1.5" fill="none" marker-end="url(#${id})"/>`
      : `<path d="M${x1} ${y1} C${x1} ${y1 + gy / 2}, ${x2} ${y2 - gy / 2}, ${x2} ${y2 - 3}" stroke="var(--line-2)" stroke-width="1.5" fill="none" marker-end="url(#${id})"/>`;
  }
  for (const s of st) {
    const [x, y] = xy[s.stage]; const on = sel === `${l.run_dir}|${s.stage}`; const c = CSSVAR[s.state] || 'var(--line-2)';
    const sub = s.input ? 'input' : `${STATE_LABEL[s.state] || s.state}${s.wall ? ' · ' + dur(s.wall) : ''}${s.jobs > 1 ? ` · ${s.jobs_ok}/${s.jobs}` : ''}`;
    nodes += `<g class="dn" data-run="${esc(l.run_dir)}" data-stage="${esc(s.stage)}" tabindex="0" role="button" aria-label="${esc(s.stage)} ${esc(sub)}"><title>${esc(s.stage)} · ${esc(sub)}</title>
      <rect x="${x}" y="${y}" width="${W}" height="${H}" rx="9" fill="var(--surface)" stroke="${on ? '#f59e0b' : c}" stroke-width="${on ? 3 : 1.6}" ${s.input ? 'stroke-dasharray="4 3"' : ''}/>
      ${s.input ? '' : `<rect x="${x}" y="${y}" width="7" height="${H}" rx="3" fill="${c}"/>`}
      <text x="${x + 16}" y="${y + 24}" font-size="13" font-weight="650">${esc(s.stage.length > 22 ? s.stage.slice(0, 21) + '…' : s.stage)}</text>
      <text x="${x + 16}" y="${y + 43}" font-size="11.5" fill="var(--mute)">${STATE_ICON[s.state] && !s.input ? esc(STATE_ICON[s.state]) + ' ' : ''}${esc(sub)}</text></g>`;
  }
  return `<div class="fmap dag"><svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-label="Run graph ${esc(l.flow)}"><defs><marker id="${id}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="var(--line-2)"/></marker></defs>${edges}${nodes}</svg></div>`;
}

async function blocksGraph(p, d, q, body) {
  const g = await api(`/v3/api/p/${enc(p)}/graph?phase=${enc(d.phase)}`);
  if (!g.nodes.length) { body.innerHTML = empty('No hierarchy', 'project(design_hierarchy) declares no blocks.'); return; }
  const vis = g.nodes.filter((n) => !n.hidden);
  const sel = vis.some((n) => n.name === q.get('blk')) ? q.get('blk') : (vis.find((n) => !n.parent) || vis[0] || {}).name;
  const cnt = {}; g.edges.forEach((e) => { cnt[e.state] = (cnt[e.state] || 0) + 1; });
  body.innerHTML = `
    <div class="legend" style="margin-bottom:12px">${Object.keys(EDGE_COL).map((k) => `<span><i style="background:${EDGE_COL[k]}"></i>${EDGE_LABEL[k]}${cnt[k] ? ` · ${cnt[k]}` : ''}</span>`).join('')}<span class="mute">edge = the parent's library tag carrying the child's release · default tag <b class="mono">${esc(g.default_tag || '—')}</b></span></div>
    <section class="card pad0">${hierGraph(g, sel)}<p class="mute small" style="margin:0 18px 14px">Click a block to see its run graph below. Library tag = the one its latest PD run reads (hover for the run).</p></section>
    <div class="grid g2" style="margin-top:14px;align-items:start">
      <section class="card"><h3 style="margin-bottom:10px">Tag edges · ${esc(g.phase)}</h3>${g.edges.length ? `<div class="tbl-wrap"><table><thead><tr><th>Child → parent</th><th>Tag</th><th>Carries</th><th>State</th></tr></thead><tbody>
        ${g.edges.map((e) => `<tr><td><b>${esc(e.child)}</b> → ${esc(e.parent)}</td><td class="mono">${esc(e.tag || '—')}</td><td class="mono" style="font-size:11.5px">${esc(e.carries || '—')}</td><td><span class="chip sm ${{ ok: 'ok', old: 'warn', stale: 'bad', missing: 'bad' }[e.state]}">${EDGE_LABEL[e.state]}</span>${e.pv_pending ? ' <span class="chip sm warn">PV pending</span>' : ''}${e.note ? `<div class="mute small">${esc(e.note)}</div>` : ''}</td></tr>`).join('')}</tbody></table></div>` : '<p class="mute">No parent / child pairs.</p>'}</section>
      <section class="card"><h3 style="margin-bottom:10px">Project library tags</h3>${g.tags.length ? g.tags.map((t) => `<div class="tagcard"><div><b class="mono">${esc(t.tag)}</b>${t.default ? ' <span class="chip sm brand">project default</span>' : ''}${t.base ? ` <span class="mute small">on ${esc(t.base)}</span>` : ''}${t.used_by.length ? ` <span class="mute small">· read by ${esc(t.used_by.join(', '))}</span>` : ''}</div>
        <div class="chips" style="margin-top:6px">${Object.entries(t.blocks).map(([b, r]) => `<span class="chip sm" title="${esc(r)}">${esc(b)} · ${esc(r.split('/').slice(2).join('/'))}</span>`).join('') || '<span class="mute small">no blocks</span>'}</div></div>`).join('') : `<p class="mute">${g.scoped ? 'Shown to project-wide roles.' : 'No project tags (library-manager project-tag create).'}</p>`}</section>
    </div>
    <div class="sechead"><h2>Run graph · ${esc(sel || '')}</h2><span class="mute">the CBflow run dashboard's stage graph, latest run of each flow in ${esc(d.phase)}</span></div>
    <div id="rungraph"><div class="skel"></div></div>`;
  body.querySelectorAll('.hn').forEach((n) => { const go = () => setQuery({ blk: n.dataset.blk, flow: null }); n.addEventListener('click', go); n.addEventListener('keydown', (e) => e.key === 'Enter' && go()); });
  const host = $('#rungraph');
  if (!sel) { host.innerHTML = ''; return; }
  let bd;
  try { bd = await api(`/v3/api/p/${enc(p)}/block/${enc(sel)}?phase=${enc(d.phase)}`); } catch (e) { host.innerHTML = empty('No run graph', esc(e.message)); return; }
  if (!bd.lanes.length) { host.innerHTML = empty(`No runs of ${sel} in ${d.phase}`); return; }
  const fl = bd.lanes.some((l) => l.flow === q.get('flow')) ? q.get('flow') : bd.lanes[0].flow;
  const lane = bd.lanes.find((l) => l.flow === fl);
  host.innerHTML = `<section class="card"><div class="boardhead" style="padding:0 0 10px"><div class="seg" role="group" aria-label="Flow">${bd.lanes.map((l) => `<button data-fl="${esc(l.flow)}" aria-pressed="${l.flow === fl}">${esc(l.flow)}</button>`).join('')}</div>
      <span class="mute small"><span class="mono">${esc(lane.run_name || lane.run)}</span> · ${esc(lane.owner || '')} · ${ago(lane.last_end)} · <a href="#/p/${enc(p)}/block/${enc(sel)}?tab=graph&phase=${enc(d.phase)}&view=dag">open the block’s Graph tab</a></span></div>
    ${legend(['passed', 'advisory', 'failed', 'running', 'blocked', 'notrun'])}${runDag(lane)}</section>`;
  host.querySelectorAll('[data-fl]').forEach((x) => x.addEventListener('click', () => setQuery({ flow: x.dataset.fl })));
  host.querySelectorAll('.dn').forEach((x) => { const go = () => { location.hash = `#/p/${enc(p)}/block/${enc(sel)}?tab=graph&phase=${enc(d.phase)}&view=dag&run=${enc(x.dataset.run)}&stage=${enc(x.dataset.stage)}`; }; x.addEventListener('click', go); x.addEventListener('keydown', (e) => e.key === 'Enter' && go()); });
}

// ── Full Chip Explorer: the chip top's floorplan with its children ─────────
async function pageChip(p, q) {
  await shell(p, 'chip', [{ t: p, href: `#/p/${enc(p)}` }, { t: 'Full chip' }]);
  const qs = new URLSearchParams(); if (q.get('top')) qs.set('top', q.get('top')); if (q.get('phase')) qs.set('phase', q.get('phase'));
  const c = await api(`/v3/api/p/${enc(p)}/chip?${qs}`);
  if (!c.tops.length) { view.innerHTML = empty('No chip top', 'project(design_hierarchy) has no block without a parent.'); return; }
  const m = c.meta;
  const kcls = (k) => (k.failing ? 'bad' : k.active ? 'run' : k.exit ? 'ok' : 'idle');
  const tab = q.get('tab') === 'explorer' ? 'explorer' : 'overview';
  const tabHref = (t) => { const x = new URLSearchParams(q); if (t === 'overview') x.delete('tab'); else x.set('tab', t); x.delete('fp'); return `#/p/${enc(p)}/chip${x.toString() ? '?' + x : ''}`; };
  const head = `<div class="head"><div><h1>Full chip · ${esc(c.top)}</h1><p class="sub">${esc(m.description || '')} · ${c.children.length} blocks below the top · ${esc(c.phase)}</p></div>
      ${c.tops.length > 1 ? `<div class="seg" role="group" aria-label="Chip top">${c.tops.map((t) => `<button aria-pressed="${t === c.top}" data-top="${esc(t)}">${esc(t)}</button>`).join('')}</div>` : ''}</div>
    <nav class="tabs" aria-label="Full chip views" style="margin-top:0">${[['overview', 'Overview'], ['explorer', 'Explorer']].map(([k, l]) => `<a href="${tabHref(k)}" class="${tab === k ? 'on' : ''}">${l}</a>`).join('')}</nav>`;
  if (tab === 'explorer') {
    view.innerHTML = `${head}<div id="chipx"><div class="skel"></div></div>`;
    view.querySelectorAll('[data-top]').forEach((x) => x.addEventListener('click', () => setQuery({ top: x.dataset.top, n: null, cand: null })));
    await chipExplorer(p, c.top, q, $('#chipx'));
    return;
  }
  view.innerHTML = `${head}
    <div class="chips" style="margin-bottom:14px">${m.exit ? `<span class="chip ok">✓ ${esc(m.exit)}</span>` : '<span class="chip idle">no exit released</span>'}${m.next_exit ? `<span class="chip outline">next ${esc(m.next_exit)}</span>` : ''}${m.active ? `<span class="chip run">${m.active} running</span>` : ''}${m.failing ? `<span class="chip bad">${m.failing} failing</span>` : ''}
      <a class="btn sm" href="#/p/${enc(p)}/block/${enc(c.top)}">Open ${esc(c.top)}</a><a class="btn sm" href="#/p/${enc(p)}/blocks?view=graph&blk=${enc(c.top)}">Tag graph</a></div>
    <div class="tbl-wrap" style="margin-bottom:6px"><table><thead><tr><th>Block</th><th>Level</th><th>Parent</th><th>Exit</th><th>Next</th><th>Status</th><th class="r">Floorplans</th></tr></thead><tbody>
      ${c.children.map((k) => `<tr class="click" data-b="${esc(k.block)}"><td style="padding-left:${12 + 18 * (k.depth - 1)}px"><b>${esc(k.block)}</b></td><td>${esc(k.level)}</td><td>${esc(k.parent)}</td><td>${k.exit ? `<span class="chip sm ok">${esc(k.exit)}</span>` : '<span class="mute">—</span>'} <span class="mute small">${k.exits_done}/${k.exits_total}</span></td><td>${esc(k.next_exit || '—')}</td>
        <td><span class="chip sm ${kcls(k)}">${k.failing ? `${k.failing} failing` : k.active ? `${k.active} running` : k.exit ? 'released' : 'not released'}</span></td><td class="r num">${k.floorplans ? `<a href="#/p/${enc(p)}/block/${enc(k.block)}?tab=design">${k.floorplans}</a>` : '0'}</td></tr>`).join('')}</tbody></table></div>
    <div class="sechead"><h2>Top floorplan</h2><span class="mute">children drawn as macros, coloured by their status · click one to open it</span></div>
    <div id="chipfp"></div>`;
  view.querySelectorAll('[data-top]').forEach((x) => x.addEventListener('click', () => setQuery({ top: x.dataset.top, fp: null })));
  view.querySelectorAll('tr[data-b]').forEach((tr) => tr.addEventListener('click', () => { location.hash = `#/p/${enc(p)}/block/${enc(tr.dataset.b)}`; }));
  const kids = Object.fromEntries(c.children.filter((k) => k.depth === 1).map((k) => [k.block, k]));
  await designBrowser($('#chipfp'), p, c.top, q, { kids, published: c.published });
}

// ── Full chip · Explorer tab: the fullchip-explorer skill's plans (read-only) ──
const FCE_VERDICT = { ok: ['ok', 'meets timing'], untimed: ['idle', 'untimed'] };
function fceDrawing(x) {
  const c = x.candidates.find((k) => k.id === x.cand); if (!c || !x.die) return '';
  const [dx1, dy1, dx2, dy2] = x.die, DW = dx2 - dx1 || 1, DH = dy2 - dy1 || 1;
  const W = 760, s = W / DW, H = DH * s, pad = 30;
  const X = (v) => pad + (v - dx1) * s, Y = (v) => pad + H - (v - dy1) * s;
  const pl = c.placement || {}, pins = (x.pins && x.pins.blocks) || {}, topPins = (x.pins && x.pins.top && x.pins.top.groups) || [];
  // a pin region 'side:a-b' -> its mid point in chip coordinates (child-local offsets for a block, die offsets for the top)
  const reg = (r, box) => { const m = /^(top|bottom|left|right):([\d.]+)-([\d.]+)$/.exec(r || ''); if (!m) return null;
    const mid = (+m[2] + +m[3]) / 2, a = +m[2], b = +m[3];
    if (m[1] === 'bottom') return { x: box.x + mid, y: box.y, seg: [box.x + a, box.y, box.x + b, box.y] };
    if (m[1] === 'top') return { x: box.x + mid, y: box.y + box.h, seg: [box.x + a, box.y + box.h, box.x + b, box.y + box.h] };
    if (m[1] === 'left') return { x: box.x, y: box.y + mid, seg: [box.x, box.y + a, box.x, box.y + b] };
    return { x: box.x + box.w, y: box.y + mid, seg: [box.x + box.w, box.y + a, box.x + box.w, box.y + b] }; };
  const dieBox = { x: dx1, y: dy1, w: DW, h: DH };
  const end = (node, port) => {
    if (node.startsWith('IO:')) { const g = topPins.find((t) => t.port === node.slice(3)); return g ? reg(g.region, dieBox) : null; }
    const b = pl[node]; if (!b) return null;
    const g = ((pins[node] || {}).groups || []).find((t) => t.port === port); const r = g ? reg(g.region, b) : null;
    return r || { x: b.x + b.w / 2, y: b.y + b.h / 2 };
  };
  let wires = '', marks = '';
  for (const bus of x.buses) {
    const a = end(bus.src, bus.src_port), b = end(bus.dst, bus.dst_port); if (!a || !b) continue;
    const t = x.timing[bus.id] || {}; const v = t.verdict || '';
    const col = v === 'ok' ? 'var(--ok)' : v === 'untimed' || !v ? 'var(--idle)' : 'var(--bad)';
    const sw = Math.min(7, 1 + Math.log2(1 + (bus.bits || 1)));
    wires += `<path d="M${X(a.x)} ${Y(a.y)} L${X(a.x)} ${Y(b.y)} L${X(b.x)} ${Y(b.y)}" fill="none" stroke="${col}" stroke-width="${sw}" stroke-opacity=".75" stroke-linejoin="round"><title>${esc(`${bus.src}.${bus.src_port} → ${bus.dst}.${bus.dst_port} · ${bus.bits} bit${bus.bits === 1 ? '' : 's'}${t.length_um !== undefined ? ` · ${fmt(t.length_um, 1)} µm` : ''}${t.slack !== undefined ? ` · slack ${fmt(t.slack, 2)} ns` : ''} · ${v || 'not timed'}`)}</title></path>`;
  }
  const seg = (r, col) => r ? `<line x1="${X(r.seg[0])}" y1="${Y(r.seg[1])}" x2="${X(r.seg[2])}" y2="${Y(r.seg[3])}" stroke="${col}" stroke-width="5" stroke-linecap="round"/>` : '';
  for (const [inst, g] of Object.entries(pins)) { const b = pl[inst]; if (!b) continue; for (const gr of g.groups || []) marks += seg(reg(gr.region, b), 'var(--brand)'); }
  for (const gr of topPins) marks += seg(reg(gr.region, dieBox), 'var(--run)');
  const blocks = Object.entries(pl).map(([inst, b]) => {
    const fw = b.w * s, fh = b.h * s;
    return `<g><rect x="${X(b.x)}" y="${Y(b.y + b.h)}" width="${fw}" height="${fh}" rx="3" fill="color-mix(in srgb,var(--brand) 10%,var(--surface))" stroke="var(--brand)" stroke-width="1.5"/>
      <text x="${X(b.x) + 6}" y="${Y(b.y + b.h) + 16}" font-size="12.5" font-weight="650">${esc(inst)}</text>
      <text x="${X(b.x) + 6}" y="${Y(b.y + b.h) + 31}" font-size="11" fill="var(--mute)">${fmt(b.w, 0)} × ${fmt(b.h, 0)} µm · ${esc(b.orient || 'R0')}</text></g>`;
  }).join('');
  const core = x.core ? `<rect x="${X(x.core[0])}" y="${Y(x.core[3])}" width="${(x.core[2] - x.core[0]) * s}" height="${(x.core[3] - x.core[1]) * s}" fill="none" stroke="var(--line-2)" stroke-dasharray="4 3"/>` : '';
  return `<div class="fmap"><svg width="${W + 2 * pad}" height="${H + 2 * pad}" viewBox="0 0 ${W + 2 * pad} ${H + 2 * pad}" role="img" aria-label="Candidate ${esc(x.cand)} placement">
    <rect x="${X(dx1)}" y="${Y(dy2)}" width="${DW * s}" height="${DH * s}" fill="var(--surface-2)" stroke="var(--ink)" stroke-width="1.5"/>${core}${blocks}${wires}${marks}
    <text x="${pad}" y="${pad - 10}" font-size="11.5" fill="var(--mute)">die ${fmt(DW, 0)} × ${fmt(DH, 0)} µm · wires: width ∝ bits, colour = timing verdict · green ticks = planned block pins, blue = top IO</text></svg></div>`;
}

async function chipExplorer(p, top, q, host) {
  const qs = new URLSearchParams({ top }); if (q.get('n')) qs.set('n', q.get('n')); if (q.get('cand')) qs.set('cand', q.get('cand'));
  const x = await api(`/v3/api/p/${enc(p)}/chip/explorer?${qs}`, { force: true });
  if (!x.runs.length) {
    host.innerHTML = empty('No full-chip plan yet', `The fullchip-explorer skill writes its plans to <span class="mono">${esc(x.dir || '<workarea>/<top>/fce/<n>/')}</span>. Ask it in Claude Code, e.g. “partition ${esc(top)} and assign the block pins”.`);
    return;
  }
  const c = x.candidates.find((k) => k.id === x.cand) || {};
  const warn = (k) => (k.rules || []).filter((r) => r.level === 'WARN').length, fail = (k) => (k.rules || []).filter((r) => r.level === 'FAIL').length;
  const tim = x.timing || {};
  const timed = x.buses.filter((b) => tim[b.id]);
  const bad = timed.filter((b) => !['ok', 'untimed'].includes(tim[b.id].verdict));
  const repin = Object.entries((x.pins && x.pins.blocks) || {});
  host.innerHTML = `
    <div class="exprow"><span class="lab">Exploration</span><select class="sel" id="fcen" aria-label="Exploration">${x.runs.map((r) => `<option value="${esc(r.n)}" ${r.n === x.n ? 'selected' : ''}>fce/${esc(r.n)} · ${r.candidates} candidates · ${esc(when(new Date(r.at * 1000).toISOString()))}</option>`).join('')}</select>
      <span class="lab" style="margin-left:12px">Candidate</span><div class="seg" role="group" aria-label="Candidate">${x.candidates.map((k) => `<button data-cand="${esc(k.id)}" aria-pressed="${k.id === x.cand}">${esc(k.id)}${k.id === x.recommended ? ' ★' : ''}</button>`).join('')}</div></div>
    <div class="chips" style="margin:4px 0 14px">${x.cand === x.recommended ? '<span class="chip ok">★ recommended</span>' : ''}<span class="chip">weighted wirelength <b>&nbsp;${fmt(c.wwl, 0)}</b></span>
      <span class="chip ${c.fails ? 'bad' : 'ok'}">${c.fails ? `${c.fails} timing failures` : 'no timing failures'}</span>${c.worst_slack !== undefined && c.worst_slack !== null ? `<span class="chip">worst slack <b>&nbsp;${fmt(c.worst_slack, 2)} ns</b></span>` : ''}
      <span class="chip ${c.overflow ? 'warn' : ''}">channel overflow ${fmt(c.overflow, 0)}</span><span class="chip ${x.feedthroughs.length ? 'warn' : ''}">${x.feedthroughs.length} feedthrough${x.feedthroughs.length === 1 ? '' : 's'}</span>
      ${x.period_ns ? `<span class="chip outline">clock ${fmt(x.period_ns, 1)} ns · wire ${esc(x.wire_layer || '—')}</span>` : ''}</div>
    <div class="dbw"><section class="card pad0">${fceDrawing(x)}</section>
      <section class="card dbside"><h3>Candidates</h3><div class="tbl-wrap" style="box-shadow:none"><table class="dbtbl"><thead><tr><th></th><th class="r">WWL</th><th class="r">fails</th><th class="r">rules</th></tr></thead><tbody>
        ${x.candidates.map((k) => `<tr class="click" data-cand="${esc(k.id)}" ${k.id === x.cand ? 'style="background:var(--brand-soft)"' : ''}><td><b>${esc(k.id)}</b>${k.id === x.recommended ? ' ★' : ''} <span class="mute small">${esc(k.family)}${k.variant ? ' · ' + esc(k.variant) : ''}</span></td><td class="r num">${fmt(k.wwl, 0)}</td><td class="r num">${fmt(k.fails, 0)}</td><td class="r num">${fail(k) ? `<span style="color:var(--bad)">${fail(k)} fail</span>` : ''}${warn(k) ? ` ${warn(k)} warn` : ''}</td></tr>`).join('')}</tbody></table></div>
        <p class="mute small" style="margin:8px 0 0">Ranked: ${esc(x.rank || '')}</p>
        ${(c.rules || []).length ? `<h3 style="margin-top:14px">Rule notes · ${esc(x.cand)}</h3><ul class="small" style="margin:0;padding-left:18px">${c.rules.map((r) => `<li><span class="chip sm ${r.level === 'FAIL' ? 'bad' : 'warn'}">${esc(r.level)}</span> ${esc(r.rule || r.msg || '')}</li>`).join('')}</ul>` : ''}</section></div>
    <div class="sechead"><h2>Buses and timing · ${esc(x.cand)}</h2><span class="mute">${x.buses.length} buses · ${timed.length} timed${bad.length ? ` · <b style="color:var(--bad)">${bad.length} need a fix</b>` : ''}</span></div>
    <div class="tbl-wrap"><table><thead><tr><th>From → to</th><th class="r">Bits</th><th class="r">Weight</th><th class="r">Length µm</th><th class="r">Delay ns</th><th class="r">Slack ns</th><th class="r">Max length µm</th><th>Verdict</th></tr></thead><tbody>
      ${x.buses.map((b) => { const t = tim[b.id] || {}; const v = t.verdict || ''; return `<tr><td><b>${esc(b.src)}</b><span class="mute">.${esc(b.src_port)}</span> → <b>${esc(b.dst)}</b><span class="mute">.${esc(b.dst_port)}</span></td><td class="r num">${b.bits}</td><td class="r num">${fmt(b.weight, 1)}</td><td class="r num">${fmt(t.length_um, 1)}</td><td class="r num">${fmt(t.delay, 2)}</td><td class="r num">${fmt(t.slack, 2)}</td><td class="r num">${fmt(t.l_max_um, 0)}</td>
        <td>${v ? `<span class="chip sm ${(FCE_VERDICT[v] || ['bad'])[0]}" title="${esc(t.why || t.fix || '')}">${esc((FCE_VERDICT[v] || [0, v])[1])}</span>` : '<span class="mute">—</span>'}${t.fix ? `<div class="mute small">${esc(t.fix)}</div>` : ''}</td></tr>`; }).join('')}</tbody></table></div>
    <div class="grid g2" style="margin-top:14px;align-items:start">
      <section class="card"><h3 style="margin-bottom:8px">Pins · ${esc(x.cand)}</h3>${repin.length ? repin.map(([inst, g]) => `<div class="tagcard"><b>${esc(inst)}</b> <span class="mute small">${esc(g.master || '')}</span> ${g.needs_repin ? '<span class="chip sm warn">re-pin needed</span>' : '<span class="chip sm ok">pins already fit</span>'}
          ${(g.repin || []).length ? `<ul class="small" style="margin:6px 0 0;padding-left:18px">${g.repin.map((r) => `<li>${esc(r)}</li>`).join('')}</ul>` : ''}
          <details style="margin-top:6px"><summary class="mute small">fp(oss,pins,constraints)</summary><pre class="code">${esc(g.value || '')}</pre></details></div>`).join('') : '<p class="mute">No pin plan for this candidate yet.</p>'}
        ${x.pins && x.pins.top ? `<div class="tagcard"><b>Top IO</b> <span class="mute small">${(x.pins.top.groups || []).length} groups${(x.pins.top.unconstrained || []).length ? ` · ${x.pins.top.unconstrained.length} unconstrained` : ''}</span><details style="margin-top:6px"><summary class="mute small">fp(oss,pins,constraints)</summary><pre class="code">${esc(x.pins.top.value || '')}</pre></details></div>` : ''}</section>
      <section class="card"><h3 style="margin-bottom:8px">Feedthroughs · ${esc(x.cand)}</h3>${x.feedthroughs.length ? `<ul class="small" style="margin:0;padding-left:18px">${x.feedthroughs.map((f) => `<li>${esc(typeof f === 'string' ? f : [f.through || f.block, f.bus || f.net, f.reason || f.why].filter(Boolean).join(' · ') || JSON.stringify(f))}</li>`).join('')}</ul><p class="mute small">Proposals only: a feedthrough changes a block's ports and needs the owner's approval.</p>` : '<p class="mute" style="margin:0">None needed — every connection routes in a channel or between neighbours.</p>'}</section></div>
    <p class="mute small" style="margin-top:14px">Read-only view of <span class="mono">${esc(x.dir)}</span>. To probe the candidates in one top FP run or apply one, ask the fullchip-explorer agent; both steps ask for approval first, and SmartGrid runs nothing.</p>`;
  $('#fcen', host).addEventListener('change', (e) => setQuery({ n: e.target.value, cand: null }));
  host.querySelectorAll('[data-cand]').forEach((b) => b.addEventListener('click', () => setQuery({ cand: b.dataset.cand })));
}

// ── pin board ─────────────────────────────────────────────────────────────
async function pagePins(p) {
  await shell(p, 'pin', [{ t: p, href: `#/p/${enc(p)}` }, { t: 'Pin board' }]);
  const pins = store.get(`sg3.pins.${p}`, []);
  const d = await api(`/v3/api/p/${enc(p)}/blocks`);
  const list = d.blocks.filter((b) => pins.includes(b.name));
  view.innerHTML = `<div class="head"><div><h1>Pin board</h1><p class="sub">Blocks you pinned (kept in this browser only)</p></div></div>
    ${list.length ? `<div class="grid g4">${list.map((b) => blockCard(p, b, d.phase, true)).join('')}</div>` : empty('Nothing pinned yet', `Pin blocks from <a href="#/p/${enc(p)}/blocks">Blocks</a> or a block page.`)}`;
  bindPins(p);
}

// ── block page ────────────────────────────────────────────────────────────
const TABS = [['stages', 'Stages'], ['graph', 'Graph'], ['runs', 'Runs'], ['releases', 'Releases'], ['checklist', 'Checklist'], ['timing', 'Timing'], ['design', 'Design Browser'], ['ask', 'SmartGenie']];
async function pageBlock(p, b, q, seq) {
  const tab = q.get('tab') || 'stages';
  const phase = q.get('phase') || '', exp = q.get('exp') || '';
  await shell(p, 'blocks', [{ t: p, href: `#/p/${enc(p)}` }, { t: 'Blocks', href: `#/p/${enc(p)}/blocks` }, { t: b }]);
  const qs = new URLSearchParams(); if (phase) qs.set('phase', phase); if (exp) qs.set('exp', exp);
  const d = await api(`/v3/api/p/${enc(p)}/block/${enc(b)}?${qs}`);
  if (seq !== routeSeq) return;
  BLOCK_PERMS = d.perms || {};
  const pinned = store.get(`sg3.pins.${p}`, []).includes(b);
  const tabHref = (t) => { const x = new URLSearchParams(q); x.set('tab', t); x.delete('run'); x.delete('stage'); x.delete('pstage'); return `#/p/${enc(p)}/block/${enc(b)}?${x}`; };
  const tabs = TABS.filter(([k]) => BLOCK_PERMS.physical !== false || !['timing', 'design'].includes(k));
  view.innerHTML = `
    <div class="bhead"><a class="iconbtn" href="#/p/${enc(p)}/blocks" aria-label="Back to blocks">←</a>
      <div style="flex:1;min-width:0"><h1>${esc(p)} <span class="mute" style="font-weight:400">/</span> ${esc(b)}</h1>
      <p class="sub">${esc(d.meta.description || '')} ${d.meta.level ? `<span class="chip sm">${esc(d.meta.level)}</span>` : ''} ${d.meta.parent ? `<span class="mute">parent ${esc(d.meta.parent)}</span>` : ''}</p></div>
      ${BLOCK_PERMS.request || BLOCK_PERMS.signoff ? '<button class="btn primary" id="reqbtn">Request…</button>' : ''}
      <button class="iconbtn pinbtn ${pinned ? 'on' : ''}" data-pin="${esc(b)}" aria-pressed="${pinned}">${svgI('pin')} ${pinned ? 'Pinned' : 'Pin'}</button></div>
    <nav class="tabs" aria-label="Block sections">${tabs.map(([k, l]) => `<a href="${tabHref(k)}" class="${tab === k ? 'on' : ''}">${l}</a>`).join('')}</nav>
    <div class="exprow"><span class="lab">Phase</span><div class="seg" role="group" aria-label="Phase">${d.phases.map((x) => `<button aria-pressed="${x === d.phase}" data-ph="${esc(x)}" ${d.phases_with_runs.includes(x) ? '' : 'title="no runs in this phase"'}>${esc(x)}${d.phases_with_runs.includes(x) ? '' : ' ·'}</button>`).join('')}</div></div>
    <div class="exprow"><span class="lab">Run</span>
      <button class="xchip" aria-pressed="${!d.exp}" data-exp="">latest of each flow</button>
      ${d.experiments.slice(0, 14).map((e) => `<button class="xchip" aria-pressed="${d.exp === e.name}" data-exp="${esc(e.name)}" title="${esc(e.flows.join(', '))} · ${esc(when(e.last))}">${esc(e.name)}</button>`).join('')}
      ${d.experiments.length > 14 ? `<span class="mute" style="font-size:12px">+${d.experiments.length - 14} more in the Runs tab</span>` : ''}</div>
    <div id="tabbody"></div>`;
  view.querySelectorAll('[data-ph]').forEach((x) => x.addEventListener('click', () => setQuery({ phase: x.dataset.ph, exp: null, run: null, stage: null })));
  view.querySelectorAll('[data-exp]').forEach((x) => x.addEventListener('click', () => setQuery({ exp: x.dataset.exp || null, run: null, stage: null })));
  bindPins(p);
  if ($('#reqbtn')) $('#reqbtn').addEventListener('click', () => openRequest(p, b));
  const body = $('#tabbody');
  const T = { stages: tabStages, graph: tabGraph, runs: tabRuns, releases: tabReleases, checklist: tabChecklist, timing: tabTiming, design: tabDesign, ask: tabAsk }[tabs.some(([k]) => k === tab) ? tab : 'stages'] || tabStages;
  await T(p, b, d, q, body);
}

function kpiStrip(d) {
  const k = d.kpis, s = d.kpi_src;
  const v = (x, digits = 3) => (x === undefined ? '—' : fmt(x, digits));
  const cls = (x) => x === undefined ? '' : x < 0 ? 'bad' : 'ok';
  const items = [
    ['Setup WNS', v(k.setup_wns), cls(k.setup_wns), s.setup_wns, 'ns', k.setup_wns === undefined ? '' : `TNS ${v(k.setup_tns, 1)} · NVP ${v(k.setup_nvp, 0)}`],
    ['Hold WNS', v(k.hold_wns), cls(k.hold_wns), s.hold_wns, 'ns', k.hold_wns === undefined ? '' : `TNS ${v(k.hold_tns, 3)} · NVP ${v(k.hold_nvp, 0)}`],
    ['Area', k.area === undefined ? '—' : Math.round(k.area).toLocaleString(), '', s.area, k.area === undefined ? '' : 'µm²'],
    ['Utilization', k.util === undefined ? '—' : `${v(k.util, 1)}`, '', s.util, k.util === undefined ? '' : '%'],
    ['DRC', k.drc === undefined ? '—' : v(k.drc, 0), k.drc === undefined ? '' : k.drc > 0 ? 'bad' : 'ok', s.drc, ''],
    ['Checks passing', k.checks_pct === undefined ? '—' : `${Math.round(k.checks_pct)}%`, k.checks_pct === undefined ? '' : k.checks_pct >= 90 ? 'ok' : k.checks_pct < 60 ? 'bad' : '', s.checks_pct, ''],
  ];
  return `<section class="card kpis" aria-label="Key metrics">${items.map(([l, val, c, src, u, extra]) => `<div class="kpi"><small>${l}</small><div class="v ${c}">${val}${u && val !== '—' ? `<span class="u">${u}</span>` : ''}</div>${extra ? `<div class="x">${esc(extra)}</div>` : ''}<div class="src" title="${esc(src || 'no stage has recorded it yet')}">${esc(src || 'no stage has recorded it yet')}</div></div>`).join('')}</section>`;
}

async function tabStages(p, b, d, q, body) { return flowTab(p, b, d, q, body, false); }
async function tabGraph(p, b, d, q, body) { return flowTab(p, b, d, q, body, true); }
// Stages = KPIs, stage summary and dashboards; Graph = the flow board, the CBflow run graph first
async function flowTab(p, b, d, q, body, graph) {
  // the discipline switcher (process boards Architecture / Design / Verification / Integration, and the
  // DFT / PD / AD / AL flow boards); a domain user sees only their disciplines
  let pr = null;
  try { pr = await api(`/v3/api/p/${enc(p)}/block/${enc(b)}/process?board=${enc(q.get('disc') || '')}&phase=${enc(d.phase)}`, { force: true }); }
  catch (e) { pr = null; }
  const head = pr ? discSwitcher(pr) : '';
  if (pr && pr.board.kind === 'process') { renderProcBoard(p, b, d, q, body, pr, head); return; }
  if (pr && pr.board.flows) d = flowsOnly(d, new Set(pr.board.flows));
  const vkey = graph ? 'sg3.graphview' : 'sg3.boardview';
  const mode = q.get('view') || store.get(vkey, 'dag');
  const S = d.summary; const tot = Object.values(S).reduce((a, x) => a + x, 0);
  const passed = (S.passed || 0) + (S.advisory || 0);
  const sumChips = `<span class="chip">${passed} / ${tot} stages passed</span>${S.advisory ? `<span class="chip warn">${S.advisory} with advisories</span>` : ''}${S.failed ? `<span class="chip bad">${S.failed} failed</span>` : ''}${S.running ? `<span class="chip run">${S.running} running</span>` : ''}${S.blocked ? `<span class="chip outline">${S.blocked} blocked</span>` : ''}${d.next ? `<span class="chip brand">Next · ${esc(d.next)} →</span>` : ''}`;
  if (!graph) {
    const gq = new URLSearchParams(q); gq.set('tab', 'graph'); gq.delete('run'); gq.delete('stage');
    body.innerHTML = `${head}${pr && pr.board.id !== 'ALL' ? '' : kpiStrip(d)}
      <div class="boardsum" style="margin-top:14px">${sumChips}<a class="btn sm" href="#/p/${enc(p)}/block/${enc(b)}?${gq}">Open the run graph →</a></div>
      <div class="sechead"><h2>Dashboards</h2><span class="mute">${esc(d.phase)} · latest runs</span></div>
      <div id="dash" class="dash"><div class="skel"></div></div>`;
    if (pr) bindDisc(p, b, pr, body);
    if (q.get('run') && q.get('stage')) openStage(p, b, q.get('run'), q.get('stage'));
    const dash = await api(`/v3/api/p/${enc(p)}/block/${enc(b)}/dash?phase=${enc(d.phase)}`);
    $('#dash').innerHTML = blockDash(d, dash);
    return;
  }
  body.innerHTML = `${head}
    <section class="card pad0" style="margin-top:16px">
      <div class="boardhead"><div><h2>${pr && pr.board.id !== 'ALL' ? `${esc(pr.board.label)} ${pr.board.mine ? '<span class="chip sm mine">● your discipline</span>' : ''}` : 'Run graph'}</h2><span class="mute" style="font-size:12.5px">${d.lanes.length} flows · ${d.exp ? `run <span class="mono">${esc(d.exp)}</span>` : 'latest run of each flow'} · ${esc(d.phase)}</span></div>
        <div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap">${legend(['passed', 'advisory', 'failed', 'running', 'blocked', 'notrun'])}
        <div class="seg" role="group" aria-label="Board view">${[['dag', 'Run graph'], ['chart', 'Chart'], ['boxes', 'Boxes'], ['map', 'Flow map']].map(([k, l]) => `<button data-view="${k}" aria-pressed="${mode === k}">${l}</button>`).join('')}</div></div></div>
      <div class="boardsum">${sumChips}</div>
      <div id="board">${d.lanes.length ? board(d, mode, q) : `<div style="padding:18px">${empty('No runs for this block in ' + d.phase, 'Runs appear here once a RACE DB exists for them (cbflow workspace create + cbflow run all).')}</div>`}</div>
    </section>`;
  body.querySelectorAll('[data-view]').forEach((x) => x.addEventListener('click', () => { store.set(vkey, x.dataset.view); setQuery({ view: x.dataset.view }); }));
  bindBoard(p, b, d, body);
  if (pr) bindDisc(p, b, pr, body);
  if (q.get('run') && q.get('stage')) openStage(p, b, q.get('run'), q.get('stage'));
}

// ── disciplines: switcher, process boards, stage approvals ────────────────
const PSTATUS = { approved: 'approved', reapprove: 're-approval needed', running: 'running', stopped: 'stopped', done: 'done', skipped: 'skipped', not_run: 'not run' };
const discLabel = (id) => (ME && ME.discipline_labels && ME.discipline_labels[id]) || id;
function flowsOnly(d, flows) {
  const lanes = d.lanes.filter((l) => flows.has(l.flow));
  const summary = {}; let next = '';
  lanes.forEach((l) => l.stages.forEach((s) => { if (s.input) return; summary[s.state] = (summary[s.state] || 0) + 1; if (!next && ['notrun', 'blocked', 'failed'].includes(s.state)) next = `${l.flow} · ${s.stage}`; }));
  return Object.assign({}, d, { lanes, summary, next });
}
function discSwitcher(pr) {
  const items = (pr.all_flows ? [{ id: 'ALL', label: 'All flows', mine: false }] : []).concat(pr.boards);
  if (items.length < 2 && !items.some((x) => x.mine)) return '';
  return `<div class="exprow discrow"><span class="lab">Discipline</span><div class="seg" role="group" aria-label="Discipline">${items.map((x) => `<button data-disc="${esc(x.id)}" aria-pressed="${pr.board_id === x.id}" title="${esc(x.mine ? `${x.label} · your discipline` : x.label)}">${esc(x.label)}${x.mine ? '<span class="yd" aria-label="your discipline"></span>' : ''}</button>`).join('')}</div>
    ${pr.board.mine ? '<span class="chip sm mine">● your discipline</span>' : ''}</div>`;
}
function discPill(p, pr) {
  const items = (pr.all_flows ? [{ id: 'ALL', label: 'All flows', mine: false }] : []).concat(pr.boards);
  return `<div class="discpill" role="region" aria-label="Current discipline"><b>${esc(p)}</b><span class="sep">·</span><span>${esc(pr.board.label)}</span>${pr.board.mine ? '<span class="sep">·</span><span class="yours">your discipline</span>' : ''}${items.length > 1 ? '<button id="discchg" aria-haspopup="menu" aria-expanded="false">Change discipline</button>' : ''}</div>
    <div class="discmenu" id="discmenu" role="menu" hidden>${items.map((x) => `<button role="menuitem" data-disc="${esc(x.id)}" aria-current="${pr.board_id === x.id}"><span>${esc(x.label)}</span>${x.mine ? '<span class="chip sm mine">your discipline</span>' : ''}</button>`).join('')}</div>`;
}
function bindDisc(p, b, pr, body) {
  if (!body.querySelector('.discpill')) body.insertAdjacentHTML('beforeend', discPill(p, pr));
  body.querySelectorAll('[data-disc]').forEach((x) => x.addEventListener('click', () => setQuery({ disc: x.dataset.disc, run: null, stage: null, pstage: null, view: null })));
  const chg = $('#discchg', body), menu = $('#discmenu', body);
  if (chg) chg.addEventListener('click', (e) => { e.stopPropagation(); menu.hidden = !menu.hidden; chg.setAttribute('aria-expanded', String(!menu.hidden)); if (!menu.hidden) { const f = menu.querySelector('button'); if (f) f.focus(); } });
  if (window.__discDoc) { document.removeEventListener('click', window.__discDoc); document.removeEventListener('keydown', window.__discDoc); }
  window.__discDoc = (e) => {
    if (!menu || menu.hidden) return;
    if ((e.type === 'click' && !menu.contains(e.target)) || (e.type === 'keydown' && e.key === 'Escape')) { menu.hidden = true; if (chg) { chg.setAttribute('aria-expanded', 'false'); if (e.type === 'keydown') chg.focus(); } }
  };
  document.addEventListener('click', window.__discDoc); document.addEventListener('keydown', window.__discDoc);
}
function evTip(s) {
  const e = s.evidence;
  if (!e) return `${s.label}: no CBflow evidence${s.sources.length ? ` (looked for ${s.sources.join('; ')})` : ' (no CBflow node maps to this stage)'}`;
  return `${s.label}: ${e.label} · ${ago(e.at)}${s.approval ? ` · approved by ${s.approval.by}` : ''}`;
}
function renderProcBoard(p, b, d, q, body, pr, head) {
  const bd = pr.board, sel = q.get('pstage') || '';
  const waiting = bd.stages.filter((s) => s.status === 'done').length;
  const nst = bd.stages.length;
  const cards = bd.stages.map((s, i) => `<div class="pcell"><button class="pcard p-${s.status} ${sel === s.id ? 'sel' : ''} ${s.pending || s.source === 'slide' ? 'tagged' : ''}" data-pst="${esc(s.id)}" title="${esc(evTip(s))}" aria-label="${esc(`${s.label}, ${PSTATUS[s.status]}`)}">
      ${s.pending ? '<span class="src pend" title="an approval request is pending">approval pending</span>' : s.source === 'slide' ? '<span class="src" title="stage name from the process slide only — to confirm">slide</span>' : ''}
      <b>${esc(s.label)}</b><span class="pchip p-${s.status}">${esc(PSTATUS[s.status])}</span>
      <span class="ev">${s.evidence ? esc(s.evidence.label) : s.mapped ? 'no CBflow evidence' : 'no CBflow node'}</span></button>
      ${i < nst - 1 ? `<span class="parr" aria-hidden="true">→</span>` : '<span class="parr" aria-hidden="true"></span>'}</div>`).join('');
  body.innerHTML = `${head}
    <section class="card pad0">
      <div class="boardhead"><div><h2>${esc(bd.label)} ${bd.mine ? '<span class="chip sm mine">● your discipline</span>' : ''}</h2>
        <span class="mute" style="font-size:12.5px">${esc(bd.summary)} · ${nst} stages · ${esc(pr.phase)} · status = CBflow run evidence + the domain lead's approval</span></div>
        <div class="legend">${['approved', 'done', 'reapprove', 'running', 'stopped', 'not_run'].map((k) => `<span><span class="pchip p-${k}">${PSTATUS[k]}</span></span>`).join('')}</div></div>
      <div class="boardsum"><span class="chip ${bd.approved === nst ? 'ok' : ''}">${bd.approved} / ${nst} stages approved in ${esc(bd.label)}</span>
        ${waiting ? `<span class="chip">${waiting} done · awaiting approval</span>` : ''}${bd.counts.reapprove ? `<span class="chip warn">${bd.counts.reapprove} need re-approval</span>` : ''}
        ${bd.stopped ? `<span class="chip bad">${bd.stopped} stopped</span>` : ''}${bd.counts.running ? `<span class="chip run">${bd.counts.running} running</span>` : ''}
        ${bd.counts.not_run ? `<span class="chip outline">${bd.counts.not_run} not run</span>` : ''}${bd.next ? `<span class="chip brand">Next · ${esc(bd.next)} →</span>` : ''}</div>
      <div class="procgrid">${cards}</div>
      ${bd.source === 'slide' ? `<p class="procnote mute">${esc(bd.note || 'Stage list from the process slide only — to confirm.')}</p>` : ''}
      ${bd.unmapped.length ? `<p class="procnote mute">No CBflow node maps to ${esc(bd.unmapped.join(', '))} yet: shown as not run until CBflow produces evidence.</p>` : ''}
    </section>`;
  body.querySelectorAll('[data-pst]').forEach((x) => x.addEventListener('click', () => setQuery({ pstage: x.dataset.pst })));
  bindDisc(p, b, pr, body);
  if (sel) openProcStage(p, b, bd.id, sel, pr.phase);
}
async function openProcStage(p, b, board, stage, phase) {
  const dr = $('#drawer');
  dr.innerHTML = '<div class="body"><div class="skel"></div></div>';
  dr.classList.add('on'); dr.setAttribute('aria-hidden', 'false'); $('#scrim').classList.add('on');
  let s;
  try { s = await api(`/v3/api/p/${enc(p)}/block/${enc(b)}/process/${enc(board)}/${enc(stage)}?phase=${enc(phase)}`, { force: true }); }
  catch (e) { dr.innerHTML = `<div class="body"><div class="err">${esc(e.message)}</div></div>`; return; }
  const e = s.evidence;
  const close = () => { dr.classList.remove('on'); dr.setAttribute('aria-hidden', 'true'); $('#scrim').classList.remove('on'); const { q } = parseHash(); if (q.get('pstage')) setQuery({ pstage: null }); };
  const ro = ME && ME.read_only;
  const evHtml = e ? `<div class="facts evfacts">
      <div class="fact"><small>Evidence</small><b>${esc(e.kind === 'node' ? 'CBflow run stage' : e.kind === 'release' ? 'CBflow release' : 'File')}</b></div>
      <div class="fact"><small>State</small><b>${esc(e.engine || e.verdict || e.status)}</b></div>
      <div class="fact"><small>When</small><b title="${esc(e.at)}">${esc(when(e.at))} · ${ago(e.at)}</b></div>
      ${e.kind === 'node' ? `<div class="fact"><small>Flow · node</small><b class="mono">${esc(e.flow)} · ${esc(e.node)}</b></div><div class="fact"><small>Run</small><b class="mono" style="font-size:11.5px">${esc(e.run)}</b></div><div class="fact"><small>Owner</small><b>${esc(e.owner || '—')}</b></div>` : ''}
      ${e.kind === 'release' ? `<div class="fact"><small>Flow · tag</small><b class="mono">${esc(e.flow)} / ${esc(e.tag)}</b></div>` : ''}
      ${e.kind === 'artifact' ? `<div class="fact" style="grid-column:1/-1"><small>File</small><b class="mono" style="font-size:11.5px">${esc(e.path)}</b></div>` : ''}
      ${e.block !== b ? `<div class="fact"><small>Read from</small><b>${esc(e.block)} <span class="mute small">(parent / subsystem)</span></b></div>` : ''}</div>
      ${e.error ? `<pre class="code">${esc(e.error)}</pre>` : ''}
      ${s.open_run ? `<div class="chips"><button class="btn" id="openrun">Open the CBflow stage (logs, reports)</button></div>` : ''}
      ${s.outside ? `<p class="mute small" style="margin:0">This evidence is a ${esc(e.flow)} run, outside your disciplines: its status is shown, its logs are not.</p>` : ''}`
    : `<div class="empty" style="text-align:left"><b>No CBflow evidence</b>${s.mapped ? 'Nothing CBflow produced for this block in ' + esc(s.phase) + ' matches this stage yet.' : 'No CBflow node maps to this stage yet, so it stays not run.'}</div>`;
  const hist = s.history || [];
  dr.innerHTML = `<header><div class="t"><div class="mute" style="font-size:12px">${esc(s.board_label)} · ${esc(b)} · ${esc(s.phase)}</div>
      <h2 style="margin-top:2px">${esc(s.label)}</h2>
      <div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap"><span class="pchip p-${s.status}">${esc(PSTATUS[s.status])}</span>${s.evidence_status !== s.status ? `<span class="chip sm">evidence ${esc(PSTATUS[s.evidence_status])}</span>` : ''}${s.source === 'slide' ? '<span class="chip sm warn">stage from the process slide — to confirm</span>' : ''}</div></div>
      <button class="iconbtn" id="dclose" aria-label="Close">✕</button></header>
    <div class="body">
      <div><h3 style="margin-bottom:8px">Evidence</h3>${evHtml}</div>
      <div><h3 style="margin-bottom:8px">Approval</h3>
        ${s.approval ? `<p style="margin:0 0 8px">Approved by <b>${esc(s.approval.by)}</b> (${esc(roleLabel(s.approval.role))}) ${ago(s.approval.at)} · <a href="#/p/${enc(p)}/approvals/${enc(s.approval.id)}">${esc(s.approval.id)}</a></p>` : ''}
        ${s.status === 'reapprove' ? '<div class="warnbox">CBflow produced newer evidence than the approval saw: re-approval needed.</div>' : ''}
        ${s.pending ? `<p style="margin:0 0 8px">Approval pending · <a href="#/p/${enc(p)}/approvals/${enc(s.pending)}">${esc(s.pending)}</a></p>` : ''}
        ${!ro && s.can_decide ? `<form id="pdec" class="form"><label>Reason <span class="mute small">(required to reject)</span><textarea name="reason" rows="2"></textarea></label><div class="chips"><button class="btn ok" data-d="approve" type="submit">Approve</button><button class="btn bad" data-d="reject" type="submit">Reject</button></div><div class="formerr" id="pderr"></div></form>` : ''}
        ${!ro && s.can_request ? `<form id="preq" class="form"><label>Note for the approver <span class="mute small">(optional)</span><input name="note"></label><div><button class="btn primary" type="submit">${s.status === 'reapprove' ? 'Request re-approval' : 'Request approval'}</button></div><div class="formerr" id="prerr"></div></form>` : ''}
        ${!s.approval && !s.pending && !s.can_request ? `<p class="mute small" style="margin:0">${s.status === 'done' ? 'Done: the Domain Lead of this discipline (or the Project / Chip Lead) approves it on request.' : 'Only a done stage (CBflow evidence passed) can be approved.'}</p>` : ''}
      </div>
      ${(s.status_history || []).length ? `<div><h3 style="margin-bottom:8px">Status history <span class="mute small">${s.since ? 'current since ' + esc(when(s.since)) + ' · ' + ago(s.since) : ''}</span></h3><div class="spark" aria-label="status history">${s.status_history.slice().reverse().map((h) => `<span class="pchip p-${esc(h.status)}" title="${esc(h.at)} · ${esc(h.evidence || '')} · ${esc(h.source || '')}">${esc(PSTATUS[h.status] || h.status)}</span>`).join('<span class="mute">›</span>')}</div><p class="mute small" style="margin:6px 0 0">Recorded in the project's process DB when the status changes (SmartGrid, the RACE engine, cbflow flow process status).</p></div>` : ''}
      ${hist.length ? `<div><h3 style="margin-bottom:8px">Approval history</h3><div class="list">${hist.map((h) => `<a href="#/p/${enc(p)}/approvals/${enc(h.id)}"><span><b>${esc(h.title)}</b><br><span class="mute small">${esc(h.requester_label)} · ${ago(h.created)}${h.decided_label ? ` · decided by ${esc(h.decided_label)}` : ''}</span></span>${statusChip(h.status)}</a>`).join('')}</div></div>` : ''}
      <div><h3 style="margin-bottom:8px">Where CBflow evidence is looked for</h3>${s.sources.length ? `<ol class="small" style="margin:0;padding-left:18px">${s.sources.map((x) => `<li class="mono" style="font-size:11.5px">${esc(x)}</li>`).join('')}</ol><p class="mute small" style="margin:6px 0 0">The first that finds something wins.</p>` : '<p class="mute small" style="margin:0">No CBflow node maps to this stage (core/config/process_disciplines.json).</p>'}</div>
    </div>`;
  $('#dclose').addEventListener('click', close); $('#dclose').focus();
  $('#scrim').onclick = close;
  const orun = $('#openrun'); if (orun) orun.addEventListener('click', () => openStage(p, b, e.run_dir, e.node));
  const rq = $('#preq');
  if (rq) rq.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    try { await post(`/v3/api/p/${enc(p)}/requests`, { kind: 'stage', block: b, discipline: '', payload: { board, stage, phase: s.phase, note: new FormData(rq).get('note') } }); cache.clear(); route(); }
    catch (err) { $('#prerr').textContent = err.message; }
  });
  const dc = $('#pdec');
  if (dc) dc.addEventListener('submit', async (ev) => {
    ev.preventDefault(); const which = ev.submitter ? ev.submitter.dataset.d : 'approve';
    try { await post(`/v3/api/requests/${enc(s.pending)}/decision`, { decision: which, reason: new FormData(dc).get('reason') }); cache.clear(); route(); }
    catch (err) { $('#pderr').textContent = err.message; }
  });
}

function board(d, mode, q) {
  const groups = [];
  for (const l of d.lanes) { let g = groups.find((x) => x.name === l.group); if (!g) groups.push(g = { name: l.group, lanes: [] }); g.lanes.push(l); }
  if (mode === 'map') return flowMap(d, groups);
  if (mode === 'dag') {
    const sel = q.get('stage') ? `${q.get('run')}|${q.get('stage')}` : '';
    return `<div class="dagwrap">${d.lanes.map((l) => `<div class="lane daglane"><div class="lh"><b><span class="dtag" style="background:${esc(d.colors[l.disc] || 'var(--idle)')}"></span>${esc(l.flow)}</b>
      <span class="mono">${esc(l.run_name || l.run)}</span><br><span class="mute" style="font-size:11.5px">${esc(l.owner || '')} · ${ago(l.last_end)}</span></div>${runDag(l, sel)}</div>`).join('')}</div>`;
  }
  const sel = q.get('stage') ? `${q.get('run')}|${q.get('stage')}` : '';
  return groups.map((g) => {
    const st = g.lanes.flatMap((l) => l.stages.filter((s) => !s.input));
    const ok = st.filter((s) => ['passed', 'advisory', 'skipped'].includes(s.state)).length;
    return `<div class="group"><div class="gh"><h3>${esc(g.name)}</h3><div class="bar"><i style="width:${st.length ? (100 * ok) / st.length : 0}%;background:var(--ok)"></i></div><span class="mute" style="font-size:12px">${ok} of ${st.length} ran</span></div>
      ${g.lanes.map((l) => lane(l, mode, sel, d.colors)).join('')}</div>`;
  }).join('');
}
function lane(l, mode, sel, colors) {
  const real = l.stages.filter((s) => !s.input), inputs = l.stages.filter((s) => s.input);
  const box = (s) => `<button class="sbox s-${s.state} ${sel === `${l.run_dir}|${s.stage}` ? 'sel' : ''}" data-run="${esc(l.run_dir)}" data-stage="${esc(s.stage)}" title="${esc(s.stage)} · ${esc(STATE_LABEL[s.state])}">
      <span class="ico" aria-hidden="true">${STATE_ICON[s.state]}</span><b>${esc(stageTitle(s))}</b>
      <small><span class="st">${esc(STATE_LABEL[s.state])}</span><span>${s.wall ? dur(s.wall) : ''}</span></small>
      <small class="mono" style="font-size:10px">${esc(s.stage)}${s.jobs > 1 ? ` · ${s.jobs_ok}/${s.jobs}` : ''}</small></button>`;
  let track;
  if (mode === 'boxes') track = `<div class="boxes">${real.map(box).join('')}</div>`;
  else {
    // levels from the stage dependencies (inputs collapse into one pill)
    const lvl = {}; const names = new Set(real.map((s) => s.stage));
    const L = (s, seen = new Set()) => { if (lvl[s.stage] !== undefined) return lvl[s.stage]; if (seen.has(s.stage)) return 0; seen.add(s.stage);
      const ds = s.deps.filter((x) => names.has(x)).map((x) => L(real.find((y) => y.stage === x), seen)); return (lvl[s.stage] = ds.length ? Math.max(...ds) + 1 : 0); };
    real.forEach((s) => L(s));
    const cols = []; real.forEach((s) => { (cols[lvl[s.stage]] ||= []).push(s); });
    track = `<div class="track">${inputs.length ? `<span class="inputs" title="${esc(inputs.map((s) => s.stage).join(', '))}">inputs · ${esc(inputs.map((s) => s.node_type || s.stage).join(' · '))}</span><span class="arrow"></span>` : ''}${cols.filter(Boolean).map((c) => `<div class="col">${c.map(box).join('')}</div>`).join('<span class="arrow"></span>')}</div>`;
  }
  return `<div class="lane"><div class="lh"><b><span class="dtag" style="background:${esc(colors[l.disc] || 'var(--idle)')}"></span>${esc(l.flow)}</b>
      <span class="mono">${esc(l.run_name || l.run)}</span><br><span class="mute" style="font-size:11.5px">${esc(l.owner || '')} · ${ago(l.last_end)}${l.alternatives > 1 ? ` · ${l.alternatives} runs` : ''}</span></div>${track}</div>`;
}
function flowMap(d, groups) {
  // one node per flow, columns = groups, arrows in the spec-to-GDS order
  const W = 190, H = 64, gx = 70, gy = 22, pad = 24;
  const cols = groups.map((g) => g.lanes);
  const maxRows = Math.max(...cols.map((c) => c.length));
  const width = pad * 2 + cols.length * W + (cols.length - 1) * gx, height = pad * 2 + 26 + maxRows * H + (maxRows - 1) * gy;
  const pos = {};
  let svg = '';
  cols.forEach((c, ci) => {
    const x = pad + ci * (W + gx);
    svg += `<text x="${x}" y="${pad + 8}" font-size="11" font-weight="700" fill="var(--mute)" style="letter-spacing:.08em">${esc(groups[ci].name.toUpperCase())}</text>`;
    c.forEach((l, ri) => {
      const y = pad + 26 + ri * (H + gy); pos[l.flow] = { x, y, ci };
      const st = l.stages.filter((s) => !s.input); const cnt = {}; st.forEach((s) => (cnt[s.state] = (cnt[s.state] || 0) + 1));
      const state = cnt.failed ? 'failed' : cnt.running ? 'running' : (cnt.blocked || cnt.notrun || cnt.stale) ? (cnt.passed ? 'advisory' : 'notrun') : 'passed';
      const ok = (cnt.passed || 0) + (cnt.advisory || 0) + (cnt.skipped || 0);
      let bx = x + 12; const bw = W - 24;
      const segs = STATE_ORDER.filter((s) => cnt[s]).map((s) => { const w = (bw * cnt[s]) / st.length; const r = `<rect x="${bx}" y="${y + 44}" width="${Math.max(0, w - 1)}" height="7" rx="2" fill="${CSSVAR[s]}"/>`; bx += w; return r; }).join('');
      svg += `<g class="fn" data-flow="${esc(l.flow)}" tabindex="0" role="button" aria-label="${esc(l.flow)} ${ok} of ${st.length} stages done"><rect x="${x}" y="${y}" width="${W}" height="${H}" rx="12" fill="var(--surface)" stroke="${CSSVAR[state === 'notrun' ? 'blocked' : state]}"/>
        <text x="${x + 12}" y="${y + 22}" font-size="13.5" font-weight="650">${esc(l.flow)}</text><text x="${x + W - 12}" y="${y + 22}" font-size="11.5" text-anchor="end" fill="var(--mute)">${ok}/${st.length}</text>
        <text x="${x + 12}" y="${y + 37}" font-size="10.5" fill="var(--mute)">${esc((l.run_name || l.run).slice(0, 26))}</text>${segs}</g>`;
    });
  });
  // arrows: consecutive flows inside a column, and last of a column -> first of the next
  const arrow = (a, b) => { const A = pos[a], B = pos[b]; if (!A || !B) return '';
    if (A.ci === B.ci) return `<path d="M${A.x + W / 2} ${A.y + H} L${B.x + W / 2} ${B.y - 4}" stroke="var(--line-2)" stroke-width="1.6" fill="none" marker-end="url(#ah)"/>`;
    return `<path d="M${A.x + W} ${A.y + H / 2} C${A.x + W + gx / 2} ${A.y + H / 2}, ${B.x - gx / 2} ${B.y + H / 2}, ${B.x - 4} ${B.y + H / 2}" stroke="var(--line-2)" stroke-width="1.6" fill="none" marker-end="url(#ah)"/>`; };
  let arrows = '';
  cols.forEach((c, ci) => { c.forEach((l, i) => { if (i) arrows += arrow(c[i - 1].flow, l.flow); }); if (ci) arrows += arrow(cols[ci - 1][cols[ci - 1].length - 1].flow, c[0].flow); });
  return `<div class="fmap"><svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-label="Flow map"><defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="var(--line-2)"/></marker></defs>${arrows}${svg}</svg>
    <p class="mute" style="font-size:12px;margin:8px 0 0">One node per flow (latest run of the selection); the bar is its stages by state. Click a flow to see its stages.</p></div>`;
}
function bindBoard(p, b, d, body) {
  body.querySelectorAll('.sbox, .dn').forEach((x) => { const go = () => setQuery({ run: x.dataset.run, stage: x.dataset.stage }); x.addEventListener('click', go); x.addEventListener('keydown', (e) => e.key === 'Enter' && go()); });
  body.querySelectorAll('.fn').forEach((g) => { const go = () => { store.set('sg3.boardview', 'chart'); setQuery({ view: 'chart' }); }; g.addEventListener('click', go); g.addEventListener('keydown', (e) => e.key === 'Enter' && go()); });
}

function blockDash(d, x) {
  const k = d.kpis;
  const cards = [];
  const ck = k.checks || {};
  cards.push(`<div class="card"><h3>Checks passing <span class="mute" style="font-weight:400;font-size:12px">${esc(d.kpi_src.checks_pct || '')}</span></h3>
    ${k.checks_pct === undefined ? empty('No checklist yet', 'Run the exit checklist (cbflow flow checklist status) or publish the run.') : `<div class="ringwrap">${ring(k.checks_pct, { color: k.checks_pct >= 90 ? 'var(--ok)' : k.checks_pct < 60 ? 'var(--bad)' : 'var(--warn)', label: 'Checks passing', sub: 'passing' })}
      ${barList(['PASS', 'WAIVED', 'FAIL', 'PENDING', 'NA', 'SKIPPED'].filter((s) => ck[s]).map((s) => ({ label: s, v: ck[s], color: { PASS: 'var(--ok)', WAIVED: 'var(--brand-2)', FAIL: 'var(--bad)', PENDING: 'var(--warn)' }[s] || 'var(--idle)' })))}</div>`}</div>`);
  const st = x.states || {}; const stTot = Object.values(st).reduce((a, v) => a + v, 0);
  cards.push(`<div class="card"><h3>Stage status</h3>${stTot ? `<div class="ringwrap">${donut(STATE_ORDER.filter((s) => st[s]).map((s) => ({ v: st[s], color: CSSVAR[s], label: STATE_LABEL[s] })), { center: String(stTot), sub: 'stages' })}
    <div class="blist" style="flex:1">${STATE_ORDER.filter((s) => st[s]).map((s) => `<div class="r" style="grid-template-columns:14px 1fr 40px"><i class="fill-${s}" style="width:12px;height:12px;border-radius:3px"></i><span>${STATE_LABEL[s]}</span><span class="v">${st[s]}</span></div>`).join('')}</div></div>` : empty('No stages run yet')}</div>`);
  if (x.dv.length) {
    const top = x.dv.slice().sort((a, b) => (a.flow < b.flow ? 1 : -1))[0];
    cards.push(`<div class="card"><h3>DV coverage <span class="mute" style="font-weight:400;font-size:12px">${esc(top.flow)} · metrics.json</span></h3><div class="ringwrap">${ring(top.code_coverage, { color: 'var(--run)', label: 'code coverage', sub: 'code' })}
      ${barList([{ label: 'functional', v: top.functional_coverage }, { label: 'vPlan', v: top.plan_coverage }, { label: 'pass rate', v: top.pass_rate }].filter((r) => r.v !== null && r.v !== undefined), { color: 'var(--run)', fmtV: (v) => `${Math.round(v)}%` })}</div>
      <p class="mute" style="font-size:12px;margin:10px 0 0">${top.tests_passing ?? '—'}/${top.tests ?? '—'} tests · ${top.runs_passed ?? '—'}/${top.runs ?? '—'} runs · ${top.plan_closed ?? '—'}/${top.plan_features ?? '—'} plan features closed</p></div>`);
    cards.push(`<div class="card"><h3>Coverage by milestone</h3>${barList(x.dv.map((r) => ({ label: `${r.flow} code`, v: r.code_coverage })).concat(x.dv.map((r) => ({ label: `${r.flow} func`, v: r.functional_coverage, color: 'var(--brand-2)' }))).filter((r) => r.v !== null && r.v !== undefined), { color: 'var(--run)', fmtV: (v) => `${Math.round(v)}%` })}</div>`);
  }
  if (x.checklists.length) cards.push(`<div class="card"><h3>Published checklists</h3>${barList(x.checklists.filter((c) => c.pct !== null).map((c) => ({ label: `${c.milestone} · ${c.flow}`, v: c.pct, color: c.pct >= 90 ? 'var(--ok)' : c.pct < 60 ? 'var(--bad)' : 'var(--warn)' })), { fmtV: (v) => `${Math.round(v)}%` })}</div>`);
  cards.push(`<div class="card"><h3>Runtime per stage <span class="mute" style="font-weight:400;font-size:12px">wall, latest runs</span></h3>${x.runtime.length ? barList(x.runtime.slice(0, 10).map((r) => ({ label: `${r.flow} · ${r.stage}`, v: r.wall })), { color: 'var(--brand)', fmtV: (v) => dur(v) }) : empty('No timed stages')}</div>`);
  return cards.join('');
}

// ── stage drawer ──────────────────────────────────────────────────────────
function closeDrawer() {
  const dr = $('#drawer'); if (!dr.classList.contains('on')) return;
  dr.classList.remove('on'); dr.setAttribute('aria-hidden', 'true'); $('#scrim').classList.remove('on');
  const { q } = parseHash(); if (q.get('stage')) setQuery({ run: null, stage: null });
}
let BLOCK_PERMS = {};
async function openStage(p, b, run, stage) {
  const dr = $('#drawer');
  if (BLOCK_PERMS.files === false) {
    dr.innerHTML = '<header><div class="t"><h2>Stage details</h2></div><button class="iconbtn" id="dclose" aria-label="Close">✕</button></header><div class="body">' + empty('Not shown for your role', 'Logs, reports and files are visible to the block\'s engineers and leads.') + '</div>';
    dr.classList.add('on'); dr.setAttribute('aria-hidden', 'false'); $('#scrim').classList.add('on');
    $('#dclose').addEventListener('click', closeDrawer); return;
  }
  dr.innerHTML = '<div class="body"><div class="skel"></div></div>';
  dr.classList.add('on'); dr.setAttribute('aria-hidden', 'false'); $('#scrim').classList.add('on');
  let d;
  try { d = await api(`/v3/api/p/${enc(p)}/block/${enc(b)}/stage?run=${enc(run)}&stage=${enc(stage)}`); }
  catch (e) { dr.innerHTML = `<div class="body"><div class="err">${esc(e.message)}</div></div>`; return; }
  const s = d.stage;
  const fileLink = (f) => `<a href="/v3/api/p/${enc(p)}/file?path=${enc(f.path)}" target="_blank" rel="noopener"><span class="mono">${esc(f.name)}</span><span class="mute">${size(f.size)}</span></a>`;
  const v = d.validate;
  const tri = d.triage ? d.triage.map((l) => /^> /.test(l) ? `<span class="e">${esc(l)}</span>` : esc(l)).join('\n') : '';
  dr.innerHTML = `<header><div class="t"><div class="mute" style="font-size:12px">${esc(d.flow)} · <span class="mono">${esc(d.run)}</span></div>
      <h2 style="margin-top:2px">${esc(stageTitle(s))} <span class="mono mute" style="font-size:13px;font-weight:400">${esc(s.stage)}</span></h2>
      <div style="margin-top:8px">${stateChip(d.state)} <span class="chip sm">engine ${esc(s.status)}</span></div></div>
      <button class="iconbtn" id="dclose" aria-label="Close">✕</button></header>
    <div class="body">
      <div class="facts">
        <div class="fact"><small>Runtime (wall)</small><b>${dur(s.wall)}</b></div><div class="fact"><small>Job time</small><b>${dur(s.cpu)}</b></div>
        <div class="fact"><small>Peak memory</small><b>${mem(d.peak_mem_mb)}</b></div><div class="fact"><small>Jobs ok</small><b>${s.jobs_ok}/${s.jobs}</b></div>
        <div class="fact"><small>Attempts</small><b>${s.runs}</b></div><div class="fact"><small>Host</small><b style="font-size:12px">${esc(s.hosts.join(', ') || '—')}</b></div>
      </div>
      <div class="mute" style="font-size:12px">Started ${esc(when(s.start))} · ended ${esc(when(s.end))}${s.deps.length ? ` · after ${esc(s.deps.join(', '))}` : ''}</div>
      ${d.bad_exit.length ? `<div class="err">Tool exit: ${esc(d.bad_exit.join(', '))}</div>` : ''}
      <div><h3 style="margin-bottom:8px">Validate verdict ${v ? chipVerdict(v.verdict) : '<span class="chip sm idle">no validate.json</span>'}</h3>
        ${v ? `<div class="list checks">${(v.checks || []).map((c) => `<div class="li"><span><b>${esc(c.check)}</b><br><span class="mute">${esc(c.detail || '')}</span></span>${chipVerdict(c.status)}</div>`).join('')}</div>` : '<p class="mute" style="margin:0;font-size:12.5px">This stage wrote no &lt;stage&gt;_validate.json (test mode, a bypass, or a stage without production validation).</p>'}</div>
      <div><h3 style="margin-bottom:8px">${d.triage_has_error ? 'First error' : 'Log digest'} <span class="mute" style="font-weight:400;font-size:12px">log_triage${d.triage_log ? ' · ' + esc(d.triage_log.split('/').pop()) : ''}</span></h3>
        ${d.triage ? `<pre class="code">${tri}</pre>` : `<p class="mute" style="margin:0;font-size:12.5px;overflow-wrap:anywhere">${s.error ? esc(s.error) : 'No stage log found.'}</p>`}</div>
      ${d.reports.length ? `<div><h3 style="margin-bottom:8px">Reports <span class="mute" style="font-weight:400;font-size:12px">${d.reports.length}</span></h3><div class="list">${d.reports.map(fileLink).join('')}</div></div>` : ''}
      ${d.logs.length ? `<div><h3 style="margin-bottom:8px">Logs</h3><div class="list">${d.logs.map(fileLink).join('')}</div></div>` : ''}
      ${CLASSIC() ? `<div class="chips"><a class="btn" href="${runDashHref(p, d.disc, d.run_dir)}" target="_blank" rel="noopener">Open in run dashboard ↗</a></div>` : ''}
    </div>`;
  $('#dclose').addEventListener('click', closeDrawer);
  $('#dclose').focus();
}
function runDashHref(p, disc, runDir) {
  // the classic SmartGrid route (/dashboard/<DISC>?run=) — served by this server for the bound project
  const base = p === BOUND ? '' : (NAV.classic_port ? `${location.protocol}//${location.hostname}:${NAV.classic_port}` : '');
  return `${base}/dashboard/${enc(disc)}?run=${enc(runDir)}`;
}

// ── runs tab ──────────────────────────────────────────────────────────────
async function tabRuns(p, b, d, q, body) {
  body.innerHTML = d.runs.length ? `<div class="tbl-wrap"><table><thead><tr><th>Run</th><th>Flow</th><th>Phase</th><th>Stages</th><th>Owner</th><th>Last activity</th><th>Result</th><th></th></tr></thead><tbody>
    ${d.runs.map((r) => { const c = { passed: r.counts.DONE || 0, failed: r.counts.FAIL || 0, running: r.counts.RUNNING || 0, skipped: r.counts.BYPASSED || 0, stale: r.counts.RETRACED || 0, notrun: r.counts.PENDING || 0 };
      return `<tr class="click" data-ph="${esc(r.phase)}" data-exp="${esc(r.run_name)}"><td><span class="mono">${esc(r.run)}</span>${r.exists ? '' : ' <span class="chip sm idle">dir gone</span>'}</td><td><b>${esc(r.flow)}</b></td><td>${esc(r.phase)}</td>
        <td style="min-width:140px">${miniBar(c)}<span class="mute" style="font-size:11px">${c.passed}/${r.n_stages} done${c.failed ? ` · ${c.failed} failed` : ''}</span></td><td>${esc(r.owner)}</td><td title="${esc(when(r.last_end))}">${ago(r.last_end || r.created)}</td><td>${r.result ? chipVerdict(r.result) : '<span class="mute">—</span>'}</td>
        <td>${CLASSIC() ? `<a href="${runDashHref(p, r.disc, r.run_dir)}" target="_blank" rel="noopener">run ↗</a>` : ''}</td></tr>`; }).join('')}</tbody></table></div>` : empty('No runs for this block', 'No RACE DB of this project names this block.');
  body.querySelectorAll('tr[data-ph]').forEach((tr) => tr.addEventListener('click', (e) => { if (e.target.closest('a')) return; setQuery({ tab: 'stages', phase: tr.dataset.ph, exp: tr.dataset.exp }); }));
}

// ── releases tab ──────────────────────────────────────────────────────────
async function tabReleases(p, b, d, q, body) {
  const r = await api(`/v3/api/p/${enc(p)}/block/${enc(b)}/releases`);
  if (!r.release_path) { body.innerHTML = empty('No release area', 'project(release,path) is not set.'); return; }
  body.innerHTML = `<p class="mute mono" style="font-size:12px;margin:0 0 12px">${esc(r.release_path)}</p>` + r.phases.map((ph) => `
    <div class="sechead"><h2>${esc(ph.phase)}</h2><span class="mute">plan: ${esc(ph.plan.join(' → ') || 'none')}</span></div>
    ${ph.releases.length ? `<div class="tbl-wrap"><table><thead><tr><th>Tag</th><th>Flow</th><th>Exit</th><th>Complete</th><th>Verdict</th><th>Released</th></tr></thead><tbody>${ph.releases.map((x) => `<tr><td><b>${esc(x.tag)}</b>${x.variant ? ` <span class="chip sm">${esc(x.variant)}</span>` : ''}<br><span class="mono mute" style="font-size:11px">${esc(x.path)}</span></td><td>${esc(x.flow)}</td><td>${x.exit ? `<span class="chip sm brand">${esc(x.exit)}</span>` : '<span class="mute">other</span>'}</td><td>${x.complete ? '<span class="chip sm ok">complete</span>' : '<span class="chip sm warn">incomplete</span>'}</td><td>${x.verdict ? chipVerdict(x.verdict) : '<span class="mute">—</span>'}</td><td title="${esc(x.timestamp)}">${ago(x.timestamp)}</td></tr>`).join('')}</tbody></table></div>` : '<p class="mute" style="margin:0">No releases in this phase.</p>'}`).join('');
}

// ── checklist tab ─────────────────────────────────────────────────────────
async function tabChecklist(p, b, d, q, body) {
  const c = await api(`/v3/api/p/${enc(p)}/block/${enc(b)}/checklist`);
  const k = d.kpis.checks;
  body.innerHTML = `${k ? `<div class="card" style="margin-bottom:14px"><h3 style="margin-bottom:10px">Selected runs (RACE checklist_results / published)</h3><div class="ringwrap">${ring(d.kpis.checks_pct, { label: 'checks passing', sub: 'passing' })}${barList(Object.entries(k).map(([s, n]) => ({ label: s, v: n, color: { PASS: 'var(--ok)', FAIL: 'var(--bad)', PENDING: 'var(--warn)' }[s] || 'var(--idle)' })))}</div></div>` : ''}
    ${c.published.length ? c.published.map((r) => `<article class="card" style="margin-bottom:12px"><div style="display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;align-items:center">
      <div><h3>${esc(r.milestone)} · ${esc(r.flow)} <span class="mute" style="font-weight:400">${esc(r.phase)}</span></h3><span class="mute" style="font-size:12px">published ${ago(r.published_at)} by ${esc(r.published_by || '—')}${r.release_tag ? ' · tag ' + esc(r.release_tag) : ''}</span></div>
      <div class="chips">${chipVerdict(r.verdict)}${Object.entries(r.checks).map(([s, n]) => `<span class="chip sm ${s === 'PASS' ? 'ok' : s === 'FAIL' ? 'bad' : s === 'PENDING' ? 'warn' : ''}">${esc(s)} ${n}</span>`).join('')}${CLASSIC() ? `<a class="btn" href="${p === BOUND ? '' : `${location.protocol}//${location.hostname}:${NAV.classic_port}`}/published/${r.id}" target="_blank" rel="noopener">details ↗</a>` : ''}</div></div>
      ${r.open.length ? `<div class="tbl-wrap" style="margin-top:12px;box-shadow:none"><table><thead><tr><th>Check</th><th>Status</th><th>Severity</th><th class="r">Value</th><th class="r">Threshold</th></tr></thead><tbody>${r.open.map((x) => `<tr><td><b>${esc(x.check_id || '')}</b> ${esc(x.check_name)}<br><span class="mute" style="font-size:12px">${esc(x.description || '')}</span></td><td>${chipVerdict(x.status)}</td><td>${esc(x.severity || '')}</td><td class="r mono">${esc(x.metric_value ?? '')}</td><td class="r mono">${esc(x.threshold ?? '')}</td></tr>`).join('')}</tbody></table></div>` : ''}
    </article>`).join('') : empty('Nothing published for this block', 'Publish a run (cbflow run release … --publish) to see its checklist here.')}`;
}

// ── timing tab ────────────────────────────────────────────────────────────
// ── block Design Browser: the published DEF floorplans of the block (canvas) ──
async function tabDesign(p, b, d, q, body) { return designBrowser(body, p, b, q); }
// the floorplan canvas of a block; opts.kids = {macro name: child block status} (Full Chip Explorer)
async function designBrowser(body, p, b, q, opts = {}) {
  const base = `/v3/api/p/${enc(p)}/block/${enc(b)}/design`;
  const kids = opts.kids || {};
  const lst = opts.published ? { published: opts.published } : await api(base);
  if (!lst.published.length) { body.innerHTML = empty('No floorplan published for this block yet', 'Floorplans are captured when an FP / PNR run is published to SmartGrid (cbflow run release … --publish).'); return; }
  const pid = +(q.get('fp') || lst.published[0].pid);
  const cur = lst.published.find((x) => x.pid === pid) || lst.published[0];
  body.innerHTML = `<div class="exprow"><span class="lab">Floorplan</span><select class="sel" id="fpsel" aria-label="Published floorplan">${lst.published.map((x) => `<option value="${x.pid}" ${x.pid === cur.pid ? 'selected' : ''}>${esc(x.phase)} · ${esc(x.milestone)} · ${esc(x.flow)} · ${esc(x.run)} (${esc(when(x.published_at))})</option>`).join('')}</select></div>
    <div class="dbw"><div class="card dbcanvas"><div class="dbtools">
        ${[['rows', 'Rows', 0], ['cells', 'Cells', 1], ['macros', 'Macros', 1], ['labels', 'Labels', 1], ['density', 'Density', 0], ['pins', 'IO pins', 0], ['blk', 'Blockages', 0]].map(([k, l, on]) => `<label class="tog"><input type="checkbox" data-l="${k}" ${on ? 'checked' : ''}> ${l}</label>`).join('')}
        <span class="sp"></span><input class="sel" id="dbfind" placeholder="find instance…" aria-label="Find instance" style="width:170px">
        <button class="btn sm" id="dbzin" aria-label="Zoom in">+</button><button class="btn sm" id="dbzout" aria-label="Zoom out">−</button><button class="btn sm" id="dbfit">Fit</button></div>
        <div class="dbstage"><canvas id="dbc" aria-label="Floorplan of ${esc(b)}"></canvas><div class="dbtip" id="dbtip" hidden></div></div>
        <div class="mute small" id="dbstat">loading floorplan…</div></div>
      <div class="card dbside" id="dbside"><h3>Floorplan</h3><p class="mute small">loading…</p></div></div>`;
  $('#fpsel').addEventListener('change', (e) => setQuery({ fp: e.target.value }));
  let fp;
  try { fp = await api(`${base}/${cur.pid}`, { ttl: 300000 }); } catch (e) { $('#dbstat').textContent = e.message; return; }
  const L = { rows: false, cells: true, macros: true, labels: true, density: false, pins: false, blk: false };
  let pins = null, blk = null, sel = -1;
  const cv = $('#dbc'), ctx2 = cv.getContext('2d'), tip = $('#dbtip');
  const [dx1, dy1, dx2, dy2] = fp.die, dw = dx2 - dx1 || 1, dh = dy2 - dy1 || 1;
  let sc = 1, ox = 0, oy = 0;
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const size = () => { const r = cv.parentElement.getBoundingClientRect(); const dpr = window.devicePixelRatio || 1; cv.width = r.width * dpr; cv.height = r.height * dpr; cv.style.width = r.width + 'px'; cv.style.height = r.height + 'px'; ctx2.setTransform(dpr, 0, 0, dpr, 0, 0); return r; };
  const fit = () => { const r = size(); sc = Math.min((r.width - 24) / dw, (r.height - 24) / dh); ox = (r.width - dw * sc) / 2 - dx1 * sc; oy = (r.height + dh * sc) / 2 + dy1 * sc; draw(); };
  const X = (x) => ox + x * sc, Y = (y) => oy - y * sc;            // DEF y up, canvas y down
  const U = fp.units || 1000;
  const FF = css('--font') || 'Inter, system-ui, sans-serif';   // the app font on the canvas too
  const kcol = (k) => css(k.failing ? '--bad' : k.active ? '--run' : k.exit ? '--ok' : '--idle') || '#7b858d';
  function draw() {
    const r = cv.getBoundingClientRect();
    ctx2.clearRect(0, 0, r.width, r.height);
    ctx2.fillStyle = css('--surface-2') || '#f4f4f2'; ctx2.fillRect(X(dx1), Y(dy2), dw * sc, dh * sc);
    ctx2.strokeStyle = css('--ink') || '#111'; ctx2.lineWidth = 1.5; ctx2.strokeRect(X(dx1), Y(dy2), dw * sc, dh * sc);
    if (L.density && fp.density) {
      const D = fp.density, cw = dw / D.cols, ch = dh / D.rows, mx = D.max || 1;
      for (let i = 0; i < D.counts.length; i++) { const v = D.counts[i]; if (!v) continue; const cx = i % D.cols, cy = Math.floor(i / D.cols);
        ctx2.fillStyle = `rgba(214,74,46,${Math.min(0.85, 0.08 + 0.8 * v / mx)})`; ctx2.fillRect(X(dx1 + cx * cw), Y(dy1 + (cy + 1) * ch), cw * sc + 0.5, ch * sc + 0.5); }
    }
    if (L.rows && fp.row_h) { ctx2.strokeStyle = css('--line') || '#ddd'; ctx2.lineWidth = 0.5; ctx2.beginPath();
      for (const [x, y, w] of fp.rows) { ctx2.rect(X(x), Y(y + fp.row_h), w * sc, fp.row_h * sc); } ctx2.stroke(); }
    if (L.cells) { ctx2.fillStyle = 'rgba(37,99,235,.55)'; const tiny = sc < 0.6;
      for (const c of fp.cells) { if (c[4] !== 'c') continue; const w = Math.max(c[2] * sc, tiny ? 0.8 : 1), h = Math.max(c[3] * sc, 0.8); ctx2.fillRect(X(c[0]), Y(c[1] + c[3]), w, h); } }
    if (L.macros) { for (const m of fp.hard) { const k = kids[m.macro];
      if (k) { const kc = kcol(k); ctx2.globalAlpha = 0.16; ctx2.fillStyle = kc; ctx2.fillRect(X(m.x), Y(m.y + m.h), m.w * sc, m.h * sc); ctx2.globalAlpha = 1; ctx2.strokeStyle = kc; ctx2.lineWidth = 2.2; }
      else { ctx2.fillStyle = 'rgba(29,127,69,.22)'; ctx2.fillRect(X(m.x), Y(m.y + m.h), m.w * sc, m.h * sc); ctx2.strokeStyle = css('--ok') || '#1d7f45'; ctx2.lineWidth = 1.2; }
      ctx2.strokeRect(X(m.x), Y(m.y + m.h), m.w * sc, m.h * sc);
      if (L.labels && m.w * sc > 40) { ctx2.fillStyle = css('--ink') || '#111'; ctx2.font = `${k ? '600 12px' : '11px'} ${FF}`; ctx2.fillText(k ? `${m.name} · ${k.block} · ${k.exit || 'no exit'}` : m.name, X(m.x) + 4, Y(m.y + m.h) + 14, m.w * sc - 8); } } }
    if (L.blk && blk) { ctx2.strokeStyle = 'rgba(185,58,38,.9)'; ctx2.setLineDash([4, 3]); ctx2.lineWidth = 1;
      for (const g of blk) for (const [a, bb, c, e] of g.rects) { ctx2.fillStyle = g.kind === 'placement' ? 'rgba(185,58,38,.12)' : 'rgba(154,98,0,.12)'; ctx2.fillRect(X(a / U), Y(e / U), (c - a) / U * sc, (e - bb) / U * sc); ctx2.strokeRect(X(a / U), Y(e / U), (c - a) / U * sc, (e - bb) / U * sc); }
      ctx2.setLineDash([]); }
    if (L.pins && pins) { for (const pn of pins) { if (pn.use === 'POWER' || pn.use === 'GROUND') continue; ctx2.fillStyle = pn.dir === 'OUTPUT' ? '#b93a26' : pn.dir === 'INPUT' ? '#1d7f45' : '#9a6200';
      for (const [a, bb, c, e] of pn.rects) { const w = Math.max((c - a) / U * sc, 3), h = Math.max((e - bb) / U * sc, 3); ctx2.fillRect(X(a / U) - (w > 3 ? 0 : 1), Y(e / U), w, h); } } }
    if (sel >= 0) { const c = fp.cells[sel]; ctx2.strokeStyle = '#f59e0b'; ctx2.lineWidth = 2; ctx2.strokeRect(X(c[0]) - 3, Y(c[1] + c[3]) - 3, Math.max(c[2] * sc, 2) + 6, Math.max(c[3] * sc, 2) + 6); }
    $('#dbstat').textContent = `${fp.cells.filter((c) => c[4] === 'c').length.toLocaleString()} logic cells · ${fp.hard.length} hard macros · ${(fp.physical_cells || 0).toLocaleString()} fillers / taps (not drawn) · zoom ${(sc).toFixed(2)} px/µm`;
  }
  const hit = (mx, my) => { const x = (mx - ox) / sc, y = (oy - my) / sc; let best = -1;
    for (let i = fp.cells.length - 1; i >= 0; i--) { const c = fp.cells[i]; if (x >= c[0] && x <= c[0] + c[2] && y >= c[1] && y <= c[1] + c[3]) { if (c[4] === 'c') return i; if (best < 0) best = i; } } return best; };
  let drag = null;
  cv.addEventListener('mousedown', (e) => { drag = { x: e.clientX, y: e.clientY, ox, oy, moved: false }; });
  window.addEventListener('mouseup', (e) => { if (drag && !drag.moved && e.target === cv) { const r = cv.getBoundingClientRect(); const i = hit(e.clientX - r.left, e.clientY - r.top); if (i >= 0) select(i); } drag = null; });
  cv.addEventListener('mousemove', (e) => { const r = cv.getBoundingClientRect();
    if (drag) { const ddx = e.clientX - drag.x, ddy = e.clientY - drag.y; if (Math.abs(ddx) + Math.abs(ddy) > 3) drag.moved = true; ox = drag.ox + ddx; oy = drag.oy + ddy; draw(); return; }
    const i = hit(e.clientX - r.left, e.clientY - r.top);
    if (i < 0) { tip.hidden = true; return; }
    const c = fp.cells[i]; tip.hidden = false; tip.style.left = (e.clientX - r.left + 14) + 'px'; tip.style.top = (e.clientY - r.top + 10) + 'px';
    tip.innerHTML = `<b>${esc(fp.inst[i])}</b><br><span class="mono">${esc(fp.macros[c[5]])}</span><br>(${c[0].toFixed(2)}, ${c[1].toFixed(2)}) µm · ${c[2]}×${c[3]}`; });
  cv.addEventListener('mouseleave', () => { tip.hidden = true; });
  cv.addEventListener('wheel', (e) => { e.preventDefault(); const r = cv.getBoundingClientRect(); const mx = e.clientX - r.left, my = e.clientY - r.top; const f = e.deltaY < 0 ? 1.2 : 1 / 1.2;
    ox = mx - (mx - ox) * f; oy = my - (my - oy) * f; sc *= f; draw(); }, { passive: false });
  const zoom = (f) => { const r = cv.getBoundingClientRect(); const mx = r.width / 2, my = r.height / 2; ox = mx - (mx - ox) * f; oy = my - (my - oy) * f; sc *= f; draw(); };
  $('#dbzin').addEventListener('click', () => zoom(1.4)); $('#dbzout').addEventListener('click', () => zoom(1 / 1.4)); $('#dbfit').addEventListener('click', fit);
  body.querySelectorAll('[data-l]').forEach((cb) => cb.addEventListener('change', async () => { L[cb.dataset.l] = cb.checked;
    try {
      if (cb.dataset.l === 'pins' && cb.checked && !pins) pins = (await api(`${base}/${cur.pid}/pins`, { ttl: 300000 })).pins;
      if (cb.dataset.l === 'blk' && cb.checked && !blk) blk = (await api(`${base}/${cur.pid}/blockages`, { ttl: 300000 })).blockages;
    } catch (e) { $('#dbstat').textContent = e.message; }
    draw(); }));
  $('#dbfind').addEventListener('keydown', (e) => { if (e.key !== 'Enter') return; const s = e.target.value.trim(); if (!s) return;
    const i = fp.inst.findIndex((n) => n === s) >= 0 ? fp.inst.findIndex((n) => n === s) : fp.inst.findIndex((n) => n.includes(s));
    if (i < 0) { $('#dbstat').textContent = `no instance matches “${s}”`; return; }
    const c = fp.cells[i]; const r = cv.getBoundingClientRect(); sc = Math.max(sc, 6); ox = r.width / 2 - (c[0] + c[2] / 2) * sc; oy = r.height / 2 + (c[1] + c[3] / 2) * sc; select(i); });
  async function select(i) {
    sel = i; draw(); const c = fp.cells[i];
    const side = $('#dbside');
    const k = c[4] === 'm' ? kids[fp.macros[c[5]]] : null;
    side.innerHTML = `<h3>${esc(fp.inst[i])}</h3><div class="mono small">${esc(fp.macros[c[5]])}</div><p class="mute small">(${c[0].toFixed(2)}, ${c[1].toFixed(2)}) µm · ${c[2]} × ${c[3]} µm · ${k ? 'child block' : c[4] === 'm' ? 'hard macro' : 'cell'}</p>
      ${k ? `<div class="kidcard"><b>${esc(k.block)}</b> <span class="mute small">${esc(k.level)}</span><div class="chips" style="margin:6px 0">${k.exit ? `<span class="chip sm ok">✓ ${esc(k.exit)}</span>` : '<span class="chip sm idle">no exit released</span>'}${k.next_exit ? `<span class="chip sm outline">next ${esc(k.next_exit)}</span>` : ''}${k.active ? `<span class="chip sm run">${k.active} running</span>` : ''}${k.failing ? `<span class="chip sm bad">${k.failing} failing</span>` : ''}</div>
        <div class="chips"><a class="btn sm primary" href="#/p/${enc(p)}/block/${enc(k.block)}?tab=design">Its floorplan</a><a class="btn sm" href="#/p/${enc(p)}/block/${enc(k.block)}">Open block</a></div></div>` : ''}
      <div id="dbconn" class="mute small">${fp.def_available ? 'loading connectivity…' : 'released DEF not on disk — connectivity unavailable'}</div>`;
    if (!fp.def_available) return;
    try { const k = await api(`${base}/${cur.pid}/cell?inst=${enc(fp.inst[i])}`, { ttl: 300000 });
      $('#dbconn').innerHTML = k.pins.length ? `<table class="dbtbl"><thead><tr><th>pin</th><th>net</th><th class="r">fanout</th></tr></thead><tbody>${k.pins.map((x) => `<tr><td class="mono">${esc(x.pin)}</td><td class="mono" title="${esc(x.peers.slice(0, 12).map((y) => y.inst + '/' + y.pin).join(', '))}">${esc(x.net)}</td><td class="r">${x.fanout}</td></tr>`).join('')}</tbody></table>` : 'no pins found';
    } catch (e) { $('#dbconn').textContent = e.message; }
  }
  $('#dbside').innerHTML = `<h3>Floorplan</h3><table class="dbtbl"><tbody>
    <tr><td>die</td><td class="r mono">${dw.toFixed(1)} × ${dh.toFixed(1)} µm</td></tr>
    <tr><td>area</td><td class="r mono">${Math.round(dw * dh).toLocaleString()} µm²</td></tr>
    <tr><td>logic cells</td><td class="r mono">${fp.cells.filter((c) => c[4] === 'c').length.toLocaleString()}</td></tr>
    <tr><td>fillers / taps</td><td class="r mono">${(fp.physical_cells || 0).toLocaleString()}</td></tr>
    <tr><td>hard macros</td><td class="r mono">${fp.hard.length}</td></tr>
    <tr><td>DEF</td><td class="r mono small">${esc(fp.def)}</td></tr></tbody></table>
    ${fp.hard.length ? `<h3 style="margin-top:14px">${Object.keys(kids).length ? 'Child blocks + hard macros' : 'Hard macros'}</h3><div class="mlist">${fp.hard.map((m) => { const k = kids[m.macro]; return `<button class="xchip" data-m="${esc(m.name)}" title="${esc(m.macro)}"${k ? ` style="border-color:${kcol(k)}"` : ''}>${k ? '■ ' : ''}${esc(m.name)}</button>`; }).join('')}</div>` : ''}
    <p class="mute small" style="margin-top:12px">Wheel to zoom, drag to pan, click a cell for its nets.</p>`;
  $('#dbside').querySelectorAll('[data-m]').forEach((x) => x.addEventListener('click', () => { $('#dbfind').value = x.dataset.m; $('#dbfind').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' })); }));
  fit();
  const ro = new ResizeObserver(() => { if (document.body.contains(cv)) { const r = size(); if (r.width) draw(); } else ro.disconnect(); });
  ro.observe(cv.parentElement);
}

async function tabTiming(p, b, d, q, body) {
  const src = q.get('src') || '';
  const t = await api(`/v3/api/p/${enc(p)}/block/${enc(b)}/timing?phase=${enc(d.phase)}${src ? '&src=' + enc(src) : ''}`);
  if (!t.sources.length) { body.innerHTML = empty(`No timing source in ${d.phase}`, 'An STA run (merge_reports1/outputs/sta_summary.rpt) or a PNR run with reports/checklist_metrics.rpt is needed.'); return; }
  const T = t.table;
  const grid = (kind) => {
    const rows = T.scenarios.filter((s) => T[kind][s]);
    const w = T.worst[kind] || {};
    if (!rows.length && !Object.keys(w).length) return '<p class="mute">No per-scenario path-group data in this source.</p>';
    const cell = (v) => { if (!v) return '<td class="cell na">N/A</td>'; const n = v.wns; const neg = n < 0; const h = neg ? Math.min(0.85, 0.18 + Math.abs(n) / 6) : 0;
      return `<td class="cell ${neg ? 'neg' : 'pos'} ${h > 0.55 ? 'neg1' : ''}" style="--h:${h}">${n.toFixed(3)}${v.nvp !== null && v.nvp !== undefined ? `<span class="nvp">(${v.nvp})</span>` : ''}</td>`; };
    return `<div class="tbl-wrap tm"><table><thead><tr><th>Scenario</th>${T.groups.map((g) => `<th class="r">${esc(g)}</th>`).join('')}</tr></thead><tbody>
      <tr class="worst"><td>worst · per group</td>${T.groups.map((g) => cell(w[g] ? { wns: w[g].wns, nvp: w[g].nvp } : null)).join('')}</tr>
      ${rows.map((s) => `<tr><td class="mono" style="font-size:12px">${esc(s)}</td>${T.groups.map((g) => cell(T[kind][s][g])).join('')}</tr>`).join('')}</tbody></table></div>`;
  };
  const bars = (kind) => { const w = T.worst[kind] || {}; const gs = T.groups.filter((g) => w[g] && w[g].wns !== null);
    if (!gs.length) return ''; const max = Math.max(...gs.map((g) => Math.abs(w[g].wns)), 0.001);
    return `<div class="blist">${gs.map((g) => { const v = w[g].wns; const pc = (50 * Math.abs(v)) / max;
      return `<div class="r" style="grid-template-columns:70px 1fr 120px"><span class="lbl mono">${esc(g)}</span><span style="position:relative;height:10px;background:var(--surface-3);border-radius:999px"><i style="position:absolute;top:0;bottom:0;${v < 0 ? `right:50%;width:${pc}%;background:var(--bad)` : `left:50%;width:${pc}%;background:var(--ok)`};border-radius:999px"></i><i style="position:absolute;left:50%;top:-3px;bottom:-3px;width:1px;background:var(--line-2)"></i></span><span class="v mono" title="${esc(w[g].scenario || '')}">${v.toFixed(3)}${w[g].nvp ? ` (${w[g].nvp})` : ''}</span></div>`; }).join('')}</div>`; };
  const scen = Object.entries(t.scen_summary || {});
  body.innerHTML = `<div class="exprow"><span class="lab">Source</span><select class="sel" id="tsrc" aria-label="Timing source">${t.sources.map((s) => `<option value="${esc(s.path)}" ${s.path === t.source.path ? 'selected' : ''}>${esc(s.kind)} · ${esc(s.run)} · ${esc(s.stage)} (${esc(ago(s.t))})</option>`).join('')}</select>
      <a class="btn" href="/v3/api/p/${enc(p)}/file?path=${enc(t.source.path)}" target="_blank" rel="noopener">open report ↗</a></div>
    ${T.note ? `<div class="preview-banner"><span>${esc(T.note)}</span></div>` : ''}
    <div class="grid g2" style="margin-bottom:14px"><div class="card"><h3 style="margin-bottom:12px">Setup · worst WNS per path group <span class="mute" style="font-weight:400;font-size:12px">ns (NVP)</span></h3>${bars('setup') || '<p class="mute">—</p>'}</div>
      <div class="card"><h3 style="margin-bottom:12px">Hold · worst WNS per path group</h3>${bars('hold') || '<p class="mute">—</p>'}</div></div>
    <div class="sechead"><h2>Setup WNS (NVP) · scenario × path group</h2><span class="mute">${esc(T.scenarios.length)} scenarios</span></div>${grid('setup')}
    <div class="sechead"><h2>Hold WNS (NVP) · scenario × path group</h2></div>${grid('hold')}
    ${scen.length ? `<div class="sechead"><h2>Per scenario</h2></div><div class="tbl-wrap"><table><thead><tr><th>Scenario</th><th class="r">Setup WNS</th><th class="r">Setup TNS</th><th class="r">Hold WNS</th><th class="r">Hold TNS</th></tr></thead><tbody>${scen.map(([s, v]) => `<tr><td class="mono" style="font-size:12px">${esc(s)}</td>${['setup_wns', 'setup_tns', 'hold_wns', 'hold_tns'].map((k) => `<td class="r mono" style="color:${v[k] < 0 ? 'var(--bad)' : 'inherit'}">${v[k].toFixed(3)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>` : ''}`;
  $('#tsrc').addEventListener('change', (e) => setQuery({ src: e.target.value }));
}

// ── auth / account ────────────────────────────────────────────────────────
const KIND_LABEL = { agent_action: 'Agent action', release: 'Release', waiver: 'Waiver', access: 'Access', ownership: 'Ownership', signoff: 'Sign-off', stage: 'Stage approval' };
const STATUS_CLS = { pending: 'warn', approved: 'ok', 'auto-approved': 'ok', rejected: 'bad', cancelled: 'idle', expired: 'idle' };
const statusChip = (s) => `<span class="chip sm ${STATUS_CLS[s] || ''}">${esc(s)}</span>`;
const roleLabel = (r) => (ME && ME.role_labels && ME.role_labels[r]) || r;
function authView(html) {
  document.documentElement.classList.add('authmode');
  const a = $('#auth'); a.hidden = false;
  a.innerHTML = `<div class="authcard"><img class="authlogo" src="${esc($('#logoimg').getAttribute('src'))}" alt="SmartSoC"><div class="authprod"><b>SmartGrid v3</b> · CBflow project dashboard</div>${html}</div>`;
  return a;
}
function pageLogin(msg = '') {
  document.title = 'SmartGrid v3 · Sign in';
  const a = authView(`<h1>Sign in</h1>
    <form id="loginf" class="form" autocomplete="on">
      <label>Email<input name="email" type="email" autocomplete="username" required autofocus></label>
      <label>Password<input name="password" type="password" autocomplete="current-password" required></label>
      <div class="formerr" id="lerr" role="alert">${esc(msg)}</div>
      <button class="btn primary wide" type="submit">Sign in</button>
      <p class="mute small">No account? Ask your Chip Lead for an invite link.</p>
      <details class="forgot"><summary>Forgot password?</summary>
        <p class="mute small">SmartGrid sends no email: ask for a one-time <b>password-reset link</b> — your <b>Chip Lead</b> (Team page) or the <b>Super Admin</b> (Admin page) creates it.
        The Super Admin can also create one on the server:<br><code>cbflow flow access reset-password --email &lt;you&gt; --project &lt;project&gt;</code></p></details></form>`);
  $('#loginf', a).addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    try { await post('/v3/api/auth/login', { email: f.get('email'), password: f.get('password') }, true); location.replace('/' + (location.hash || '')); }
    catch (err) { $('#lerr').textContent = err.message; }
  });
}
async function pageInvite(tok) {
  document.title = 'SmartGrid v3 · Accept invite';
  let inv;
  try { const r = await fetch(`/v3/api/auth/invite?token=${enc(tok)}`); inv = await r.json(); if (!r.ok) throw new Error(inv.error || `HTTP ${r.status}`); }
  catch (e) { authView(`<h1>Invite</h1><div class="err">${esc(e.message)}</div><p><a href="/login">Go to sign in</a></p>`); return; }
  if (inv.purpose === 'reset') {
    const r = authView(`<h1>Reset your password</h1><p class="sub">${esc(inv.email)}</p>
      <form id="rstf" class="form">
        <label>New password (12+ characters)<input name="password" type="password" minlength="12" autocomplete="new-password" required autofocus></label>
        <label>Repeat the new password<input name="password2" type="password" minlength="12" autocomplete="new-password" required></label>
        <div class="formerr" id="rerr" role="alert"></div>
        <button class="btn primary wide" type="submit">Set new password</button>
        <p class="mute small">Your roles and blocks stay as they are; other devices are signed out.</p></form>`);
    $('#rstf', r).addEventListener('submit', async (e) => {
      e.preventDefault(); const f = new FormData(e.target);
      if (f.get('password') !== f.get('password2')) { $('#rerr').textContent = 'the passwords differ'; return; }
      try { await post('/v3/api/auth/accept', { token: tok, name: '', password: f.get('password') }, true); location.replace('/'); }
      catch (err) { $('#rerr').textContent = err.message; }
    });
    return;
  }
  const a = authView(`<h1>${inv.purpose === 'setup' ? 'Set up the Super Admin' : 'Accept your invite'}</h1>
    <p class="sub">${esc(inv.email)} · <b>${esc(inv.role)}</b>${inv.project !== '*' ? ` on <b>${esc(inv.project)}</b>` : ''}${inv.discipline ? ` · ${esc(inv.discipline)}` : ''}${inv.blocks.length ? ` · blocks ${esc(inv.blocks.join(', '))}` : ''}</p>
    <form id="invf" class="form">
      ${inv.existing ? '' : '<label>Your name<input name="name" autocomplete="name" required></label>'}
      <label>${inv.existing ? 'Your current password' : 'Choose a password (12+ characters)'}<input name="password" type="password" minlength="12" autocomplete="${inv.existing ? 'current-password' : 'new-password'}" required></label>
      ${inv.existing ? '' : '<label>Repeat the password<input name="password2" type="password" minlength="12" autocomplete="new-password" required></label>'}
      <div class="formerr" id="ierr" role="alert"></div>
      <button class="btn primary wide" type="submit">${inv.existing ? 'Join' : 'Create account'}</button></form>`);
  $('#invf', a).addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    if (!inv.existing && f.get('password') !== f.get('password2')) { $('#ierr').textContent = 'the passwords differ'; return; }
    try { await post('/v3/api/auth/accept', { token: tok, name: f.get('name') || '', password: f.get('password') }, true); location.replace('/'); }
    catch (err) { $('#ierr').textContent = err.message; }
  });
}
function renderAccount() {
  const u = ME.user;
  const ini = (u.name || u.email).split(/[^A-Za-z0-9]+/).filter(Boolean).slice(0, 2).map((x) => x[0].toUpperCase()).join('');
  const roles = [...ME.global_roles.map((r) => roleLabel(r)), ...ME.memberships.filter((m) => m.project !== '*').map((m) => `${m.role_label}${m.discipline ? ' ' + m.discipline : ''} · ${m.project}`)];
  $('#acct').innerHTML = `<button class="iconbtn acctbtn" id="acctbtn" aria-haspopup="true" aria-expanded="false" title="${esc(u.email)}"><span class="av">${esc(ini)}</span><span class="nm">${esc(u.name || u.email)}</span></button>
    <div class="acctmenu" id="acctmenu" hidden><div><b>${esc(u.name || '—')}</b><div class="mute small">${esc(u.email)}</div></div>
      <div class="chips">${roles.map((r) => `<span class="chip sm brand">${esc(r)}</span>`).join('') || '<span class="mute small">no roles yet</span>'}</div>
      <details><summary>Change password</summary><form id="pwf" class="form"><label>Current<input type="password" name="old" autocomplete="current-password" required></label><label>New (12+)<input type="password" name="new" minlength="12" autocomplete="new-password" required></label><div class="formerr" id="pwerr"></div><button class="btn" type="submit">Change</button></form></details>
      ${ME.can_view_as ? `<button class="btn" id="viewasbtn">${ME.view_as ? 'Switch preview…' : 'View as another role…'}</button>` : ''}
      <button class="btn bad" id="logout">Sign out</button></div>`;
  const menu = $('#acctmenu');
  $('#acctbtn').addEventListener('click', () => { menu.hidden = !menu.hidden; $('#acctbtn').setAttribute('aria-expanded', String(!menu.hidden)); });
  if ($('#viewasbtn')) $('#viewasbtn').addEventListener('click', () => { menu.hidden = true; openViewAs(); });
  const vt = $('#viewasTop');
  if (vt) { vt.hidden = !ME.can_view_as; vt.textContent = ME.view_as ? 'Switch view…' : 'View as…'; vt.onclick = openViewAs; }
  renderViewAsBar();
  $('#logout').addEventListener('click', async () => { try { await post('/v3/api/auth/logout', {}); } catch { /* */ } location.replace('/login'); });
  $('#pwf').addEventListener('submit', async (e) => {
    e.preventDefault(); const f = new FormData(e.target);
    try { await post('/v3/api/auth/password', { old: f.get('old'), new: f.get('new') }); $('#pwerr').textContent = 'Password changed.'; e.target.reset(); }
    catch (err) { $('#pwerr').textContent = err.message; }
  });
}

// ── block SmartGenie tab: agent requests of this block (+ MCP activity for project-wide roles) ──
async function askPanel(p, block, host) {
  const ap = await api(`/v3/api/p/${enc(p)}/approvals?tab=all`, { ttl: 5000 });
  const items = ap.items.filter((x) => x.kind === 'agent_action' && (!block || x.block === block));
  let act = null;
  if (NAV.perms && NAV.perms.wide) { try { act = await api('/v3/api/activity', { ttl: 10000 }); } catch { act = null; } }
  const calls = act ? act.events.slice(0, 40) : [];
  host.innerHTML = `<div class="grid g2" style="align-items:start">
    <div class="card"><h3 style="margin-bottom:10px">Agent requests${block ? ` on ${esc(block)}` : ''}</h3>
      ${items.length ? `<div class="list">${items.map((x) => `<a href="#/p/${enc(p)}/approvals/${enc(x.id)}"><span><b>${esc(x.title)}</b><br><span class="mute small">${esc(x.action_class)} · ${esc(x.requester_label)} · ${ago(x.created)}</span></span>${statusChip(x.status)}</a>`).join('')}</div>`
        : empty('No agent requests', 'When an agent wants to act on this block, its request (preview + approval) shows here and in Approvals.')}</div>
    <div class="card"><h3 style="margin-bottom:10px">Recent MCP tool calls</h3>
      ${act ? (calls.length ? `<div class="list">${calls.map((e) => `<div class="li"><span><b>${esc(e.server.replace(/^cbflow-/, ''))}</b> · <span class="mono">${esc(e.tool)}</span><br><span class="mute small">${esc(when(e.ts))} · ${e.ms ?? '—'} ms</span></span>${e.error ? '<span class="chip sm bad">error</span>' : '<span class="chip sm ok">ok</span>'}</div>`).join('')}</div>` : empty('No agent activity logged yet'))
        : empty('Not shown for your role', 'The host-wide MCP activity log is visible to project-wide roles.')}</div></div>`;
}
async function tabAsk(p, b, d, q, body) { await askPanel(p, b, body); }

// ── approvals inbox ──────────────────────────────────────────────────────
async function pageApprovals(p, q) {
  const tab = q.get('tab') || 'needs';
  await shell(p, 'approvals', [{ t: p, href: `#/p/${enc(p)}` }, { t: 'Approvals' }]);
  const d = await api(`/v3/api/p/${enc(p)}/approvals?tab=${enc(tab)}`, { force: true });
  const tabs = [['needs', 'Needs my approval', d.counts.needs], ['mine', 'My requests', d.counts.mine_pending], ['all', 'All in my scope', null]];
  view.innerHTML = `<div class="head"><div><h1>Approvals</h1><p class="sub">Releases, waivers, sign-offs, access / ownership and agent actions — routed by role; nothing is executed by SmartGrid</p></div>
      <button class="btn" id="newreq">Request access / ownership…</button></div>
    <div class="seg" role="group" aria-label="Approval tabs">${tabs.map(([k, l, n]) => `<button aria-pressed="${tab === k}" data-tab="${k}">${l}${n ? ` <span class="badge">${n}</span>` : ''}</button>`).join('')}</div>
    <div style="margin-top:14px">${d.items.length ? `<div class="tbl-wrap"><table><thead><tr><th>Request</th><th>Kind</th><th>Block</th><th>Requested by</th><th>Waiting for</th><th>Status</th><th>When</th></tr></thead><tbody>
      ${d.items.map((x) => `<tr class="click" data-id="${esc(x.id)}"><td><b>${esc(x.title)}</b><br><span class="mono mute small">${esc(x.id)}</span></td><td><span class="chip sm">${esc(KIND_LABEL[x.kind] || x.kind)}</span>${x.action_class ? `<br><span class="mute small">${esc(x.action_class)}</span>` : ''}</td><td>${esc(x.block || '—')}</td><td>${esc(x.requester_label)}</td>
        <td>${x.status === 'pending' ? esc(x.steps[x.step] || '') + (x.steps.length > 1 ? ` <span class="mute small">step ${x.step + 1}/${x.steps.length}</span>` : '') : esc(x.decided_label || '—')}</td><td>${statusChip(x.status)}${x.can_decide ? ' <span class="chip sm brand">you</span>' : ''}</td><td title="${esc(x.created)}">${ago(x.created)}</td></tr>`).join('')}</tbody></table></div>`
      : empty(tab === 'needs' ? 'Nothing waits for you' : 'No requests', tab === 'needs' ? 'Requests you may decide show here.' : '')}</div>
    <div id="reqform"></div>`;
  view.querySelectorAll('[data-tab]').forEach((b) => b.addEventListener('click', () => setQuery({ tab: b.dataset.tab })));
  view.querySelectorAll('tr[data-id]').forEach((tr) => tr.addEventListener('click', () => { location.hash = `#/p/${enc(p)}/approvals/${enc(tr.dataset.id)}`; }));
  $('#newreq').addEventListener('click', () => accessForm(p, $('#reqform')));
}
function accessForm(p, host) {
  host.innerHTML = `<section class="card" style="margin-top:16px"><h3>Request access or block ownership</h3>
    <form class="form grid g2" id="accf"><label>Kind<select name="kind"><option value="access">Access (a role on ${esc(p)})</option><option value="ownership">Block ownership</option></select></label>
      <label>Person (email)<input name="email" type="email" required value="${esc(ME.user.email)}"></label>
      <label>Role (access)<select name="role">${['engineer', 'full_chip_engineer', 'domain_lead', 'full_chip_lead', 'project_lead', 'project_manager', 'chip_lead'].map((r) => `<option value="${r}">${esc(roleLabel(r))}</option>`).join('')}</select></label>
      <label>Discipline<select name="discipline"><option value="">—</option>${ME.disciplines.map((x) => `<option>${x}</option>`).join('')}</select></label>
      <label>Block (ownership)<input name="block" placeholder="e.g. gcd"></label>
      <label>Note<input name="note" placeholder="why"></label>
      <div class="formerr" id="accerr"></div><div><button class="btn primary" type="submit">File request</button></div></form></section>`;
  $('#accf').addEventListener('submit', async (e) => {
    e.preventDefault(); const f = Object.fromEntries(new FormData(e.target));
    try {
      const r = await post(`/v3/api/p/${enc(p)}/requests`, { kind: f.kind, block: f.kind === 'ownership' ? f.block : '', discipline: f.discipline, payload: { email: f.email, role: f.role, discipline: f.discipline, kind: 'owner', note: f.note } });
      location.hash = `#/p/${enc(p)}/approvals/${enc(r.id)}`;
    } catch (err) { $('#accerr').textContent = err.message; }
  });
}
function prettyPayload(r) {
  const pl = r.payload || {};
  if (r.kind === 'agent_action') {
    return `<div class="facts"><div class="fact"><small>Agent tool</small><b class="mono">${esc((pl.server || '').replace(/^cbflow-/, ''))}.${esc(pl.tool || '')}</b></div><div class="fact"><small>Action class</small><b>${esc(pl.class || '')}</b></div>
      <div class="fact"><small>Tape-out</small><b>${pl.tapeout ? 'yes — Chip Lead only' : 'no'}</b></div><div class="fact"><small>Unix login</small><b>${esc(pl.unix_login || '—')}</b></div></div>
      <h3 style="margin:14px 0 6px">What it would do (preview)</h3><pre class="diff">${diffHtml(typeof pl.preview === 'string' ? pl.preview : JSON.stringify(pl.preview, null, 2))}</pre>
      <h3 style="margin:14px 0 6px">Arguments <span class="mute small">(the approval is bound to their hash)</span></h3><pre class="code">${esc(JSON.stringify(pl.args, null, 2))}</pre>`;
  }
  if (r.kind === 'stage') {
    const e = pl.evidence || {};
    return `<div class="facts"><div class="fact"><small>Discipline</small><b>${esc(pl.board_label || pl.board)}</b></div><div class="fact"><small>Stage</small><b>${esc(pl.stage_label || pl.stage)}</b></div>
      <div class="fact"><small>Phase</small><b>${esc(pl.phase)}</b></div><div class="fact"><small>Re-approval</small><b>${pl.reapproval ? 'yes' : 'no'}</b></div>
      <div class="fact" style="grid-column:1/-1"><small>CBflow evidence at request time</small><b class="mono" style="font-size:12px">${esc(e.label || '—')}${e.at ? ' · ' + esc(when(e.at)) : ''}${e.run ? '<br>' + esc(e.run) : ''}</b></div>
      ${pl.note ? `<div class="fact" style="grid-column:1/-1"><small>Note</small><b>${esc(pl.note)}</b></div>` : ''}</div>
      ${r.block ? `<div class="chips" style="margin-top:12px"><a class="btn" href="#/p/${enc(r.project)}/block/${enc(r.block)}?tab=stages&disc=${enc(pl.board)}&phase=${enc(pl.phase)}&pstage=${enc(pl.stage)}">Open the stage</a></div>` : ''}`;
  }
  const rows = Object.entries(pl).filter(([k]) => !['command', 'result', 'order_warning', 'release'].includes(k) && pl[k] !== '' && pl[k] !== false);
  const rel = pl.release && typeof pl.release === 'object' ? pl.release : null;
  return `<div class="facts">${rows.map(([k, v]) => `<div class="fact"><small>${esc(k.replace(/_/g, ' '))}</small><b>${esc(v === true ? 'yes' : v)}</b></div>`).join('')}</div>
    ${pl.order_warning ? `<div class="warnbox">${esc(pl.order_warning)}</div>` : ''}
    ${pl.command ? `<h3 style="margin:14px 0 6px">Run this (the requester; SmartGrid executes nothing)</h3><pre class="code">${esc(pl.command)}</pre>` : ''}
    ${pl.result ? `<div class="okbox">${esc(pl.result)}</div>` : ''}
    ${rel ? `<h3 style="margin:14px 0 6px">Used by CBflow (single use)</h3><div class="facts">${Object.entries(rel).filter(([, v]) => v).map(([k, v]) => `<div class="fact" style="grid-column:1/-1"><small>${esc(k.replace(/_/g, ' '))}</small><b class="mono" style="font-size:11.5px">${esc(v)}</b></div>`).join('')}</div>` : ''}`;
}
function diffHtml(txt) {
  return String(txt || '').split('\n').map((l) => { const c = /^(\+\+\+|---|@@)/.test(l) ? 'h' : l.startsWith('+') ? 'a' : l.startsWith('-') ? 'd' : ''; return c ? `<span class="${c}">${esc(l)}</span>` : esc(l); }).join('\n');
}
async function pageRequest(p, id) {
  await shell(p, 'approvals', [{ t: p, href: `#/p/${enc(p)}` }, { t: 'Approvals', href: `#/p/${enc(p)}/approvals` }, { t: id }]);
  const r = await api(`/v3/api/p/${enc(p)}/approvals/${enc(id)}`, { force: true });
  view.innerHTML = `<div class="head"><div><h1>${esc(r.title)}</h1><p class="sub"><span class="mono">${esc(r.id)}</span> · ${esc(KIND_LABEL[r.kind] || r.kind)}${r.block ? ` · ${esc(r.block)}` : ''}${r.discipline ? ` · ${esc(r.discipline)}` : ''} · requested by ${esc(r.requester_label)} ${ago(r.created)}</p></div>${statusChip(r.status)}</div>
    <div class="steps">${r.steps_full.map((s, i) => `<div class="stp ${r.status === 'approved' || i < r.step ? 'done' : i === r.step && r.status === 'pending' ? 'cur' : ''}"><small>Step ${i + 1}</small><b>${esc(s.label)}</b></div>`).join('')}</div>
    <div class="grid g2" style="align-items:start;margin-top:14px">
      <section class="card">${prettyPayload(r)}</section>
      <section class="card"><h3 style="margin-bottom:10px">Decision</h3>
        ${r.can_decide ? `<form id="decf" class="form"><label>Reason <span class="mute small">(required to reject)</span><textarea name="reason" rows="3"></textarea></label><div class="formerr" id="decerr"></div>
          <div class="chips"><button class="btn ok" data-d="approve" type="submit">Approve as ${esc(roleLabel(r.as_role))}</button><button class="btn bad" data-d="reject" type="submit">Reject</button></div></form>`
          : `<p class="mute">${r.status === 'pending' ? `Waiting for ${esc((r.steps_full[r.step] || {}).label || '')}.` : `Decided by ${esc(r.decided_label || '—')} ${r.decided_role ? '(' + esc(roleLabel(r.decided_role)) + ')' : ''} ${ago(r.decided_at)}.`}${r.kind === 'agent_action' && r.status === 'approved' ? ` The agent may now proceed with <span class="mono">approval_id=${esc(r.id)}</span> (single use${r.consumed_at ? `; used ${ago(r.consumed_at)}` : ''}).` : ''}${['release', 'signoff', 'waiver'].includes(r.kind) && r.status === 'approved' ? (r.consumed_at ? ` Used by CBflow ${ago(r.consumed_at)} (single use).` : ' The CBflow command above now passes the approval gate (single use).') : ''}</p>`}
        ${r.can_cancel ? '<button class="btn" id="cancelreq">Cancel my request</button>' : ''}
        <h3 style="margin:18px 0 8px">History</h3><div class="feed">${r.events.map((e) => `<div class="li"><b>${esc(e.event.replace(/_/g, ' '))}</b> <span class="mute small">${esc(e.label || '')}${e.role ? ' · ' + esc(roleLabel(e.role)) : ''} · ${ago(e.at)}</span>${e.text ? `<div class="small">${esc(e.text)}</div>` : ''}</div>`).join('')}</div>
        <form id="cmtf" class="form" style="margin-top:10px"><label>Comment<input name="text" required></label><button class="btn" type="submit">Add comment</button></form></section></div>`;
  const dec = $('#decf');
  if (dec) dec.addEventListener('submit', async (e) => {
    e.preventDefault(); const which = e.submitter ? e.submitter.dataset.d : 'approve';
    try { await post(`/v3/api/requests/${enc(id)}/decision`, { decision: which, reason: new FormData(dec).get('reason') }); route(); }
    catch (err) { $('#decerr').textContent = err.message; }
  });
  const c = $('#cancelreq'); if (c) c.addEventListener('click', async () => { try { await post(`/v3/api/requests/${enc(id)}/cancel`, {}); route(); } catch (err) { c.textContent = err.message; } });
  $('#cmtf').addEventListener('submit', async (e) => { e.preventDefault(); try { await post(`/v3/api/requests/${enc(id)}/comment`, { text: new FormData(e.target).get('text') }); route(); } catch { /* */ } });
}

// ── Request… (block page) ────────────────────────────────────────────────
async function openRequest(p, b) {
  const dr = $('#drawer');
  dr.innerHTML = '<div class="body"><div class="skel"></div></div>';
  dr.classList.add('on'); dr.setAttribute('aria-hidden', 'false'); $('#scrim').classList.add('on');
  let f;
  try { f = await api(`/v3/api/p/${enc(p)}/block/${enc(b)}/requestform`); } catch (e) { dr.innerHTML = `<div class="body"><div class="err">${esc(e.message)}</div></div>`; return; }
  dr.innerHTML = `<header><div class="t"><h2>Request… <span class="mute" style="font-weight:400">${esc(b)}</span></h2><div class="mute small">filed into Approvals; routed by role</div></div><button class="iconbtn" id="dclose" aria-label="Close">✕</button></header>
    <div class="body"><form id="rqf" class="form">
      <label>Kind<select name="kind">${BLOCK_PERMS.request ? '<option value="release">Release an exit</option><option value="waiver">Waive a checklist check</option>' : ''}${BLOCK_PERMS.signoff ? '<option value="signoff">Milestone sign-off (Domain Lead → Chip Lead)</option>' : ''}</select></label>
      <label>Phase<select name="phase">${f.phases.map((x) => `<option ${x === f.current_phase ? 'selected' : ''}>${esc(x)}</option>`).join('')}</select></label>
      <label>Exit / milestone<select name="exit"></select></label>
      <div class="mute small" id="rqplan"></div>
      <label>Discipline<select name="discipline">${f.disciplines.map((x) => `<option ${x === 'PD' ? 'selected' : ''}>${x}</option>`).join('')}</select></label>
      <label>Run<select name="run_dir"><option value="">—</option>${f.runs.map((r) => `<option value="${esc(r.run_dir)}">${esc(r.run)}</option>`).join('')}</select></label>
      <div class="k-release"><label class="cb"><input type="checkbox" name="publish"> publish to SmartGrid (Chip Lead approves)</label><label class="cb"><input type="checkbox" name="override"> --override (Chip Lead approves)</label></div>
      <div class="k-waiver" hidden><label>Check id<input name="check" placeholder="TMG-010"></label><label>Reason<input name="reason"></label></div>
      <label>Note<textarea name="note" rows="2"></textarea></label>
      <div class="formerr" id="rqerr"></div><button class="btn primary" type="submit">File request</button></form></div>`;
  const form = $('#rqf');
  const sync = () => {
    const ph = form.phase.value, kind = form.kind.value, plan = f.plan[ph] || [], done = f.released[ph] || [];
    form.exit.innerHTML = plan.map((e) => `<option ${done.includes(e) ? '' : ''}>${esc(e)}</option>`).join('') || '<option value="">(no exits in this phase)</option>';
    $('#rqplan').textContent = `${ph} plan: ${plan.join(' → ') || 'none'} · released: ${done.join(', ') || 'none'}`;
    form.querySelector('.k-release').hidden = kind !== 'release';
    form.querySelector('.k-waiver').hidden = kind !== 'waiver';
  };
  form.phase.addEventListener('change', sync); form.kind.addEventListener('change', sync); sync();
  $('#dclose').addEventListener('click', closeDrawer);
  form.addEventListener('submit', async (e) => {
    e.preventDefault(); const v = Object.fromEntries(new FormData(form));
    try {
      const r = await post(`/v3/api/p/${enc(p)}/requests`, { kind: v.kind, block: b, discipline: v.discipline, payload: { phase: v.phase, exit: v.exit, run_dir: v.run_dir, publish: !!v.publish, override: !!v.override, check: v.check, reason: v.reason, note: v.note } });
      closeDrawer(); location.hash = `#/p/${enc(p)}/approvals/${enc(r.id)}`;
    } catch (err) { $('#rqerr').textContent = err.message; }
  });
}

// ── Team (Chip Lead) ─────────────────────────────────────────────────────
async function pageTeam(p) {
  await shell(p, 'team', [{ t: p, href: `#/p/${enc(p)}` }, { t: 'Team' }]);
  const t = await api(`/v3/api/p/${enc(p)}/team`, { force: true });
  const cell = (b, u) => { const m = t.matrix.find((x) => x.block === b && x.user_id === u.id); return `<td><select class="own" data-b="${esc(b)}" data-u="${u.id}" aria-label="${esc(u.email)} on ${esc(b)}"><option value="">—</option><option value="owner" ${m && m.kind === 'owner' ? 'selected' : ''}>owner</option><option value="member" ${m && m.kind === 'member' ? 'selected' : ''}>member</option></select></td>`; };
  const TECH = t.invitable;                         // the Chip Lead's roles to invite / remove (TECH_ROLES)
  const tech = t.members.filter((u) => u.roles.some((r) => [...TECH, 'chip_lead'].includes(r.role)));
  view.innerHTML = `<div class="head"><div><h1>Team</h1><p class="sub">Only the Chip Lead invites Project Leads, Full Chip Leads / Engineers, Domain Leads and Engineers, and assigns block ownership</p></div></div>
    <div class="grid g2" style="align-items:start">
    <section class="card"><h3 style="margin-bottom:10px">Members <span class="mute small">${t.members.length}</span></h3>
      <div class="tbl-wrap" style="box-shadow:none"><table><thead><tr><th>Person</th><th>Roles</th><th>Status</th><th></th></tr></thead><tbody>
      ${t.members.map((u) => `<tr><td><b>${esc(u.name || '—')}</b><br><span class="mute small">${esc(u.email)}</span></td><td>${u.roles.map((r) => `<span class="chip sm brand">${esc(r.label)}${r.discipline ? ' ' + esc(r.discipline) : ''}${TECH.includes(r.role) ? ` <button class="x" data-rm="${r.membership_id}" title="remove this role" aria-label="remove">×</button>` : ''}</span>`).join(' ')}</td>
        <td><span class="chip sm ${u.status === 'active' ? 'ok' : u.status === 'invited' ? 'warn' : 'idle'}">${esc(u.status)}</span></td><td>${u.roles.every((r) => TECH.includes(r.role)) ? `${u.status === 'active' ? `<button class="btn sm" data-trp="${u.id}">Reset password</button> ` : ''}<button class="btn sm" data-dis="${u.id}" data-en="${u.status === 'disabled' ? 1 : 0}">${u.status === 'disabled' ? 'Enable' : 'Disable'}</button>` : ''}</td></tr>`).join('')}</tbody></table></div>
      <div id="trplink"></div>
      ${t.invites.length ? `<h3 style="margin:14px 0 6px">Open invites</h3><div class="list">${t.invites.map((i) => `<div class="li"><span>${esc(i.email)} · ${esc(roleLabel(i.role))}${i.discipline ? ' ' + esc(i.discipline) : ''}${i.blocks.length ? ' · ' + esc(i.blocks.join(', ')) : ''}</span><span class="mute small">expires ${esc(i.expires.slice(0, 10))}</span></div>`).join('')}</div>` : ''}
      <div class="formerr" id="tmerr"></div></section>
    <section class="card"><h3 style="margin-bottom:10px">Invite</h3><form id="invform" class="form">
      <label>Email<input name="email" type="email" required placeholder="name@company.com"></label>
      <label>Role<select name="role">${t.invitable.map((r) => `<option value="${r}">${esc(roleLabel(r))}</option>`).join('')}</select></label>
      <fieldset class="cbs"><legend>Disciplines <span class="mute small">(at least one for an Engineer / Domain Lead; they see only these)</span></legend>${t.disciplines.map((d) => `<label class="cb"><input type="checkbox" name="disciplines" value="${esc(d)}"> ${esc((t.discipline_labels || {})[d] || d)}</label>`).join('')}</fieldset>
      <fieldset class="cbs"><legend>Blocks to own <span class="mute small">(a Full Chip Lead owns the chip top automatically; full-chip roles see every block)</span></legend>${t.blocks.map((b) => `<label class="cb"><input type="checkbox" name="blocks" value="${esc(b)}"> ${esc(b)}</label>`).join('')}</fieldset>
      <div class="formerr" id="inverr"></div><button class="btn primary" type="submit">Create invite link</button>
      <div id="invlink"></div></form></section></div>
    <div class="sechead"><h2>Block ownership</h2><span class="mute">blocks × people · engineers see only the blocks they own or are members of</span></div>
    ${tech.length ? `<div class="tbl-wrap"><table class="matrix"><thead><tr><th>Block</th>${tech.map((u) => `<th>${esc(u.name || u.email)}<br><span class="mute small">${esc(u.roles.map((r) => r.label + (r.discipline ? ' ' + r.discipline : '')).join(', '))}</span></th>`).join('')}</tr></thead><tbody>
      ${t.blocks.map((b) => `<tr><td><b>${esc(b)}</b></td>${tech.map((u) => cell(b, u)).join('')}</tr>`).join('')}</tbody></table></div>` : empty('No technical members yet', 'Invite people first.')}`;
  view.querySelectorAll('select.own').forEach((s) => s.addEventListener('change', async () => {
    try { await post(`/v3/api/p/${enc(p)}/team/block`, { block: s.dataset.b, user_id: +s.dataset.u, kind: s.value }); s.classList.add('saved'); }
    catch (err) { $('#tmerr').textContent = err.message; }
  }));
  view.querySelectorAll('[data-rm]').forEach((b) => b.addEventListener('click', async () => { try { await post(`/v3/api/p/${enc(p)}/team/remove`, { membership_id: +b.dataset.rm }); route(); } catch (err) { $('#tmerr').textContent = err.message; } }));
  view.querySelectorAll('[data-trp]').forEach((b) => b.addEventListener('click', async () => { try { const r = await post(`/v3/api/p/${enc(p)}/team/reset_password`, { user_id: +b.dataset.trp }); $('#trplink').innerHTML = `<div class="okbox">One-time password-reset link for <b>${esc(r.email)}</b> (valid ${r.expires_days} days):<input class="mono linkbox" readonly value="${esc(r.link)}" onfocus="this.select()"></div>`; } catch (err) { $('#tmerr').textContent = err.message; } }));
  view.querySelectorAll('[data-dis]').forEach((b) => b.addEventListener('click', async () => { try { await post(`/v3/api/p/${enc(p)}/team/disable`, { user_id: +b.dataset.dis, enable: b.dataset.en === '1' }); route(); } catch (err) { $('#tmerr').textContent = err.message; } }));
  $('#invform').addEventListener('submit', async (e) => {
    e.preventDefault(); const fd = new FormData(e.target);
    try {
      const r = await post(`/v3/api/p/${enc(p)}/team/invite`, { email: fd.get('email'), role: fd.get('role'), disciplines: fd.getAll('disciplines'), blocks: fd.getAll('blocks') });
      $('#invlink').innerHTML = `<div class="okbox">One-time link (valid ${r.expires_days} days) — send it to the person:<input class="mono linkbox" readonly value="${esc(r.link)}" onfocus="this.select()"></div>`;
      $('#inverr').textContent = '';
    } catch (err) { $('#inverr').textContent = err.message; }
  });
}

// ── Project settings → Agents ────────────────────────────────────────────
async function pageSettings(p) {
  await shell(p, 'settings', [{ t: p, href: `#/p/${enc(p)}` }, { t: 'Project settings' }, { t: 'Agents' }]);
  const [s, sk] = await Promise.all([api(`/v3/api/p/${enc(p)}/settings`, { force: true }), api('/v3/api/skills', { ttl: 60000 }).catch(() => null)]);
  const a = s.agents, dis = s.can_edit ? '' : 'disabled';
  view.innerHTML = `<div class="head"><div><h1>Agents</h1><p class="sub">How CBflow agents act on ${esc(p)} · set by the Chip Lead</p></div></div>
    <div class="grid g2" style="align-items:start">
    <section class="card"><form id="agf" class="form">
      <fieldset class="modes"><legend>Mode</legend>
        <label class="mode ${a.mode === 'human' ? 'on' : ''}"><input type="radio" name="mode" value="human" ${a.mode === 'human' ? 'checked' : ''} ${dis}><b>Human</b><span>The agent suggests; every write / launch waits for a person (Approvals or chat).</span></label>
        <label class="mode ${a.mode === 'auto' ? 'on' : ''}"><input type="radio" name="mode" value="auto" ${a.mode === 'auto' ? 'checked' : ''} ${dis}><b>Auto</b><span>The agent proceeds on its own for the classes ticked below; everything else still waits.</span></label></fieldset>
      <fieldset class="cbs"><legend>Allowed in Auto</legend>${s.eligible.map((c) => `<label class="cb"><input type="checkbox" name="classes" value="${c.id}" ${a.classes.includes(c.id) ? 'checked' : ''} ${dis}> ${esc(c.label)}</label>`).join('')}</fieldset>
      <fieldset class="cbs"><legend>Never automatic, whatever the mode</legend>${s.never.map((c) => `<label class="cb muted"><input type="checkbox" disabled> ${esc(c.label)}</label>`).join('')}</fieldset>
      <div class="formerr" id="agerr"></div>
      ${s.can_edit ? '<button class="btn primary" type="submit">Save</button>' : '<p class="mute small">Only the Chip Lead changes these settings.</p>'}</form></section>
    <section class="card"><h3 style="margin-bottom:6px">Approval gates on CBflow commands</h3>
      <p class="mute small" style="margin:0 0 10px">What a CBflow command does without an approved request here. <b>warn</b> (default): it proceeds and prints where to ask; <b>enforce</b>: it is refused; <b>off</b>: no check. Test-mode runs are never gated. Process DB: <span class="mono">${esc(s.process_db || '')}</span></p>
      <form id="gatef" class="form">${(s.gate_kinds || []).map((k) => `<label>${esc(k.label)}<select name="${k.id}" ${dis}>${s.gate_modes.map((m) => `<option ${s.gates[k.id] === m ? 'selected' : ''}>${m}</option>`).join('')}</select></label>`).join('')}
        <div class="formerr" id="gateerr"></div>${s.can_edit ? '<button class="btn primary" type="submit">Save gates</button>' : ''}</form></section>
    <section class="card"><h3 style="margin-bottom:10px">Auto-approved recently</h3>
      ${s.auto_recent.length ? `<div class="list">${s.auto_recent.map((x) => `<a href="#/p/${enc(p)}/approvals/${enc(x.id)}"><span><b>${esc(x.title)}</b><br><span class="mute small">${esc(x.action_class)} · ${ago(x.created)}</span></span>${statusChip(x.status)}</a>`).join('')}</div>` : empty('Nothing auto-approved yet')}</section></div>
    ${sk ? `<div class="sechead"><h2>Agents of this install</h2><span class="mute">${sk.agents.length}</span></div><div class="grid g3">${sk.agents.map((x) => `<article class="card"><h3>${esc(x.name)}</h3><p class="sub small" style="display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden">${esc(x.description)}</p><div class="bstats"><span><b>${x.calls}</b> MCP calls</span><span>${x.last ? 'last ' + ago(x.last) : 'not used yet'}</span></div></article>`).join('')}</div>` : ''}`;
  const gf = $('#gatef');
  if (gf) gf.addEventListener('submit', async (e) => {
    e.preventDefault();
    try { await post(`/v3/api/p/${enc(p)}/settings/gates`, { gates: Object.fromEntries(new FormData(gf)) }); route(); }
    catch (err) { $('#gateerr').textContent = err.message; }
  });
  const form = $('#agf');
  form.addEventListener('submit', async (e) => {
    e.preventDefault(); const fd = new FormData(form);
    try { await post(`/v3/api/p/${enc(p)}/settings/agents`, { mode: fd.get('mode'), classes: fd.getAll('classes') }); route(); }
    catch (err) { $('#agerr').textContent = err.message; }
  });
}

// ── Admin (Super Admin; CAD Manager: CAD Member invites) ─────────────────
async function pageAdmin(p) {
  await shell(p, 'admin', [{ t: 'Admin' }]);
  const isAdmin = ME.admin;
  const roleOpts = isAdmin ? ['chip_lead', 'project_manager', 'cad_manager', 'cad_member'] : ['cad_member'];
  const inviteForm = `<section class="card"><h3 style="margin-bottom:10px">Invite</h3><form id="ainv" class="form">
      <label>Email<input name="email" type="email" required></label>
      <label>Role<select name="role">${roleOpts.map((r) => `<option value="${r}">${esc(roleLabel(r))}</option>`).join('')}</select></label>
      ${isAdmin ? `<label>Project <span class="mute small">(Chip Lead / Project Manager)</span><select name="project"><option value="*">— (CAD roles: all projects)</option>${ME.projects.map((x) => `<option>${esc(x)}</option>`).join('')}</select></label>` : ''}
      <div class="formerr" id="ainverr"></div><button class="btn primary" type="submit">Create invite link</button><div id="ainvlink"></div></form></section>`;
  if (!isAdmin) {
    view.innerHTML = `<div class="head"><div><h1>CAD team</h1><p class="sub">CAD Managers invite CAD Members</p></div></div><div class="grid g2">${inviteForm}</div>`;
  } else {
    const [u, ss, au, cli] = await Promise.all([api('/v3/api/admin/users', { force: true }), api('/v3/api/admin/sessions', { force: true }), api('/v3/api/admin/audit', { force: true }), api('/v3/api/admin/cli', { force: true })]);
    view.innerHTML = `<div class="head"><div><h1>Admin</h1><p class="sub">Users, global roles, Chip Lead / PM / CAD assignment, sessions and the audit log</p></div></div>
      <div class="grid g2" style="align-items:start">${inviteForm}
      <section class="card"><h3 style="margin-bottom:10px">Grant a role to an existing user</h3><form id="agrant" class="form">
        <label>User<select name="user_id">${u.users.map((x) => `<option value="${x.id}">${esc(x.email)}</option>`).join('')}</select></label>
        <label>Role<select name="role">${['chip_lead', 'project_manager', 'cad_manager', 'cad_member'].map((r) => `<option value="${r}">${esc(roleLabel(r))}</option>`).join('')}</select></label>
        <label>Project<select name="project"><option value="*">—</option>${u.projects.map((x) => `<option>${esc(x)}</option>`).join('')}</select></label>
        <div class="formerr" id="agerr2"></div><button class="btn" type="submit">Grant</button></form>
        <h3 style="margin:16px 0 6px">roles.json (fallback / export)</h3><button class="btn" id="exp">Preview the diff</button><div id="expout"></div></section></div>
      <div class="sechead"><h2>CBflow command line</h2><span class="mute">one identity: <span class="mono">${esc(cli.identity_db)}</span></span></div>
      <div class="grid g2" style="align-items:start">
      <section class="card"><h3 style="margin-bottom:6px">Access enforcement</h3><p class="mute small" style="margin:0 0 10px">Off = audit only (a denial is logged as would-deny and the command proceeds). The CLI reads these from the identity DB.</p>
        <div class="list">${[['default', 'Default (every project not set below)'], ['framework', 'Framework (flow owners)']].concat(cli.projects.map((x) => [x, x])).map(([k, l]) => { const on = k === 'default' || k === 'framework' ? cli.enforce[k] : cli.enforce.projects[k]; const set = k === 'default' || k === 'framework' || k in cli.enforce.projects; return `<label class="cb"><input type="checkbox" data-enf="${esc(k)}" ${on ? 'checked' : ''}> ${esc(l)} <span class="mute small">${on ? 'enforced' : set ? 'audit only' : 'default'}</span></label>`; }).join('')}</div></section>
      <section class="card"><h3 style="margin-bottom:6px">Role mapping (SmartGrid → CLI)</h3><table><tbody>${cli.mapping.map(([a, b]) => `<tr><td>${esc(a)}</td><td class="mono">${esc(b)}</td></tr>`).join('')}</tbody></table><p class="mute small">The CLI user is the unix login linked below; an unlinked account has no CLI role.</p></section></div>
      <div class="sechead"><h2>Users</h2><span class="mute">${u.users.length}</span></div>
      <div class="tbl-wrap"><table><thead><tr><th>User</th><th>Roles</th><th>Unix login</th><th>Status</th><th></th></tr></thead><tbody>
        ${u.users.map((x) => `<tr><td><b>${esc(x.name || '—')}</b><br><span class="mute small">${esc(x.email)}</span></td>
          <td>${x.roles.map((r) => `<span class="chip sm brand">${esc(r.label)}${r.discipline ? ' ' + esc(r.discipline) : ''}${r.project !== '*' ? ' · ' + esc(r.project) : ''} <button class="x" data-arm="${r.membership_id}" aria-label="remove">×</button></span>`).join(' ') || '<span class="mute small">none</span>'}${x.cli_only ? ' <span class="chip sm warn">CLI only</span>' : ''}${(x.cli_roles || []).length ? `<div class="mute small mono" style="margin-top:4px" title="CBflow CLI roles (core/access.py)">CLI: ${esc(x.cli_roles.join(', '))}</div>` : ''}</td>
          <td><input class="unix" data-u="${x.id}" value="${esc(x.unix_login)}" placeholder="login" size="10"></td><td>${esc(x.status)}</td>
          <td>${x.status === 'active' ? `<button class="btn sm" data-rp="${x.id}" title="one-time password-reset link">Reset password</button> ` : ''}${x.email === ME.user.email ? '' : `<button class="btn sm" data-st="${x.id}" data-to="${x.status === 'disabled' ? 'active' : 'disabled'}">${x.status === 'disabled' ? 'Enable' : 'Disable'}</button>`}</td></tr>`).join('')}</tbody></table></div>
      <div id="rplink"></div>
      <div class="formerr" id="admerr"></div>
      <div class="sechead"><h2>Sessions</h2><span class="mute">${ss.sessions.length}</span></div>
      <div class="tbl-wrap"><table><thead><tr><th>User</th><th>IP</th><th>Signed in</th><th>Last seen</th><th></th></tr></thead><tbody>${ss.sessions.map((x) => `<tr><td>${esc(x.email)}</td><td class="mono">${esc(x.ip)}</td><td>${ago(x.created)}</td><td>${ago(x.last_seen)}</td><td><button class="btn sm" data-rev="${esc(x.id)}">Revoke</button></td></tr>`).join('')}</tbody></table></div>
      <div class="sechead"><h2>Audit log</h2><span class="mute">latest ${au.audit.length}</span></div>
      <div class="tbl-wrap"><table><thead><tr><th>When</th><th>Actor</th><th>Action</th><th>Target</th><th>Detail</th><th>IP</th></tr></thead><tbody>${au.audit.map((x) => `<tr><td title="${esc(x.at)}">${ago(x.at)}</td><td>${esc(x.actor)}</td><td><b>${esc(x.action)}</b></td><td>${esc(x.target)}</td><td class="mono small">${esc(JSON.stringify(x.detail)).slice(0, 160)}</td><td class="mono">${esc(x.ip)}</td></tr>`).join('')}</tbody></table></div>`;
    const err = (m) => { $('#admerr').textContent = m; };
    view.querySelectorAll('[data-arm]').forEach((b) => b.addEventListener('click', async () => { try { await post('/v3/api/admin/membership_remove', { membership_id: +b.dataset.arm }); route(); } catch (e) { err(e.message); } }));
    view.querySelectorAll('[data-st]').forEach((b) => b.addEventListener('click', async () => { try { await post('/v3/api/admin/user_status', { user_id: +b.dataset.st, status: b.dataset.to }); route(); } catch (e) { err(e.message); } }));
    view.querySelectorAll('[data-rp]').forEach((b) => b.addEventListener('click', async () => { try { const r = await post('/v3/api/admin/reset_password', { user_id: +b.dataset.rp }); $('#rplink').innerHTML = `<div class="okbox">One-time password-reset link for <b>${esc(r.email)}</b> (valid ${r.expires_days} days; hand it over yourself — SmartGrid sends no email):<input class="mono linkbox" readonly value="${esc(r.link)}" onfocus="this.select()"></div>`; } catch (e) { err(e.message); } }));
    view.querySelectorAll('[data-rev]').forEach((b) => b.addEventListener('click', async () => { try { await post('/v3/api/admin/session_revoke', { id: b.dataset.rev }); route(); } catch (e) { err(e.message); } }));
    view.querySelectorAll('input.unix').forEach((i) => i.addEventListener('change', async () => { try { await post('/v3/api/admin/unix_login', { user_id: +i.dataset.u, unix_login: i.value }); i.classList.add('saved'); } catch (e) { err(e.message); } }));
    $('#agrant').addEventListener('submit', async (e) => { e.preventDefault(); const f = Object.fromEntries(new FormData(e.target)); try { await post('/v3/api/admin/grant', { user_id: +f.user_id, role: f.role, project: f.project }); route(); } catch (x) { $('#agerr2').textContent = x.message; } });
    view.querySelectorAll('[data-enf]').forEach((c) => c.addEventListener('change', async () => { try { await post('/v3/api/admin/enforce', { scope: c.dataset.enf, on: c.checked }); route(); } catch (e) { err(e.message); } }));
    $('#exp').addEventListener('click', async () => { const d = await api('/v3/api/admin/export_roles', { force: true }); $('#expout').innerHTML = `<pre class="diff">${diffHtml([...d.diff, ...d.notes.map((n) => '# ' + n)].join('\n') || '# roles.json already matches')}</pre><p class="mute small">${esc(d.apply)}</p>`; });
  }
  $('#ainv').addEventListener('submit', async (e) => {
    e.preventDefault(); const f = Object.fromEntries(new FormData(e.target));
    try { const r = await post('/v3/api/admin/invite', { email: f.email, role: f.role, project: f.project || '*' }); $('#ainvlink').innerHTML = `<div class="okbox">One-time link (valid ${r.expires_days} days):<input class="mono linkbox" readonly value="${esc(r.link)}" onfocus="this.select()"></div>`; $('#ainverr').textContent = ''; }
    catch (x) { $('#ainverr').textContent = x.message; }
  });
}

// ── jobs ──────────────────────────────────────────────────────────────────
async function pageJobs(p, q) {
  const f = q.get('f') || 'all';
  await shell(p, 'jobs', [{ t: p, href: `#/p/${enc(p)}` }, { t: 'Jobs' }]);
  const d = await api(`/v3/api/p/${enc(p)}/jobs?filter=${enc(f)}`);
  const tiles = [['all', 'All', ''], ['needs_you', 'Needs you', 'bad'], ['running', 'Running', 'run'], ['failed', 'Failed', 'warn'], ['done', 'Done', 'ok']];
  view.innerHTML = `<div class="head"><div><h1>Jobs</h1><p class="sub">Stage jobs from every RACE DB of ${esc(p)} (latest attempt) · <b>Needs you</b> = failed stages of your (${esc(d.user)}) newest runs</p></div>
      <input class="search" id="jq" placeholder="Filter block, flow, stage, run…" aria-label="Filter jobs"></div>
    <div class="tiles" role="group" aria-label="Job filter">${tiles.map(([k, l, c]) => `<button class="tile ${c}" aria-pressed="${f === k}" data-f="${k}"><span class="n">${d.counts[k]}</span><span class="l">${l}</span></button>`).join('')}</div>
    <div id="jt"></div>`;
  const draw = (needle) => {
    const rows = d.jobs.filter((j) => !needle || `${j.block} ${j.flow} ${j.stage} ${j.run} ${j.owner}`.toLowerCase().includes(needle));
    $('#jt').innerHTML = rows.length ? `<div class="tbl-wrap"><table><thead><tr><th>Status</th><th>Block</th><th>Flow</th><th>Stage</th><th>Run</th><th>Owner</th><th>Ended</th><th class="r">Wall</th><th class="r">Peak mem</th><th>First error</th></tr></thead><tbody>
      ${rows.map((j) => `<tr class="click" data-b="${esc(j.block)}" data-ph="${esc(j.phase)}" data-run="${esc(j.run_dir)}" data-stage="${esc(j.stage)}"><td class="nw">${j.kind === 'failed' ? '<span class="chip sm bad">failed</span>' : j.kind === 'running' ? '<span class="chip sm run">running</span>' : j.kind === 'done' ? '<span class="chip sm ok">done</span>' : `<span class="chip sm idle">${esc(j.status.toLowerCase())}</span>`}${j.needs_you ? ' <span class="chip sm warn">you</span>' : ''}${j.superseded && j.kind === 'failed' ? ' <span class="chip sm idle" title="a newer run of this block / flow exists">superseded</span>' : ''}</td>
        <td><b>${esc(j.block)}</b></td><td>${esc(j.flow)}</td><td class="mono">${esc(j.stage)}</td><td class="mono" style="font-size:11.5px">${esc(j.run)}</td><td>${esc(j.owner)}</td><td class="nw" title="${esc(when(j.end || j.start))}">${ago(j.end || j.start)}</td><td class="r num">${dur(j.wall)}</td><td class="r num">${mem(j.mem_mb)}</td><td class="mute" style="max-width:280px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(j.error)}">${esc(j.error || '')}</td></tr>`).join('')}</tbody></table></div>
      ${d.truncated ? '<p class="mute" style="font-size:12px">Showing the newest 400.</p>' : ''}` : empty('Nothing in this filter', f === 'needs_you' ? 'None of your newest runs has a failed stage.' : '');
    $('#jt').querySelectorAll('tr[data-b]').forEach((tr) => tr.addEventListener('click', () => { location.hash = `#/p/${enc(p)}/block/${enc(tr.dataset.b)}?phase=${enc(tr.dataset.ph)}&run=${enc(tr.dataset.run)}&stage=${enc(tr.dataset.stage)}`; }));
  };
  draw('');
  $('#jq').addEventListener('input', (e) => draw(e.target.value.trim().toLowerCase()));
  view.querySelectorAll('.tile').forEach((x) => x.addEventListener('click', () => setQuery({ f: x.dataset.f === 'all' ? null : x.dataset.f })));
}

// ── releases (project) ────────────────────────────────────────────────────
async function pageReleases(p, q) {
  await shell(p, 'releases', [{ t: p, href: `#/p/${enc(p)}` }, { t: 'Releases' }]);
  const d = await api(`/v3/api/p/${enc(p)}/releases`, { ttl: 30000 });
  if (!d.phases.length) { view.innerHTML = empty('No releases', d.release_path ? 'The release tree has no hierarchy / phases.' : 'project(release,path) is not set.'); return; }
  const ph = q.get('phase') || d.current_phase || d.phases[0].phase;
  const P = d.phases.find((x) => x.phase === ph) || d.phases[0];
  const cls = { full: 'ok', impl: 'warn', signoff: 'run', none: 'idle' };
  const lbl = { full: 'released + signoff', impl: 'impl only', signoff: 'signoff only', none: '—' };
  view.innerHTML = `<div class="head"><div><h1>Releases</h1><p class="sub mono" style="font-size:12px">${esc(d.release_path)}</p></div>
      <div class="seg" role="group" aria-label="Phase">${d.phases.map((x) => `<button aria-pressed="${x.phase === P.phase}" data-ph="${esc(x.phase)}">${esc(x.phase)} · ${x.pct}%</button>`).join('')}</div></div>
    <div class="grid g4" style="margin-bottom:16px">${P.by_exit.map((e) => `<div class="card"><div style="display:flex;justify-content:space-between"><h3>${esc(e.exit)}</h3><span class="num" style="font-weight:700">${e.released}/${P.total_blocks}</span></div><div class="bar" style="margin:8px 0"><i style="width:${P.total_blocks ? (100 * e.released) / P.total_blocks : 0}%;background:var(--brand)"></i></div><span class="mute" style="font-size:12px">${e.full} with full signoff${e.out_of_order ? ` · <span style="color:var(--warn)">${e.out_of_order} out of order</span>` : ''}</span></div>`).join('') || empty('No exits planned in ' + P.phase)}</div>
    ${P.exits.length ? `<div class="tbl-wrap"><table><thead><tr><th>Block</th>${P.exits.map((e) => `<th>${esc(e)}</th>`).join('')}<th class="r">Progress</th></tr></thead><tbody>
      ${d.order.map((b) => { const x = P.blocks[b]; if (!x) return ''; return `<tr class="click" data-b="${esc(b)}"><td style="padding-left:${12 + 18 * (d.depth[b] || 0)}px"><b>${esc(b)}</b></td>${P.exits.map((e) => { const c = x.exits[e]; return `<td><span class="chip sm ${cls[c.state]}" title="${esc([c.flow, c.verdict, c.signoff.length ? 'signoff ' + c.signoff.join('/') : '', c.missing.length ? 'missing ' + c.missing.join('/') : ''].filter(Boolean).join(' · '))}">${lbl[c.state]}${c.order_ok ? '' : ' ⚠'}</span></td>`; }).join('')}<td class="r num">${x.pct}%</td></tr>`; }).join('')}</tbody></table></div>` : ''}`;
  view.querySelectorAll('[data-ph]').forEach((x) => x.addEventListener('click', () => setQuery({ phase: x.dataset.ph })));
  view.querySelectorAll('tr[data-b]').forEach((tr) => tr.addEventListener('click', () => { location.hash = `#/p/${enc(p)}/block/${enc(tr.dataset.b)}?tab=releases`; }));
}

// ── checklists (project) ──────────────────────────────────────────────────
async function pageChecklists(p, q) {
  await shell(p, 'checklists', [{ t: p, href: `#/p/${enc(p)}` }, { t: 'Checklists' }]);
  const d = await api(`/v3/api/p/${enc(p)}/checklists`);
  const m = q.get('m') || '';
  const rows = d.rows.filter((r) => !m || r.milestone === m);
  view.innerHTML = `<div class="head"><div><h1>Checklists</h1><p class="sub">Latest published checklist per phase × milestone × block × flow (tracker.db)</p></div></div>
    <div class="chips" style="margin-bottom:14px"><button class="xchip" aria-pressed="${!m}" data-m="">all</button>${d.milestones.map((x) => `<button class="xchip" aria-pressed="${m === x}" data-m="${esc(x)}">${esc(x)}</button>`).join('')}</div>
    ${rows.length ? `<div class="tbl-wrap"><table><thead><tr><th>Block</th><th>Phase</th><th>Milestone</th><th>Flow</th><th>Verdict</th><th>Passing</th><th class="r">PASS</th><th class="r">FAIL</th><th class="r">WAIVED</th><th class="r">PENDING</th><th class="r">NA / skipped</th><th>Published</th></tr></thead><tbody>
      ${rows.map((r) => `<tr class="click" data-b="${esc(r.block)}"><td><b>${esc(r.block)}</b></td><td>${esc(r.phase)}</td><td>${esc(r.milestone)}</td><td>${esc(r.flow)}</td><td>${chipVerdict(r.verdict)}</td>
        <td style="min-width:120px">${r.pct === null ? '<span class="mute">—</span>' : `<div style="display:flex;align-items:center;gap:8px"><div class="bar" style="flex:1"><i style="width:${r.pct}%;background:${r.pct >= 90 ? 'var(--ok)' : r.pct < 60 ? 'var(--bad)' : 'var(--warn)'}"></i></div><span class="num" style="font-size:12px">${Math.round(r.pct)}%</span></div>`}</td>
        ${['PASS', 'FAIL', 'WAIVED', 'PENDING'].map((s) => `<td class="r num">${r.checks[s] || ''}</td>`).join('')}<td class="r num mute">${(r.checks.NA || 0) + (r.checks.SKIPPED || 0) || ''}</td><td title="${esc(when(r.published_at))}">${ago(r.published_at)}</td></tr>`).join('')}</tbody></table></div>` : empty('Nothing published yet', 'Published runs (cbflow run release … --publish) carry their checklists here.')}`;
  view.querySelectorAll('[data-m]').forEach((x) => x.addEventListener('click', () => setQuery({ m: x.dataset.m || null })));
  view.querySelectorAll('tr[data-b]').forEach((tr) => tr.addEventListener('click', () => { location.hash = `#/p/${enc(p)}/block/${enc(tr.dataset.b)}?tab=checklist`; }));
}

// ── compute ───────────────────────────────────────────────────────────────
async function pageCompute(p) {
  await shell(p, 'compute', [{ t: p, href: `#/p/${enc(p)}` }, { t: 'Compute' }]);
  const d = await api(`/v3/api/p/${enc(p)}/compute`);
  view.innerHTML = `<div class="head"><div><h1>Compute</h1><p class="sub">${d.runs} runs · ${d.running} running · stage wall time and peak memory from the RACE DBs and the tools' .rusage files</p></div></div>
    ${d.by_flow.length ? `<div class="grid g2" style="align-items:start"><div class="card"><h3 style="margin-bottom:12px">Wall time per flow</h3>${barList(d.by_flow.map((f) => ({ label: f.flow, v: f.wall })), { fmtV: (v) => dur(v) })}</div>
      <div class="card"><h3 style="margin-bottom:12px">Peak memory per flow</h3>${barList(d.by_flow.filter((f) => f.peak_mb).map((f) => ({ label: f.flow, v: f.peak_mb, color: 'var(--run)' })), { fmtV: (v) => mem(v) }) || '<p class="mute">No peak memory recorded.</p>'}</div></div>
      <div class="sechead"><h2>Per flow</h2></div><div class="tbl-wrap"><table><thead><tr><th>Flow</th><th class="r">Runs</th><th class="r">Stages</th><th class="r">Wall</th><th class="r">Job time</th><th class="r">Peak mem</th><th class="r">Failed stages</th></tr></thead><tbody>${d.by_flow.map((f) => `<tr><td><b>${esc(f.flow)}</b></td><td class="r num">${f.runs}</td><td class="r num">${f.stages}</td><td class="r num">${dur(f.wall)}</td><td class="r num">${dur(f.cpu)}</td><td class="r num">${mem(f.peak_mb)}</td><td class="r num" style="color:${f.failed ? 'var(--bad)' : 'inherit'}">${f.failed}</td></tr>`).join('')}</tbody></table></div>
      <div class="sechead"><h2>Longest stages</h2></div><div class="tbl-wrap"><table><thead><tr><th>Block</th><th>Flow</th><th>Stage</th><th>Run</th><th class="r">Wall</th><th class="r">Peak mem</th></tr></thead><tbody>${d.longest.map((x) => `<tr><td><b>${esc(x.block)}</b></td><td>${esc(x.flow)}</td><td class="mono">${esc(x.stage)}</td><td class="mono" style="font-size:11.5px">${esc(x.run)}</td><td class="r num">${dur(x.wall)}</td><td class="r num">${mem(x.mem_mb)}</td></tr>`).join('')}</tbody></table></div>`
      : empty('No runs', 'project(race,db_path) holds no RACE DB.')}`;
}

// ── Super Admin "View as" (read-only preview of another person / role) ────
function renderViewAsBar() {
  const bar = $('#viewasbar');
  if (!bar) return;
  if (!ME.view_as) { bar.hidden = true; bar.innerHTML = ''; return; }
  bar.hidden = false;
  bar.innerHTML = `<span><b>Viewing as</b> ${esc(ME.view_as)}</span><span class="mute small">read-only preview — actions are disabled</span><span class="sp"></span>
    <button class="btn sm" id="vaswitch">Switch…</button><button class="btn sm primary" id="vaexit">Exit preview</button>`;
  $('#vaswitch').addEventListener('click', openViewAs);
  $('#vaexit').addEventListener('click', async () => { try { await post('/v3/api/auth/view_as/stop', {}); } catch { /* */ } reloadMe(); });
}
async function reloadMe() {
  ME = await api('/v3/api/auth/me', { force: true });
  cache.clear();
  PROJECTS = null; NAV = {};                     // the project list / nav of the previous identity
  renderAccount();
  location.hash = '#/';
  route();
}
async function openViewAs() {
  let o;
  try { o = await api('/v3/api/auth/view_as/options', { force: true }); } catch (e) { alert(e.message); return; }
  const projs = Object.keys(o.projects);
  const dlg = document.createElement('dialog');
  dlg.className = 'vadlg';
  dlg.innerHTML = `<form method="dialog" id="vaform"><h3>View as…</h3>
    <p class="mute small">See SmartGrid exactly as this person or role would. Read-only: nothing can be approved, requested or changed while previewing.</p>
    <div class="tabs2"><button type="button" class="btn sm on" data-m="role">A role</button><button type="button" class="btn sm" data-m="user">A person</button></div>
    <div id="va-role">
      <label>Role<select name="role">${o.roles.map((r) => `<option value="${r.role}" data-g="${r.global ? 1 : 0}">${esc(r.label)}</option>`).join('')}</select></label>
      <label id="va-proj">Project<select name="project">${projs.map((p) => `<option>${esc(p)}</option>`).join('')}</select></label>
      <label id="va-disc">Discipline<select name="discipline"><option value="" id="va-any">every discipline (no domain)</option>${o.disciplines.map((d) => `<option value="${esc(d)}">${esc((o.discipline_labels || {})[d] || d)}</option>`).join('')}</select></label>
      <div id="va-blocks"><div class="mute small">Blocks assigned</div><div class="blk" id="va-blk"></div></div>
    </div>
    <div id="va-user" hidden>
      <label>Person<select name="user_id">${o.users.map((u) => `<option value="${u.id}">${esc(u.name || u.email)} — ${esc(u.email)}${u.roles.length ? ' (' + esc(u.roles.join(', ')) + ')' : ''}</option>`).join('')}${(o.invited || []).map((v) => `<option value="i:${v.invite_id}">${esc(v.email)} — invited, not signed in yet (${esc(v.role)}${v.discipline ? ' ' + esc(v.discipline) : ''} · ${esc(v.project)}${v.blocks.length ? ' · ' + esc(v.blocks.join(', ')) : ''})</option>`).join('')}${o.users.length || (o.invited || []).length ? '' : '<option value="">no other users or open invites yet</option>'}</select></label>
      <p class="mute small">Invited people are previewed from their invite: exactly what they will see after accepting it.</p>
    </div>
    <div class="formerr" id="vaerr"></div>
    <div class="row"><button type="button" class="btn" id="vacancel">Cancel</button><button type="submit" class="btn primary">Start preview</button></div></form>`;
  document.body.appendChild(dlg);
  let mode = 'role';
  const f = $('#vaform', dlg);
  const sync = () => {
    $('#va-role', dlg).hidden = mode !== 'role'; $('#va-user', dlg).hidden = mode !== 'user';
    const opt = f.role.selectedOptions[0]; const g = opt && opt.dataset.g === '1'; const r = f.role.value;
    $('#va-proj', dlg).hidden = g; $('#va-disc', dlg).hidden = !['domain_lead', 'engineer'].includes(r);
    $('#va-any', dlg).hidden = r === 'domain_lead'; if (r === 'domain_lead' && !f.discipline.value) f.discipline.value = o.disciplines[0];
    $('#va-blocks', dlg).hidden = !['engineer', 'domain_lead'].includes(r);
    $('#va-blk', dlg).innerHTML = (o.projects[f.project.value] || []).map((b) => `<label><input type="checkbox" value="${esc(b)}"> ${esc(b)}</label>`).join('') || '<span class="mute small">no blocks in this project</span>';
  };
  dlg.querySelectorAll('[data-m]').forEach((b) => b.addEventListener('click', () => { mode = b.dataset.m; dlg.querySelectorAll('[data-m]').forEach((x) => x.classList.toggle('on', x === b)); sync(); }));
  f.role.addEventListener('change', sync); f.project.addEventListener('change', sync);
  $('#vacancel', dlg).addEventListener('click', () => dlg.close());
  dlg.addEventListener('close', () => dlg.remove());
  f.addEventListener('submit', async (e) => {
    e.preventDefault();
    const body = mode === 'user' ? (String(f.user_id.value).startsWith('i:') ? { mode: 'invite', invite_id: +f.user_id.value.slice(2) } : { mode, user_id: +f.user_id.value })
      : { mode, role: f.role.value, project: f.project.value, discipline: f.discipline.value, blocks: [...dlg.querySelectorAll('#va-blk input:checked')].map((x) => x.value) };
    try { await post('/v3/api/auth/view_as', body); dlg.close(); reloadMe(); } catch (x) { $('#vaerr', dlg).textContent = x.message; }
  });
  sync();
  dlg.showModal();
}

// ── boot: sign-in first ───────────────────────────────────────────────────
async function boot() {
  const m = location.pathname.match(/^\/invite\/([A-Za-z0-9_-]+)$/);
  if (m) return pageInvite(m[1]);
  try { ME = await api('/v3/api/auth/me', { force: true }); }
  catch (e) { if (e.status === 401) return pageLogin(); view.innerHTML = `<div class="err"><b>Could not load SmartGrid.</b> ${esc(e.message)}</div>`; return; }
  if (location.pathname === '/login') history.replaceState(null, '', '/' + location.hash);
  renderAccount();
  document.addEventListener('click', (e) => { const mnu = $('#acctmenu'); if (mnu && !mnu.hidden && !e.target.closest('#acct')) mnu.hidden = true; });
  route();
}
boot();
