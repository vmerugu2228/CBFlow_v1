#!/usr/bin/env python3
"""Analog-layout checks for the CBflow open-source AL flows (AL_GEN / AL_LAYOUT /
AL_PV / AL_PEX / AL_ABSTRACT). Runs inside the CBflow tool container (python3,
PyYAML). The layout readers and the LVS reference handling are those of the IP
pool's hard-IP qualification (RTL/utils/oss/ip_pool_hard.py) — imported, not
copied — so a pool IP and an AL_PV run of the same layout give the same result.

  layout-check  --gds <g> --cell <c> --ports <ports.txt> --bbox <bbox.txt>
                [--netlist <spice>] [--ignore <glob> …] [--must-match true|false]
                -o <report> --status <file>
                top cell present in the GDS, layout ports vs the schematic
                .subckt pins, bounding box / area
  drc-collect   [--klayout-why <f>] [--magic-why <f>] -o violations.csv
                per-rule counts of both DRC engines ("<count> <rule>" lines)
                -> rule,engine,count,status,waiver
  waive         --violations <csv> [--waivers <yaml>] [--today YYYY-MM-DD]
                -o violations_final.csv --report <rpt>
                waivers: [{rule (glob), engine? (klayout|magic), reason, owner,
                expires (YYYY-MM-DD)}] — reason / owner / expires mandatory;
                expired waivers do not apply (listed); a malformed one fails
  pv-signoff    --violations <final csv> --lvs <lvs.rpt> --design <d>
                [--max-drc N] -o <signoff.rpt> --status <file>
                PASS = open DRC <= max and LVS match
  lvs-prep      --ref <lvs.spice> [--extra <spice> …] --pdk <pdk> --work <dir>
                -o <list.txt>
                the schematic-side files for Netgen circuit 2 in read order: the
                sky130_fd_sc_* SPICE libraries of std cells the reference uses
                without defining, then the reference(s) with PDK diodes
                normalised (ip_pool_hard)
  lvs-result    --rpt <netgen report> --pass <regex> --design <d>
                [--ext <spice>] [--ref <spice>] -o <lvs.rpt>
  pex-check     --pex <raw spice> --cell <c> --netlist <lvs.spice>
                -o <d>.pex.spice --report <pex.rpt> --status <file>
                top .subckt pins = schematic pins, rewritten in schematic order;
                R / C / device counts
  pin-classes   --ports <ports.txt> --cell <c> [--model <v>] [--power <glob> …]
                [--ground <glob> …] -o <classes.txt>
                "<pin> <class> <use>" per port for Magic `port … class|use`
  abstract-check --lef <lef> --cell <c> --netlist <lvs.spice> [--model <v>]
                [--must-match true|false] -o <report> --status <file>
"""
import argparse
import csv
import datetime
import fnmatch
import os
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_RTL_OSS = os.path.join(os.environ.get('CBFLOW_RTL_DIR') or os.path.join(_HERE, '..', '..', '..', 'RTL'),
                        'utils', 'oss')
sys.path.insert(0, os.path.normpath(_RTL_OSS))
import ip_pool_hard as iph  # noqa: E402  (gds_cells, lef_macros, normalise_reference, std_cell_libs)

VCOLS = ['rule', 'engine', 'count', 'status', 'waiver']


def _die(msg):
    print(f'ERROR: {msg}', file=sys.stderr)
    sys.exit(1)


def _lines(path):
    return [l.strip() for l in open(path, errors='replace') if l.strip()]


def _spice_logical(path):
    """SPICE lines with '+' continuations joined, comments dropped"""
    out = []
    for raw in open(path, errors='replace'):
        l = raw.rstrip('\n')
        if l.lstrip().startswith('*') or not l.strip():
            continue
        if l.lstrip().startswith('+') and out:
            out[-1] += ' ' + l.lstrip()[1:].strip()
        else:
            out.append(l.strip())
    return out


