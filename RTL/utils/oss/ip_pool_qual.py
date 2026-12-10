#!/usr/bin/env python3
# =============================================================================
# ip_pool_qual.py — IP-pool qualification through CBflow runs (project ippool)
#
#   ip_pool.py qualify <ip>[@ver] [--function F] [--only spec,lint,synth,sta,pv]
#                      [--period-ns N] [--max-parallel N] [--dry-run] [--no-run]
#   ip_pool.py record  <ip>[@ver] [--function F] [--dry-run] [--force]
#
# Run rule (user, 2026-12-06): every tool run is a CBflow run in the project workarea
# (`bin/cbflow workspace create` + `bin/cbflow run all`, xterms on). This module only plans,
# writes inputs / user configs, calls bin/cbflow and reads the runs' reports — it never
# launches yosys / verilator / OpenSTA / magic itself.
#
# Per provided function (catalog row) of a family:
#   block      ipq_<family>_<function> in the ippool workarea (a DL2 child of ippool_top in
#              project(design_hierarchy) — a new block needs that project-config edit; qualify
#              prints it and stops before launching)
#   soft IP    inputs/ippool/<block>/<phase>/: rtl/<block>.sv (flat-port wrapper of qual.top with
#              qual.params), spec/<block>.spec.yaml (ips: the function @ the exact version), <block>.f
#              (ip_pool resolve closure + recipe qual wrapper + block wrapper), <block>.func.sdc
#              (qual period on the clock ports, io delay qual.io_delay_pct), <block>.upf
#              runs  RTL_SPEC -> RTL_LINT (SPEC_EXIT -> LINT_SIGNOFF)      lint gate
#                    SYNTH (yosys, release <phase>_SYNTH_<run>) -> STA (opensta on the synthesis
#                    netlist, sta(oss,allow_no_spef) true, extraction1 bypassed) area + Fmax gate
#                    smoke test: the TEST_GATES node when the flow has one, else "pending node"
#   hard IP    AL_PV on the IP's GDS / SPICE views (al_pv(oss,top) = the cell)  DRC + LVS gate;
#              views gate from the files (no tool); model gate "pending node" (AD_MODEL needs a
#              schematic release)
# State per run set: <workarea>/<block>/logs/ipq_<run>.json (run dirs + run-all results),
# read by `record`, which writes ip.yaml qualification.functions.<f> (+ cbflow_runs).
# =============================================================================

import copy
import datetime
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ip_pool as P                                            # noqa: E402
import ip_pool_hard as hard                                    # noqa: E402
from filelist import Filelist, write_filelist                  # noqa: E402

ROOT = P.ROOT
CB = os.path.join(ROOT, 'bin', 'cbflow')
PROJECT = os.environ.get('CBFLOW_IPQ_PROJECT', 'ippool')
INPUTS = os.path.join(ROOT, 'inputs', PROJECT)
FIRST_STAGE = {'RTL_SPEC': 'spec1', 'RTL_LINT': 'rtl1', 'SYNTH': 'rtl1', 'STA': 'netlist1', 'AL_PV': 'gds1'}
GATE_FLOWS = {'spec': 'RTL_SPEC', 'lint': 'RTL_LINT', 'synth': 'SYNTH', 'sta': 'STA', 'pv': 'AL_PV'}

# Smoke-test gate: a CBflow node that compiles + runs the recipe's smoke testbench. The first entry
# whose stage is in the flow's node config AND whose keys the config declares is used; otherwise
# the test gate is reported "pending node" (no tool is launched outside a CBflow run). Wire a new
# node here: flow, its node config, the stage (regex), the user-config keys it reads, and the
# status file it writes (relative to the run dir; PASS / FAIL on the first line).
TEST_GATES = [
    {'flow': 'RTL_LINT', 'array': 'rtl_lint',
     'node_config': 'RTL/config/flow/v1.0.0/node_configs/RTL_LINT_verilator_config.tcl',
     'stage': r'\b(sim\d+)\b',
     'keys': {'tb': 'oss,sim,tb', 'top': 'oss,sim,top', 'pass': 'oss,sim,pass'},
     'status': 'work/RTL_LINT/{stage}/outputs/sim.status'},
]


class QualError(Exception):
    pass


def now():
    return datetime.datetime.now().strftime('%Y-%m-%d')


# ── project ──────────────────────────────────────────────────────────────────
def project_cfg():
    g = os.path.join(ROOT, 'global', 'config', 'project', PROJECT, 'v1.0.0', f'{PROJECT}_config.tcl')
    if not os.path.exists(g):
        raise QualError(f'project {PROJECT}: {g} not found (create it with the project-kickoff skill)')
    ov = sorted(f for f in (os.path.join(ROOT, d, 'config', 'project', PROJECT, 'v1.0.0', f'{PROJECT}_{d.lower()}_config.tcl')
                            for d in ('PD', 'DFT', 'DV', 'RTL', 'AD', 'AL')) if os.path.exists(f))
    srcs = ' '.join('{%s}' % f for f in [g] + ov)
    script = f'''foreach f {{{srcs}}} {{ if {{[catch {{ source $f }} e]}} {{ puts stderr "$f: $e" }} }}
foreach k {{workarea_path release,path current_phase lib_config_tag top_module owner release,expiry_date}} {{
    puts "cfg\\t$k\\t[expr {{[info exists project($k)] ? $project($k) : ""}}]"
}}
dict for {{b d}} $project(design_hierarchy) {{ puts "block\\t$b\\t[dict get $d level]\\t[dict get $d parent]" }}
puts "blist\\t$project(block_list)"
'''
    r = subprocess.run(['tclsh'], input=script, capture_output=True, text=True)
    if r.returncode:
        raise QualError(f'tclsh: {r.stderr.strip()}')
    c = {'blocks': {}, 'cfg': g}
    for line in r.stdout.splitlines():
        f = line.split('\t')
        if f[0] == 'cfg':
            c[f[1]] = f[2]
        elif f[0] == 'block':
            c['blocks'][f[1]] = {'level': f[2], 'parent': f[3]}
        elif f[0] == 'blist':
            c['block_list'] = f[1].split()
    for k in ('workarea_path', 'release,path', 'current_phase', 'lib_config_tag'):
        if not c.get(k):
            raise QualError(f'project {PROJECT}: project({k}) not set')
    return c


def hierarchy_edit(c, blocks):
    """the project-config edit that adds qualification blocks (DL2 under the top)"""
    top = c.get('top_module') or f'{PROJECT}_top'
    ents = '\n'.join(f'    {b} {{\n        description "{desc}"\n        level       "DL2"\n'
                     f'        parent      "{top}"\n        children    {{}}\n    }}' for b, desc in blocks)
    return (f'{os.path.relpath(c["cfg"], ROOT)}: project(design_hierarchy)\n'
            f'  1. append to the children of {top}: {" ".join(b for b, _ in blocks)}\n'
            f'  2. add these entries:\n{ents}')


# ── SystemVerilog module header (ports of qual.top, no tool run) ──────────────
_TOK = re.compile(r"\s*(?:(\d+)?\s*'\s*([sS]?)([bBoOdDhH])\s*([0-9a-fA-F_xXzZ?]+)|(\d[\d_]*)|(\$?[A-Za-z_][\w$]*(?:::[A-Za-z_]\w*)?)"
                  r"|(\*\*|<<<|>>>|<<|>>|<=|>=|==|!=|&&|\|\||[-+*/%<>!~&|^?:(),]))")


