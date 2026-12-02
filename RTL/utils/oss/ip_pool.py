#!/usr/bin/env python3
# =============================================================================
# ip_pool.py — CBflow open-source soft-IP pool (CBflow_clone/ip_pool/)
#
#   ip_pool.py catalog [--rebuild] [--json]          list (and regenerate catalog.json)
#   ip_pool.py search <terms...> [--category C] [--protocol P] [--role R]
#                     [--tier proven|gray|fpga|none] [--status S]
#   ip_pool.py show <family|function>[@version]
#   ip_pool.py import <recipe> [--ref <tag|sha>] [--force]
#   ip_pool.py qualify <family>[@version] [--only lint|synth|test] [--period-ns N]
#   ip_pool.py resolve <function|family>[@ver] ... [-o out.f] [--json]
#   ip_pool.py update [<family>|--all] --check-only    newer upstream tags than the pool's
#   ip_pool.py audit (--filelist F | --spec S | --pool) [--bom out.json] [--require-qualified]
#   ip_pool.py lint-meta                              schema + licence files + size checks
#
# Hard IPs (recipe `kind: hard`, category analog: layout macros with GDS / LEF / SPICE /
# Verilog model / Liberty views) are vendored as views/<kind>/ and qualified by DRC / LVS /
# model compile instead of lint / synth — see ip_pool_hard.py.
#
# Layout: ip_pool/<category>/<family>/<version>/{ip.yaml, LICENSE*, rtl/, qual/, spec/},
# recipes/<family>.yaml (how to import), policy.yaml (licences), schema/*.json.
# A family is one vendored upstream tree; its `provides` list holds the instantiable
# functions (catalog rows). Version directories are immutable once qualified.
#
# Licences: only policy.yaml `allow` (permissive) is admitted. Detection reads every
# LICENSE / COPYING file (text fingerprints) and the SPDX header / banner of every
# vendored file; denied, unknown or ambiguous -> refused, never assumed from the recipe.
# Qualification (in the CBflow open-source tool container): slang + verilator lint,
# yosys (read_slang) synthesis on the sky130 slow-corner library + OpenSTA area / Fmax,
# and the recipe's test; `qualified` only when every gate of every function passes.
# =============================================================================

import argparse
import datetime
import fnmatch
import glob
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from filelist import Filelist, read_filelist, write_filelist   # noqa: E402
import ip_pool_hard as hard                                    # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))   # CBFLOW_ROOT
POOL = os.environ.get('CBFLOW_IP_POOL', os.path.join(ROOT, 'ip_pool'))
RECIPES = os.path.join(POOL, 'recipes')
WORK = os.path.join(POOL, '.work')                   # scratch (git-ignored)
OSS = os.path.join(ROOT, 'global', 'bin', 'cbflow-oss')
TIERS = ['proven', 'gray', 'fpga', 'none']
LICENSE_GLOBS = ['LICENSE*', 'LICENCE*', 'COPYING*', 'NOTICE*', 'COPYRIGHT*']
SV_EXT = ('.sv', '.svh', '.v', '.vh')
# qualification library (sky130 hd, the project slow signoff corner)
QUAL_LIB_TAG = os.environ.get('CBFLOW_IP_QUAL_LIBTAG',
                              '/Users/vmerugu/eda/lib_tags/skywater_130nm/OSS5')
QUAL_LIB = 'stdcell/lib/hd/svt_ss_1p60v_100c_sky130_fd_sc_hd__ss_100C_1v60.lib'
QUAL_DONT_USE = ('sky130_fd_sc_hd__clkbuf* sky130_fd_sc_hd__clkinv* sky130_fd_sc_hd__clkdlybuf* '
                 'sky130_fd_sc_hd__dlygate* sky130_fd_sc_hd__dlymetal* sky130_fd_sc_hd__lpflow_* '
                 'sky130_fd_sc_hd__probe* sky130_fd_sc_hd__macro_sparecell')


class PoolError(Exception):
    pass


def die(msg):
    sys.exit(f'ip_pool: ERROR: {msg}')


def now():
    return datetime.datetime.now().strftime('%Y-%m-%d')


def load_yaml(p):
    with open(p) as fh:
        return yaml.safe_load(fh)


def dump_yaml(p, d):
    with open(p, 'w') as fh:
        yaml.safe_dump(d, fh, sort_keys=False, width=110, allow_unicode=True)


def policy():
    return load_yaml(os.path.join(POOL, 'policy.yaml'))


def validate(doc, schema_name, what):
    import jsonschema
    sch = json.load(open(os.path.join(POOL, 'schema', schema_name)))
    errs = sorted(jsonschema.Draft202012Validator(sch).iter_errors(doc), key=lambda e: list(e.path))
    return [f'{what}: {"/".join(str(x) for x in e.path) or "<root>"}: {e.message}' for e in errs]


# ── versions ─────────────────────────────────────────────────────────────────
# a version number at a word start (CF_TMR32-v2.1.0 -> 2.1.0, not the 32 of the name)
_SEMVER = re.compile(r'(?:^|[^A-Za-z0-9])v?(\d+)(?:\.(\d+))?(?:\.(\d+))?')


def vkey(v):
    """semver tuple + commit date (0.0.0-<yyyymmdd>-g<sha> versions order by date)"""
    m = _SEMVER.search(v or '')
    sem = tuple(int(x or 0) for x in m.groups()) if m else (-1, -1, -1)
    d = re.search(r'-(\d{8})-g[0-9a-f]+', v or '')
    return sem + (int(d.group(1)) if d else 0,)


def vmatch(v, constraint):
    """constraint: '' / '*' / exact / '>=a.b' / '<a.b' / space-separated ranges"""
    if not constraint or constraint == '*':
        return True
    for c in constraint.split():
        m = re.match(r'(>=|<=|>|<|==|=)?(.+)', c)
        op, want = (m.group(1) or '=='), m.group(2)
        a, b = vkey(v), vkey(want)
        ok = {'>=': a >= b, '<=': a <= b, '>': a > b, '<': a < b, '==': a == b or v == want,
              '=': a == b or v == want}[op]
        if not ok:
            return False
    return True


def norm_version(ref, sha, date):
    """tag -> its version part (CF_UART-v2.0.2 -> v2.0.2); a commit -> 0.0.0-<date>-g<sha12>"""
    if ref and not re.fullmatch(r'[0-9a-f]{7,40}', ref):
        m = re.search(r'v?\d+\.\d+(?:\.\d+)?\S*$', ref)
        if m:
            return m.group(0)
    return f'0.0.0-{date.replace("-", "")}-g{sha[:12]}'