def subckt_pins(path, cell):
    """pins of `.subckt <cell>` (parameters key=value dropped)"""
    for l in _spice_logical(path):
        t = l.split()
        if len(t) >= 2 and t[0].lower() == '.subckt' and t[1] == cell:
            return [p for p in t[2:] if '=' not in p and p.lower() != 'params:']
    return None


def verilog_ports(path, cell):
    """{port: direction} of `module <cell>` (ANSI or non-ANSI declarations)"""
    txt = re.sub(r'//[^\n]*|/\*.*?\*/', ' ', open(path, errors='replace').read(), flags=re.S)
    m = re.search(r'\bmodule\s+' + re.escape(cell) + r'\b(.*?)\bendmodule\b', txt, re.S)
    if not m:
        return None
    body = m.group(1)
    out = {}
    parts = re.split(r'\b(input|output|inout)\b', body)
    for d, chunk in zip(parts[1::2], parts[2::2]):
        chunk = re.sub(r'\[[^\]]*\]', ' ', re.split(r'[;)]', chunk)[0])
        for tok in re.split(r'[,\s]+', chunk):
            if not tok or tok in ('wire', 'reg', 'logic', 'var', 'signed', 'unsigned', 'real', 'wreal',
                                  'electrical', 'tri', 'supply0', 'supply1'):
                continue
            if re.match(r'^[A-Za-z_]\w*$', tok):
                out.setdefault(tok, d)
    return out


def _bbox(path):
    v = [float(x) for x in open(path).read().split()[:4]]
    return v


def _write_report(path, lines):
    with open(path, 'w') as fh:
        fh.write('\n'.join(lines) + '\n')
    print('\n'.join(lines), file=sys.stderr)


def _status(path, ok):
    with open(path, 'w') as fh:
        fh.write(('PASS' if ok else 'FAIL') + '\n')


def _pin_compare(layout, schem, ignore):
    keep = lambda p: not any(fnmatch.fnmatch(p, g) for g in ignore)  # noqa: E731
    lay = sorted({p for p in layout if keep(p)})
    sch = sorted({p for p in schem if keep(p)})
    missing = [p for p in sch if p not in lay]
    extra = [p for p in lay if p not in sch]
    return lay, sch, missing, extra


# ── layout-check ─────────────────────────────────────────────────────────────
def cmd_layout_check(a):
    cells = iph.gds_cells(a.gds)
    has_top = a.cell in cells
    ports = _lines(a.ports)
    bb = _bbox(a.bbox)
    w, h = bb[2] - bb[0], bb[3] - bb[1]
    lines = [f'Layout check — {a.cell}', f'  GDS             : {a.gds}',
             f'  GDS cells       : {len(cells)}',
             f'  Top cell        : {"present" if has_top else "MISSING"}',
             f'  Width (um)      : {w:.3f}', f'  Height (um)     : {h:.3f}',
             f'  Area (um2)      : {w * h:.1f}',
             f'  Bounding box    : {" ".join(f"{x:.3f}" for x in bb)}',
             f'  Layout pins     : {len(ports)}  {" ".join(ports)}']
    # no ports: fails a check against the schematic, reported otherwise (AL_GEN)
    ok = has_top and (len(ports) > 0 or not a.netlist)
    if not ports:
        lines.append('  NOTE: the top cell has no ports (pin labels defined as ports)')
    if a.netlist:
        sch = subckt_pins(a.netlist, a.cell)
        if sch is None:
            lines.append(f'  Schematic pins  : .subckt {a.cell} NOT FOUND in {a.netlist}')
            ok = False
        else:
            lay, sch2, missing, extra = _pin_compare(ports, sch, a.ignore or [])
            n = len(missing) + len(extra)
            lines += [f'  Schematic pins  : {len(sch)}  {" ".join(sch)}',
                      f'  Pin mismatches  : {n}']
            if missing:
                lines.append(f'  Missing in layout   : {" ".join(missing)}')
            if extra:
                lines.append(f'  Extra in layout     : {" ".join(extra)}')
            if n and a.must_match == 'true':
                ok = False
    lines.append(f'  Status          : {"PASS" if ok else "FAIL"}')
    _write_report(a.output, lines)
    _status(a.status, ok)