def _tokens(s):
    out, i = [], 0
    # casts: unsigned'(x) / int'(x) / 32'(x) -> (x)
    s = re.sub(r"(?:\b[A-Za-z_]\w*|\b\d+)\s*'\s*\(", '(', str(s)).strip()
    while i < len(s):
        m = _TOK.match(s, i)
        if not m or m.end() == i:
            raise QualError(f'cannot evaluate "{s}" (at "{s[i:i + 12]}")')
        if m.group(3):
            base = {'b': 2, 'o': 8, 'd': 10, 'h': 16}[m.group(3).lower()]
            dig = m.group(4).replace('_', '')
            if re.search(r'[xXzZ?]', dig):
                raise QualError(f'x / z literal in "{s}"')
            out.append(('n', int(dig, base)))
        elif m.group(5):
            out.append(('n', int(m.group(5).replace('_', ''))))
        elif m.group(6):
            out.append(('id', m.group(6)))
        else:
            out.append(('op', m.group(7)))
        i = m.end()
        while i < len(s) and s[i].isspace():
            i += 1
    return out


def _clog2(x):
    return 0 if x <= 1 else (x - 1).bit_length()


_BIN = [('||',), ('&&',), ('|',), ('^',), ('&',), ('==', '!='), ('<', '<=', '>', '>='),
        ('<<', '>>', '<<<', '>>>'), ('+', '-'), ('*', '/', '%'), ('**',)]