# ── git ──────────────────────────────────────────────────────────────────────
def git(*args, cwd=None, check=True):
    r = subprocess.run(['git'] + list(args), cwd=cwd, capture_output=True, text=True)
    if check and r.returncode:
        raise PoolError(f'git {" ".join(args)}: {r.stderr.strip()[:400]}')
    return r.stdout


def remote_tags(url):
    tags = {}
    for line in git('ls-remote', '--tags', url).splitlines():
        sha, ref = line.split('\t')
        name = ref[len('refs/tags/'):]
        if name.endswith('^{}'):
            tags[name[:-3]] = sha                    # peeled (commit) sha wins
        else:
            tags.setdefault(name, sha)
    return tags


def latest_tag(url, pattern):
    rx = re.compile(pattern or r'^v?\d+\.\d+\.\d+$')
    tags = [t for t in remote_tags(url) if rx.search(t)]
    if not tags:
        return None
    return max(tags, key=vkey)


def fetch(url, ref, dest, submodules=False):
    """shallow checkout of one ref (tag, branch or sha) -> commit sha (submodules: pinned
    by the superproject, checked out recursively)"""
    os.makedirs(dest, exist_ok=True)
    git('init', '-q', cwd=dest)
    git('remote', 'add', 'origin', url, cwd=dest, check=False)
    r = subprocess.run(['git', 'fetch', '-q', '--depth', '1', 'origin', ref], cwd=dest,
                       capture_output=True, text=True)
    if r.returncode:                                 # some servers refuse sha fetches at depth 1
        git('fetch', '-q', 'origin', cwd=dest)
        git('checkout', '-q', ref, cwd=dest)
    else:
        git('checkout', '-q', 'FETCH_HEAD', cwd=dest)
    if submodules:
        git('submodule', 'update', '-q', '--init', '--recursive', '--depth', '1', cwd=dest)
    return git('rev-parse', 'HEAD', cwd=dest).strip()


# ── licences ─────────────────────────────────────────────────────────────────
def _norm(t):
    return re.sub(r'\s+', ' ', t).lower()


def detect_text(text, pol):
    t = _norm(text)
    for fp in pol['fingerprints']:
        if all(_norm(p) in t for p in fp['all']):
            return fp['spdx']
    return None


_SPDX = re.compile(r'SPDX-License-Identifier:\s*([A-Za-z0-9.\-+ ()]+?)\s*(?:\*/|$)', re.M)


def spdx_ids(expr):
    return [x for x in re.split(r'\s+(?:AND|OR|WITH)\s+|[()]', expr or '') if x.strip()]


def licence_check(root, files, pol):
    """-> (spdx expression, licence files, detected_by, per_file {path: spdx}, problems)"""
    allow, deny = set(pol['allow']), set(pol['deny'])
    lic_files, found, problems, by = [], [], [], []
    for g in LICENSE_GLOBS:
        for p in sorted(glob.glob(os.path.join(root, g))):
            if os.path.isfile(p):
                lic_files.append(os.path.relpath(p, root))
                s = detect_text(open(p, errors='replace').read(), pol)
                if s:
                    found.append(s)
                elif not os.path.basename(p).upper().startswith(('NOTICE', 'COPYRIGHT')):
                    problems.append(f'{os.path.relpath(p, root)}: licence text not recognised')
    if found:
        by.append('license-text')
    per_file = {}
    for f in files:
        if f.lower().endswith(hard.BINARY):          # layout / images: no headers to read
            continue
        try:
            head = ''.join(open(os.path.join(root, f), errors='replace').readlines()[:80])
        except OSError:
            continue
        m = _SPDX.search(head)
        if m:
            ids = spdx_ids(m.group(1))
            per_file[f] = m.group(1).strip()
            for i in ids:
                if i not in allow:
                    problems.append(f'{f}: SPDX {m.group(1).strip()} not allowed')
        for b in pol['deny_banners']:
            if b.lower() in head.lower():
                problems.append(f'{f}: banner "{b}"')
        if not m:
            s = detect_text(head, pol)
            if s and s not in allow:
                problems.append(f'{f}: header licence {s}')
            elif s:                                 # a permissive licence stated in the banner
                per_file[f] = s
                if 'header-text' not in by:
                    by.append('header-text')
    if per_file and any(_SPDX.search(''.join(open(os.path.join(root, f), errors='replace').readlines()[:80]))
                        for f in per_file):
        by.append('spdx-header')
    ids = sorted(set(found) | {i for v in per_file.values() for i in spdx_ids(v)})
    for i in ids:
        if i in deny or any(i.startswith(d) for d in deny):
            problems.append(f'licence {i} is denied by policy.yaml')
        elif i not in allow:
            problems.append(f'licence {i} is not in the allow list')
    if not ids:
        problems.append('no licence detected (no LICENSE text recognised, no SPDX headers)')
    # only keep per-file entries that differ from the repo licence
    repo = set(found)
    per_file = {k: v for k, v in per_file.items() if set(spdx_ids(v)) - repo}
    return ' AND '.join(ids), lic_files, by, per_file, problems


# ── vendoring ────────────────────────────────────────────────────────────────
def _glob_rel(root, pattern):
    return [os.path.relpath(p, root) for p in glob.glob(os.path.join(root, pattern), recursive=True)
            if os.path.isfile(p)]


def select_files(root, include, exclude):
    sel = set()
    for g in include:
        sel |= set(_glob_rel(root, g))
    for g in exclude or []:
        sel = {f for f in sel if not fnmatch.fnmatch(f, g)}
    return sorted(sel)


def _pkg_first(files):
    return sorted(files, key=lambda f: (0 if re.search(r'_pkg\.s?v$', f) else 1))


BENDER_ACTIVE = {'rtl', 'asic', 'synthesis'}        # the targets a CBflow ASIC build sets


def bender_target(expr, active):
    """evaluate a Bender target expression: name | all(..) | any(..) | not(..) | '*'"""
    toks = re.findall(r'[A-Za-z_][\w\-]*|\*|[(),]', expr)
    pos = 0

    def parse():
        nonlocal pos
        t = toks[pos]
        pos += 1
        if t in ('all', 'any', 'not') and pos < len(toks) and toks[pos] == '(':
            pos += 1
            args = []
            while toks[pos] != ')':
                args.append(parse())
                if toks[pos] == ',':
                    pos += 1
            pos += 1
            return all(args) if t == 'all' else any(args) if t == 'any' else not args[0]
        return t == '*' or t in active
    return parse() if toks else True


