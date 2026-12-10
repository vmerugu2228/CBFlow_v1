#!/usr/bin/env python3
"""cbflow-flow-diagram — MCP server of the flow-diagram skill (stdio).

The diagram is data (<I>/spec/<block>.diagram.yaml) the agent writes; the
tools check it against the house style, render a local preview with the
RTL_SPEC renderer (RTL/utils/oss/block_diagram.py) into the block's workarea,
and regenerate + release it through the RTL_SPEC run (confirm).

  inspect  the block's facts to draw (spec, uarch module tree) + the diagram YAML's figures + style lint
  render   preview: SVG (+ PNG) of every figure into <workarea>/<block>/diagrams, with the lint
  publish  (confirm) RTL_SPEC retrace from gen_collateral1 + run all, in the background
  status   the launched run, the generated diagrams and the SPEC_EXIT release images
"""
import glob
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(HERE)
ROOT = os.path.realpath(os.path.join(SK, '..', '..', '..'))
sys.path[:0] = [os.path.join(ROOT, 'global', 'utils', 'mcp')]

from skill_mcp import SkillServer, ToolError, contained, short, confirm_or_preview, CONFIRM_SCHEMA  # noqa: E402
import cbruns as R  # noqa: E402

srv = SkillServer('cbflow-flow-diagram')
RENDER = os.path.join(ROOT, 'RTL', 'utils', 'oss', 'block_diagram.py')
SPEC_TOOL = os.path.join(ROOT, 'RTL', 'utils', 'oss', 'spec_tool.py')
SPEC = {'spec': {'type': 'string', 'description': 'block spec YAML (inputs/<proj>/<block>/<phase>/spec/<block>.spec.yaml)'}}
KINDS = ('box', 'bus', 'sig', 'ctl', 'label', 'line', 'reg', 'marker')


def _paths(a):
    sp = contained(a['spec'])
    try:
        P = R.spec_paths(sp)
    except R.RunError as e:
        raise ToolError(str(e))
    import yaml
    s = yaml.safe_load(open(sp))
    P['diagram'] = os.path.join(os.path.dirname(sp), f"{s['block']}.diagram.yaml")
    P['out'] = os.path.join(P['WA'], 'diagrams')
    return P, s


def _spec_runs(P):
    rs = [u for u in R.ucs(P['WA'], P['phase'], ['RTL_SPEC']) if u['exists'] and os.path.realpath(
        R.tcl_sets(os.path.join(P['WA'], u['uc'])).get('rtl_spec(input,spec)', '') or '/-') == os.path.realpath(P['spec'])]
    return sorted(rs, key=lambda u: os.path.getmtime(os.path.join(P['WA'], u['run_dir'])))


# ── style lint ─────────────────────────────────────────────────────────────
def _segs(pts):
    return list(zip(pts, pts[1:]))


def lint(fig):
    W, H = fig.get('size', [900, 700])
    issues = []
    boxes, labels, lines = [], [], []
    for i, it in enumerate(fig.get('items') or []):
        kind = next((k for k in KINDS if k in it), None)
        tag = f"#{i} {kind or '?'}" + (f" '{it.get('title') or it.get('text')}'" if it.get('title') or it.get('text') else '')
        if not kind:
            issues.append(f'ERROR {tag}: unknown item {list(it)[:3]} (renderer stops)')
            continue
        if any(k in it for k in ('color', 'colour', 'fill', 'stroke')) or re.search(r'#[0-9a-fA-F]{3,6}\b', json.dumps(it)):
            issues.append(f'ERROR {tag}: colour — the house style is black and white')
        v = it[kind]
        pts = []
        if kind in ('box', 'reg'):
            x, y, w, h = v
            boxes.append((tag, x, y, w, h))
            pts = [(x, y), (x + w, y + h)]
            if kind == 'box' and not it.get('title'):
                issues.append(f'WARN {tag}: box without a title')
        elif kind in ('bus', 'sig', 'ctl'):
            pts = [tuple(p) for p in v]
            lines.append((tag, pts))
            for (x1, y1), (x2, y2) in _segs(pts):
                if x1 != x2 and y1 != y2:
                    issues.append(f'WARN {tag}: diagonal segment ({x1},{y1})-({x2},{y2}) — keep lines orthogonal')
                    break
        elif kind == 'label':
            pts = [tuple(v)]
            labels.append((tag, v[0], v[1]))
        elif kind == 'line':
            pts = [(v[0], v[1]), (v[2], v[3])]
        elif kind == 'marker':
            pts = [tuple(v)]
        for x, y in pts:
            if x < 0 or y < 0 or x > W or y > H:
                issues.append(f'WARN {tag}: ({x},{y}) outside the {W}x{H} canvas')
                break
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i], boxes[j]
            ox = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
            oy = min(a[2] + a[4], b[2] + b[4]) - max(a[2], b[2])
            inside = (a[1] <= b[1] and a[2] <= b[2] and a[1] + a[3] >= b[1] + b[3] and a[2] + a[4] >= b[2] + b[4]) or \
                     (b[1] <= a[1] and b[2] <= a[2] and b[1] + b[3] >= a[1] + a[3] and b[2] + b[4] >= a[2] + a[4])
            if ox > 2 and oy > 2 and not inside:
                issues.append(f'WARN {a[0]} overlaps {b[0]}')

    def near(pts, d=45):
        for (x1, y1), (x2, y2) in _segs(pts) or [(pts[0], pts[0])]:
            for _, lx, ly in labels:
                if min(x1, x2) - d <= lx <= max(x1, x2) + d and min(y1, y2) - d <= ly <= max(y1, y2) + d:
                    return True
        return False
    unl = [t for t, p in lines if not near(p)]
    if unl:
        issues.append(f'WARN {len(unl)} line(s) without a label nearby (every line labelled): ' + ', '.join(unl[:6]))
    if not fig.get('title'):
        issues.append('WARN figure without a title (caption)')
    return issues