# ── DRC ──────────────────────────────────────────────────────────────────────
def _read_why(path):
    out = []
    if path and os.path.exists(path):
        for l in _lines(path):
            m = re.match(r'^(\d+)\s+(.*)$', l)
            if m and int(m.group(1)) > 0:
                out.append((m.group(2).strip(), int(m.group(1))))
    return out


def cmd_drc_collect(a):
    rows = []
    for eng, f in (('klayout', a.klayout_why), ('magic', a.magic_why)):
        if f and not os.path.exists(f):
            _die(f'{eng} DRC per-rule file not found: {f}')
        for rule, n in _read_why(f):
            rows.append({'rule': rule, 'engine': eng, 'count': n, 'status': 'open', 'waiver': ''})
    with open(a.output, 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=VCOLS)
        w.writeheader()
        w.writerows(rows)
    print(f'{len(rows)} DRC rule(s) with violations, {sum(r["count"] for r in rows)} violation(s)', file=sys.stderr)


def _read_csv(path):
    with open(path, newline='') as fh:
        return list(csv.DictReader(fh))


def cmd_waive(a):
    rows = _read_csv(a.violations)
    today = datetime.date.fromisoformat(a.today) if a.today else datetime.date.today()
    waivers, bad, expired = [], [], []
    if a.waivers:
        import yaml
        w = yaml.safe_load(open(a.waivers)) or {}
        lst = w.get('waivers', w) if isinstance(w, dict) else w
        for i, x in enumerate(lst or []):
            if not isinstance(x, dict):
                bad.append(f'waiver {i}: not a mapping')
                continue
            miss = [k for k in ('rule', 'reason', 'owner', 'expires') if not x.get(k)]
            if miss:
                bad.append(f'waiver {i}: missing {miss}')
                continue
            try:
                exp = x['expires'] if isinstance(x['expires'], datetime.date) \
                    else datetime.date.fromisoformat(str(x['expires']))
            except ValueError:
                bad.append(f'waiver {i}: expires {x["expires"]!r} is not YYYY-MM-DD')
                continue
            if exp < today:
                expired.append(f'waiver {i} ({x["rule"]}) expired {exp}')
                continue
            x['_used'] = 0
            waivers.append(x)
    for r in rows:
        if r['status'] != 'open':
            continue
        for x in waivers:
            if not fnmatch.fnmatch(r['rule'], str(x['rule'])):
                continue
            if x.get('engine') and str(x['engine']) != r['engine']:
                continue
            r['status'] = 'waived'
            r['waiver'] = f'{x["owner"]} until {x["expires"]}: {x["reason"]}'
            x['_used'] += 1
            break
    with open(a.output, 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=VCOLS)
        w.writeheader()
        w.writerows(rows)
    unused = [str(x['rule']) for x in waivers if not x['_used']]
    lines = [f'DRC waivers — {a.waivers or "(none)"}', f'  Active waivers  : {len(waivers)}',
             f'  Applied to      : {sum(r["status"] == "waived" for r in rows)} rule(s), '
             f'{sum(int(r["count"]) for r in rows if r["status"] == "waived")} violation(s)',
             f'  Expired         : {len(expired)}', f'  Malformed       : {len(bad)}', f'  Unused          : {len(unused)}']
    lines += [f'  EXPIRED: {e}' for e in expired] + [f'  MALFORMED: {b}' for b in bad] + [f'  UNUSED: {u}' for u in unused]
    _write_report(a.report, lines)
    if bad:
        sys.exit(1)