def bender_filelist(root, targets):
    """sources of Bender.yml (the package itself, not its dependencies) for the ASIC targets"""
    b = load_yaml(os.path.join(root, 'Bender.yml'))
    active = BENDER_ACTIVE | set(targets or [])
    files, incdirs, defines = [], [], {}
    for d in b.get('export_include_dirs') or []:
        incdirs.append(d)

    def walk(entries):
        for e in entries or []:
            if isinstance(e, str):
                files.append(e)
            elif isinstance(e, dict):
                if 'target' in e and not bender_target(str(e['target']), active):
                    continue
                for d in e.get('include_dirs') or []:
                    if d not in incdirs:
                        incdirs.append(d)
                defines.update(e.get('defines') or {})
                walk(e.get('files'))
    src = b.get('sources')
    walk([src] if isinstance(src, dict) else src)      # `sources:` may be a list or one group
    return files, incdirs, defines


_MOD = re.compile(r'^\s*(?:module|macromodule)\s+(?:automatic\s+|static\s+)?(\w+)', re.M)
_PKG = re.compile(r'^\s*package\s+(?:automatic\s+|static\s+)?(\w+)', re.M)
_IFC = re.compile(r'^\s*interface\s+(?:automatic\s+|static\s+)?(\w+)', re.M)


_COMMENT = re.compile(r'"(?:\\.|[^"\\\n])*"|//[^\n]*|/\*.*?\*/', re.S)


def defined_units(root, files):
    mods, pkgs = [], []
    for f in files:
        if not f.endswith(SV_EXT):
            continue
        # one pass, so a `//****` banner never opens a block comment (and `/* // */` is fine)
        t = _COMMENT.sub(lambda m: m.group(0) if m.group(0)[0] == '"' else ' ',
                         open(os.path.join(root, f), errors='replace').read())
        mods += _MOD.findall(t) + _IFC.findall(t)
        pkgs += _PKG.findall(t)
    return sorted(set(mods)), sorted(set(pkgs))


# ── the pool on disk ─────────────────────────────────────────────────────────
def all_ips():
    out = []
    for p in sorted(glob.glob(os.path.join(POOL, '*', '*', '*', 'ip.yaml'))):
        d = load_yaml(p)
        d['_dir'] = os.path.dirname(p)
        out.append(d)
    return out


def find_family(name, version=None, ips=None):
    """family or function name -> ip.yaml dict (highest version matching)"""
    ips = ips if ips is not None else all_ips()
    cand = [d for d in ips if d['family'] == name or any(p['name'] == name for p in d['provides'])]
    if version:
        cand = [d for d in cand if vmatch(d['version'], version) or d['version'] == version]
    if not cand:
        raise PoolError(f'{name}{"@" + version if version else ""}: not in the pool')
    return max(cand, key=lambda d: (d['status'] == 'qualified', vkey(d['version'])))


def split_at(s):
    n, _, v = s.partition('@')
    return n, (v or None)


# ── commands ─────────────────────────────────────────────────────────────────
def catalog_rows(ips):
    rows = []
    for d in ips:
        q = d.get('qualification') or {}
        for p in d['provides']:
            qs = (q.get('functions') or {}).get(p['name'], {})
            rows.append({'name': p['name'], 'family': d['family'], 'version': d['version'],
                         'category': d['category'], 'status': d['status'],
                         'tier': d['silicon']['tier'], 'license': d['license']['spdx'],
                         'top': p['top'], 'summary': p['summary'],
                         'keywords': p.get('keywords', []),
                         'protocols': [f'{x["protocol"]}:{x["role"]}' for x in p.get('protocols', [])],
                         'kind': d.get('kind', 'soft'),
                         'area_um2': (qs.get('synth') or qs.get('macro') or {}).get('area_um2'),
                         'fmax_mhz': (qs.get('synth') or {}).get('fmax_mhz'),
                         'path': os.path.relpath(d['_dir'], POOL)})
    return rows


def cmd_catalog(a):
    ips = all_ips()
    rows = catalog_rows(ips)
    if a.rebuild:
        with open(os.path.join(POOL, 'catalog.json'), 'w') as fh:
            json.dump({'generated': now(), 'families': len(ips), 'functions': rows}, fh, indent=1)
    if a.json:
        print(json.dumps(rows, indent=1))
        return
    print_rows(rows)
    print(f'{len(ips)} families, {len(rows)} functions'
          + ('  -> catalog.json' if a.rebuild else ''))


def print_rows(rows):
    if not rows:
        print('(none)')
        return
    hdr = f'{"function":24} {"family":18} {"version":22} {"category":10} {"status":10} {"tier":6} ' \
          f'{"licence":16} {"area um2":>9} {"Fmax":>6}  summary'
    print(hdr)
    for r in rows:
        area = f'{r["area_um2"]:.0f}' if r.get('area_um2') else '-'
        fmax = f'{r["fmax_mhz"]:.0f}' if r.get('fmax_mhz') else '-'
        print(f'{r["name"]:24} {r["family"]:18} {r["version"][:22]:22} {r["category"]:10} '
              f'{r["status"]:10} {r["tier"]:6} {r["license"][:16]:16} {area:>9} {fmax:>6}  '
              f'{r["summary"][:70]}')


def cmd_search(a):
    rows = catalog_rows(all_ips())
    terms = [t.lower() for t in a.terms]

    def score(r):
        hay = ' '.join([r['name'], r['family'], r['summary'], ' '.join(r['keywords']),
                        ' '.join(r['protocols'])]).lower()
        return sum(3 if t in r['name'] else 2 if t in ' '.join(r['keywords']).lower() else 1
                   for t in terms if t in hay) if terms else 1
    out = []
    for r in rows:
        if a.category and r['category'] != a.category:
            continue
        if a.status and r['status'] != a.status:
            continue
        if a.tier and TIERS.index(r['tier']) > TIERS.index(a.tier):
            continue
        if a.protocol and not any(p.startswith(a.protocol + ':') for p in r['protocols']):
            continue
        if a.role and not any(p.endswith(':' + a.role) for p in r['protocols']):
            continue
        s = score(r)
        if s:
            out.append((s, r))
    out.sort(key=lambda x: (-x[0], TIERS.index(x[1]['tier']), x[1]['status'] != 'qualified'))
    print_rows([r for _, r in out])


def cmd_show(a):
    n, v = split_at(a.ip)
    d = find_family(n, v)
    d = {k: v for k, v in d.items() if k != '_dir'}
    print(yaml.safe_dump(d, sort_keys=False, width=110))