# ── inspect ────────────────────────────────────────────────────────────────
@srv.tool('inspect', 'The facts to draw (spec interfaces / memories / ports, uarch.md module tree lines) and the '
          'diagram YAML: figures, item counts, style lint (B&W, orthogonal, labelled, overlaps, canvas).',
          SPEC, required=['spec'])
def inspect(a):
    P, s = _paths(a)
    up = os.path.join(P['I'], 'spec', 'uarch.md')
    tree = []
    if os.path.isfile(up):
        t = open(up, errors='replace').read()
        m = re.search(r'(?ms)^#+[^\n]*(module tree|hierarch)[^\n]*\n(.*?)(?=^#+ )', t, re.I)
        if m:
            tree = [l.rstrip() for l in m.group(2).splitlines() if l.strip() and not l.strip().startswith('```')][:30]
    facts = {'block': s['block'], 'description': (s.get('description') or '').strip()[:300],
             'interfaces': [f"{i['name']}: {i.get('protocol')} {i.get('mode', '')}" for i in s.get('interfaces') or []],
             'memories': sorted({f"{m['macro']} x{sum(1 for x in s['memories'] if x['macro'] == m['macro'])}"
                                 for m in s.get('memories') or []}),
             'clocks': [c['port'] for c in s.get('clocks', [])], 'ports': len(s['ports']),
             'ips': [e.get('ip') for e in s.get('ips') or []], 'uarch_module_tree': tree or 'no module tree section in uarch.md'}
    out = {'facts': facts, 'diagram': short(P['diagram'])}
    if not os.path.isfile(P['diagram']):
        refs = sorted(glob.glob(os.path.join(ROOT, 'inputs', '*', '*', '*', 'spec', '*.diagram.yaml')))
        out.update({'exists': False, 'reference_diagrams': [short(r) for r in refs][:4],
                    'next': 'write the YAML (start from a reference; facts only — never invent blocks or signals)'})
        return out
    import yaml
    try:
        d = yaml.safe_load(open(P['diagram'])) or {}
    except yaml.YAMLError as e:
        raise ToolError(f'YAML error: {str(e)[:400]}')
    figs = []
    for f in d.get('figures') or []:
        cnt = {}
        for it in f.get('items') or []:
            k = next((k for k in KINDS if k in it), '?')
            cnt[k] = cnt.get(k, 0) + 1
        figs.append({'name': f.get('name'), 'title': f.get('title'), 'size': f.get('size'), 'items': cnt, 'lint': lint(f)[:15]})
    out.update({'exists': True, 'figures': figs or 'no figures', 'next': 'render(spec) to preview'})
    return out


# ── render ─────────────────────────────────────────────────────────────────
@srv.tool('render', 'Preview: render every figure (+ the port symbol) with the RTL_SPEC renderer into '
          '<workarea>/<block>/diagrams (png=true also makes PNGs to Read). Returns files and the style lint.',
          dict(SPEC, png={'type': 'boolean', 'description': 'also write PNGs (qlmanage) for a visual check'}),
          required=['spec'])