def sv_eval(expr, env):
    """constant SystemVerilog expression -> int (parameters from env: name -> expr text or int)"""
    toks = _tokens(str(expr))
    pos = [0]

    def peek():
        return toks[pos[0]] if pos[0] < len(toks) else ('end', None)

    def take(v=None):
        t = peek()
        if v is not None and t[1] != v:
            raise QualError(f'"{expr}": expected {v}')
        pos[0] += 1
        return t

    def primary():
        t = take()
        if t[0] == 'n':
            return t[1]
        if t[1] == '(':
            v = ternary()
            take(')')
            return v
        if t[1] in ('-', '+', '!', '~'):
            v = primary()
            return {'-': -v, '+': v, '!': int(not v), '~': ~v}[t[1]]
        if t[0] == 'id':
            if t[1] == '$clog2':
                take('(')
                v = ternary()
                take(')')
                return _clog2(v)
            if t[1] not in env:
                raise QualError(f'"{expr}": {t[1]} is not a parameter of the module (package constant?)')
            v = env[t[1]]
            return v if isinstance(v, int) else sv_eval(v, env)
        raise QualError(f'"{expr}": unexpected {t[1]}')

    def binary(level):
        if level == len(_BIN):
            return primary()
        v = binary(level + 1)
        while peek()[0] == 'op' and peek()[1] in _BIN[level]:
            op = take()[1]
            r = binary(level + 1)
            v = {'||': lambda a, b: int(bool(a or b)), '&&': lambda a, b: int(bool(a and b)),
                 '|': lambda a, b: a | b, '^': lambda a, b: a ^ b, '&': lambda a, b: a & b,
                 '==': lambda a, b: int(a == b), '!=': lambda a, b: int(a != b),
                 '<': lambda a, b: int(a < b), '<=': lambda a, b: int(a <= b),
                 '>': lambda a, b: int(a > b), '>=': lambda a, b: int(a >= b),
                 '<<': lambda a, b: a << b, '>>': lambda a, b: a >> b,
                 '<<<': lambda a, b: a << b, '>>>': lambda a, b: a >> b,
                 '+': lambda a, b: a + b, '-': lambda a, b: a - b, '*': lambda a, b: a * b,
                 '/': lambda a, b: a // b, '%': lambda a, b: a % b, '**': lambda a, b: a ** b}[op](v, r)
        return v

    def ternary():
        c = binary(0)
        if peek()[1] == '?':
            take('?')
            a = ternary()
            take(':')
            b = ternary()
            return a if c else b
        return c

    v = ternary()
    if pos[0] != len(toks):
        raise QualError(f'"{expr}": trailing {toks[pos[0]][1]}')
    return v


def _strip_comments(t):
    return re.sub(r'//[^\n]*|/\*.*?\*/', ' ', t, flags=re.S)


def _logical_lines(t):
    return re.sub(r'\\[ \t]*\n', ' ', t).split('\n')


_DEF = re.compile(r'^\s*`define\s+([A-Za-z_]\w*)(\([^)]*\))?(.*)$')


def collect_macros(files, defines):
    """`define NAME[(args)] body of every file (+ filelist defines) -> {name: (args, body)}"""
    macros = {k: ([], '' if v is None else str(v)) for k, v in (defines or {}).items()}
    for f in files:
        if not os.path.exists(f):
            continue
        for ln in _logical_lines(_strip_comments(open(f, errors='replace').read())):
            m = _DEF.match(ln)
            if m:
                macros[m.group(1)] = ([x.strip().split('=')[0].strip() for x in m.group(2)[1:-1].split(',')]
                                      if m.group(2) else [], m.group(3).strip())
    return macros


def preprocess(t, macros):
    """conditionals (`ifdef / `ifndef / `elsif / `else / `endif) and macro expansion (with arguments,
    `` token pasting); other directives dropped"""
    out, stack = [], []                          # stack: [active, taken]
    for ln in _logical_lines(t):
        m = re.match(r'^\s*`(ifdef|ifndef|elsif|else|endif|define|undef|include|timescale|default_nettype|'
                     r'resetall|celldefine|endcelldefine|pragma|line)\b\s*(\S*)', ln)
        act = all(s[0] for s in stack)
        if m:
            k, arg = m.group(1), m.group(2)
            if k in ('ifdef', 'ifndef'):
                c = (arg in macros) == (k == 'ifdef')
                stack.append([act and c, c])
            elif k == 'elsif' and stack:
                s = stack[-1]
                outer = all(x[0] for x in stack[:-1])
                s[0] = outer and not s[1] and arg in macros
                s[1] = s[1] or arg in macros
            elif k == 'else' and stack:
                s = stack[-1]
                s[0] = all(x[0] for x in stack[:-1]) and not s[1]
                s[1] = True
            elif k == 'endif' and stack:
                stack.pop()
            elif k == 'define' and act:
                d = _DEF.match(ln)
                if d:
                    macros[d.group(1)] = ([x.strip().split('=')[0].strip() for x in d.group(2)[1:-1].split(',')]
                                          if d.group(2) else [], d.group(3).strip())
            elif k == 'undef' and act:
                macros.pop(arg, None)
            continue
        if act:
            out.append(ln)
    t = '\n'.join(out)
    pos, n = 0, 0
    while True:                                  # left to right; an expansion is rescanned (nesting)
        m = None
        for m in re.finditer(r'`([A-Za-z_]\w*)', t[pos:]):
            if m.group(1) in macros:
                break
        else:
            return t
        n += 1
        if n > 20000:
            raise QualError('macro expansion does not terminate')
        off = pos
        m = re.compile(r'`([A-Za-z_]\w*)').match(t, off + m.start())
        args, body = macros[m.group(1)]
        end = m.end()
        if args:
            j = end
            while j < len(t) and t[j].isspace():
                j += 1
            if j >= len(t) or t[j] != '(':
                raise QualError(f'macro `{m.group(1)} used without arguments')
            k = _matching(t, j)
            acts = _split_top(t[j + 1:k])
            end = k + 1
            sub = dict(zip(args, acts))                 # all formals in one pass
            if sub:
                body = re.sub(r'\b(' + '|'.join(re.escape(f) for f in sub) + r')\b',
                              lambda _m: sub[_m.group(1)], body)
        body = body.replace('``', '')
        t = t[:m.start()] + body + t[end:]
        pos = m.start()


def package_params(files):
    """{pkg: {name: expr}} of the parameters / localparams declared in the packages of files"""
    out = {}
    for f in files:
        if not os.path.exists(f):
            continue
        txt = _strip_comments(open(f, errors='replace').read())
        for m in re.finditer(r'\bpackage\s+(?:automatic\s+)?([A-Za-z_]\w*)\s*;(.*?)\bendpackage\b', txt, re.S):
            env, types = {}, {}
            for st in re.findall(r'\b(?:parameter|localparam)\b([^;]*);', m.group(2)):
                try:
                    _params(_split_top(st), env, types)
                except QualError:
                    pass
            # a package constant's expression names its siblings bare: qualify them (pkg::NAME)
            if env:
                sib = re.compile(r'(?<![:\w$])(' + '|'.join(re.escape(k) for k in env) + r')\b')
                env = {k: (v if isinstance(v, int) else sib.sub(lambda x, pk=m.group(1): f'{pk}::{x.group(1)}', v))
                       for k, v in env.items()}
            out[m.group(1)] = env
    return out


def _matching(t, i, o='(', c=')'):
    """index of the bracket closing t[i] (== o)"""
    d = 0
    for j in range(i, len(t)):
        if t[j] == o:
            d += 1
        elif t[j] == c:
            d -= 1
            if d == 0:
                return j
    raise QualError('unbalanced brackets in the module header')


def _split_top(t):
    out, d, cur = [], 0, ''
    for ch in t:
        if ch in '([{':
            d += 1
        elif ch in ')]}':
            d -= 1
        if ch == ',' and d == 0:
            out.append(cur.strip())
            cur = ''
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


_DTYPE = r'(?:(?:parameter|localparam|int|integer|bit|logic|reg|wire|unsigned|signed|longint|shortint|byte|time|real|string)\b\s*|\[[^\]]*\]\s*)*'


def _params(items, env, types):
    for it in items:
        if not it.strip():
            continue
        it = re.sub(r'^\s*(parameter|localparam)\s+', '', it)
        m = re.match(r'type\s+([A-Za-z_]\w*)\s*(?:=\s*(.+))?$', it, re.S)
        if m:
            types[m.group(1)] = (m.group(2) or 'logic').strip()
            continue
        m = re.match(_DTYPE + r'([A-Za-z_]\w*)\s*(\[[^\]]*\]\s*)*(?:=\s*(.+))?$', it, re.S) or \
            re.match(r'(?:[A-Za-z_][\w:]*\s+)' + _DTYPE + r'([A-Za-z_]\w*)\s*(\[[^\]]*\]\s*)*(?:=\s*(.+))?$', it, re.S)
        if not m:                                     # (second form: enum / typedef-typed parameter)
            raise QualError(f'parameter "{it[:60]}" not understood')
        if m.group(3) is not None:
            env.setdefault(m.group(1), m.group(3).strip())


def _dims_width(dims, env):
    w = 1
    for d in re.findall(r'\[([^\]]*)\]', dims or ''):
        parts = re.split(r'(?<!:):(?!:)', d, maxsplit=1)    # not the :: of pkg::NAME
        if len(parts) == 1:
            w *= sv_eval(d, env)                      # [N] = N bits
            continue
        msb, lsb = parts
        w *= abs(sv_eval(msb, env) - sv_eval(lsb, env)) + 1
    return w


def _type_width(t, env, types, depth=0):
    if depth > 8:
        raise QualError(f'type {t}: recursion')
    t = t.strip()
    m = re.match(r'(?:logic|bit|reg|wire|var)?\s*(?:signed|unsigned)?\s*((?:\[[^\]]*\]\s*)*)$', t)
    if m:
        return _dims_width(m.group(1), env)
    m = re.match(r'([A-Za-z_]\w*)\s*((?:\[[^\]]*\]\s*)*)$', t)
    if m and m.group(1) in types:
        return _type_width(types[m.group(1)], env, types, depth + 1) * _dims_width(m.group(2), env)
    raise QualError(f'port type "{t}" is not a flat vector (typedef / struct / interface) — '
                    'give the function a CBflow qual wrapper with flat ports (recipe provides[].qual.wrapper)')


_PORT = re.compile(r'^(input|output|inout)?\s*((?:(?:wire|logic|reg|var|bit|tri|uwire|signed|unsigned)\b\s*)*)'
                   r'([A-Za-z_][\w:]*\s+)?((?:\[[^\]]*\]\s*)*)([A-Za-z_]\w*)\s*((?:\[[^\]]*\]\s*)*)(=.*)?$', re.S)


def module_ports(files, top, overrides, defines=None):
    """[(name, dir, width)] of `module top` in files (preprocessed with the files' macros + the
    filelist defines), parameters overridden by qual.params, package parameters of imports"""
    pat = re.compile(r'\bmodule\s+(?:automatic\s+|static\s+)?' + re.escape(top) + r'\b')
    for f in files:
        if not f.endswith(P.SV_EXT) or not os.path.exists(f):
            continue
        raw = _strip_comments(open(f, errors='replace').read())
        if pat.search(raw):
            break
    else:
        raise QualError(f'module {top} not found in the closure / qual wrapper')
    txt = preprocess(raw, collect_macros(files, defines))
    m = pat.search(txt)
    if not m:
        raise QualError(f'module {top}: excluded by the preprocessor conditionals')
    imports = re.findall(r'\bimport\s+([A-Za-z_]\w*)::\*\s*;', txt[:m.start()])
    i = m.end()
    while True:                                            # package imports before the params
        mm = re.match(r'\s*import\s+([^;]+);', txt[i:])
        if not mm:
            break
        imports += re.findall(r'([A-Za-z_]\w*)::\*', mm.group(1))
        i += mm.end()
    env, types = {k: (v if isinstance(v, int) else str(v)) for k, v in (overrides or {}).items()}, {}
    rest = txt[i:].lstrip()
    i = len(txt) - len(rest)
    if rest.startswith('#'):
        j = txt.index('(', i)
        k = _matching(txt, j)
        _params(_split_top(txt[j + 1:k]), env, types)
        i = k + 1
    j = txt.index('(', i)
    k = _matching(txt, j)
    plist = txt[j + 1:k]
    body = txt[k + 1:]
    end = re.search(r'\bendmodule\b', body)
    body = body[:end.start()] if end else body
    if '`' in plist:
        raise QualError(f'module {top}: unresolved macro in the port list ({re.search(r"`\w+", plist).group(0)})')
    pk = package_params(files)                             # lowest priority: pkg::NAME, imported NAME
    for pkg, penv in pk.items():
        for n_, e_ in penv.items():
            env.setdefault(f'{pkg}::{n_}', e_)
    for pkg in imports:
        for n_, e_ in (pk.get(pkg) or {}).items():
            env.setdefault(n_, e_)
    # body parameters (Verilog-2001 / non-ANSI): parameter / localparam statements
    for st in re.findall(r'\b(?:parameter|localparam)\b([^;]*);', body):
        try:
            _params(_split_top(st), env, types)
        except QualError:
            pass
    items = _split_top(plist)
    ports, last = [], None
    ansi = bool(re.search(r'\b(input|output|inout)\b', plist))
    decl = {}
    if not ansi:
        for d, rest_ in re.findall(r'\b(input|output|inout)\b([^;]*);', body):
            mm = re.match(r'\s*((?:(?:wire|logic|reg|var|bit|signed|unsigned)\b\s*)*)((?:\[[^\]]*\]\s*)*)(.*)$', rest_, re.S)
            for n in _split_top(mm.group(3)):
                decl[n.strip()] = (d, mm.group(2))
    for it in items:
        if not it:
            continue
        if not ansi:
            n = it.strip()
            if n not in decl:
                raise QualError(f'module {top}: port {n} has no direction declaration')
            ports.append((n, decl[n][0], _dims_width(decl[n][1], env)))
            continue
        if re.match(r'^[A-Za-z_]\w*\s*\.\s*\w+\s', it) or re.match(r'^interface\b', it):
            raise QualError(f'module {top}: interface port "{it}" — use a qual wrapper')
        mm = _PORT.match(it)
        if not mm:
            raise QualError(f'module {top}: port "{it[:60]}" not understood')
        d, kw, utype, dims, name, udims, _ = mm.groups()
        if udims and udims.strip():
            raise QualError(f'module {top}: unpacked port {name} — use a qual wrapper')
        if not d and not kw and not utype and not dims and last:
            d, w = last[0], last[1]                         # `input [7:0] a, b` continuation
        else:
            d = d or (last[0] if last else None)
            if not d:
                raise QualError(f'module {top}: port {name} has no direction')
            if utype and utype.strip() not in ('wire', 'logic', 'reg'):
                w = _type_width(utype.strip(), env, types) * _dims_width(dims, env)
            else:
                w = _dims_width(dims, env)
        ports.append((name, d, w))
        last = (d, w)
    if not ports:
        raise QualError(f'module {top}: no ports')
    return ports


def sv_param(v):
    if isinstance(v, bool):
        return "1'b1" if v else "1'b0"
    if isinstance(v, int):
        return str(v)
    s = str(v)
    return s if re.match(r"^(\d+)?'[sS]?[bBoOdDhH][0-9a-fA-F_]+$|^-?\d+$|^[A-Za-z_][\w:]*$", s) else json.dumps(s)


_CLK_SEG = re.compile(r'^(clk|clock|[a-z]clk|clki)$')
_NOT_CLK = {'en', 'enable', 'gate', 'gated', 'div', 'sel', 'cnt', 'count', 'req', 'ack', 'o', 'out', 'sync', 'cfg', 'mux'}


def clock_ports(ports, qclk):
    out = [qclk] if qclk else []
    for n, d, w in ports:
        segs = n.lower().split('_')
        if d == 'input' and w == 1 and n not in out and any(_CLK_SEG.match(s) for s in segs) \
                and not (set(segs) & _NOT_CLK):
            out.append(n)
    return out


_RST = re.compile(r'(?i)^(.*_)?(rst|reset|rstn|resetn|rst_n|reset_n|aresetn|areset|nreset|nrst|arst)(_?n|_?ni|_?i|_?b|_?in)?$')


def reset_ports(ports):
    out = []
    for n, d, w in ports:
        if d == 'input' and w == 1 and _RST.match(n):
            low = bool(re.search(r'(?i)(rstn|resetn|aresetn|nreset|nrst|_n$|_ni$|_b$|rst_n|reset_n)', n))
            out.append((n, 'low' if low else 'high'))
    return out


# ── plan ─────────────────────────────────────────────────────────────────────
def run_name(version):
    return 'q_' + re.sub(r'[^A-Za-z0-9]+', '_', version).strip('_').lower()


def block_name(d, p):
    return f'ipq_{d["family"]}_{p["name"]}'.lower()


def test_gate(p, d):
    """-> (gate dict | None, message)"""
    t = (p.get('qual') or {}).get('test') or {}
    if not t.get('cmd'):
        return None, 'no smoke test in the recipe'
    for g in TEST_GATES:
        cfgp = os.path.join(ROOT, g['node_config'])
        if not os.path.exists(cfgp):
            continue
        txt = open(cfgp).read()
        st = re.search(r'^\s*stages\s*\{([^}]*)\}', txt, re.M)
        sm = re.search(g['stage'], st.group(1)) if st else None
        if not sm:
            continue
        missing = [k for k in g['keys'].values() if k not in txt]
        if missing:
            return None, (f'{g["flow"]} has node {sm.group(1)} but not the keys {missing} '
                          '(wire TEST_GATES in RTL/utils/oss/ip_pool_qual.py)')
        recipes = os.path.join(P.RECIPES, d['family'])
        cmd = t['cmd'].replace('{recipes}', recipes).replace('{ip}', d['_dir'])
        tbs = [f for f in re.findall(r'(\S+\.s?v)\b', cmd) if os.path.exists(f)]
        top = re.search(r'(?:--top-module|--top|-s)\s+(\S+)', cmd)
        if not tbs or not top:
            return None, f'recipe test cmd: testbench file / top not found in "{t["cmd"][:80]}"'
        return {**g, 'stage_name': sm.group(1), 'tb': tbs, 'top': top.group(1), 'pass': t.get('pass') or ''}, \
            f'{g["flow"]} {sm.group(1)}'
    return None, 'pending node (no CBflow smoke-test / sim node yet — TEST_GATES)'


def plan_function(c, d, p, a, ips):
    q = p.get('qual') or {}
    hard_ip = d.get('kind') == 'hard'
    blk = block_name(d, p)
    phase = c['current_phase']
    rn = run_name(d['version'])
    bdir = os.path.join(c['workarea_path'], blk)
    idir = os.path.join(INPUTS, blk, phase)
    pl = {'family': d['family'], 'version': d['version'], 'function': p['name'], 'block': blk, 'phase': phase,
          'run': rn, 'block_dir': bdir, 'inputs': idir, 'kind': 'hard' if hard_ip else 'soft',
          'in_hierarchy': blk in c.get('block_list', []), 'period_ns': a.period_ns, 'files': {}, 'ucs': {},
          'chains': [], 'test': None, 'test_msg': '', 'problems': [], 'warnings': []}
    hdr = [f'# {blk} {{flow}} {phase} — IP-pool qualification of {d["family"]} {d["version"]} :: {p["name"]}',
           '# generated by ip_pool.py qualify (edit the recipe, not this file)']
    common = [('project(name)', f'"{PROJECT}"'), ('flow(type)', '"{flow}"'), ('flow(design_name)', f'"{blk}"'),
              ('flow(run_name)', f'"{rn}"'), ('flow(test_mode)', '"false"'), ('flow(use_lsf)', '"false"'),
              ('flow(use_xterm)', '"true"'), ('project(phase)', f'"{phase}"'),
              ('project(release,phase)', f'"{phase}"'), ('project(lib_config_tag)', f'"{c["lib_config_tag"]}"')]

    def uc(flow, extra):
        lines = [h.format(flow=flow) for h in hdr] + \
                [f'set {k:<30s} {v.format(flow=flow)}' for k, v in common + extra]
        pl['ucs'][flow] = (os.path.join(bdir, f'uc_{flow}_{phase}_{rn}.tcl'), '\n'.join(lines) + '\n')

    only = set((a.only or '').split(',')) - {''}
    want = lambda g: not only or g in only                     # noqa: E731

    if hard_ip:
        gds = next((f for f in hard.view_files(d, 'gds') if p['top'] in hard.gds_cells(f)), None)
        lvs_refs = [os.path.join(d['_dir'], f) for f in q.get('lvs_refs') or []] or \
            hard.view_files(d, 'spice') + hard.view_files(d, 'cdl')
        ref = next((f for f in lvs_refs if not f.endswith(('.v', '.vg')) and p['top'] in hard.spice_subckts(f)), None)
        if not gds:
            pl['problems'].append(f'no GDS view holding cell {p["top"]}')
        if not ref and not q.get('skip_lvs'):
            pl['problems'].append(f'no SPICE / CDL view with .subckt {p["top"]} (LVS reference)')
        extra = [('al_pv(input,gds)', f'"{gds or ""}"'), ('al_pv(input,netlist_lvs)', f'"{ref or ""}"'),
                 ('al_pv(oss,top)', f'"{p["top"]}"')]
        others = [f for f in lvs_refs if f != ref and not f.endswith(('.v', '.vg'))]
        if others:
            extra.append(('al_pv(oss,lvs,extra_netlists)', '{' + ' '.join(others) + '}'))
        wv = q.get('drc_waive') or []
        if wv:
            wf = os.path.join(idir, 'pv', f'{blk}_drc_waivers.yaml')
            pl['files'][wf] = yaml.safe_dump({'waivers': [
                {'rule': r, 'reason': f'recipe {d["family"]} qual.drc_waive (user-approved; see ip.yaml notes)',
                 'owner': c.get('owner') or 'unknown', 'expires': c.get('release,expiry_date') or ''} for r in wv]},
                sort_keys=False)
            extra.append(('al_pv(oss,waivers)', f'"{wf}"'))
        else:
            extra.append(('al_pv(oss,waivers)', '""'))
        bypass = (['drc1', 'drc_full1'] if q.get('skip_drc') else []) + (['lvs1'] if q.get('skip_lvs') else [])
        uc('AL_PV', extra)
        if want('pv'):
            pl['chains'].append([{'flow': 'AL_PV', 'bypass': bypass}])
        pl['test_msg'] = 'model: pending node (AD_MODEL needs an AD_SCHEMATIC release)'
        return pl

    # soft IP: wrapper, spec, filelist, SDC, UPF
    order = P.closure([f'{d["family"]}@{d["version"]}'], ips)
    fl = P.filelist_of(order)
    top = q.get('top', p['top'])
    params = q.get('params') or {}
    wrap = [os.path.join(P.RECIPES, d['family'], q['wrapper'])] if q.get('wrapper') else []
    try:
        ports = module_ports(wrap + fl.files, top, params, fl.defines)
    except QualError as e:
        pl['problems'].append(str(e))
        return pl
    clks = clock_ports(ports, q.get('clock'))
    rsts = reset_ports(ports)
    rtl = os.path.join(idir, 'rtl', f'{blk}.sv')
    pdecl = ',\n'.join(f'    {dr:<6} logic {"[" + str(w - 1) + ":0] " if w > 1 else ""}{n}' for n, dr, w in ports)
    pinst = (' #(\n' + ',\n'.join(f'        .{k}({sv_param(v)})' for k, v in params.items()) + '\n    )') if params else ''
    pl['files'][rtl] = (f'// {blk} — CBflow IP-pool qualification block (project {PROJECT})\n'
                        f'// {d["family"]} {d["version"]} :: {p["name"]} — {top} with the recipe qual parameters behind\n'
                        f'// flat ports (generated by ip_pool.py qualify; the IP is instantiated, never edited)\n'
                        f'module {blk} (\n{pdecl}\n);\n'
                        f'    {top}{pinst} u_dut (\n' + ',\n'.join(f'        .{n}({n})' for n, _, _ in ports)
                        + '\n    );\nendmodule\n')
    pct = float(q.get('io_delay_pct', 0))
    per = a.period_ns
    spec = {
        'spec_version': 1, 'block': blk, 'version': '1.0', 'vendor': 'smartsocs.com', 'library': PROJECT,
        'description': f'IP-pool qualification block: pool IP {d["family"]} {d["version"]} function {p["name"]} '
                       f'({top}, params {params or "default"}) behind flat ports.',
        'clocks': [{'name': 'core_clock' if n == q.get('clock') else f'clk_{n}', 'port': n, 'period_ns': per}
                   for n in clks],
        'resets': [{'name': f'reset_{n}', 'port': n, 'active': act, 'synchronous': False} for n, act in rsts],
        'ports': [{'name': n, 'dir': {'input': 'in', 'output': 'out', 'inout': 'inout'}[dr], 'width': w} for n, dr, w in ports],
        'io_timing': {'input_delay_pct': pct, 'output_delay_pct': pct},
        'power': {'upf_version': '2.1', 'domains': [{'name': 'PD_IPQ', 'elements': ['.'],
                                                     'supply': {'power': 'VPWR', 'ground': 'VGND'},
                                                     'switchable': False, 'states': {'ON': 1.80}}]},
        'rtl': {'top': blk, 'language': 'systemverilog', 'sources': wrap + [f'../rtl/{blk}.sv']},
        'ips': [{'inst': 'u_dut', 'ip': p['name'], 'version': d['version'],
                 **({'params': params} if params else {}),
                 **({'allow_candidate': True} if d['status'] != 'qualified' else {})}],
    }
    specf = os.path.join(idir, 'spec', f'{blk}.spec.yaml')
    pl['files'][specf] = (f'# {blk} — block specification (CBflow spec schema v1), {PROJECT} {phase}\n'
                          f'# generated by ip_pool.py qualify from the {d["family"]} recipe (qual.top / params / clock)\n'
                          + yaml.safe_dump(spec, sort_keys=False, width=110))
    flf = os.path.join(idir, f'{blk}.f')
    full = Filelist(files=fl.files + wrap + [rtl], incdirs=fl.incdirs, defines=fl.defines,
                    single_unit=fl.single_unit, blackbox=fl.blackbox)
    pl['files'][flf] = full
    sdc = [f'# {blk} functional constraints — IP-pool qualification: clock period {per} ns on every clock port,',
           f'# IO delays {pct} % of the period (recipe qual.io_delay_pct), generated by ip_pool.py qualify']
    names = [s['name'] for s in spec['clocks']]
    for s in spec['clocks']:
        sdc.append(f'create_clock -name {s["name"]} -period {per} [get_ports {s["port"]}]')
    iod = round(per * pct / 100.0, 3)
    ref = names[0] if names else 'vclk'
    if not names:
        sdc.append(f'create_clock -name vclk -period {per}   ;# combinational IP: IO paths against a virtual clock')
    nonclk = ' '.join(clks)
    sdc.append(f'set_input_delay  {iod} -clock {ref} '
               + (f'[delete_from_list [all_inputs] [get_ports {{{nonclk}}}]]' if clks else '[all_inputs]'))
    sdc.append(f'set_output_delay {iod} -clock {ref} [all_outputs]')
    if len(names) > 1:
        sdc.append('set_clock_groups -asynchronous ' + ' '.join(f'-group {{{n}}}' for n in names))
    for n, _ in rsts:
        sdc.append(f'set_false_path -from [get_ports {n}]')
    sdcf = os.path.join(idir, f'{blk}.func.sdc')
    pl['files'][sdcf] = '\n'.join(sdc) + '\n'
    upff = os.path.join(idir, f'{blk}.upf')
    pl['files'][upff] = '\n'.join([
        f'# {blk} power intent (IEEE 1801-2.1) — generated by ip_pool.py qualify', 'upf_version 2.1', 'set_scope .', '',
        'create_power_domain PD_IPQ -include_scope', '',
        'create_supply_port VPWR -direction in', 'create_supply_port VGND -direction in',
        'create_supply_net  VPWR', 'create_supply_net  VGND',
        'connect_supply_net VPWR -ports VPWR', 'connect_supply_net VGND -ports VGND',
        'set_domain_supply_net PD_IPQ -primary_power_net VPWR -primary_ground_net VGND', '',
        'add_port_state VPWR -state {ON 1.80}', 'add_port_state VGND -state {GND 0.00}',
        f'create_pst pst_{blk} -supplies {{VPWR VGND}}', f'add_pst_state RUN -pst pst_{blk} -state {{ON  GND}}']) + '\n'

    uc('RTL_SPEC', [('rtl_spec(tool,name)', '"rtlcheck"'), ('rtl_spec(input,spec)', f'"{specf}"')])
    waiv = os.path.join(idir, 'rtl', f'{blk}_rtl_waivers.yaml')
    gate, pl['test_msg'] = test_gate(p, d)
    lint_extra = [('rtl_lint(tool,name)', '"verilator"'), ('rtl_lint(input,release_tag)', '"SPEC_EXIT"'),
                  ('rtl_lint(oss,waivers)', f'"{waiv}"' if os.path.exists(waiv) else '""')]
    if gate and gate['flow'] == 'RTL_LINT':
        pl['test'] = {'flow': 'RTL_LINT', 'stage': gate['stage_name'], 'status': gate['status']}
        lint_extra += [(f'rtl_lint({gate["keys"]["tb"]})', '{' + ' '.join(gate['tb']) + '}'),
                       (f'rtl_lint({gate["keys"]["top"]})', f'"{gate["top"]}"'),
                       (f'rtl_lint({gate["keys"]["pass"]})', '{' + gate['pass'] + '}')]
    uc('RTL_LINT', lint_extra)
    stag = f'{phase}_SYNTH_{rn}'
    uc('SYNTH', [('flow(run_type)', '"hier"'), ('synth(tool,name)', '"yosys"'),
                 ('synth(input,rtl_filelist)', f'"{flf}"'), ('synth(input,rtl_format)', '"sverilog"'),
                 ('synth(input,sdc_func_file)', f'"{sdcf}"'), ('synth(input,upf_file)', f'"{upff}"'),
                 ('project(release,tag)', f'"{stag}"')])
    # signoff STA reads only its release (explicit input paths are refused); the resolver takes the
    # SYNTH release's <design>.v for the .pt.v handshake
    sta_extra = [('flow(run_type)', '"hier"'), ('sta(tool,name)', '"opensta"'),
                 ('sta(input,release_tag)', f'"{stag}"   ;# synthesis netlist (no layout: no DEF / SPEF)'),
                 ('sta(oss,allow_no_spef)', 'true')]
    sta_cfg = open(os.path.join(ROOT, 'PD', 'config', 'flow', 'v1.0.0', 'node_configs', 'STA_opensta_config.tcl')).read()
    ib = a.ideal_buffering
    if ib == 'auto':
        ib = 'on' if re.search(r'^\s*oss,sta,ideal_buffering\s', sta_cfg, re.M) else 'off'
    if ib == 'on':
        sta_extra += [('sta(oss,sta,ideal_buffering)', 'true   ;# unplaced netlist: high fanout buffered, ideal clocks'),
                      ('sta(oss,tool,timing)', '"openroad"')]
    pl['ideal_buffering'] = ib == 'on'
    uc('STA', sta_extra)
    if not clks:
        pl['warnings'].append('no clock port: Fmax not measured (STA skipped)')
    lint_chain = [s for s in (({'flow': 'RTL_SPEC'} if want('spec') or want('lint') else None),
                              ({'flow': 'RTL_LINT'} if want('lint') else None)) if s]
    syn_chain = [s for s in (({'flow': 'SYNTH'} if want('synth') or want('sta') else None),
                             ({'flow': 'STA', 'bypass': ['extraction1']} if want('sta') and clks else None)) if s]
    pl['chains'] = [ch for ch in (lint_chain, syn_chain) if ch]
    pl['sta_release'] = stag
    return pl


def write_inputs(pl):
    for path, content in pl['files'].items():
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if isinstance(content, Filelist):
            write_filelist(path, content, [f'{pl["block"]} — {pl["family"]} {pl["version"]} :: {pl["function"]}: '
                                           'ip_pool resolve closure + qual wrapper + block wrapper (ip_pool.py qualify)'])
        else:
            open(path, 'w').write(content)
    os.makedirs(pl['block_dir'], exist_ok=True)
    for flow, (path, text) in pl['ucs'].items():
        open(path, 'w').write(text)


# ── launch (bin/cbflow only) ─────────────────────────────────────────────────
def run_dir_of(pl, flow):
    return os.path.join(pl['block_dir'], f'{pl["phase"]}_run_{flow}_{pl["block"]}_{pl["run"]}')


class Launcher:
    def __init__(self, pls, max_par):
        self.pls = pls
        self.sem = threading.Semaphore(max_par)
        self.lock = threading.Lock()

    def say(self, msg):
        with self.lock:
            print(f'[{time.strftime("%H:%M:%S")}] {msg}', flush=True)

    def sh(self, cmd, cwd, log):
        with open(log, 'a') as fh:
            fh.write(f'\n$ (cd {cwd} && {" ".join(cmd)})\n')
            fh.flush()
            r = subprocess.run(cmd, cwd=cwd, stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        return r.returncode

    def step(self, pl, st, state):
        flow = st['flow']
        uc_path = pl['ucs'][flow][0]
        rd = run_dir_of(pl, flow)
        log = os.path.join(pl['block_dir'], 'logs', f'ipq_{flow}_{pl["run"]}.log')
        os.makedirs(os.path.dirname(log), exist_ok=True)
        t0 = time.time()
        rec = state['runs'].setdefault(flow, {})
        rec.update({'run_dir': rd, 'log': log, 'started': datetime.datetime.now().isoformat(timespec='seconds'),
                    'result': 'RUNNING'})
        self.save(pl, state)
        if os.path.isdir(rd):
            ucr = os.path.join(rd, 'setup', 'user_config.tcl')
            if not os.path.exists(ucr) or open(ucr).read() != open(uc_path).read():
                shutil.copy2(uc_path, ucr)
            self.say(f'{pl["block"]}: {flow} retrace {os.path.basename(rd)}')
            if self.sh([CB, 'run', 'retrace', '--from', FIRST_STAGE[flow]], rd, log):
                m = re.findall(r'Valid stages:\s*(\S+?),', open(log).read())
                if not m or self.sh([CB, 'run', 'retrace', '--from', m[-1]], rd, log):
                    rec['result'] = 'RETRACE_FAILED'
                    return False
        else:
            self.say(f'{pl["block"]}: {flow} workspace create ({os.path.basename(uc_path)})')
            if self.sh([CB, 'workspace', 'create', '--config', uc_path], pl['block_dir'], log) or not os.path.isdir(rd):
                rec['result'] = 'CREATE_FAILED'
                return False
        for s in st.get('bypass', []):
            self.sh([CB, 'run', 'bypass', '--stages', s], rd, log)
        self.say(f'{pl["block"]}: {flow} run all ({os.path.basename(rd)})')
        mark = os.path.getsize(log)
        self.sh([CB, 'run', 'all'], rd, log)
        with open(log, errors='replace') as fh:
            fh.seek(mark)
            txt = re.sub(r'\x1b\[[0-9;]*m', '', fh.read())
        res = re.findall(r'result=(\w+)', txt)
        rec['result'] = res[-1] if res else 'UNKNOWN'
        rec['finished'] = datetime.datetime.now().isoformat(timespec='seconds')
        rec['minutes'] = round((time.time() - t0) / 60.0, 1)
        self.say(f'{pl["block"]}: {flow} {rec["result"]} ({rec["minutes"]} min) — triage: '
                 f'python3 global/utils/commands/log_triage.py --run {rd}' if rec['result'] != 'PASS'
                 else f'{pl["block"]}: {flow} PASS ({rec["minutes"]} min)')
        return rec['result'] == 'PASS'

    def save(self, pl, state):
        with self.lock:
            p = os.path.join(pl['block_dir'], 'logs', f'ipq_{pl["run"]}.json')
            os.makedirs(os.path.dirname(p), exist_ok=True)
            json.dump(state, open(p + '.tmp', 'w'), indent=1)
            os.replace(p + '.tmp', p)

    def chain(self, pl, ch, state):
        with self.sem:
            for st in ch:
                if not self.step(pl, st, state):
                    for rest in ch[ch.index(st) + 1:]:
                        state['runs'].setdefault(rest['flow'], {})['result'] = f'SKIPPED ({st["flow"]} failed)'
                    break
                self.save(pl, state)
        self.save(pl, state)

    def run(self):
        threads = []
        for pl in self.pls:
            sp = os.path.join(pl['block_dir'], 'logs', f'ipq_{pl["run"]}.json')
            state = json.load(open(sp)) if os.path.exists(sp) else {}
            state.update({'ip': f'{pl["family"]}@{pl["version"]}', 'function': pl['function'], 'block': pl['block'],
                          'phase': pl['phase'], 'run': pl['run'], 'period_ns': pl['period_ns'],
                          'ideal_buffering': pl.get('ideal_buffering'), 'sta_release': pl.get('sta_release'),
                          'test': pl['test'], 'test_msg': pl['test_msg'], 'qualified_at': now()})
            state.setdefault('runs', {})
            for ch in pl['chains']:
                t = threading.Thread(target=self.chain, args=(pl, ch, state))
                t.start()
                threads.append(t)
        for t in threads:
            t.join()


def cmd_qualify(a):
    n, v = P.split_at(a.ip)
    ips = P.all_ips()
    d = P.find_family(n, v, ips)
    if d['status'] == 'rejected':
        P.die(f'{d["family"]} {d["version"]} is rejected ({d.get("notes", "")})')
    c = project_cfg()
    fns = [p for p in d['provides'] if not a.function or p['name'] == a.function]
    if not fns:
        P.die(f'{d["family"]} has no function {a.function} ({", ".join(p["name"] for p in d["provides"])})')
    pls = []
    for p in fns:
        try:
            pls.append(plan_function(c, d, p, a, ips))
        except (QualError, P.PoolError) as e:
            P.die(f'{p["name"]}: {e}')
    print(f'qualify {d["family"]} {d["version"]} ({d["status"]}) — project {PROJECT}, phase {c["current_phase"]}, '
          f'workarea {c["workarea_path"]}')
    for pl in pls:
        print(f'\n  {pl["function"]} -> block {pl["block"]} ({"in" if pl["in_hierarchy"] else "NOT in"} the hierarchy), '
              f'run {pl["run"]}, {pl["kind"]} IP')
        for f in pl['files']:
            print(f'    input  {os.path.relpath(f, ROOT)}')
        for flow, (path, _) in pl['ucs'].items():
            print(f'    uc     {path}')
        for ch in pl['chains']:
            print('    chain  ' + ' -> '.join(st['flow'] + (f' (bypass {",".join(st["bypass"])})' if st.get('bypass') else '')
                                          for st in ch))
        print(f'    test   {pl["test_msg"]}')
        if pl.get('ideal_buffering') is not None:
            print(f'    STA    ideal buffering {"on" if pl["ideal_buffering"] else "off"}')
        for w in pl['warnings']:
            print(f'    WARN   {w}')
        for pr in pl['problems']:
            print(f'    PROBLEM {pr}')
    bad = [pl for pl in pls if pl['problems']]
    if a.dry_run:
        if a.show:
            for pl in pls:
                for f, content in pl['files'].items():
                    if not isinstance(content, Filelist):
                        print(f'\n----- {f}\n{content}', end='')
                for flow, (path, text) in pl['ucs'].items():
                    print(f'\n----- {path}\n{text}', end='')
        miss = [(pl['block'], f'{pl["family"]} {pl["version"]} {pl["function"]} qualification block')
                for pl in pls if not pl['in_hierarchy']]
        if miss:
            print('\nproject-config edit needed before these runs can launch:\n' + hierarchy_edit(c, miss))
        print('\n(dry run: nothing written, nothing launched)')
        return
    if bad:
        P.die('fix the problems above (recipe qual top / wrapper / views) — nothing written')
    for pl in pls:
        write_inputs(pl)
    missing = [(pl['block'], f'{pl["family"]} {pl["version"]} {pl["function"]} qualification block')
               for pl in pls if not pl['in_hierarchy']]
    if missing:
        print('\nSTOP: new qualification block(s) — project-config edit needed (configs are protected; '
              'ask the user), then rerun qualify:\n' + hierarchy_edit(c, missing))
        sys.exit(2)
    if a.no_run:
        print('\ninputs and user configs written (--no-run: nothing launched)')
        return
    Launcher(pls, a.max_parallel).run()
    print(f'\nruns finished — record the results: python3 RTL/utils/oss/ip_pool.py record {d["family"]}@{d["version"]}'
          + (f' --function {a.function}' if a.function else ''))
    for pl in pls:
        sp = os.path.join(pl['block_dir'], 'logs', f'ipq_{pl["run"]}.json')
        st = json.load(open(sp))
        print(f'  {pl["function"]:24} ' + '  '.join(f'{k} {v.get("result")}' for k, v in st['runs'].items()))


# ── record ───────────────────────────────────────────────────────────────────
def _read(p):
    return open(p, errors='replace').read() if os.path.exists(p) else None


def _validate(rd, flow, node):
    p = os.path.join(rd, 'work', flow, node, 'run', f'{node}_validate.json')
    try:
        return json.load(open(p)).get('verdict')
    except (OSError, ValueError):
        return None


def rec_lint(rd):
    rpt = _read(os.path.join(rd, 'work', 'RTL_LINT', 'report1', 'reports', 'lint_signoff.rpt'))
    st = _read(os.path.join(rd, 'work', 'RTL_LINT', 'report1', 'outputs', 'signoff.status'))
    if rpt is None:
        return {'result': 'missing', 'note': 'no lint_signoff.rpt (run not finished?)'}
    g = lambda k: int((re.search(rf'^\s*{k}\s*:\s*(\d+)', rpt, re.M) or [0, 0])[1])   # noqa: E731
    ip_err = ip_warn = 0
    csv = _read(os.path.join(rd, 'work', 'RTL_LINT', 'waiver_apply1', 'outputs', 'violations_final.csv')) or ''
    import csv as _csv
    for row in _csv.DictReader(csv.splitlines()):
        if row.get('status') == 'excluded':
            ip_err += row.get('severity') == 'error'
            ip_warn += row.get('severity') == 'warning'
    tools = (re.search(r'^\s*Tools\s*:\s*(.*)$', rpt, re.M) or [None, ''])[1].strip()
    signoff = (st or '').strip().split('\n')[0] or 'missing'
    return {'result': 'pass' if signoff == 'PASS' and ip_err == 0 else 'fail', 'signoff': signoff,
            'open_errors': g('Open errors'), 'open_warnings': g('Open warnings'), 'waived': g('Waived'),
            'ip_errors': ip_err, 'ip_warnings': ip_warn, 'tools': tools}


def rec_synth(rd, c):
    st = _read(os.path.join(rd, 'work', 'SYNTH', 'synthesis1', 'reports', 'synthesis_stat.rpt'))
    if st is None:
        return {'result': 'missing', 'note': 'no synthesis_stat.rpt'}
    m = re.findall(r'Chip area for (?:top )?module .*?:\s*([\d.]+)', st)
    cells = re.findall(r'Number of cells:\s*(\d+)', st)
    if not cells:                                   # newer yosys: "<n> cells" summary line
        cells = re.findall(r'^\s*(\d+)\s+[\d.Ee+]+\s+cells\s*$', st, re.M)
    area = float(m[-1]) if m else None
    log = _read(os.path.join(rd, 'work', 'SYNTH', 'synthesis1', 'run', 'synthesis1.log')) or ''
    ls = re.findall(r'Mapping library set:\s*(\S+)', log)
    ok = area is not None and _validate(rd, 'SYNTH', 'synthesis1') in ('PASS', 'PASS_WAIVED')
    return {'result': 'pass' if ok else 'fail', 'area_um2': area, 'cells': int(cells[-1]) if cells else None,
            'lib_set': ls[-1] if ls else None, 'lib_tag': c.get('lib_config_tag')}


def rec_sta(rd, period, pct):
    summ = _read(os.path.join(rd, 'work', 'STA', 'merge_reports1', 'outputs', 'sta_summary.rpt'))
    if summ is None:
        return {'note': 'no sta_summary.rpt'}
    rows = re.findall(r'^(\S+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s*$', summ, re.M)
    rows = [(s, float(w)) for s, w, *_ in rows if s != 'scenario']
    if not rows:
        return {'note': 'no scenario rows in sta_summary.rpt'}
    scen, wns = min(rows, key=lambda r: r[1])
    crit = period - wns
    if pct and crit > 0:
        crit = crit / (1.0 + pct / 100.0)
    return {'fmax_mhz': round(1000.0 / crit, 1) if crit > 0 else None, 'period_ns': period, 'io_delay_pct': pct,
            'setup_wns_ns': round(wns, 3), 'fmax_scenario': scen}


def rec_test(st, rd_lint):
    t = st.get('test')
    if not t:
        return {'kind': 'smoke', 'result': 'pending', 'note': st.get('test_msg') or 'pending node'}
    s = _read(os.path.join(rd_lint, t['status'].format(stage=t['stage'])))
    if s is None:
        v = _validate(rd_lint, t['flow'], t['stage'])
        return {'kind': 'smoke', 'result': 'pass' if v in ('PASS', 'PASS_WAIVED') else 'fail' if v else 'missing',
                'node': f'{t["flow"]} {t["stage"]}'}
    return {'kind': 'smoke', 'result': 'pass' if s.strip().startswith('PASS') else 'fail', 'node': f'{t["flow"]} {t["stage"]}'}


def rec_pv(rd):
    rpt = _read(os.path.join(rd, 'work', 'AL_PV', 'signoff1', 'reports', 'al_pv_signoff.rpt'))
    if rpt is None:
        return {'result': 'missing'}, {'result': 'missing'}
    g = lambda k: (re.search(rf'^\s*{k}\s*:\s*(.*)$', rpt, re.M) or [None, ''])[1].strip()   # noqa: E731
    num = lambda s: int(re.match(r'\d+', s).group(0)) if re.match(r'\d+', s) else None      # noqa: E731
    by = os.path.exists(os.path.join(rd, 'work', 'AL_PV', 'drc1', 'BYPASSED'))
    drc = {'result': 'skipped' if by else ('pass' if num(g('Open DRC')) == 0 else 'fail'),
           'open': num(g('Open DRC')), 'klayout': num(g('KLayout DRC')), 'magic': num(g('Magic DRC')),
           'waived': num(g('Waived DRC'))}
    lby = os.path.exists(os.path.join(rd, 'work', 'AL_PV', 'lvs1', 'BYPASSED'))
    final = g('LVS result')
    lvs = {'result': 'skipped' if lby else ('pass' if hard.LVS_PASS.search(final) else 'fail'), 'final': final or 'no result'}
    return drc, lvs


def record_function(d, p, c):
    blk = block_name(d, p)
    rn = run_name(d['version'])
    bdir = os.path.join(c['workarea_path'], blk)
    sp = os.path.join(bdir, 'logs', f'ipq_{rn}.json')
    st = json.load(open(sp)) if os.path.exists(sp) else {'runs': {}}
    phase = st.get('phase') or c['current_phase']
    rd = lambda f: (st['runs'].get(f) or {}).get('run_dir') or \
        os.path.join(bdir, f'{phase}_run_{f}_{blk}_{rn}')              # noqa: E731
    q = p.get('qual') or {}
    runs = {f: rd(f) for f in (['AL_PV'] if d.get('kind') == 'hard' else ['RTL_SPEC', 'RTL_LINT', 'SYNTH', 'STA'])
            if os.path.isdir(rd(f))}
    if not runs:
        raise QualError(f'{blk}: no qualification runs ({bdir}/{phase}_run_*_{blk}_{rn}) — run qualify first')
    res = {'top': q.get('top', p['top']) if d.get('kind') != 'hard' else p['top'], 'block': blk}
    if d.get('kind') == 'hard':
        probs, _ = hard.check_views(d['_dir'], d.get('views') or {}, [p])
        res['views'] = {'result': 'fail' if probs else 'pass', 'missing': probs,
                        'have': sorted(d.get('views') or {})}
        if 'AL_PV' in runs:
            res['drc'], res['lvs'] = rec_pv(runs['AL_PV'])
        lefs = hard.view_files(d, 'lef')
        size = next((hard.lef_macros(f).get(p['top']) for f in lefs if hard.lef_macros(f).get(p['top'])), None)
        if size:
            res['macro'] = {'width_um': size[0], 'height_um': size[1], 'area_um2': round(size[0] * size[1], 1)}
        res['model'] = {'result': 'pending', 'note': 'AD_MODEL needs an AD_SCHEMATIC release (pending node)'}
        # mandatory timing library: provider full set, else generated (no tool: file generation)
        try:
            res['liberty'] = hard.liberty_gate(d, p, P.policy())
        except ValueError as e:
            res['liberty'] = {'result': 'fail', 'error': str(e)}
    else:
        res['params'] = q.get('params') or {}
        if 'RTL_LINT' in runs:
            res['lint'] = rec_lint(runs['RTL_LINT'])
        elif 'RTL_SPEC' in runs:
            res['lint'] = {'result': 'fail', 'note': f'RTL_SPEC {(st["runs"].get("RTL_SPEC") or {}).get("result")}'}
        if 'SYNTH' in runs:
            res['synth'] = rec_synth(runs['SYNTH'], c)
            if 'STA' in runs:
                res['synth'].update(rec_sta(runs['STA'], float(st.get('period_ns') or 10.0), float(q.get('io_delay_pct', 0))))
                res['synth']['sta_ideal_buffering'] = bool(st.get('ideal_buffering'))
        res['test'] = rec_test(st, runs.get('RTL_LINT', ''))
    res['cbflow_runs'] = {f: {'run_dir': r, 'result': (st['runs'].get(f) or {}).get('result', 'unknown')}
                          for f, r in runs.items()}
    res['recorded'] = now()
    return res


def gates_ok(d, funcs):
    """-> (all pass, pending gates) over every function"""
    pend, ok = [], True
    for p in d['provides']:
        r = funcs.get(p['name']) or {}
        gates = ['views', 'drc', 'lvs', 'model', 'liberty'] if d.get('kind') == 'hard' else ['lint', 'synth', 'test']
        for g in gates:
            v = (r.get(g) or {}).get('result')
            if v == 'pending':
                pend.append(f'{p["name"]}.{g}')
            elif v not in ('pass', 'skipped') or (g in ('views', 'synth', 'lint', 'liberty') and v != 'pass'):
                ok = False
    return ok, pend


def cmd_record(a):
    n, v = P.split_at(a.ip)
    d = P.find_family(n, v)
    c = project_cfg()
    path = os.path.join(d['_dir'], 'ip.yaml')
    ip = P.load_yaml(path)
    old = copy.deepcopy(ip)
    funcs = copy.deepcopy((ip.get('qualification') or {}).get('functions') or {})
    for p in d['provides']:
        if a.function and p['name'] != a.function:
            continue
        try:
            funcs[p['name']] = record_function(d, p, c)
        except QualError as e:
            print(f'record: {p["name"]}: {e}')
    ok, pend = gates_ok(d, funcs)
    ip['qualification'] = {'date': now(), 'method': f'CBflow runs, project {PROJECT}', 'functions': funcs}
    if ip['status'] in ('candidate', 'qualified'):
        if ok and not pend:
            ip['status'] = 'qualified'
        elif not ok:
            ip['status'] = 'candidate'
        # pending gates (no CBflow node yet) neither promote nor demote
    errs = P.validate({k: v for k, v in ip.items() if k != '_dir'}, 'ip.schema.json', os.path.relpath(path, P.POOL))
    diff = ''.join(difflib.unified_diff(yaml.safe_dump(old, sort_keys=False, width=110).splitlines(True),
                                        yaml.safe_dump(ip, sort_keys=False, width=110).splitlines(True),
                                        f'a/{os.path.relpath(path, ROOT)}', f'b/{os.path.relpath(path, ROOT)}'))
    print(diff or '(no change)')
    for e in errs:
        print(f'SCHEMA: {e}')
    print(f'{d["family"]} {d["version"]}: status {old["status"]} -> {ip["status"]}'
          + (f'; pending gates (no CBflow node): {", ".join(pend)}' if pend else '')
          + ('' if ok else '; a gate failed'))
    if errs:
        P.die('ip.yaml would not validate — not written')
    if a.dry_run:
        print('(dry run: ip.yaml not written)')
        return
    if old['status'] == 'qualified' and not a.force:
        print('(qualified version: the version directory is immutable — ip.yaml not written; '
              're-record with --force after the user approves the re-qualification)')
        return
    P.dump_yaml(path, ip)
    print(f'written {os.path.relpath(path, ROOT)} — then: ip_pool.py catalog --rebuild && ip_pool.py lint-meta')
