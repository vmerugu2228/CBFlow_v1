#!/usr/bin/env python3
"""cbflow-openip — MCP server of the openip skill (stdio).

Coarse tools over the CBflow IP pool (RTL/utils/oss/ip_pool.py, imported
read-only; the pool is never written here except by the confirmed `maintain`
actions, which call the ip_pool.py CLI). IPs are reused, never edited.

  search    functions matching terms / protocol / role / tier / status, ranked
  show      one IP version: licence, status, silicon tier + evidence, deps, functions, qualification
  propose   a block spec's interfaces / features -> candidate pool functions (+ its existing ips:)
  resolve   dependency closure + filelist + BOM + licence / seal check (write ips.f: confirm)
  audit     licence / status audit + seal integrity of a spec, filelist or the whole pool
  maintain  import / qualify / record / liberty / update / catalog: dry-run preview, confirm runs it
"""
import contextlib
import io
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(HERE)
ROOT = os.path.realpath(os.path.join(SK, '..', '..', '..'))
OSSU = os.path.join(ROOT, 'RTL', 'utils', 'oss')
sys.path[:0] = [os.path.join(ROOT, 'global', 'utils', 'mcp'), OSSU]

from skill_mcp import SkillServer, ToolError, contained, short, confirm_or_preview, CONFIRM_SCHEMA  # noqa: E402
import ip_pool as P  # noqa: E402

srv = SkillServer('cbflow-openip')
CLI = os.path.join(OSSU, 'ip_pool.py')


def _row(r, wide=False):
    a = f"{r['area_um2']:.0f}um2" if r.get('area_um2') else '-'
    f = f"{r['fmax_mhz']:.0f}MHz" if r.get('fmax_mhz') else '-'
    out = f"{r['name']} = {r['family']}@{r['version']} {r['status']} {r['tier']} {r['license']} {a} {f}"
    return out + (f" [{','.join(r['protocols'])}] {r['summary'][:90]}" if wide else f" — {r['summary'][:70]}")


def _evidence(d):
    ev = (d.get('silicon') or {}).get('evidence') or []
    return [f"{e.get('chip')}, {e.get('process')}, {e.get('year')}" for e in ev[:2] if e.get('chip')]


def _rank(rows, terms):
    terms = [t.lower() for t in terms]

    def score(r):            # ip_pool.py cmd_search scoring
        hay = ' '.join([r['name'], r['family'], r['summary'], ' '.join(r['keywords']), ' '.join(r['protocols'])]).lower()
        return sum(3 if t in r['name'] else 2 if t in ' '.join(r['keywords']).lower() else 1
                   for t in terms if t in hay) if terms else 1
    out = [(score(r), r) for r in rows]
    out = [(s, r) for s, r in out if s]
    out.sort(key=lambda x: (-x[0], P.TIERS.index(x[1]['tier']), x[1]['status'] != 'qualified'))
    return [r for _, r in out]


def _filter(rows, a):
    out = []
    for r in rows:
        if a.get('category') and r['category'] != a['category']:
            continue
        if a.get('status') and r['status'] != a['status']:
            continue
        if a.get('tier') and P.TIERS.index(r['tier']) > P.TIERS.index(a['tier']):
            continue
        if a.get('protocol') and not any(p.startswith(a['protocol'] + ':') for p in r['protocols']):
            continue
        if a.get('role') and not any(p.endswith(':' + a['role']) or p.endswith(':both') for p in r['protocols']):
            continue
        out.append(r)
    return out


# ── search ─────────────────────────────────────────────────────────────────
@srv.tool('search', 'Pool functions matching terms (and category / protocol / role / tier-or-better / status), '
          'ranked like `ip_pool.py search`: function = family@version status tier licence area Fmax.',
          {'terms': {'type': 'array', 'items': {'type': 'string'}}, 'category': {'type': 'string'},
           'protocol': {'type': 'string'}, 'role': {'type': 'string'}, 'tier': {'type': 'string'},
           'status': {'type': 'string'}, 'limit': {'type': 'integer', 'description': 'rows (default 12)'}})
def search(a):
    ips = P.all_ips()
    rows = _rank(_filter(P.catalog_rows(ips), a), a.get('terms') or [])
    n = int(a.get('limit') or 12)
    fam = {d['family'] + '@' + d['version']: d for d in ips}
    top = []
    for r in rows[:n]:
        d = fam.get(r['family'] + '@' + r['version'], {})
        e = _evidence(d)
        top.append(_row(r) + (f" | silicon: {e[0]}" if e else '') + (' | HARD' if r['kind'] == 'hard' else ''))
    return {'matches': len(rows), 'rows': top, 'more': max(0, len(rows) - n),
            'note': 'prefer qualified, highest tier; a candidate needs explicit user approval' if rows else
                    'not in the pool — check reference.md wanted / rejected lists, then offer an import'}