def cmd_import(a):
    rp = a.recipe if os.path.isfile(a.recipe) else os.path.join(RECIPES, f'{a.recipe}.yaml')
    if not os.path.isfile(rp):
        die(f'recipe {a.recipe} not found (ip_pool/recipes/<family>.yaml)')
    r = load_yaml(rp)
    errs = validate(r, 'recipe.schema.json', os.path.basename(rp))
    if errs:
        die('\n'.join(errs))
    pol = policy()
    ref = a.ref or r['ref']
    local = r['upstream'].startswith('local:')       # CBflow-authored IP inside this repo
    if local and ref in ('latest-tag', 'head'):
        die(f'{r["family"]}: a local (CBflow-authored) recipe needs an explicit version in ref')
    if ref == 'latest-tag':
        ref = latest_tag(r['upstream'], r.get('tag_pattern'))
        if not ref:
            die(f'{r["family"]}: no release tag matches; set ref (commit / head) in the recipe')
    os.makedirs(WORK, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix=f'{r["family"]}-', dir=WORK)
    try:
        if local:
            lsrc = os.path.join(ROOT, r['upstream'][len('local:'):])
            if not os.path.isdir(lsrc):
                die(f'local source {lsrc} not found')
            shutil.rmtree(tmp)
            shutil.copytree(lsrc, tmp)
            rel = os.path.relpath(lsrc, ROOT)
            if git('status', '--porcelain', '--', rel, cwd=ROOT).strip():
                die(f'{rel} has uncommitted changes — commit the CBflow-authored IP first (the pool pins a commit)')
            sha = git('log', '-1', '--format=%H', '--', rel, cwd=ROOT).strip()
            if not sha:
                die(f'{rel} is not committed')
        else:
            sha = fetch(r['upstream'], 'HEAD' if ref == 'head' else ref, tmp, bool(r.get('submodules')))
        src = os.path.join(tmp, r.get('subdir', '')) if r.get('subdir') else tmp
        # a commit-pinned version is named by the commit's date (re-imports land in the same dir)
        cdate = git('log', '-1', '--format=%cs', sha, cwd=ROOT if local else tmp).strip() or now()
        version = norm_version(ref if ref != 'head' else '', sha, cdate)
        dest = os.path.join(POOL, r['category'], r['family'], version)
        if os.path.exists(dest):
            old = load_yaml(os.path.join(dest, 'ip.yaml')) if os.path.exists(os.path.join(dest, 'ip.yaml')) else {}
            if old.get('status') == 'qualified' and not a.force:
                die(f'{r["family"]} {version} is qualified (immutable); re-import needs --force')
            shutil.rmtree(dest)
        if r.get('kind') == 'hard':
            return import_hard(r, src, dest, ref, sha, version, pol)
        if 'vendor_files' not in r:
            die(f'{r["family"]}: a soft IP recipe needs vendor_files')
        vf = r['vendor_files']
        files = select_files(src, vf['include'], vf.get('exclude'))
        if not files:
            die('vendor_files.include matched nothing')
        big = [f for f in files if os.path.getsize(os.path.join(src, f)) > pol['max_file_bytes']]
        if big:
            die(f'files larger than {pol["max_file_bytes"]} bytes: {big[:5]}')
        spdx, lic_files, by, per_file, problems = licence_check(src, files, pol)
        if r.get('license_expect') and r['license_expect'] not in spdx:
            print(f'  NOTE: recipe expects {r["license_expect"]}, detected {spdx or "nothing"}')
        # filelist
        fl = r.get('filelist') or {'from': 'glob'}
        how = fl.get('from', 'explicit' if fl.get('files') else 'glob')
        if how == 'bender':
            ffiles, incdirs, defines = bender_filelist(src, fl.get('bender_targets', []))
        elif how == 'explicit':
            ffiles, incdirs, defines = fl['files'], [], {}
        else:
            ffiles, incdirs, defines = _pkg_first([f for f in files if f.endswith(('.sv', '.v'))]), [], {}
        ffiles = [f for f in ffiles if not any(fnmatch.fnmatch(f, g) for g in fl.get('exclude', []))]
        incdirs = incdirs + [d for d in fl.get('incdirs', []) if d not in incdirs]
        defines = {**defines, **(fl.get('defines') or {})}
        single_unit = bool(fl.get('single_unit'))
        missing = [f for f in ffiles if f not in files]
        if missing:
            die(f'filelist names files that are not vendored (add them to vendor_files): {missing[:6]}')
        # copy
        os.makedirs(os.path.join(dest, 'rtl'))
        for f in files:
            os.makedirs(os.path.dirname(os.path.join(dest, 'rtl', f)), exist_ok=True)
            shutil.copy2(os.path.join(src, f), os.path.join(dest, 'rtl', f))
        for f in lic_files:
            shutil.copy2(os.path.join(src, f), os.path.join(dest, os.path.basename(f)))
        mods, pkgs = defined_units(src, ffiles)
        tops = [p['top'] for p in r['provides']]
        lost = [t for t in tops if t not in mods]
        if lost:
            problems.append(f'top module(s) not defined by the filelist: {lost}')
        status = 'rejected' if any('denied' in p or 'not in the allow' in p or 'banner' in p or
                                   'no licence' in p for p in problems) else 'candidate'
        ip = {'schema': 1, 'family': r['family'], 'version': version, 'category': r['category'],
              'vendor': r['vendor'],
              'upstream': {'url': r['upstream'], 'ref': ref, 'commit': sha, 'fetched': now(),
                           **({'subdir': r['subdir']} if r.get('subdir') else {})},
              'license': {'spdx': spdx or 'UNKNOWN', 'files': [os.path.basename(f) for f in lic_files],
                          'detected_by': by, **({'per_file': per_file} if per_file else {})},
              'summary': r['summary'], 'language': r['language'],
              **({'generated': r['generated']} if r.get('generated') else {}),
              'filelist': {'incdirs': [f'rtl/{d}' for d in incdirs], 'defines': defines,
                           'files': [f'rtl/{f}' for f in ffiles],
                           **({'single_unit': True} if single_unit else {})},
              'depends': r.get('depends', []),
              'provides': r['provides'], 'modules': mods, 'packages': pkgs,
              'silicon': r['silicon'], 'maturity': r.get('maturity', ''),
              'status': status, 'qualification': {}}
        notes = [x for x in (r.get('notes'), 'import: ' + '; '.join(problems) if problems else None) if x]
        if notes:
            ip['notes'] = ' | '.join(notes)
        errs = validate(ip, 'ip.schema.json', 'ip.yaml')
        if errs:
            die('\n'.join(errs))
        dump_yaml(os.path.join(dest, 'ip.yaml'), ip)
        # module-name collisions with other families
        clash = []
        for d in all_ips():
            if d['family'] == r['family']:
                continue
            same = set(d.get('modules', [])) & set(mods)
            if same:
                clash.append(f'{d["family"]}: {sorted(same)[:5]}')
        print(f'import {r["family"]} {version} ({sha[:12]}): {len(files)} files, '
              f'{len(ffiles)} in the filelist, licence {spdx or "?"} -> status {status}')
        for p in problems:
            print(f'  PROBLEM: {p}')
        for c in clash:
            print(f'  NOTE: module names shared with {c} (a design may not use both)')
        print(f'  -> {os.path.relpath(dest, ROOT)}')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def import_hard(r, src, dest, ref, sha, version, pol):
    """hard IP: vendor the views (views/<kind>/), licence check, cell presence per view"""
    if not r.get('tech') or not r.get('views'):
        die(f'{r["family"]}: a hard IP recipe needs tech and views')
    try:
        views = hard.collect_views(src, r, select_files)
    except ValueError as e:
        die(str(e))
    files = sorted({f for v in views.values() for f in v})
    if not files:
        die('views matched nothing')
    limit = pol.get('max_file_bytes_hard', pol['max_file_bytes'])

    def landed(f):                                  # the size in the pool: .gds.gz is unpacked
        p = os.path.join(src, f)
        if f.endswith('.gds.gz'):
            with gzip.open(p, 'rb') as fh:
                return sum(len(c) for c in iter(lambda: fh.read(1 << 20), b''))
        return os.path.getsize(p)
    big = [f for f in files if landed(f) > limit]
    if big:
        die(f'view files larger than {limit} bytes: {big[:5]}')
    spdx, lic_files, by, per_file, problems = licence_check(src, files, pol)
    os.makedirs(dest)
    try:
        vviews = hard.vendor_views(src, dest, views)
    except ValueError as e:
        shutil.rmtree(dest)
        die(str(e))
    for f in lic_files:
        shutil.copy2(os.path.join(src, f), os.path.join(dest, os.path.basename(f)))
    # CBflow-authored views (e.g. a behavioural Verilog model upstream does not ship):
    # files next to the recipe, copied with provenance `cbflow:`
    for kind, fs in (r.get('cbflow_views') or {}).items():
        d = os.path.join(dest, 'views', kind)
        os.makedirs(d, exist_ok=True)
        for f in fs:
            sp = os.path.join(RECIPES, r['family'], f)
            if not os.path.isfile(sp):
                shutil.rmtree(dest)
                die(f'cbflow_views: {sp} not found')
            shutil.copy2(sp, os.path.join(d, os.path.basename(f)))
            vviews.setdefault(kind, []).append(f'views/{kind}/{os.path.basename(f)}')
            views.setdefault(kind, []).append(f'cbflow:recipes/{r["family"]}/{f}')
    # GDS streamed from the Magic layout when upstream checks in only .mag (derived view)
    derived = {}
    if r.get('gds_from_mag'):
        for p in r['provides']:
            g = hard.gds_from_mag(dest, vviews, p['top'], oss_run, _q)
            if g:
                vviews.setdefault('gds', []).append(g)
                derived[g] = 'magic gds write (from views/mag)'
            else:
                problems.append(f'gds_from_mag: Magic wrote no GDS for {p["top"]}')
    vprob, mods = hard.check_views(dest, vviews, r['provides'])
    problems += vprob
    status = 'rejected' if any('denied' in p or 'not in the allow' in p or 'banner' in p or
                               'no licence' in p for p in problems) else 'candidate'
    ip = {'schema': 1, 'kind': 'hard', 'family': r['family'], 'version': version, 'category': r['category'],
          'vendor': r['vendor'], 'tech': r['tech'],
          'upstream': {'url': r['upstream'], 'ref': ref, 'commit': sha, 'fetched': now(),
                       **({'subdir': r['subdir']} if r.get('subdir') else {})},
          'license': {'spdx': spdx or 'UNKNOWN', 'files': [os.path.basename(f) for f in lic_files],
                      'detected_by': by, **({'per_file': per_file} if per_file else {}),
                      **({'note': r['license_note']} if r.get('license_note') else {})},
          'summary': r['summary'], 'language': r['language'],
          'views': vviews, 'views_upstream': views,
          **({'views_derived': derived} if derived else {}),
          # the behavioural model: what an RTL design simulates / black-boxes
          'filelist': {'incdirs': [], 'defines': {}, 'files': vviews.get('verilog', [])},
          'depends': r.get('depends', []),
          'provides': r['provides'], 'modules': mods, 'packages': [],
          'silicon': r['silicon'], 'maturity': r.get('maturity', ''),
          'status': status, 'qualification': {}}
    notes = [x for x in (r.get('notes'), 'import: ' + '; '.join(problems) if problems else None) if x]
    if notes:
        ip['notes'] = ' | '.join(notes)
    errs = validate(ip, 'ip.schema.json', 'ip.yaml')
    if errs:
        die('\n'.join(errs))
    dump_yaml(os.path.join(dest, 'ip.yaml'), ip)
    print(f'import {r["family"]} {version} ({sha[:12]}): hard IP, views '
          + ', '.join(f'{k} {len(v)}' for k, v in vviews.items()) + f', licence {spdx or "?"} -> status {status}')
    for p in problems:
        print(f'  PROBLEM: {p}')
    print(f'  -> {os.path.relpath(dest, ROOT)}')


