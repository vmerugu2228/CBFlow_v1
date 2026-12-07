#!/usr/bin/env python3
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AD (Analog Design) — open-source helper (AD_SPEC / AD_SCHEMATIC /
# AD_SIM / AD_PEX_SIM / AD_MODEL command files call it through oss_py).
#
#   spec-check   CBflow analog block spec (YAML) [+ upstream CACE datasheet]:
#                schema, pins vs supplies, PVT corners, every spec has a limit
#                and a measurement -> spec.json + spec_check.rpt
#   datasheet    the CACE datasheet (cace_format 5.2) from the checked spec,
#                merged with the upstream datasheet; templates / symbols copied;
#                validated with CACE's reader -> <d>.yaml + datasheet.rpt
#   sch-check    schematic netlists: top .subckt ports vs the spec pins and the
#                symbol pins, ERC-like checks (unused ports, single-connection
#                nets, missing subcircuits) -> erc.rpt
#   cace-prep    a CACE project dir around a netlist (schematic or extracted):
#                datasheet paths rewritten, the DUT netlist at
#                netlist/schematic/<d>.spice (ports in the schematic order)
#   cace-report  the CACE summary.md -> per spec param min / typ / max measured
#                vs limits, cace_summary.rpt, violations csv, results json
#   model-ports  behavioural Verilog model ports vs spec pins / .subckt ports
#   model-tb     directed testbench (iverilog) from the spec's model checks
#   model-compare  the directed run's log vs the spec / CACE results
#
# Every report carries `<Label> : <n>` lines (oss_report_value / checklist
# metrics). Exit status 1 = the check found errors (the report says which).
# ═══════════════════════════════════════════════════════════════════════════════
import argparse
import csv
import json
import os
import re
import shutil
import sys

try:
    import yaml
except ImportError:  # pragma: no cover — the CBflow tool container ships PyYAML
    yaml = None

PIN_DIRS = {"input", "output", "inout"}
PIN_TYPES = {"analog", "digital", "supply", "ground"}
PROCESS_CORNERS = {"tt", "ss", "ff", "sf", "fs", "mc"}
CACE_PIN_TYPE = {"analog": "analog", "digital": "digital", "supply": "power", "ground": "ground"}


def _load_yaml(path):
    if yaml is None:
        sys.exit("ad_tool: PyYAML not available")
    with open(path) as fh:
        return yaml.safe_load(fh) or {}


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


class Report:
    def __init__(self, title):
        self.title = title
        self.counts = []
        self.errors = []
        self.warnings = []
        self.lines = []

    def err(self, msg):
        self.errors.append(msg)

    def warn(self, msg):
        self.warnings.append(msg)

    def count(self, label, n):
        self.counts.append((label, n))

    def write(self, path):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(f"# {self.title}\n")
            for label, n in self.counts:
                fh.write(f"{label:<22}: {n}\n")
            fh.write(f"{'Errors':<22}: {len(self.errors)}\n")
            fh.write(f"{'Warnings':<22}: {len(self.warnings)}\n")
            for line in self.lines:
                fh.write(line + "\n")
            for e in self.errors:
                fh.write(f"ERROR   {e}\n")
            for w in self.warnings:
                fh.write(f"WARNING {w}\n")
        for e in self.errors:
            print(f"ad_tool: error: {e}")
        for w in self.warnings:
            print(f"ad_tool: warning: {w}")


# ── SPICE netlist parsing ─────────────────────────────────────────────────────
def spice_lines(path):
    """Logical lines (continuations joined, comments dropped)."""
    out = []
    with open(path, errors="replace") as fh:
        for raw in fh:
            line = raw.rstrip("\n")
            if line.startswith("+") and out:
                out[-1] += " " + line[1:]
            elif line.strip().startswith("*") or not line.strip():
                continue
            else:
                out.append(line)
    return out


def spice_subckts(path):
    """{name: {'ports': [...], 'body': [lines]}} of every .subckt."""
    subs, cur = {}, None
    for line in spice_lines(path):
        toks = line.split()
        if not toks:
            continue
        kw = toks[0].lower()
        if kw == ".subckt":
            ports = [t for t in toks[2:] if "=" not in t]
            cur = {"ports": ports, "body": []}
            subs[toks[1]] = cur
        elif kw == ".ends":
            cur = None
        elif cur is not None:
            cur["body"].append(line)
    return subs


def instance_nodes(line, subckt_names):
    """Nodes of a device / instance line (SPICE element letter rules);
    parameters (k=v, quoted expressions) dropped first."""
    line = re.sub(r"'[^']*'|\{[^}]*\}", "", line)
    line = re.sub(r"\s*=\s*", "=", line)
    toks = []
    for t in line.split():
        if "=" in t:
            break
        toks.append(t)
    if not toks:
        return [], None
    head = toks[0][0].lower()
    if head == "x":
        return toks[1:-1], toks[-1] if len(toks) > 1 else None
    if head == "m":
        return toks[1:5], toks[5] if len(toks) > 5 else None
    if head == "q":
        return toks[1:4], None
    if head in "eg":
        return toks[1:5], None
    return toks[1:3], None


# ── spec-check ────────────────────────────────────────────────────────────────
def cmd_spec_check(a):
    rep = Report("CBflow analog spec check")
    spec = _load_yaml(a.spec)
    sdir = os.path.dirname(os.path.abspath(a.spec))
    block = spec.get("block")
    if not block:
        rep.err("spec: 'block' missing")
    elif a.block and block != a.block:
        rep.err(f"spec block '{block}' != flow(design_name) '{a.block}'")

    # upstream CACE datasheet / templates (paths relative to the spec)
    # (--no-cace: a released spec read for its pins / specs only — the
    # datasheet travels separately as cace/<d>.yaml)
    cace_cfg = {} if a.no_cace else (spec.get("cace") or {})
    cace_ds = None
    if cace_cfg.get("datasheet"):
        p = os.path.normpath(os.path.join(sdir, cace_cfg["datasheet"]))
        if os.path.isfile(p):
            cace_ds = p
        else:
            rep.err(f"cace.datasheet not found: {p}")
    tdir = None
    if cace_cfg.get("templates"):
        tdir = os.path.normpath(os.path.join(sdir, cace_cfg["templates"]))
        if not os.path.isdir(tdir):
            rep.err(f"cace.templates not a directory: {tdir}")
            tdir = None
    elif cace_ds and os.path.isdir(os.path.join(os.path.dirname(cace_ds), "templates")):
        tdir = os.path.join(os.path.dirname(cace_ds), "templates")

    # pins
    pins = spec.get("pins") or []
    names = []
    for i, p in enumerate(pins):
        n = p.get("name")
        if not n:
            rep.err(f"pins[{i}]: name missing")
            continue
        if n in names:
            rep.err(f"pin {n}: declared twice")
        names.append(n)
        if p.get("dir") not in PIN_DIRS:
            rep.err(f"pin {n}: dir '{p.get('dir')}' not one of {sorted(PIN_DIRS)}")
        if p.get("type") not in PIN_TYPES:
            rep.err(f"pin {n}: type '{p.get('type')}' not one of {sorted(PIN_TYPES)}")
    if not pins:
        rep.err("spec: no pins")
    pin_by = {p.get("name"): p for p in pins if p.get("name")}

    # supplies: every supply / ground pin has a supply entry and vice versa
    supplies = {s.get("name"): s for s in (spec.get("supplies") or []) if s.get("name")}
    for n, p in pin_by.items():
        if p.get("type") in ("supply", "ground") and n not in supplies:
            rep.err(f"{p.get('type')} pin {n}: no entry in supplies")
    for n, s in supplies.items():
        if n not in pin_by:
            rep.err(f"supply {n}: not a pin")
        elif pin_by[n].get("type") not in ("supply", "ground"):
            rep.err(f"supply {n}: pin type is {pin_by[n].get('type')}, not supply / ground")
        nom = _num(s.get("nominal"))
        if nom is None:
            rep.err(f"supply {n}: nominal voltage missing")
        lo, hi = _num(s.get("min")), _num(s.get("max"))
        if lo is not None and hi is not None and not (lo <= (nom if nom is not None else lo) <= hi):
            rep.err(f"supply {n}: min {lo} <= nominal {nom} <= max {hi} violated")
        if pin_by.get(n, {}).get("type") == "supply" and (lo is None or hi is None):
            rep.warn(f"supply {n}: no min / max range (corners use the nominal only)")
    if not any(p.get("type") == "ground" for p in pins):
        rep.err("spec: no ground pin")
    # digital pins reference their supply domain
    for n, p in pin_by.items():
        if p.get("type") == "digital":
            d = p.get("domain")
            if not d:
                rep.warn(f"digital pin {n}: no domain (supply) given")
            elif d not in supplies:
                rep.err(f"digital pin {n}: domain {d} is not a supply")
        if p.get("type") == "analog" and p.get("voltage") is not None and _num(p.get("voltage")) is None:
            rep.err(f"analog pin {n}: voltage '{p.get('voltage')}' not a number")

    # corners
    corners = spec.get("corners") or {}
    proc = corners.get("process") or []
    if not proc:
        rep.err("corners.process: empty (at least tt)")
    for c in proc:
        if c not in PROCESS_CORNERS:
            rep.err(f"corners.process: '{c}' not one of {sorted(PROCESS_CORNERS)}")
    temps = corners.get("temperature") or []
    if not temps:
        rep.err("corners.temperature: empty")
    for t in temps:
        if _num(t) is None:
            rep.err(f"corners.temperature: '{t}' not a number")
    sup_c = corners.get("supply") or {}
    for n, vals in sup_c.items():
        if n not in supplies:
            rep.err(f"corners.supply: {n} is not a supply")
        for v in vals or []:
            if _num(v) is None:
                rep.err(f"corners.supply.{n}: '{v}' not a number")
    mc = corners.get("monte_carlo") or {}
    if mc and (_num(mc.get("iterations")) is None or _num(mc.get("iterations")) < 1):
        rep.err("corners.monte_carlo.iterations: positive number required")

    # upstream datasheet (parameters + pins)
    up = {}
    if cace_ds:
        try:
            up = _load_yaml(cace_ds)
        except Exception as e:  # noqa: BLE001
            rep.err(f"cace datasheet {cace_ds}: {e}")
        if up:
            if up.get("name") and block and up.get("name") != block:
                rep.err(f"cace datasheet name '{up.get('name')}' != block '{block}'")
            up_pins = set((up.get("pins") or {}).keys())
            for n in names:
                if up_pins and n not in up_pins:
                    rep.err(f"pin {n}: not in the CACE datasheet pins")
            for n in sorted(up_pins - set(names)):
                rep.err(f"CACE datasheet pin {n}: not in the spec")
    up_params = (up.get("parameters") or {}) if up else {}

    # specs: unique, a limit, a measurement
    specs = spec.get("specs") or []
    if not specs:
        rep.err("spec: no specs")
    seen = set()
    for i, s in enumerate(specs):
        n = s.get("name")
        if not n:
            rep.err(f"specs[{i}]: name missing")
            continue
        if n in seen:
            rep.err(f"spec {n}: declared twice")
        seen.add(n)
        lo, hi = s.get("min"), s.get("max")
        if _num(lo) is None and _num(hi) is None:
            rep.err(f"spec {n}: no limit (min and / or max)")
        if _num(lo) is not None and _num(hi) is not None and _num(lo) > _num(hi):
            rep.err(f"spec {n}: min {lo} > max {hi}")
        for k in ("min", "typ", "max"):
            if s.get(k) is not None and _num(s.get(k)) is None:
                rep.err(f"spec {n}: {k} '{s.get(k)}' not a number")
        tb, meth = s.get("testbench"), s.get("method")
        if n in up_params:
            pass                                  # measured by the upstream datasheet
        elif tb:
            if a.no_cace:
                pass
            elif tdir and not os.path.isfile(os.path.join(tdir, tb)):
                rep.err(f"spec {n}: testbench {tb} not in {tdir}")
            elif not tdir:
                rep.err(f"spec {n}: testbench {tb} but no cace.templates directory")
        elif meth:
            if meth not in ("magic_area", "magic_drc", "netgen_lvs", "klayout_drc"):
                rep.err(f"spec {n}: method '{meth}' unknown (magic_area / magic_drc / netgen_lvs / klayout_drc, or a testbench)")
        else:
            rep.err(f"spec {n}: no measurement (testbench, method, or a CACE datasheet parameter of that name)")
        if not s.get("unit") and not meth:
            rep.warn(f"spec {n}: no unit")
        for c in (s.get("conditions") or {}):
            if not (c in ("corner", "temperature", "iterations") or c.lstrip("V") in supplies or c in pin_by
                    or c in ((up.get("default_conditions") or {}) if up else {})):
                rep.warn(f"spec {n}: condition {c} is not a pin / supply / default condition")

    # model checks (AD_MODEL) — pins exist
    for i, c in enumerate(((spec.get("model") or {}).get("checks") or [])):
        for k in list((c.get("set") or {}).keys()) + list((c.get("expect") or {}).keys()) + \
                ([c["pin"]] if c.get("pin") else []):
            if k not in pin_by:
                rep.err(f"model.checks[{i}] ({c.get('name')}): {k} is not a pin")
        if c.get("spec") and c["spec"] not in seen:
            rep.err(f"model.checks[{i}] ({c.get('name')}): spec {c['spec']} not declared")

    rep.count("Pins", len(pins))
    rep.count("Supplies", len(supplies))
    rep.count("Specs", len(specs))
    rep.count("Corners", len(proc) * max(1, len(temps)))
    rep.count("Model checks", len(((spec.get("model") or {}).get("checks") or [])))
    rep.lines.append(f"Spec       : {os.path.abspath(a.spec)}")
    rep.lines.append(f"Datasheet  : {cace_ds or '-'}")
    rep.lines.append(f"Templates  : {tdir or '-'}")
    norm = dict(spec)
    norm["_cace_datasheet"] = cace_ds
    norm["_cace_templates"] = tdir
    norm["_spec_file"] = os.path.abspath(a.spec)
    with open(a.out, "w") as fh:
        json.dump(norm, fh, indent=2, default=str)
    rep.write(a.report)
    return 1 if rep.errors else 0


# ── datasheet ─────────────────────────────────────────────────────────────────
def _limit(v, fail):
    d = {"value": str(v) if v is not None else "any"}
    if fail and v is not None:
        d["fail"] = True
    return d


def cmd_datasheet(a):
    rep = Report("CBflow CACE datasheet")
    with open(a.spec) as fh:
        spec = json.load(fh)
    block = spec["block"]
    ds = {}
    if spec.get("_cace_datasheet"):
        ds = _load_yaml(spec["_cace_datasheet"])
    ds["name"] = block
    ds.setdefault("description", spec.get("description", block))
    ds["PDK"] = spec.get("pdk", ds.get("PDK", "sky130A"))
    ds.setdefault("cace_format", 5.2)
    if spec.get("authorship"):
        ds["authorship"] = spec["authorship"]
    paths = ds.get("paths") or {}
    paths.update({"root": "..", "templates": "cace/templates", "netlist": "netlist"})
    ds["paths"] = paths
    sup = {s["name"]: s for s in spec.get("supplies") or []}

    # pins (spec wins; upstream descriptions kept)
    up_pins = ds.get("pins") or {}
    pins = {}
    for p in spec.get("pins") or []:
        n = p["name"]
        e = dict(up_pins.get(n) or {})
        e["description"] = p.get("description", e.get("description", n))
        e["type"] = CACE_PIN_TYPE[p["type"]]
        e["direction"] = p["dir"]
        if p["type"] in ("supply", "ground") and n in sup:
            s = sup[n]
            e["Vmin"] = str(s.get("min", s.get("nominal")))
            e["Vmax"] = str(s.get("max", s.get("nominal")))
        pins[n] = e
    ds["pins"] = pins

    # default conditions: supplies, temperature, corner, iterations
    dc = ds.get("default_conditions") or {}
    for n, s in sup.items():
        k = f"V{n}"
        e = dict(dc.get(k) or {})
        e.update({"description": f"{n} voltage", "display": n, "unit": "V", "typical": str(s["nominal"])})
        if s.get("min") is not None:
            e["minimum"] = str(s["min"])
        if s.get("max") is not None:
            e["maximum"] = str(s["max"])
        dc[k] = e
    corners = spec.get("corners") or {}
    temps = [_num(t) for t in corners.get("temperature") or [25]]
    dc["temperature"] = {"description": "Ambient temperature", "display": "Temp", "unit": "°C",
                         "minimum": str(min(temps)), "typical": str(25 if 25 in temps else temps[0]),
                         "maximum": str(max(temps))}
    proc = corners.get("process") or ["tt"]
    dc["corner"] = {"description": "Process corner", "display": "Corner",
                    "minimum": "ss" if "ss" in proc else proc[0], "typical": "tt" if "tt" in proc else proc[0],
                    "maximum": "ff" if "ff" in proc else proc[-1]}
    mc_iter = int(_num((corners.get("monte_carlo") or {}).get("iterations")) or 0)
    if mc_iter:
        dc["iterations"] = {"description": "Monte Carlo iterations", "display": "Iterations",
                            "minimum": "1", "maximum": str(mc_iter), "step": "linear", "stepsize": "1"}
    ds["default_conditions"] = dc

    # parameters: upstream ones kept; one per spec without a parameter
    params = ds.get("parameters") or {}
    added = 0
    for s in spec.get("specs") or []:
        n = s["name"]
        if n in params:
            continue
        p = {"description": s.get("description", n), "display": s.get("display", n)}
        if s.get("method"):
            lim = {}
            if s.get("max") is not None:
                lim["maximum"] = _limit(s["max"], True)
            if s.get("min") is not None:
                lim["minimum"] = _limit(s["min"], True)
            res = {"magic_area": "area", "magic_drc": "drc_errors", "netgen_lvs": "lvs_errors",
                   "klayout_drc": "drc_errors"}[s["method"]]
            p["spec"] = {res: lim}
            p["tool"] = s["method"]
        else:
            if s.get("unit"):
                p["unit"] = s["unit"]
            # CACE 5.2: spec.<result name>.{minimum,typical,maximum}; the
            # testbench writes the result column(s) named in variables
            res = s.get("result", n)
            p["spec"] = {res: {"minimum": _limit(s.get("min"), s.get("min") is not None),
                               "typical": _limit(s.get("typ"), False),
                               "maximum": _limit(s.get("max"), s.get("max") is not None)}}
            cond = {}
            for k, v in (s.get("conditions") or {}).items():
                cond[k] = {"typical": str(v)} if not isinstance(v, (list, dict)) else (
                    {"enumerate": [str(x) for x in v]} if isinstance(v, list) else v)
            if s.get("monte_carlo") and mc_iter:
                cond["corner"] = {"typical": "mc"}
                cond["iterations"] = {"typical": str(mc_iter)}
            else:
                cond.setdefault("corner", {"enumerate": list(proc)})
                cond.setdefault("temperature", {"enumerate": [str(t) for t in corners.get("temperature") or [25]]})
                for sn, vals in (corners.get("supply") or {}).items():
                    cond.setdefault(f"V{sn}", {"enumerate": [str(v) for v in vals]})
            p["conditions"] = cond
            p["tool"] = {"ngspice": {"template": s["testbench"], "format": "ascii", "suffix": ".data",
                                     "variables": s.get("variables", [res])}}
        params[n] = p
        added += 1
    ds["parameters"] = params

    out_dir = a.out_dir
    os.makedirs(out_dir, exist_ok=True)
    # upstream cace dir content (symbols, xschemrc, scripts) + templates
    if spec.get("_cace_datasheet"):
        src = os.path.dirname(spec["_cace_datasheet"])
        for f in os.listdir(src):
            fp = os.path.join(src, f)
            if f.endswith(".yaml") or f in ("runs", "templates"):
                continue
            dst = os.path.join(out_dir, f)
            if os.path.isdir(fp):
                shutil.copytree(fp, dst, dirs_exist_ok=True)
            else:
                shutil.copy2(fp, dst)
    if spec.get("_cace_templates"):
        shutil.copytree(spec["_cace_templates"], os.path.join(out_dir, "templates"), dirs_exist_ok=True)
    else:
        os.makedirs(os.path.join(out_dir, "templates"), exist_ok=True)
    out = os.path.join(out_dir, f"{block}.yaml")
    with open(out, "w") as fh:
        fh.write(f"# CACE datasheet of {block} — written by CBflow AD_SPEC from {spec['_spec_file']}\n")
        yaml.safe_dump(ds, fh, sort_keys=False, allow_unicode=True)

    # missing templates
    tdir = os.path.join(out_dir, "templates")
    for n, p in params.items():
        t = p.get("tool")
        if isinstance(t, dict) and "ngspice" in t:
            tpl = t["ngspice"].get("template")
            if tpl and not os.path.isfile(os.path.join(tdir, tpl)):
                st = (p.get("status") or "").lower()
                (rep.warn if st == "skip" else rep.err)(f"parameter {n}: template {tpl} not in templates/")
    # CACE's own reader
    valid = "SKIPPED"
    try:
        import cace.parameter  # noqa: F401 — package first (cace_read import cycle)
        from cace.common.cace_read import cace_read_yaml
        got = cace_read_yaml(out)
        valid = "VALID" if got else "INVALID"
        if not got:
            rep.err("CACE could not read the datasheet")
    except ImportError:
        rep.warn("cace not importable — datasheet not validated by CACE")
    except Exception as e:  # noqa: BLE001
        valid = "INVALID"
        rep.err(f"CACE reader: {e}")
    rep.count("Parameters", len(params))
    rep.count("Generated parameters", added)
    rep.lines.append(f"Datasheet  : {valid}")
    rep.lines.append(f"File       : {out}")
    rep.write(a.report)
    return 1 if rep.errors else 0


# ── sch-check ─────────────────────────────────────────────────────────────────
def _sym_pins(path):
    pins = []
    with open(path, errors="replace") as fh:
        for line in fh:
            if line.startswith("B ") and "name=" in line:
                m = re.search(r"name=([^\s}]+)", line)
                d = re.search(r"dir=(\w+)", line)
                if m:
                    pins.append((m.group(1), d.group(1) if d else ""))
    return pins


def cmd_sch_check(a):
    rep = Report("CBflow schematic check")
    with open(a.spec) as fh:
        spec = json.load(fh)
    block = spec["block"]
    spins = {p["name"]: p for p in spec.get("pins") or []}
    mism = 0
    for label, net in (("simulation", a.netlist), ("lvs", a.lvs)):
        if not net:
            continue
        subs = spice_subckts(net)
        if block not in subs:
            rep.err(f"{label} netlist {net}: no .subckt {block} (top must be a subcircuit)")
            mism += 1
            continue
        ports = subs[block]["ports"]
        for p in ports:
            if p not in spins:
                rep.err(f"{label} netlist: port {p} not a spec pin")
                mism += 1
        for p in spins:
            if p not in ports:
                rep.err(f"{label} netlist: spec pin {p} not a port")
                mism += 1
        if label == "simulation":
            rep.lines.append(f"Ports      : {' '.join(ports)}")
            # ERC-like: missing subcircuits, unused ports, single-connection nets
            with open(net, errors="replace") as fh:
                txt = fh.read()
            for m in re.finditer(r"(\S+)\s+IS MISSING", txt):
                rep.err(f"subcircuit {m.group(1)} IS MISSING (symbol without schematic / model)")
            names = set(subs)
            for sname, sub in subs.items():
                count = {}
                for line in sub["body"]:
                    if line.split()[0].startswith("."):
                        continue
                    nodes, _ = instance_nodes(line, names)
                    for n in nodes:
                        count[n] = count.get(n, 0) + 1
                for p in sub["ports"]:
                    if count.get(p, 0) == 0:
                        rep.err(f"{sname}: port {p} not connected inside the subcircuit")
                for n, c in sorted(count.items()):
                    if c == 1 and n not in sub["ports"] and n not in ("0", "gnd", "GND"):
                        rep.warn(f"{sname}: net {n} has one connection (floating?)")
            # PININFO directions vs spec
            m = re.search(rf"\.subckt\s+{re.escape(block)}\b.*?\n\*\.PININFO(.*)", txt, re.I)
            if m:
                dmap = {"I": "input", "O": "output", "B": "inout"}
                for tok in m.group(1).split():
                    if ":" in tok:
                        n, d = tok.split(":", 1)
                        if n in spins and dmap.get(d) and dmap[d] != spins[n]["dir"]:
                            rep.err(f"pin {n}: schematic direction {dmap[d]} != spec {spins[n]['dir']}")
                            mism += 1
    if a.sym:
        sp = _sym_pins(a.sym)
        dmap = {"in": "input", "out": "output", "inout": "inout"}
        for n, d in sp:
            if n not in spins:
                rep.err(f"symbol pin {n} not a spec pin")
                mism += 1
            elif d and dmap.get(d) and dmap[d] != spins[n]["dir"]:
                rep.err(f"symbol pin {n}: dir {dmap[d]} != spec {spins[n]['dir']}")
                mism += 1
        for n in spins:
            if n not in [x for x, _ in sp]:
                rep.err(f"spec pin {n} not on the symbol")
                mism += 1
        rep.count("Symbol pins", len(sp))
    rep.count("Spec pins", len(spins))
    rep.count("Mismatches", mism)
    rep.write(a.report)
    return 1 if rep.errors else 0


# ── cace-prep ─────────────────────────────────────────────────────────────────
def reorder_ports(src, dst, block, order):
    """Copy a netlist, the top .subckt ports put in `order` (names)."""
    with open(src, errors="replace") as fh:
        text = fh.read()
    lines = text.replace("\n+", " ").splitlines()
    out = []
    for line in lines:
        toks = line.split()
        if len(toks) > 1 and toks[0].lower() == ".subckt" and toks[1] == block:
            ports = [t for t in toks[2:] if "=" not in t]
            params = [t for t in toks[2:] if "=" in t]
            missing = [p for p in order if p not in ports]
            extra = [p for p in ports if p not in order]
            if missing or extra:
                raise SystemExit(f"ad_tool: {src}: .subckt {block} ports differ from the schematic "
                                 f"(missing {missing}, extra {extra})")
            line = " ".join([".subckt", block] + list(order) + params)
        out.append(line)
    with open(dst, "w") as fh:
        fh.write("\n".join(out) + "\n")


def cmd_cace_prep(a):
    with open(a.spec) as fh:
        spec = json.load(fh)
    block = spec["block"]
    proj = os.path.abspath(a.proj)
    if os.path.isdir(proj):
        shutil.rmtree(proj)
    cdir = os.path.join(proj, "cace")
    shutil.copytree(os.path.dirname(os.path.abspath(a.cace)), cdir,
                    ignore=shutil.ignore_patterns("runs"))
    ndir = os.path.join(proj, "netlist", "schematic")
    os.makedirs(ndir)
    dut = os.path.join(ndir, f"{block}.spice")
    if a.order_from:
        order = spice_subckts(a.order_from).get(block, {}).get("ports")
        if not order:
            raise SystemExit(f"ad_tool: no .subckt {block} in {a.order_from}")
        reorder_ports(a.netlist, dut, block, order)
    else:
        shutil.copy2(a.netlist, dut)
    if block not in spice_subckts(dut):
        raise SystemExit(f"ad_tool: DUT netlist {a.netlist} has no .subckt {block}")
    # DUT symbols reachable from the templates (testbenches call the symbol)
    tdir = os.path.join(cdir, "templates")
    os.makedirs(tdir, exist_ok=True)
    for f in os.listdir(cdir):
        if f.endswith(".sym") and not os.path.exists(os.path.join(tdir, f)):
            shutil.copy2(os.path.join(cdir, f), tdir)
    # xschem/: the DUT symbol(s) only — CACE netlists the testbenches with this
    # directory on the library path; with no <d>.sch in it CACE takes the given
    # netlist as is instead of re-netlisting a schematic
    xdir = os.path.join(proj, "xschem")
    os.makedirs(xdir)
    for s in a.sym or []:
        if os.path.isfile(s):
            shutil.copy2(s, xdir)
            if not os.path.exists(os.path.join(tdir, os.path.basename(s))):
                shutil.copy2(s, tdir)
    ds = _load_yaml(os.path.join(cdir, os.path.basename(a.cace)))
    paths = dict(ds.get("paths") or {})
    for k in ("magic", "layout", "verilog", "lvs_netlist"):
        paths.pop(k, None)
    # the given netlist as the "structural netlist": CACE uses it as is
    # (no xschem regeneration) — netlist/schematic/<d>.spice is the DUT
    paths.update({"root": "..", "templates": "cace/templates", "netlist": "netlist",
                  "schematic": "xschem", "verilog": "netlist/schematic"})
    ds["paths"] = paths
    skip = set(a.skip or [])
    # physical checks belong to AL (DRC / LVS / area) — not run here
    for n, p in (ds.get("parameters") or {}).items():
        t = p.get("tool")
        tname = t if isinstance(t, str) else (list(t.keys())[0] if isinstance(t, dict) and t else "")
        if tname in ("magic_area", "magic_drc", "netgen_lvs", "klayout_drc", "magic_antenna_check") or n in skip:
            p["status"] = "skip"
    if a.mc_iterations:
        dc = ds.setdefault("default_conditions", {})
        dc["iterations"] = {"description": "Monte Carlo iterations", "minimum": "1",
                            "maximum": str(a.mc_iterations), "step": "linear", "stepsize": "1"}
    with open(os.path.join(cdir, os.path.basename(a.cace)), "w") as fh:
        yaml.safe_dump(ds, fh, sort_keys=False, allow_unicode=True)
    print(f"ad_tool: CACE project {proj} (DUT {dut})")
    return 0


# ── cace-report ───────────────────────────────────────────────────────────────
def _parse_summary(path):
    rows = []
    with open(path, errors="replace") as fh:
        for line in fh:
            if not line.startswith("|") or ":---" in line or "---:" in line:
                continue
            cells = [c.strip().replace("​", "") for c in line.strip().strip("|").split("|")]
            if len(cells) < 10 or cells[0] == "Parameter":
                continue
            rows.append(dict(zip(["param", "tool", "result", "min_limit", "min_value", "typ_target",
                                  "typ_value", "max_limit", "max_value", "status"], cells[:10])))
    return rows


def _status(s):
    s = s.lower()
    for k in ("fail", "error", "skip", "pass", "success", "unknown", "cancel"):
        if k in s:
            return {"success": "PASS", "pass": "PASS", "fail": "FAIL", "error": "ERROR", "skip": "SKIPPED",
                    "unknown": "ERROR", "cancel": "ERROR"}[k]
    return "ERROR"


def cmd_cace_report(a):
    rep = Report(f"CBflow CACE characterization ({a.source})")
    runs = os.path.join(a.proj, a.run_path) if a.run_path else os.path.join(a.proj, "cace", "runs")
    summ = None
    if os.path.isdir(runs):
        cand = sorted((os.path.join(runs, d, "summary.md") for d in os.listdir(runs)),
                      key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0)
        cand = [c for c in cand if os.path.exists(c)]
        summ = cand[-1] if cand else None
    if not summ:
        rep.err(f"no CACE summary.md under {runs} — CACE did not run (datasheet not loaded?)")
        rep.count("Parameters", 0)
        rep.count("Passed", 0)
        rep.count("Failed", 0)
        rep.write(a.report)
        return 1
    rows = _parse_summary(summ)
    with open(a.spec) as fh:
        spec = json.load(fh)
    declared = [s["name"] for s in spec.get("specs") or []]
    res = {"block": spec["block"], "source": a.source, "summary": summ, "params": []}
    counts = {"PASS": 0, "FAIL": 0, "ERROR": 0, "SKIPPED": 0}
    os.makedirs(os.path.dirname(os.path.abspath(a.csv)), exist_ok=True)
    with open(a.csv, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["parameter", "result", "tool", "min_limit", "min_value", "typ_target", "typ_value",
                    "max_limit", "max_value", "status", "source"])
        for r in rows:
            st = _status(r["status"])
            counts[st] += 1
            w.writerow([r["param"], r["result"], r["tool"], r["min_limit"], r["min_value"], r["typ_target"],
                        r["typ_value"], r["max_limit"], r["max_value"], st, a.source])
            res["params"].append({**r, "status": st})
            rep.lines.append(f"  {st:<8} {r['param']:<28} min {r['min_value'] or '-':>14} "
                             f"typ {r['typ_value'] or '-':>14} max {r['max_value'] or '-':>14}  "
                             f"(limits {r['min_limit'] or '-'} / {r['max_limit'] or '-'})")
    # every spec of the analog spec characterized (by display or parameter name)
    names = {r["param"] for r in rows}
    up = {}
    try:
        cds = _load_yaml(a.cace) if a.cace else {}
        up = {n: (p.get("display") or n) for n, p in (cds.get("parameters") or {}).items()}
    except Exception:  # noqa: BLE001
        pass
    unmeasured = 0
    for n in declared:
        if n not in names and up.get(n, n) not in names:
            rep.err(f"spec {n}: no CACE result")
            unmeasured += 1
    for r in res["params"]:
        if r["status"] in ("FAIL", "ERROR"):
            rep.err(f"{r['param']} {r['result']}: {r['status']}")
    with open(a.json, "w") as fh:
        json.dump(res, fh, indent=2)
    rep.count("Parameters", len(rows))
    rep.count("Passed", counts["PASS"])
    rep.count("Failed", counts["FAIL"])
    rep.count("Sim errors", counts["ERROR"])
    rep.count("Skipped", counts["SKIPPED"])
    rep.count("Unmeasured specs", unmeasured)
    rep.write(a.report)
    return 1 if rep.errors and a.fail else 0


# ── AD_MODEL ──────────────────────────────────────────────────────────────────
def verilog_ports(path, module):
    with open(path, errors="replace") as fh:
        txt = re.sub(r"//[^\n]*|/\*.*?\*/", "", fh.read(), flags=re.S)
    m = re.search(rf"\bmodule\s+{re.escape(module)}\b(.*?)\bendmodule\b", txt, re.S)
    if not m:
        return None
    body = m.group(1)
    ports = {}
    for d, names in re.findall(r"\b(input|output|inout)\b\s*(?:wire|reg|logic|real|wreal|electrical)?\s*"
                               r"(?:\[[^\]]*\]\s*)?([\w\s,]+?)(?=[;)]|\b(?:input|output|inout)\b)", body):
        for n in re.split(r"[\s,]+", names.strip()):
            if n and n not in ("wire", "reg", "logic"):
                ports[n] = d
    return ports


def cmd_model_ports(a):
    rep = Report("CBflow model port check")
    with open(a.spec) as fh:
        spec = json.load(fh)
    block = spec["block"]
    spins = {p["name"]: p["dir"] for p in spec.get("pins") or []}
    vp = verilog_ports(a.model, block)
    mism = 0
    if vp is None:
        rep.err(f"model {a.model}: no module {block}")
        mism += 1
        vp = {}
    for n, d in vp.items():
        if n not in spins:
            rep.err(f"model port {n} not a spec pin")
            mism += 1
        elif d != spins[n]:
            rep.err(f"model port {n}: {d} != spec {spins[n]}")
            mism += 1
    for n in spins:
        if n not in vp:
            rep.err(f"spec pin {n} not a model port")
            mism += 1
    if a.netlist:
        sub = spice_subckts(a.netlist).get(block)
        if not sub:
            rep.err(f"no .subckt {block} in {a.netlist}")
            mism += 1
        else:
            for n in sub["ports"]:
                if n not in vp:
                    rep.err(f".subckt port {n} not a model port")
                    mism += 1
    rep.count("Model ports", len(vp))
    rep.count("Spec pins", len(spins))
    rep.count("Mismatches", mism)
    rep.write(a.report)
    return 1 if rep.errors else 0


def cmd_model_tb(a):
    """Directed testbench: each model check sets inputs, waits, then samples
    (expect) or counts output toggles over a window (frequency)."""
    with open(a.spec) as fh:
        spec = json.load(fh)
    block = spec["block"]
    pins = spec.get("pins") or []
    checks = ((spec.get("model") or {}).get("checks") or [])
    sup = {s["name"]: s for s in spec.get("supplies") or []}
    L = ["`timescale 1ns / 1ps", f"// CBflow AD_MODEL directed testbench for {block} (generated)",
         "module cbflow_ad_model_tb;"]
    for p in pins:
        n = p["name"]
        L.append(f"  {'wire' if p['dir'] == 'output' else 'reg'} {n};" if p["dir"] != "inout"
                 else f"  reg {n}_drv; wire {n} = {n}_drv;")
    conn = ", ".join(f".{p['name']}({p['name']})" for p in pins)
    L.append(f"  {block} dut ({conn});")
    L.append("  integer toggles; integer errors; reg prev;")
    L.append("  initial begin")
    L.append("    errors = 0;")
    for p in pins:   # supplies up, grounds low, other inputs 0
        n = p["name"]
        tgt = f"{n}_drv" if p["dir"] == "inout" else n
        if p["dir"] == "output":
            continue
        v = 0 if p["type"] == "ground" or (p["type"] == "supply" and _num(sup.get(n, {}).get("nominal")) == 0) else (
            1 if p["type"] == "supply" else 0)
        L.append(f"    {tgt} = 1'b{v};")
    L.append("    #10;")
    for i, c in enumerate(checks):
        name = c.get("name", f"check{i}")
        for k, v in (c.get("set") or {}).items():
            pd = next((p for p in pins if p["name"] == k), {})
            tgt = f"{k}_drv" if pd.get("dir") == "inout" else k
            L.append(f"    {tgt} = 1'b{int(_num(v) or 0)};")
        if c.get("toggles_window_ns") or c.get("kind") == "frequency":
            pin = c["pin"]
            win = int(_num(c.get("toggles_window_ns") or c.get("window_ns")) or 10000)
            L.append(f"    #({int(_num(c.get('after_ns')) or 0)});")
            L.append(f"    toggles = 0; prev = {pin};")
            L.append(f"    repeat ({win}) begin #1; if ({pin} !== prev) begin toggles = toggles + 1; prev = {pin}; end end")
            L.append(f"    $display(\"CBFLOW_MODEL_CHECK {name} toggles %0d window_ns {win}\", toggles);")
        else:
            L.append(f"    #({int(_num(c.get('after_ns')) or 100)});")
            for k, v in (c.get("expect") or {}).items():
                L.append(f"    $display(\"CBFLOW_MODEL_CHECK {name} pin {k} value %b expect {int(_num(v) or 0)}\", {k});")
    L.append("    $display(\"CBFLOW_MODEL_DONE\");")
    L.append("    $finish;")
    L.append("  end")
    L.append("endmodule")
    with open(a.out, "w") as fh:
        fh.write("\n".join(L) + "\n")
    print(f"ad_tool: directed testbench {a.out} ({len(checks)} checks)")
    return 0


def _to_si(value, unit):
    """CACE summary value '512.345 kHz' -> Hz-like SI float (unit prefix)."""
    if value is None:
        return None
    m = re.match(r"\s*([-+0-9.eE]+)\s*(\S*)", str(value))
    if not m:
        return None
    v = float(m.group(1))
    u = m.group(2) or unit or ""
    pref = {"T": 1e12, "G": 1e9, "M": 1e6, "k": 1e3, "m": 1e-3, "u": 1e-6, "µ": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15}
    if len(u) > 1 and u[0] in pref:
        v *= pref[u[0]]
    return v


def cmd_model_compare(a):
    rep = Report("CBflow model vs SPICE (directed checks)")
    with open(a.spec) as fh:
        spec = json.load(fh)
    checks = {c.get("name"): c for c in ((spec.get("model") or {}).get("checks") or [])}
    specs = {s["name"]: s for s in spec.get("specs") or []}
    results = {}
    if a.results and os.path.isfile(a.results):
        with open(a.results) as fh:
            for r in json.load(fh).get("params", []):
                results[r["param"]] = r
    log = open(a.log, errors="replace").read() if os.path.isfile(a.log) else ""
    if "CBFLOW_MODEL_DONE" not in log:
        rep.err(f"directed simulation did not finish ({a.log})")
    passed = failed = compared = 0
    for line in log.splitlines():
        m = re.match(r"CBFLOW_MODEL_CHECK (\S+) pin (\S+) value (\S+) expect (\S+)", line)
        if m:
            ok = m.group(3) == m.group(4)
            passed += ok
            failed += not ok
            rep.lines.append(f"  {'PASS' if ok else 'FAIL':<5} {m.group(1)}: {m.group(2)} = {m.group(3)} (expect {m.group(4)})")
            if not ok:
                rep.err(f"model check {m.group(1)}: {m.group(2)} = {m.group(3)}, expected {m.group(4)}")
            continue
        m = re.match(r"CBFLOW_MODEL_CHECK (\S+) toggles (\d+) window_ns (\d+)", line)
        if m:
            name, tog, win = m.group(1), int(m.group(2)), int(m.group(3))
            freq = tog / 2.0 / (win * 1e-9)
            c = checks.get(name, {})
            ok = tog >= int(_num(c.get("toggles_min")) or 1)
            msg = f"{name}: {tog} toggles in {win} ns -> {freq:.4g} Hz"
            sp = c.get("spec")
            if ok and sp:
                ref, src = None, ""
                r = results.get(sp) or results.get((specs.get(sp) or {}).get("display", ""))
                if r and r.get("typ_value"):
                    ref, src = _to_si(r["typ_value"], (specs.get(sp) or {}).get("unit")), "AD_SIM CACE typ"
                elif specs.get(sp, {}).get("typ") is not None:
                    ref, src = _to_si(f"{specs[sp]['typ']} {specs[sp].get('unit', '')}", None), "spec typ"
                if ref:
                    compared += 1
                    err = abs(freq - ref) / abs(ref) * 100.0
                    ok = err <= a.tolerance
                    msg += f" vs {ref:.4g} ({src}) — {err:.1f} % (tolerance {a.tolerance} %)"
            passed += ok
            failed += not ok
            rep.lines.append(f"  {'PASS' if ok else 'FAIL':<5} {msg}")
            if not ok:
                rep.err(f"model check {msg}")
    if passed + failed == 0 and checks:
        rep.err("no model check results in the simulation log")
    if not checks:
        rep.warn("spec declares no model checks (model.checks) — only ports / compile checked")
    rep.count("Checks", passed + failed)
    rep.count("Passed", passed)
    rep.count("Failed", failed)
    rep.count("Compared to SPICE", compared)
    rep.write(a.report)
    return 1 if rep.errors else 0


def main():
    ap = argparse.ArgumentParser(prog="ad_tool.py", description=__doc__)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("spec-check")
    p.add_argument("--spec", required=True)
    p.add_argument("--block", default="")
    p.add_argument("--no-cace", action="store_true", help="ignore the spec's cace: section")
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--report", required=True)
    p = sp.add_parser("datasheet")
    p.add_argument("--spec", required=True, help="spec.json of spec-check")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--report", required=True)
    p = sp.add_parser("sch-check")
    p.add_argument("--spec", required=True)
    p.add_argument("--netlist", required=True)
    p.add_argument("--lvs", default="")
    p.add_argument("--sym", default="")
    p.add_argument("--report", required=True)
    p = sp.add_parser("cace-prep")
    p.add_argument("--spec", required=True)
    p.add_argument("--cace", required=True)
    p.add_argument("--netlist", required=True)
    p.add_argument("--order-from", default="", help="netlist whose top .subckt port order the DUT takes")
    p.add_argument("--sym", nargs="*")
    p.add_argument("--skip", nargs="*")
    p.add_argument("--mc-iterations", type=int, default=0)
    p.add_argument("--proj", required=True)
    p = sp.add_parser("cace-report")
    p.add_argument("--proj", required=True)
    p.add_argument("--run-path", default="")
    p.add_argument("--spec", required=True)
    p.add_argument("--cace", default="")
    p.add_argument("--source", default="schematic")
    p.add_argument("--report", required=True)
    p.add_argument("--csv", required=True)
    p.add_argument("--json", required=True)
    p.add_argument("--fail", action="store_true", help="exit 1 when a spec fails")
    p = sp.add_parser("model-ports")
    p.add_argument("--spec", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--netlist", default="")
    p.add_argument("--report", required=True)
    p = sp.add_parser("model-tb")
    p.add_argument("--spec", required=True)
    p.add_argument("-o", "--out", required=True)
    p = sp.add_parser("model-compare")
    p.add_argument("--spec", required=True)
    p.add_argument("--log", required=True)
    p.add_argument("--results", default="")
    p.add_argument("--tolerance", type=float, required=True)
    p.add_argument("--report", required=True)
    a = ap.parse_args()
    return {"spec-check": cmd_spec_check, "datasheet": cmd_datasheet, "sch-check": cmd_sch_check,
            "cace-prep": cmd_cace_prep, "cace-report": cmd_cace_report, "model-ports": cmd_model_ports,
            "model-tb": cmd_model_tb, "model-compare": cmd_model_compare}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