# ── show ───────────────────────────────────────────────────────────────────
@srv.tool('show', 'One IP (function or family[@version]): licence, status, silicon tier with evidence, depends, '
          'functions with protocols and qualification (lint / area / Fmax / test / liberty), upstream commit.',
          {'ip': {'type': 'string'}}, required=['ip'])
def show(a):
    n, v = P.split_at(a['ip'])
    try:
        d = P.find_family(n, v)
    except P.PoolError as e:
        raise ToolError(str(e))
    q = (d.get('qualification') or {}).get('functions') or {}
    funcs = []
    for p in d['provides']:
        qs = q.get(p['name'], {})
        syn = qs.get('synth') or qs.get('macro') or {}
        funcs.append({'name': p['name'], 'top': p['top'], 'summary': p['summary'][:120],
                      'protocols': [f"{x['protocol']}:{x['role']}" for x in p.get('protocols', [])],
                      'params': list((p.get('qual') or {}).get('params') or {})[:8],
                      'qual': {k: (qs[k].get('result') if isinstance(qs.get(k), dict) else qs.get(k))
                               for k in ('lint', 'test', 'liberty', 'drc', 'lvs') if k in qs},
                      'area_um2': syn.get('area_um2'), 'fmax_mhz': syn.get('fmax_mhz')})
    seal = P.verify(d['_dir'])
    out = {'family': d['family'], 'version': d['version'], 'category': d['category'], 'kind': d.get('kind', 'soft'),
           'status': d['status'], 'license': d['license']['spdx'], 'per_file_licences': len(d['license'].get('per_file') or []),
           'silicon': d['silicon']['tier'], 'evidence': _evidence(d),
           'depends': [f"{x['family']} {x.get('version', '')}" for x in d.get('depends', [])],
           'functions': funcs, 'files': len(d['filelist']['files']), 'incdirs': len(d['filelist'].get('incdirs') or []),
           'upstream': f"{d['upstream']['url']} @ {d['upstream']['commit'][:12]}", 'seal': 'intact' if not seal else seal[:3],
           'path': short(d['_dir']), 'notes': (d.get('notes') or '')[:300]}
    if d.get('kind') == 'hard':
        out['views'] = {k: len(v) for k, v in (d.get('views') or {}).items()}
    h, secs = srv.store({'ip_yaml': {k: v for k, v in d.items() if k != '_dir'}}, ['ip_yaml'])
    out.update({'handle': h, 'sections': secs})
    return out


# ── propose ────────────────────────────────────────────────────────────────
STOP = {'the', 'and', 'with', 'for', 'from', 'each', 'into', 'over', 'every', 'when', 'mode', 'data', 'test'}
GENERIC = {'register', 'registers', 'access', 'result', 'read', 'back', 'write', 'stream', 'interface', 'port', 'bus',
           'slave', 'master', 'apb', 'apb4', 'axi', 'clock', 'reset', 'control', 'status', 'memory', 'mem', 'sram'}


@srv.tool('propose', 'For a block spec: candidate pool functions per interface (protocol + role) and per feature '
          '(keywords), best tier first, plus the spec\'s existing ips: resolved. Nothing is written.',
          {'spec': {'type': 'string'}, 'per_need': {'type': 'integer', 'description': 'candidates per need (default 3)'}},
          required=['spec'])
def propose(a):
    import yaml
    sp = contained(a['spec'])
    s = yaml.safe_load(open(sp))
    k = int(a.get('per_need') or 3)
    rows = P.catalog_rows(P.all_ips())
    needs = []
    for i in s.get('interfaces') or []:
        proto = i.get('protocol')
        if not proto or proto in ('valid_ready',):
            continue
        # the IP serves the other side of the block's interface
        role = {'slave': 'master', 'master': 'slave'}.get(i.get('mode', ''), '')
        c = [r for r in rows if any(p.split(':')[0] == proto for p in r['protocols'])]
        needs.append({'need': f"interface {i['name']} ({proto} {i.get('mode', '')})",
                      'candidates': [_row(r) for r in _rank(c, [proto])[:k]],
                      'hint': f'a {proto} {role or "peer"}: bridge / interconnect / CDC if the IP side differs'})
    for f in s.get('features') or []:
        words = [w for w in re.findall(r'[a-z][a-z0-9_]{2,}', (f.get('name', '') + ' ' + f.get('desc', '')).lower())
                 if w not in STOP]
        def hits(r):         # words naming the function itself (name / keywords), not its summary
            toks = set(re.findall(r'[a-z0-9]+', (r['name'] + ' ' + ' '.join(r['keywords'])).lower()))
            return sum(1 for w in set(words) if w in toks and w not in GENERIC)
        c = sorted((r for r in rows if hits(r)), key=lambda r: (-hits(r), P.TIERS.index(r['tier']), r['status'] != 'qualified'))
        if c:
            needs.append({'need': f"feature {f['id']} {f.get('name', '')}", 'candidates': [_row(r) for r in c[:k]]})
    existing = []
    if s.get('ips'):
        try:
            order = P.closure([e['ip'] + ('@' + str(e['version']) if e.get('version') else '') for e in s['ips']])
            existing = [f"{d['family']}@{d['version']} {d['license']['spdx']} {d['status']} {d['silicon']['tier']}" for d in order]
        except P.PoolError as e:
            existing = [f'ERROR {e}']
    return {'spec': short(sp), 'block': s.get('block'), 'needs': needs, 'existing_ips_closure': existing,
            'next': 'pick per need (highest tier, qualified, smaller area), add glue; show the list to the user — '
                    'nothing is written before approval; then write ips: in the spec (inst, ip, version, params, connect)'}


