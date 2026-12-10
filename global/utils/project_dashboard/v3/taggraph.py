"""Blocks Graph tab: the design hierarchy as a release / library-tag graph.

One node per hierarchy block (its releases in the phase, the highest exit, the
library tag its latest implementation run reads); one edge per child -> parent:
the parent's library tag and which release of the child it carries, judged as

  ok          the tag carries the child's newest implementation release
  old         the child has a newer implementation release in the phase
  stale       the child was re-released after the tag copied it
  missing     the child is not in the tag (or its source is no longer released)
  pv_pending  flag: the tag's gds / cdl of the child come from PNR (no PV yet)

Read-only and data-only (the same files tag_audit.py reads: <release>/<phase>/
<block>/<FLOW>/<tag>/RELEASE_COMPLETE, <lib_tag>/blocks_config.tcl, block/<b>/SOURCE,
the run's setup/user_config.tcl + override_config*.tcl).
"""
import glob
import os
import re

import dash_config
import releases

IMPL_FLOWS = ('ECO', 'PNR', 'SYNTH_PNR')
_TAG_SET = re.compile(r'^\s*set\s+project\(lib_config_tag\)\s+"?([A-Za-z0-9_.-]+)"?', re.M)


def _complete(path):
    rc = os.path.join(path, dash_config.release_name('marker,complete'))
    return os.path.getmtime(rc) if os.path.isfile(rc) else None


def lib_tag_dir(project, tag):
    """A base / combined tag <root>/<tech>/<tag>, else the project tag <root>/<tech>/projects/<p>/<tag>."""
    root = dash_config.project_value(project, 'lib_tag_root') or ''
    tech = dash_config.project_value(project, 'technology') or ''
    if not root or not tech or not tag:
        return ''
    d = os.path.join(root, tech, tag)
    if os.path.isfile(os.path.join(d, 'lib_config.tcl')):
        return d
    return os.path.join(root, tech, 'projects', project, tag)


def tag_blocks(project, tag):
    """{child: {'release', 'pv_release', 'copied'}} from <tag>/blocks_config.tcl."""
    d = lib_tag_dir(project, tag)
    bc = os.path.join(d, 'blocks_config.tcl') if d else ''
    if not bc or not os.path.isfile(bc):
        return {}
    with open(bc, errors='replace') as fh:
        t = fh.read()
    out = {}
    for b, path in re.findall(r'set tech\(block,(\w+),release\)\s+"([^"]*)"', t):
        pv = re.search(r'set tech\(block,%s,pv_release\)\s+"([^"]*)"' % re.escape(b), t)
        src = os.path.join(d, 'block', b, 'SOURCE')
        out[b] = {'release': path, 'pv_release': pv.group(1) if pv else '',
                  'copied': os.path.getmtime(src) if os.path.isfile(src) else 0}
    return out


def _tag_base(project, tag):
    b = os.path.join(lib_tag_dir(project, tag), 'BASE')
    if os.path.isfile(b):
        with open(b) as fh:
            return fh.read().strip()
    return ''


def project_tags(project):
    """The project's own library tags (projects/<p>/<TAG>/lib_config.tcl), natural order."""
    root = dash_config.project_value(project, 'lib_tag_root') or ''
    tech = dash_config.project_value(project, 'technology') or ''
    if not root or not tech:
        return []
    hits = glob.glob(os.path.join(root, tech, 'projects', project, '*', 'lib_config.tcl'))
    nat = lambda s: [int(x) if x.isdigit() else x for x in re.split(r'(\d+)', s)]  # noqa: E731
    return sorted((os.path.basename(os.path.dirname(h)) for h in hits), key=nat)


def run_lib_tag(run_dir):
    """project(lib_config_tag) a run sets (user_config, then the override files: last writer wins)."""
    tag = ''
    files = [os.path.join(run_dir, 'setup', 'user_config.tcl')] + \
        sorted(glob.glob(os.path.join(run_dir, 'setup', 'override_config*.tcl')))
    for f in files:
        try:
            with open(f, errors='replace') as fh:
                m = _TAG_SET.findall(fh.read())
        except OSError:
            continue
        if m:
            tag = m[-1]
    return tag


def _short(rel_root, path):
    try:
        return os.path.relpath(path, rel_root) if rel_root and path.startswith(rel_root) else path
    except ValueError:
        return path