def closure(names, ips=None):
    """function / family names (with @constraints) -> ordered list of ip dicts (deps first)"""
    ips = ips if ips is not None else all_ips()
    order, seen = [], {}

    def visit(name, constraint, chain):
        d = find_family(name, constraint, ips)
        fam = d['family']
        if fam in seen:
            if seen[fam]['version'] != d['version'] and constraint and not vmatch(seen[fam]['version'], constraint):
                raise PoolError(f'{fam}: {seen[fam]["version"]} already chosen, {constraint} required by {chain}')
            return
        if fam in chain:
            raise PoolError(f'dependency cycle: {" -> ".join(chain + [fam])}')
        for dep in d.get('depends', []):
            visit(dep['family'], dep.get('version'), chain + [fam])
        if d['status'] == 'rejected':
            raise PoolError(f'{fam} {d["version"]} is rejected ({(d.get("notes") or "")[:160]})'
                            + (f' — needed by {" -> ".join(chain)}' if chain else ''))
        seen[fam] = d
        order.append(d)
    for n in names:
        nm, v = split_at(n)
        visit(nm, v, [])
    # duplicate module definitions inside the closure
    owner = {}
    for d in order:
        for m in d.get('modules', []) + d.get('packages', []):
            if m in owner and owner[m] != d['family']:
                raise PoolError(f'module / package {m} defined by both {owner[m]} and {d["family"]}')
            owner[m] = d['family']
    return order