# ── resolve ────────────────────────────────────────────────────────────────
@srv.tool('resolve', 'Dependency closure of pool IPs (names with @constraints, or a spec\'s ips:): families in order, '
          'files, licences vs policy, status, seals. With output, writes the filelist (confirm).',
          dict({'ips': {'type': 'array', 'items': {'type': 'string'}}, 'spec': {'type': 'string'},
                'output': {'type': 'string', 'description': 'ips.f to write (inputs/<proj>/<block>/<phase>/ips.f)'}},
               **CONFIRM_SCHEMA))
def resolve(a):
    names = list(a.get('ips') or [])
    if a.get('spec'):
        import yaml
        s = yaml.safe_load(open(contained(a['spec'])))
        names += [e['ip'] + ('@' + str(e['version']) if e.get('version') else '') for e in s.get('ips') or []]
    if not names:
        raise ToolError('give ips or a spec with ips:')
    try:
        order = P.closure(names)
    except P.PoolError as e:
        raise ToolError(str(e))
    fl = P.filelist_of(order)
    pol = P.policy()
    fams = []
    probs = []
    for d in order:
        ids = P.spdx_ids(d['license']['spdx'])
        lic_ok = bool(ids) and all(i in pol['allow'] for i in ids)
        seal = P.verify(d['_dir'])
        fams.append(f"{d['family']}@{d['version']} {d['license']['spdx']} {d['status']} {d['silicon']['tier']}")
        if not lic_ok:
            probs.append(f"{d['family']}: licence {d['license']['spdx']} not allowed")
        if d['status'] != 'qualified':
            probs.append(f"{d['family']}: {d['status']} (needs explicit user approval)")
        if seal:
            probs.append(f"{d['family']}: seal {seal[:2]}")
    out = {'families': fams, 'files': len(fl.files), 'incdirs': len(fl.incdirs), 'defines': fl.defines, 'problems': probs}
    if a.get('output'):
        o = contained(a['output'], must_exist=False)
        pv = confirm_or_preview(a, dict(out, write=short(o)))
        if pv:
            return pv
        P.write_filelist(o, fl, [f'ip_pool resolve {" ".join(names)}',
                                 'families: ' + ', '.join(f'{d["family"]}@{d["version"]}' for d in order)])
        out['written'] = short(o)
    return out


# ── audit ──────────────────────────────────────────────────────────────────
@srv.tool('audit', 'Licence / status audit (policy.yaml) and seal integrity of a spec\'s IPs, a filelist, or the '
          'whole pool (pool=true): problems only, plus counts.',
          {'spec': {'type': 'string'}, 'filelist': {'type': 'string'}, 'pool': {'type': 'boolean'},
           'require_qualified': {'type': 'boolean'}})
def audit(a):
    args = ['audit'] + (['--pool'] if a.get('pool') else ['--spec', contained(a['spec'])] if a.get('spec') else
                        ['--filelist', contained(a['filelist'])] if a.get('filelist') else [])
    if len(args) == 1:
        raise ToolError('give spec, filelist or pool=true')
    if a.get('require_qualified'):
        args.append('--require-qualified')
    r = subprocess.run([sys.executable, CLI] + args, capture_output=True, text=True, timeout=600, cwd=ROOT)
    lines = r.stdout.splitlines()
    bad = [re.sub(r'\s+', ' ', l) for l in lines if 'NOT ALLOWED' in l or 'NOT QUALIFIED' in l or 'rejected' in l]
    fams = [l.split()[0] for l in lines[1:] if l.strip() and not l.startswith('audit:')]
    seals = []
    for fam in fams:
        try:
            d = P.find_family(fam)
        except P.PoolError:
            continue
        pr = P.verify(d['_dir'])
        if pr:
            seals.append(f"{fam}: {pr[:2]}")
    return {'summary': next((l for l in lines if l.startswith('audit:')), (r.stderr or '').strip()[-300:]),
            'problems': bad[:30], 'seal_problems': seals[:20], 'verdict': 'PASS' if r.returncode == 0 and not seals else 'FAIL'}