def cmd_pv_signoff(a):
    rows = _read_csv(a.violations)
    per = lambda eng, st: sum(int(r['count']) for r in rows if r['engine'] == eng and r['status'] == st)  # noqa: E731
    open_n = sum(int(r['count']) for r in rows if r['status'] == 'open')
    waived = sum(int(r['count']) for r in rows if r['status'] == 'waived')
    lvs = open(a.lvs, errors='replace').read()
    m = re.search(r'^result\s+(.*)$', lvs, re.M)
    res = m.group(1).strip() if m else 'no result'
    match = re.search(r'^match\s+1\s*$', lvs, re.M) is not None
    ok = open_n <= a.max_drc and match
    lines = [f'AL_PV sign-off (LAYOUT_EXIT) — {a.design}',
             f'  KLayout DRC     : {per("klayout", "open") + per("klayout", "waived")}  (open {per("klayout", "open")})',
             f'  Magic DRC       : {per("magic", "open") + per("magic", "waived")}  (open {per("magic", "open")})',
             f'  Open DRC        : {open_n}',
             f'  Waived DRC      : {waived}',
             f'  LVS result      : {res}',
             f'  LVS mismatch    : {0 if match else 1}',
             f'  Policy          : open DRC <= {a.max_drc} + LVS match',
             f'  Status          : {"PASS" if ok else "FAIL"}', '']
    opens = sorted((r for r in rows if r['status'] == 'open'), key=lambda r: -int(r['count']))
    if opens:
        lines.append('  Open DRC by rule:')
        lines += [f'    {r["engine"]:<8} {int(r["count"]):>6}  {r["rule"]}' for r in opens[:40]]
    wv = [r for r in rows if r['status'] == 'waived']
    if wv:
        lines.append('  Waived DRC by rule:')
        lines += [f'    {r["engine"]:<8} {int(r["count"]):>6}  {r["rule"]}  — {r["waiver"]}' for r in wv]
    _write_report(a.output, lines)
    _status(a.status, ok)


# ── LVS ──────────────────────────────────────────────────────────────────────
def cmd_lvs_prep(a):
    """schematic-side netlists for Netgen circuit 2, in read order: the sky130_fd_sc_*
    SPICE libraries of std cells the references use without defining (first), then the
    references with PDK diodes normalised (ip_pool_hard) — one path per line"""
    iph.PDK = a.pdk
    os.makedirs(a.work, exist_ok=True)
    refs = [a.ref] + list(a.extra or [])
    norm = [iph.normalise_reference(f, os.path.join(a.work, f'lvs_ref{i}.spice')) for i, f in enumerate(refs)]
    stdlibs = iph.std_cell_libs(norm)
    with open(a.output, 'w') as fh:
        fh.write('\n'.join(stdlibs + norm) + '\n')
    print(f'circuit 2: {len(stdlibs)} std-cell lib(s), {len(norm)} reference netlist(s) -> {a.output}', file=sys.stderr)


def cmd_lvs_result(a):
    final = ''
    if os.path.exists(a.rpt):
        m = re.findall(r'Final result:\s*([^\n]*)', open(a.rpt, errors='replace').read())
        final = m[-1].strip() if m else ''
    match = bool(final) and re.search(a.pass_re, final, re.I) is not None
    lines = [f'design {a.design}', f'result {final or "no result"}', f'match {1 if match else 0}']
    if a.ext:
        lines.append(f'layout {a.ext}')
    if a.ref:
        lines.append(f'reference {a.ref}')
    lines.append(f'netgen_report {a.rpt}')
    _write_report(a.output, lines)