def filelist_of(order):
    fl = Filelist()
    for d in order:
        base = d['_dir']
        part = Filelist(files=[os.path.join(base, f) for f in d['filelist']['files']],
                        incdirs=[os.path.join(base, x) for x in d['filelist'].get('incdirs', [])],
                        defines=dict(d['filelist'].get('defines') or {}),
                        single_unit=bool(d['filelist'].get('single_unit')))
        fl.extend(part)
    return fl


def bom_of(order):
    return [{'family': d['family'], 'version': d['version'], 'commit': d['upstream']['commit'],
             'url': d['upstream']['url'], 'license': d['license']['spdx'],
             'license_files': [os.path.join(os.path.relpath(d['_dir'], POOL), f) for f in d['license']['files']],
             'status': d['status'], 'silicon': d['silicon']['tier']} for d in order]


def cmd_resolve(a):
    try:
        order = closure(a.names)
    except PoolError as e:
        die(str(e))
    fl = filelist_of(order)
    if a.json:
        print(json.dumps({'files': fl.files, 'incdirs': fl.incdirs, 'defines': fl.defines,
                          'bom': bom_of(order)}, indent=1))
    if a.output:
        write_filelist(a.output, fl, [f'ip_pool resolve {" ".join(a.names)}',
                                      'families: ' + ', '.join(f'{d["family"]}@{d["version"]}' for d in order)])
        print(f'resolve: {len(order)} families, {len(fl.files)} files -> {a.output}')
    elif not a.json:
        for d in order:
            print(f'{d["family"]}@{d["version"]}  {d["license"]["spdx"]}  {d["status"]}  tier {d["silicon"]["tier"]}')
        print(f'{len(fl.files)} files, incdirs {len(fl.incdirs)}, defines {fl.defines}')


# ── qualification ────────────────────────────────────────────────────────────
def oss_run(script, log, cwd):
    """run a bash script inside the CBflow open-source tool container"""
    env = dict(os.environ, CBFLOW_OSS_MOUNTS=':'.join(sorted({POOL, cwd, QUAL_LIB_TAG})))
    with open(log, 'w') as fh:
        r = subprocess.run([OSS, 'exec', '--', 'bash', '-c', f'cd {cwd} && {script}'], cwd=ROOT,
                           stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env)
    return r.returncode, open(log, errors='replace').read()


def _q(s):
    return "'" + str(s).replace("'", "'\\''") + "'"


def qualify_function(d, p, order, work, period_ns, only):
    q = p.get('qual') or {}
    top = q.get('top', p['top'])
    params = q.get('params') or {}
    fl = filelist_of(order)
    wrap = q.get('wrapper')                     # CBflow qual wrapper: ip_pool/recipes/<family>/<file>
    files = fl.files + ([os.path.join(RECIPES, d['family'], wrap)] if wrap else [])
    res = {'top': top, 'params': params}
    gparams = ' '.join(f'-G {k}={_q(v)}' for k, v in params.items())
    vparams = ' '.join(f'-G{k}={_q(v)}' for k, v in params.items())
    flist = ' '.join(_q(f) for f in files)
    os.makedirs(work, exist_ok=True)
    # lint: slang (errors fail), verilator (errors fail, warnings counted)
    if only in (None, 'lint'):
        rc, out = oss_run(f'slang --top {top} {" ".join(_q(x) for x in fl.args("slang"))} {gparams} '
                          f'--ignore-unknown-modules -Wno-unused {flist}',
                          os.path.join(work, f'{p["name"]}_slang.log'), work)
        se = len(re.findall(r'\berror:', out))
        rc2, out2 = oss_run(f'verilator --lint-only -Wall -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSED '
                            f'-Wno-PINCONNECTEMPTY --top-module {top} {vparams} '
                            f'{" ".join(_q(x) for x in fl.args("verilator"))} {flist}',
                            os.path.join(work, f'{p["name"]}_verilator.log'), work)
        ve = len(re.findall(r'^%Error', out2, re.M))
        vw = len(re.findall(r'^%Warning', out2, re.M))
        res['lint'] = {'slang_errors': se, 'verilator_errors': ve, 'verilator_warnings': vw,
                       'result': 'pass' if se == 0 and ve == 0 else 'fail'}
    # synth: yosys + yosys-slang on the slow corner, OpenSTA Fmax
    if only in (None, 'synth'):
        lib = os.path.join(QUAL_LIB_TAG, QUAL_LIB)
        dont = ' '.join(f'-dont_use {c}' for c in QUAL_DONT_USE.split())
        ys = os.path.join(work, f'{p["name"]}.ys')
        with open(ys, 'w') as fh:
            ys_params = ' '.join(f'-G {k}={v}' for k, v in params.items())
            # initial blocks are simulation-only (checks, $display dumps): ignored for synthesis
            fh.write(f'read_slang --ignore-initial --top {top} {" ".join(fl.args("yosys_slang"))} {ys_params} '
                     f'{" ".join(files)}\n'
                     f'hierarchy -top {top}\nsynth -top {top} -flatten\n'
                     f'dfflibmap -liberty {lib} {dont}\nabc -liberty {lib} {dont}\n'
                     f'delete t:$print\nchformal -remove\nopt_clean -purge\nhilomap -hicell sky130_fd_sc_hd__conb_1 HI -locell sky130_fd_sc_hd__conb_1 LO\n'
                     f'tee -o {p["name"]}_stat.rpt stat -liberty {lib}\n'
                     f'write_verilog -noattr {p["name"]}_net.v\n')
        rc, out = oss_run(f'yosys -q -s {ys}', os.path.join(work, f'{p["name"]}_yosys.log'), work)
        area = None
        st = os.path.join(work, f'{p["name"]}_stat.rpt')
        if os.path.exists(st):
            m = re.findall(r'Chip area for (?:top )?module .*?:\s*([\d.]+)', open(st).read())
            area = float(m[-1]) if m else None
            cells = re.findall(r'Number of cells:\s*(\d+)', open(st).read())
        syn = {'result': 'pass' if rc == 0 and area else 'fail', 'area_um2': area,
               'cells': int(cells[-1]) if area and cells else None,
               'lib': os.path.basename(lib), 'lib_tag': os.path.basename(QUAL_LIB_TAG)}
        clk = q.get('clock')
        if rc == 0 and area and clk:
            # qual.io_delay_pct: in / out delay as % of the period (default 0: ports count fully);
            # Fmax is solved for the period, so a percentage keeps core / wrapper numbers comparable
            pct = float(q.get('io_delay_pct', 0))
            iod = round(period_ns * pct / 100.0, 3)
            sta = os.path.join(work, f'{p["name"]}_sta.tcl')
            with open(sta, 'w') as fh:
                fh.write(f'read_liberty {lib}\nread_verilog {p["name"]}_net.v\nlink_design {top}\n'
                         f'create_clock -name clk -period {period_ns} [get_ports {clk}]\n'
                         f'set_input_delay {iod} -clock clk [delete_from_list [all_inputs] [get_ports {clk}]]\n'
                         f'set_output_delay {iod} -clock clk [all_outputs]\n'
                         f'puts "WNS [sta::worst_slack -max]"\nexit\n')
            rc3, out3 = oss_run(f'sta -no_init -exit {sta}', os.path.join(work, f'{p["name"]}_sta.log'), work)
            m = re.search(r'WNS\s+(-?[\d.]+)', out3)
            if m:
                crit = period_ns - float(m.group(1))
                if pct:                                  # paths through ports scale with the period
                    crit = crit / (1.0 + pct / 100.0) if crit > 0 else crit
                syn['fmax_mhz'] = round(1000.0 / crit, 1) if crit > 0 else None
                syn['period_ns'] = period_ns
                syn['io_delay_pct'] = pct
        res['synth'] = syn
    # test: the recipe's command (run in the IP directory, inside the container)
    if only in (None, 'test'):
        t = q.get('test')
        if t and t.get('cmd'):
            # {filelist}: the closure as a filelist (+incdir / +define); {recipes}: CBflow-authored
            # smoke testbenches next to the recipe (ip_pool/recipes/<family>/)
            flf = os.path.join(work, f'{p["name"]}.f')
            write_filelist(flf, fl)
            cmd = (t['cmd'].replace('{ip}', d['_dir']).replace('{work}', work)
                   .replace('{recipes}', os.path.join(RECIPES, d['family'])).replace('{filelist}', flf))
            rc, out = oss_run(cmd, os.path.join(work, f'{p["name"]}_test.log'), d['_dir'])
            ok = rc == 0 and (not t.get('pass') or re.search(t['pass'], out, re.M))
            res['test'] = {'kind': t.get('kind', 'upstream'), 'result': 'pass' if ok else 'fail'}
        else:
            res['test'] = {'kind': 'none', 'result': 'missing'}
    return res