def render(a):
    P, s = _paths(a)
    os.makedirs(P['out'], exist_ok=True)
    sj = os.path.join(P['out'], 'spec.json')
    r = subprocess.run([sys.executable, SPEC_TOOL, 'check', '--spec', P['spec'], '-o', sj, '--report',
                        os.path.join(P['out'], 'spec_check.rpt')], capture_output=True, text=True, timeout=300)
    if r.returncode or not os.path.isfile(sj):
        raise ToolError('spec check failed: ' + (r.stderr or r.stdout)[-500:])
    args = [sys.executable, RENDER, '--spec', sj, '--out', P['out']] + \
        (['--diagram', P['diagram']] if os.path.isfile(P['diagram']) else [])
    r = subprocess.run(args, capture_output=True, text=True, timeout=300)
    if r.returncode:
        raise ToolError('render failed: ' + (r.stderr or r.stdout)[-600:])
    svgs = re.findall(r'^\s+(\S+\.svg)$', r.stdout, re.M)
    out = {'svg': [f"{short(p)} ({os.path.getsize(p) // 1024} KB)" for p in svgs]}
    if a.get('png') and svgs:
        pd = os.path.join(P['out'], 'png')
        os.makedirs(pd, exist_ok=True)
        subprocess.run(['qlmanage', '-t', '-s', '1400', '-o', pd] + svgs, capture_output=True, text=True, timeout=120)
        out['png'] = [short(p) for p in sorted(glob.glob(os.path.join(pd, '*.png')))]
    if os.path.isfile(P['diagram']):
        import yaml
        d = yaml.safe_load(open(P['diagram'])) or {}
        out['lint'] = {f.get('name'): lint(f)[:10] for f in d.get('figures') or []}
    out['next'] = 'Read a PNG to check the layout; when clean, publish(spec) regenerates it in RTL_SPEC'
    return out


# ── publish ────────────────────────────────────────────────────────────────
@srv.tool('publish', 'Regenerate the diagrams as design collateral: the block\'s RTL_SPEC run for this spec retraced '
          'from gen_collateral1 + run all (or created), in the background. Confirm needed.',
          dict(SPEC, uc={'type': 'string', 'description': 'RTL_SPEC user config (default: the one reading this spec)'},
               **CONFIRM_SCHEMA), required=['spec'])
def publish(a):
    P, s = _paths(a)
    if a.get('uc'):
        uc = a['uc']
    else:
        rs = _spec_runs(P)
        cand = [u for u in R.ucs(P['WA'], P['phase'], ['RTL_SPEC']) if os.path.realpath(
            R.tcl_sets(os.path.join(P['WA'], u['uc'])).get('rtl_spec(input,spec)', '') or '/-') == os.path.realpath(P['spec'])]
        if not cand:
            raise ToolError(f'no RTL_SPEC user config of {P["phase"]} reads {short(P["spec"])} in {short(P["WA"])}')
        uc = (rs[-1] if rs else cand[0])['uc']
    rd = R.run_dir(P['WA'], R.tcl_sets(os.path.join(P['WA'], uc)))
    step = {'uc': uc}
    if os.path.isdir(rd) and 'gen_collateral1' in dict(R.status(rd)):
        step['from'] = 'gen_collateral1'
    try:
        planned = R.plan(P['WA'], [[step]])
    except R.RunError as e:
        raise ToolError(str(e))
    rel = f"cbflow run release --from-run {short(rd)} --node release_data1 --publish"
    pv = confirm_or_preview(a, {'runs': planned, 'then (user)': rel,
                                'shows on': 'SmartGrid published run -> Diagrams tab (SPEC_EXIT images/)'})
    if pv:
        return pv
    st = R.launch(P['WA'], P['out'], 'diagram_' + time.strftime('%Y%m%d_%H%M%S'), planned, a['reason'])
    return {'status': 'started', 'label': st['label'], 'log': short(st['log']), 'run': os.path.basename(rd),
            'next': f'status(spec) until DONE; publishing is the user\'s command: {rel}'}


# ── status ─────────────────────────────────────────────────────────────────
@srv.tool('status', 'The launched RTL_SPEC chain, the diagrams its gen_collateral1 generated, and the images in '
          'the SPEC_EXIT release.', SPEC, required=['spec'])
def status(a):
    P, s = _paths(a)
    ch = R.chain_state(P['out'])
    out = {'chain': ch and {k: ch[k] for k in ('label', 'verdict', 'runs', 'log_tail')}}
    rs = _spec_runs(P)
    if rs:
        rd = os.path.join(P['WA'], rs[-1]['run_dir'])
        nr = R.node_results(rd, ['gen_collateral1', 'release_data1'])
        gen = sorted(glob.glob(os.path.join(rd, 'work', 'RTL_SPEC', 'gen_collateral1', 'outputs', 'diagrams', '*.svg')))
        out['run'] = {'dir': short(rd), 'nodes': nr,
                      'generated': [f"{os.path.basename(g)} {time.strftime('%m-%d %H:%M', time.localtime(os.path.getmtime(g)))}"
                                    for g in gen],
                      'diagram_yaml_newer': os.path.isfile(P['diagram']) and bool(gen) and
                      os.path.getmtime(P['diagram']) > min(os.path.getmtime(g) for g in gen)}
    relp = R.project_cfg(P['project']).get('release,path', '')
    imgs = sorted(glob.glob(os.path.join(relp, P['phase'], P['block'], 'RTL_SPEC', 'SPEC_EXIT', 'images', '*.svg')))
    out['release_images'] = [os.path.basename(i) for i in imgs]
    return out


if __name__ == '__main__':
    srv.serve()