# ── PEX ──────────────────────────────────────────────────────────────────────
def cmd_pex_check(a):
    sch = subckt_pins(a.netlist, a.cell)
    if sch is None:
        _die(f'.subckt {a.cell} not found in {a.netlist}')
    raw = open(a.pex, errors='replace').read().split('\n')
    # the top .subckt line (+ continuations)
    i0 = next((i for i, l in enumerate(raw)
               if re.match(r'^\s*\.subckt\s+' + re.escape(a.cell) + r'(\s|$)', l, re.I)), None)
    if i0 is None:
        _die(f'.subckt {a.cell} not in the extracted netlist {a.pex} (top cell not written as a subcircuit)')
    i1 = i0 + 1
    while i1 < len(raw) and raw[i1].lstrip().startswith('+'):
        i1 += 1
    head = ' '.join([raw[i0]] + [l.lstrip()[1:] for l in raw[i0 + 1:i1]]).split()
    pins = [p for p in head[2:] if '=' not in p]
    lay, schs, missing, extra = _pin_compare(pins, sch, [])
    n_mis = len(missing) + len(extra)
    ok = n_mis == 0
    if ok:
        raw[i0:i1] = [f'.subckt {a.cell} ' + ' '.join(sch)]
    body = [l for l in raw if l.strip() and not l.lstrip().startswith('*')]
    cnt = lambda c: sum(1 for l in body if l.lstrip()[:1].upper() == c)  # noqa: E731
    hdr = [f'* CBflow AL_PEX — {a.cell}: parasitic-extracted netlist (Magic), pins in schematic order',
           f'* schematic pins from {os.path.basename(a.netlist)}']
    with open(a.output, 'w') as fh:
        fh.write('\n'.join(hdr + raw) + '\n')
    lines = [f'PEX check — {a.cell}', f'  Extracted       : {a.pex}',
             f'  Schematic pins  : {len(sch)}  {" ".join(sch)}',
             f'  Layout pins     : {len(pins)}  {" ".join(pins)}',
             f'  Pin mismatches  : {n_mis}']
    if missing:
        lines.append(f'  Missing in layout   : {" ".join(missing)}')
    if extra:
        lines.append(f'  Extra in layout     : {" ".join(extra)}')
    lines += [f'  Pin order       : {"schematic order" if ok else "UNCHANGED (pins differ)"}',
              f'  Devices (X/M)   : {cnt("X") + cnt("M")}',
              f'  Resistors       : {cnt("R")}', f'  Capacitors      : {cnt("C")}',
              f'  Diodes          : {cnt("D")}',
              f'  Status          : {"PASS" if ok else "FAIL"}']
    _write_report(a.report, lines)
    _status(a.status, ok)


# ── abstract ─────────────────────────────────────────────────────────────────
def cmd_pin_classes(a):
    ports = _lines(a.ports)
    dirs = verilog_ports(a.model, a.cell) if a.model else None
    if a.model and dirs is None:
        _die(f'module {a.cell} not found in the model {a.model}')
    out = []
    for p in ports:
        use, cls = 'signal', None
        if any(fnmatch.fnmatch(p, g) for g in (a.power or [])):
            use, cls = 'power', 'inout'
        elif any(fnmatch.fnmatch(p, g) for g in (a.ground or [])):
            use, cls = 'ground', 'inout'
        if dirs and p in dirs and use == 'signal':
            cls = dirs[p]
        out.append(f'{p} {cls or "default"} {use}')
    with open(a.output, 'w') as fh:
        fh.write('\n'.join(out) + '\n')
    print('\n'.join(out), file=sys.stderr)


def _lef_pins(path, cell):
    txt = open(path, errors='replace').read()
    m = re.search(r'^\s*MACRO\s+' + re.escape(cell) + r'\b(.*?)^\s*END\s+' + re.escape(cell) + r'\b', txt, re.S | re.M)
    if not m:
        return None
    return re.findall(r'^\s*PIN\s+(\S+)', m.group(1), re.M)