def cmd_qualify(a):
    n, v = split_at(a.ip)
    ips = all_ips()
    d = find_family(n, v, ips)
    if d['status'] == 'rejected':
        die(f'{d["family"]} {d["version"]} is rejected ({d.get("notes", "")})')
    if d.get('kind') == 'hard':
        return qualify_hard(d, a)
    order = closure([f'{d["family"]}@{d["version"]}'], ips)
    work = os.path.join(WORK, 'qual', d['family'], d['version'])
    os.makedirs(work, exist_ok=True)
    qd = os.path.join(d['_dir'], 'qual')
    os.makedirs(qd, exist_ok=True)
    funcs = (d.get('qualification') or {}).get('functions', {})
    for p in d['provides']:
        if a.function and p['name'] != a.function:
            continue
        print(f'qualify {d["family"]} {d["version"]} :: {p["name"]} (top {(p.get("qual") or {}).get("top", p["top"])})')
        r = qualify_function(d, p, order, work, a.period_ns, a.only)
        old = funcs.get(p['name'], {})
        old.update(r)
        funcs[p['name']] = old
        for g in ('lint', 'synth', 'test'):
            if g in r:
                x = r[g]
                extra = (f' area {x.get("area_um2")} um2, Fmax {x.get("fmax_mhz")} MHz' if g == 'synth'
                         else f' slang {x["slang_errors"]} err, verilator {x["verilator_errors"]} err / '
                              f'{x["verilator_warnings"]} warn' if g == 'lint' else f' {x["kind"]}')
                print(f'  {g:5} {x["result"]}{extra}')
        for f in glob.glob(os.path.join(work, f'{p["name"]}_*')):     # keep small evidence
            if f.endswith(('.log', '.rpt')):
                txt = open(f, errors='replace').read().splitlines()
                with open(os.path.join(qd, os.path.basename(f)), 'w') as fh:
                    fh.write('\n'.join(txt[-60:]) + '\n')
    ok = all(all((funcs.get(p['name'], {}).get(g) or {}).get('result') == 'pass' for g in ('lint', 'synth', 'test'))
             for p in d['provides'])
    path = os.path.join(d['_dir'], 'ip.yaml')
    ip = load_yaml(path)
    ip['qualification'] = {'date': now(), 'functions': funcs}
    if ip['status'] in ('candidate', 'qualified'):
        ip['status'] = 'qualified' if ok else 'candidate'
    dump_yaml(path, ip)
    print(f'{d["family"]} {d["version"]}: status {ip["status"]}'
          + ('' if ok else '  (every function needs lint, synth and test pass)'))


def qualify_hard(d, a):
    work = os.path.join(WORK, 'qual', d['family'], d['version'])
    qd = os.path.join(d['_dir'], 'qual')
    os.makedirs(qd, exist_ok=True)
    funcs = (d.get('qualification') or {}).get('functions', {})
    for p in d['provides']:
        if a.function and p['name'] != a.function:
            continue
        print(f'qualify {d["family"]} {d["version"]} :: {p["name"]} (hard cell {p["top"]})')
        r = hard.qualify_cell(d, p, work, oss_run, _q, os.path.join(RECIPES, d['family']))
        funcs[p['name']] = r
        print(hard.summary_line(r))
        for f in glob.glob(os.path.join(work, f'{p["name"]}_*')):
            if f.endswith(('.log', '.rpt')):
                txt = open(f, errors='replace').read().splitlines()
                with open(os.path.join(qd, os.path.basename(f)), 'w') as fh:
                    fh.write('\n'.join(txt[-60:]) + '\n')
    ok = all(hard.cell_ok(funcs.get(p['name'], {}), bool(((p.get('qual') or {}).get('test') or {}).get('cmd')))
             for p in d['provides'])
    path = os.path.join(d['_dir'], 'ip.yaml')
    ip = load_yaml(path)
    ip['qualification'] = {'date': now(), 'functions': funcs}
    if ip['status'] in ('candidate', 'qualified'):
        ip['status'] = 'qualified' if ok else 'candidate'
    dump_yaml(path, ip)
    print(f'{d["family"]} {d["version"]}: status {ip["status"]}'
          + ('' if ok else '  (every cell needs views, DRC, LVS and model pass)'))