# ── maintain ───────────────────────────────────────────────────────────────
ACTIONS = {'import': '`ip_pool.py import <recipe>`: fetch upstream (pinned commit), detect the licence, vendor files',
           'qualify': 'plan + launch the CBflow qualification runs (ippool project)',
           'record': 'read the qualification runs into ip.yaml (--force for a qualified version)',
           'liberty': 'hard IPs: check / generate the per-corner timing libraries into the pool',
           'update': 'list newer upstream tags (read-only, network)',
           'catalog': 'rebuild catalog.json, then lint-meta'}


def _compact_out(txt, n=40):
    L = [re.sub(re.escape(ROOT) + '/', '', l) for l in txt.splitlines() if l.strip()]
    return L if len(L) <= n else L[:n // 2] + [f'... {len(L) - n} lines ...'] + L[-n // 2:]


@srv.tool('maintain', 'Pool maintenance: import / qualify / record / liberty / update / catalog. Without confirm: '
          'the dry-run plan (nothing written / launched); confirm=true runs it. update is read-only.',
          dict({'action': {'type': 'string', 'enum': list(ACTIONS)}, 'ip': {'type': 'string', 'description': 'family[@ver] or recipe'},
                'function': {'type': 'string'}, 'force': {'type': 'boolean', 'description': 'record / liberty / import: user-approved'},
                'options': {'type': 'array', 'items': {'type': 'string'}, 'description': 'e.g. ["--period-ns","20"]'}},
               **CONFIRM_SCHEMA), required=['action'])
def maintain(a):
    act = a['action']
    opts = [o for o in a.get('options') or [] if re.fullmatch(r'[-\w.=@,/]+', o)]
    base = [act] + ([a['ip']] if a.get('ip') else []) + (['--function', a['function']] if a.get('function') else []) + opts
    if a.get('force') and act in ('record', 'liberty', 'import'):
        base.append('--force')
    if act == 'update':
        base.append('--check-only')
    if act in ('import', 'qualify', 'record', 'liberty') and not a.get('ip') and '--all' not in opts:
        raise ToolError(f'{act} needs ip (family[@ver] / recipe)')

    def run(args, timeout=3600):
        r = subprocess.run([sys.executable, CLI] + args, capture_output=True, text=True, timeout=timeout, cwd=ROOT)
        return r.returncode, r.stdout + r.stderr
    if act == 'update':
        rc, out = run(base, 900)
        return {'rc': rc, 'new': [l for l in out.splitlines() if l.rstrip().endswith('NEW')], 'output': _compact_out(out, 30)}
    if act in ('qualify', 'record', 'liberty'):
        rc, out = run(base + ['--dry-run'], 600)
        plan = {'rc': rc, 'dry_run': _compact_out(out)}
    elif act == 'import':
        rp = a['ip'] if os.path.isfile(a['ip']) else os.path.join(P.RECIPES, f"{a['ip']}.yaml")
        if not os.path.isfile(rp):
            raise ToolError(f'no recipe {short(rp)} — write it first (template: an existing recipe)')
        r = P.load_yaml(rp)
        plan = {'recipe': short(rp), 'upstream': r.get('upstream'), 'ref': r.get('ref'),
                'license_expect': r.get('license_expect'), 'silicon': (r.get('silicon') or {}).get('tier'),
                'provides': [p.get('name') for p in r.get('provides') or []],
                'note': 'the detected licence is shown after the import; rejected stays out'}
    else:
        plan = {'commands': ['ip_pool.py catalog --rebuild', 'ip_pool.py lint-meta']}
    pv = confirm_or_preview(a, {'action': f"{act}: {ACTIONS[act]}", 'command': 'ip_pool.py ' + ' '.join(base), **plan})
    if pv:
        return pv
    if act == 'catalog':
        rc, out = run(['catalog', '--rebuild'])
        rc2, out2 = run(['lint-meta'])
        return {'rc': [rc, rc2], 'output': _compact_out(out, 6) + _compact_out(out2, 20)}
    rc, out = run(base, 7200)
    h, secs = srv.store({'output': out.splitlines()}, ['output'])
    return {'rc': rc, 'output': _compact_out(out), 'handle': h, 'sections': secs,
            'next': {'import': 'show the detected licence to the user; then qualify', 'qualify': 'runs launched in the '
                     'ippool workarea; record when they finish (log_triage on a failed run)',
                     'record': 'catalog (rebuild + lint-meta)', 'liberty': 'catalog (rebuild + lint-meta)'}.get(act, '')}


if __name__ == '__main__':
    srv.serve()