def cmd_abstract_check(a):
    macros = iph.lef_macros(a.lef)
    size = macros.get(a.cell)
    lpins = _lef_pins(a.lef, a.cell)
    sch = subckt_pins(a.netlist, a.cell)
    ok = True
    lines = [f'Abstract check — {a.cell}', f'  LEF             : {a.lef}',
             f'  LEF macro       : {"present" if a.cell in macros else "MISSING"}']
    if a.cell not in macros:
        ok = False
    if size:
        lines += [f'  Size (um)       : {size[0]:.3f} x {size[1]:.3f}', f'  Area (um2)      : {size[0] * size[1]:.1f}']
    if sch is None:
        lines.append(f'  Schematic pins  : .subckt {a.cell} NOT FOUND in {a.netlist}')
        ok = False
        sch = []
    mism = 0
    _, _, miss, extra = _pin_compare(lpins or [], sch, [])
    mism += len(miss) + len(extra)
    lines += [f'  Schematic pins  : {len(sch)}  {" ".join(sch)}',
              f'  LEF pins        : {len(lpins or [])}  {" ".join(lpins or [])}']
    if miss:
        lines.append(f'  Missing in LEF      : {" ".join(miss)}')
    if extra:
        lines.append(f'  Extra in LEF        : {" ".join(extra)}')
    if a.model:
        mp = verilog_ports(a.model, a.cell)
        if mp is None:
            lines.append(f'  Model           : module {a.cell} NOT FOUND in {a.model}')
            ok = False
            lines.append('  Model present   : 0')
        else:
            _, _, mm, me = _pin_compare(list(mp), sch, [])
            mism += len(mm) + len(me)
            lines += ['  Model present   : 1', f'  Model ports     : {len(mp)}  '
                      + ' '.join(f'{p}:{d}' for p, d in mp.items())]
            if mm:
                lines.append(f'  Missing in model    : {" ".join(mm)}')
            if me:
                lines.append(f'  Extra in model      : {" ".join(me)}')
    else:
        lines.append('  Model present   : 0  (no AD_MODEL model staged)')
    lines.append(f'  Pin mismatches  : {mism}')
    if mism and a.must_match == 'true':
        ok = False
    lines.append(f'  Liberty         : not generated')
    lines.append(f'  Status          : {"PASS" if ok else "FAIL"}')
    _write_report(a.output, lines)
    _status(a.status, ok)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('layout-check')
    for k in ('--gds', '--cell', '--ports', '--bbox', '--status'):
        p.add_argument(k, required=True)
    p.add_argument('--netlist'); p.add_argument('--ignore', nargs='*'); p.add_argument('--must-match', default='true')
    p.add_argument('-o', '--output', required=True)
    p = sp.add_parser('drc-collect'); p.add_argument('--klayout-why'); p.add_argument('--magic-why')
    p.add_argument('-o', '--output', required=True)
    p = sp.add_parser('waive'); p.add_argument('--violations', required=True); p.add_argument('--waivers')
    p.add_argument('--today'); p.add_argument('-o', '--output', required=True); p.add_argument('--report', required=True)
    p = sp.add_parser('pv-signoff'); p.add_argument('--violations', required=True); p.add_argument('--lvs', required=True)
    p.add_argument('--design', required=True); p.add_argument('--max-drc', type=int, default=0)
    p.add_argument('-o', '--output', required=True); p.add_argument('--status', required=True)
    p = sp.add_parser('lvs-prep')
    for k in ('--ref', '--pdk', '--work'):
        p.add_argument(k, required=True)
    p.add_argument('--extra', nargs='*'); p.add_argument('-o', '--output', required=True)
    p = sp.add_parser('lvs-result'); p.add_argument('--rpt', required=True)
    p.add_argument('--pass', dest='pass_re', required=True); p.add_argument('--design', required=True)
    p.add_argument('--ext'); p.add_argument('--ref'); p.add_argument('-o', '--output', required=True)
    p = sp.add_parser('pex-check')
    for k in ('--pex', '--cell', '--netlist', '--report', '--status'):
        p.add_argument(k, required=True)
    p.add_argument('-o', '--output', required=True)
    p = sp.add_parser('pin-classes'); p.add_argument('--ports', required=True); p.add_argument('--cell', required=True)
    p.add_argument('--model'); p.add_argument('--power', nargs='*'); p.add_argument('--ground', nargs='*')
    p.add_argument('-o', '--output', required=True)
    p = sp.add_parser('abstract-check')
    for k in ('--lef', '--cell', '--netlist', '--status'):
        p.add_argument(k, required=True)
    p.add_argument('--model'); p.add_argument('--must-match', default='true'); p.add_argument('-o', '--output', required=True)
    a = ap.parse_args()
    {'layout-check': cmd_layout_check, 'drc-collect': cmd_drc_collect, 'waive': cmd_waive,
     'pv-signoff': cmd_pv_signoff, 'lvs-prep': cmd_lvs_prep, 'lvs-result': cmd_lvs_result,
     'pex-check': cmd_pex_check, 'pin-classes': cmd_pin_classes, 'abstract-check': cmd_abstract_check}[a.cmd](a)


if __name__ == '__main__':
    main()