# ── maintenance ──────────────────────────────────────────────────────────────
def cmd_update(a):
    recipes = sorted(glob.glob(os.path.join(RECIPES, '*.yaml')))
    have = {}
    for d in all_ips():
        have.setdefault(d['family'], []).append(d['version'])
    for rp in recipes:
        r = load_yaml(rp)
        if a.family and r['family'] != a.family:
            continue
        cur = max(have.get(r['family'], ['-']), key=vkey)
        if r['ref'] == 'latest-tag':
            try:
                new = latest_tag(r['upstream'], r.get('tag_pattern'))
            except PoolError as e:
                print(f'{r["family"]:20} ERROR {e}')
                continue
            flag = 'NEW' if new and (cur == '-' or vkey(new) > vkey(cur)) else 'ok'
            print(f'{r["family"]:20} pool {cur:28} upstream {new or "-":20} {flag}')
        else:
            print(f'{r["family"]:20} pool {cur:28} pinned ref {r["ref"]}')
    if not a.check_only:
        print('update: re-import with `ip_pool.py import <family>` and re-qualify (report-first by design)')


def cmd_audit(a):
    ips = all_ips()
    if a.pool:
        order = ips
    else:
        if a.spec:
            files = []
            spec = load_yaml(a.spec)
            for e in spec.get('ips') or []:
                files.append(e['ip'] + ('@' + str(e['version']) if e.get('version') else ''))
            order = closure(files, ips) if files else []
        else:
            fl = read_filelist(a.filelist)
            fams = {}
            for f in fl.files:
                m = re.search(r'ip_pool/[^/]+/([^/]+)/([^/]+)/', f) or re.search(r'rtl/ip/([^/]+)/([^/]+)/', f)
                if m:
                    fams[(m.group(1), m.group(2))] = 1
            order = [find_family(fam, ver, ips) for fam, ver in fams]
    pol = policy()
    bad = 0
    print(f'{"family":20} {"version":24} {"licence":22} {"status":10} {"tier":6} commit')
    for d in order:
        ids = spdx_ids(d['license']['spdx'])
        lic_ok = ids and all(i in pol['allow'] for i in ids)
        st_ok = d['status'] == 'qualified' or not a.require_qualified
        bad += (not lic_ok) or (not st_ok) or d['status'] == 'rejected'
        print(f'{d["family"]:20} {d["version"][:24]:24} {d["license"]["spdx"][:22]:22} {d["status"]:10} '
              f'{d["silicon"]["tier"]:6} {d["upstream"]["commit"][:12]}'
              + ('' if lic_ok else '  LICENCE NOT ALLOWED') + ('' if st_ok else '  NOT QUALIFIED'))
    if a.bom:
        with open(a.bom, 'w') as fh:
            json.dump({'generated': now(), 'ips': bom_of(order)}, fh, indent=1)
    print(f'audit: {len(order)} families, {bad} problem(s)')
    sys.exit(1 if bad else 0)


def cmd_lint_meta(a):
    pol = policy()
    errs = []
    for rp in sorted(glob.glob(os.path.join(RECIPES, '*.yaml'))):
        errs += validate(load_yaml(rp), 'recipe.schema.json', os.path.relpath(rp, POOL))
    seen_mods = {}
    for d in all_ips():
        rel = os.path.relpath(d['_dir'], POOL)
        doc = {k: v for k, v in d.items() if k != '_dir'}
        errs += validate(doc, 'ip.schema.json', rel)
        for f in d['license']['files']:
            if not os.path.exists(os.path.join(d['_dir'], f)):
                errs.append(f'{rel}: licence file {f} missing')
        for f in d['filelist']['files']:
            if not os.path.exists(os.path.join(d['_dir'], f)):
                errs.append(f'{rel}: filelist entry {f} missing')
        for p in glob.glob(os.path.join(d['_dir'], '**', '*'), recursive=True):
            lim = pol.get('max_file_bytes_hard', pol['max_file_bytes']) if d.get('kind') == 'hard' else pol['max_file_bytes']
            if os.path.isfile(p) and os.path.getsize(p) > lim:
                errs.append(f'{rel}: {os.path.relpath(p, d["_dir"])} larger than {lim} bytes')
        if d.get('kind') == 'hard':
            for k, fs in (d.get('views') or {}).items():
                errs += [f'{rel}: view {f} missing' for f in fs if not os.path.exists(os.path.join(d['_dir'], f))]
        elif not d['filelist']['files']:
            errs.append(f'{rel}: empty filelist')
        if d['status'] != 'rejected':
            for i in spdx_ids(d['license']['spdx']):
                if i not in pol['allow']:
                    errs.append(f'{rel}: licence {i} not allowed but status {d["status"]}')
        if d['silicon']['tier'] in ('proven', 'gray') and not d['silicon'].get('evidence'):
            errs.append(f'{rel}: silicon tier {d["silicon"]["tier"]} without evidence')
    size = sum(os.path.getsize(p) for p in glob.glob(os.path.join(POOL, '**', '*'), recursive=True)
               if os.path.isfile(p) and '/.work/' not in p)
    for e in errs:
        print(e)
    print(f'lint-meta: {len(errs)} problem(s); pool size {size / 1e6:.1f} MB')
    sys.exit(1 if errs else 0)


def main():
    ap = argparse.ArgumentParser(description='CBflow open-source soft-IP pool')
    sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('catalog'); p.add_argument('--rebuild', action='store_true'); p.add_argument('--json', action='store_true')
    p = sp.add_parser('search'); p.add_argument('terms', nargs='*')
    for o in ('--category', '--protocol', '--role', '--status'):
        p.add_argument(o)
    p.add_argument('--tier', choices=TIERS, help='this tier or better')
    p = sp.add_parser('show'); p.add_argument('ip')
    p = sp.add_parser('import'); p.add_argument('recipe'); p.add_argument('--ref'); p.add_argument('--force', action='store_true')
    p = sp.add_parser('qualify'); p.add_argument('ip'); p.add_argument('--function')
    p.add_argument('--only', choices=['lint', 'synth', 'test']); p.add_argument('--period-ns', type=float, default=10.0)
    p = sp.add_parser('resolve'); p.add_argument('names', nargs='+'); p.add_argument('-o', '--output'); p.add_argument('--json', action='store_true')
    p = sp.add_parser('update'); p.add_argument('family', nargs='?'); p.add_argument('--check-only', action='store_true')
    p = sp.add_parser('audit'); g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--filelist'); g.add_argument('--spec'); g.add_argument('--pool', action='store_true')
    p.add_argument('--bom'); p.add_argument('--require-qualified', action='store_true')
    sp.add_parser('lint-meta')
    a = ap.parse_args()
    try:
        {'catalog': cmd_catalog, 'search': cmd_search, 'show': cmd_show, 'import': cmd_import,
         'qualify': cmd_qualify, 'resolve': cmd_resolve, 'update': cmd_update, 'audit': cmd_audit,
         'lint-meta': cmd_lint_meta}[a.cmd](a)
    except PoolError as e:
        die(str(e))


if __name__ == '__main__':
    main()