def graph(project, phase, runs, plan):
    """{'phase', 'default_tag', 'tags', 'nodes', 'edges'} — runs = data.run_index(project),
    plan = the phase's exit plan (exit names in order)."""
    hier = {b: dict(spec, children=spec.get('children') or [x for x, sx in dash_config.hierarchy(project).items()
                                                             if sx.get('parent') == b])
            for b, spec in dash_config.hierarchy(project).items()}
    rel_root = dash_config.project_value(project, 'release,path') or ''
    default = dash_config.project_value(project, 'lib_config_tag') or ''
    pdir = os.path.join(rel_root, phase) if rel_root else ''
    nodes, newest = [], {}
    for b, spec in hier.items():
        recs = releases.scan_block(pdir, b, plan) if pdir else []
        done = [e for e in plan if any(x['exit'] == e and not x['variant'] and x['complete'] for x in recs)]
        impl = [(x, _complete(x['path'])) for x in recs if x['flow'] in IMPL_FLOWS and x['complete']]
        impl = [(x, t) for x, t in impl if t]
        if impl:
            newest[b] = max(impl, key=lambda xt: xt[1])
        br = [r for r in runs if r['block'] == b and r['phase'] == phase and r.get('disc') == 'PD']
        br.sort(key=lambda r: r.get('last_end') or r.get('first_start') or '', reverse=True)
        tag, src = '', ''
        for r in br:
            tag = run_lib_tag(r['run_dir']) if r.get('run_dir') else ''
            if tag:
                src = f"run {r['run']}"
                break
        if not tag and spec.get('children'):
            tag, src = default, 'project default'
        nodes.append({'name': b, 'level': spec.get('level', ''), 'parent': spec.get('parent', ''),
                      'children': spec.get('children', []), 'description': spec.get('description', ''),
                      'exit': done[-1] if done else '', 'exits_done': len(done), 'exits_total': len(plan),
                      'releases': [{'flow': x['flow'], 'tag': x['tag'], 'exit': x['exit'], 'variant': x['variant'],
                                    'complete': x['complete'], 'verdict': x['verdict'], 'timestamp': x['timestamp']}
                                   for x in recs],
                      'newest_impl': f"{phase}/{b}/{newest[b][0]['flow']}/{newest[b][0]['tag']}" if b in newest else '',
                      'lib_tag': tag, 'lib_tag_src': src})
    cache, edges = {}, []
    for n in nodes:
        if not n['children']:
            continue
        tag = n['lib_tag']
        if tag not in cache:
            cache[tag] = tag_blocks(project, tag) if tag else {}
        tb = cache[tag]
        for k in n['children']:
            e = {'child': k, 'parent': n['name'], 'tag': tag, 'carries': '', 'state': 'missing', 'note': '',
                 'pv_pending': False}
            ent = tb.get(k)
            if not tag:
                e['note'] = f'{n["name"]} has no library tag'
            elif not ent:
                e['note'] = f'{k} is not in {tag}'
            else:
                e['carries'] = _short(rel_root, ent['release'])
                e['pv_pending'] = ent['pv_release'] == 'PENDING'
                t = _complete(ent['release'])
                if t is None:
                    e['note'] = f'{tag}: source {e["carries"]} is no longer released'
                elif ent['copied'] and t > ent['copied'] + 1:
                    e['state'], e['note'] = 'stale', f'{k} re-released after {tag} copied it — re-add it to a new tag'
                elif k in newest and os.path.realpath(newest[k][0]['path']) != os.path.realpath(ent['release']) \
                        and newest[k][1] > t:
                    nx = newest[k][0]
                    e['state'], e['note'] = 'old', f'newer {k} release in {phase}: {nx["flow"]}/{nx["tag"]}'
                else:
                    e['state'] = 'ok'
                    cph = e['carries'].split('/')[0]
                    if cph != phase:
                        e['note'] = f'carries the {cph} release of {k}'
            edges.append(e)
    tags = []
    for t in project_tags(project):
        tb = cache.get(t)
        if tb is None:
            tb = tag_blocks(project, t)
        tags.append({'tag': t, 'base': _tag_base(project, t), 'default': t == default,
                     'used_by': sorted(n['name'] for n in nodes if n['lib_tag'] == t),
                     'blocks': {b: _short(rel_root, v['release']) for b, v in sorted(tb.items())}})
    return {'phase': phase, 'default_tag': default, 'tags': tags, 'nodes': nodes, 'edges': edges}
