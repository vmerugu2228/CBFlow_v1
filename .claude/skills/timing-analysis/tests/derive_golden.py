#!/usr/bin/env python3
"""Independent golden-value extractor for the timing-analysis skill tests.

Plain regex parsing of the raw OpenSTA / OpenROAD reports CBflow writes. It
deliberately imports NOTHING from CBflow (not ta.py, timing_summary.py,
run_summary.py, mmmc_qor.py): the numbers it produces are meant to check the
engine, not to copy it.

    python3 derive_golden.py            # (re)write tests/golden/*.json
    python3 derive_golden.py --check    # derive and diff against the committed JSON
    python3 derive_golden.py --print    # derive and print, write nothing

Read-only on every run directory.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
GOLDEN_DIR = os.path.join(HERE, "golden")
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))

GROUPS = ["R2R", "I2R", "R2O", "I2O", "CG", "MEM_IN", "MEM_OUT"]

CASES = {
    "gcd_sta": os.path.join(REPO, "workarea/gcd/P3_run_STA_gcd_p3_pathgroups"),
    "riscv2_sta": "/Users/vmerugu/projects/opensky_riscv2/workarea/opensky_riscv2_top/"
                  "P2_run_STA_opensky_riscv2_top_p2_synth_pathgroups",
    "gcd_pnr": os.path.join(REPO, "workarea/gcd/P3_run_PNR_gcd_p3_pathgroups"),
    "gcd_pnr_opts": os.path.join(REPO, "workarea/gcd/P3_run_PNR_gcd_p3_opts"),
}
PNR_STAGES = ["place1", "cts1", "cts_opt1", "route1", "pro1", "signoff1"]

# Regression definition used for the golden "regressions" (see README):
#  a group's worst setup/hold WNS crosses from >= 0 to < 0 between consecutive
#  stages, or an already-negative WNS worsens by more than REGRESS_NS.
REGRESS_NS = 0.1
# compare(): a direction is only asserted when |delta| > COMPARE_MIN_NS.
COMPARE_MIN_NS = 0.05


def r3(x):
    return None if x is None else round(float(x), 3)


def num(tok):
    tok = tok.strip()
    if tok in ("N/A", "-", ""):
        return None
    return float(tok)


def read(path):
    with open(path, errors="replace") as fh:
        return fh.read()


# --------------------------------------------------------------------------
# Parsers
# --------------------------------------------------------------------------
GROUP_ROW = re.compile(
    r"^(\S+)\s+(Setup|Hold)\s+(\S+|\(ungrouped\))\s+(\S+)\s+(\S+)\s+(\S+)\s+(.*)$")


def parse_group_table(path, default_view=None):
    """<view> <Setup|Hold> <group> WNS TNS NVP endpoints  ->  {view:{setup|hold:{g:{...}}}}"""
    out = {}
    for line in read(path).splitlines():
        m = GROUP_ROW.match(line)
        if not m:
            continue
        view, chk, grp, wns, tns, nvp, ep = m.groups()
        if grp == "(ungrouped)":
            continue
        if view == "-":
            view = default_view
        ep = ep.strip()
        entry = {
            "wns": r3(num(wns)), "tns": r3(num(tns)),
            "nvp": None if nvp == "N/A" else int(nvp),
            "endpoints": 0 if ep.startswith("none") else int(ep.split()[0]),
            "in_design": not ep.startswith("none"),
        }
        out.setdefault(view, {}).setdefault(chk.lower(), {})[grp] = entry
    return out


def parse_qor_tcl(path):
    q = {}
    for m in re.finditer(r'^set qor\((\w+)\)\s+"?([^"\n{]*)"?\s*$', read(path), re.M):
        q[m.group(1)] = m.group(2).strip()
    return q


def parse_drv_counts(path):
    """drv.rpt: first a worst-only summary (one row per check), then the full
    lists. Count VIOLATED rows of the LAST section of each kind."""
    sections = []  # (kind, count)
    kind, cnt = None, 0
    for line in read(path).splitlines():
        s = line.strip()
        if s in ("max slew", "max capacitance", "max fanout"):
            if kind:
                sections.append((kind, cnt))
            kind, cnt = s, 0
        elif "(VIOLATED)" in s:
            cnt += 1
    if kind:
        sections.append((kind, cnt))
    last = {}
    for k, c in sections:
        last[k] = c
    return {"max_tran": last.get("max slew", 0), "max_cap": last.get("max capacitance", 0),
            "max_fanout": last.get("max fanout", 0)}


def parse_paths(path):
    """OpenSTA full path report -> [{slack, group, startpoint, endpoint, n_cells}]"""
    paths = []
    txt = read(path)
    for blk in re.split(r"\n(?=Startpoint: )", txt):
        sm = re.search(r"^Startpoint: (\S+)", blk, re.M)
        em = re.search(r"^Endpoint: (\S+)", blk, re.M)
        gm = re.search(r"^Path Group: (\S+)", blk, re.M)
        km = re.search(r"^\s*(-?\d+\.\d+)\s+slack \((MET|VIOLATED)\)", blk, re.M)
        if not (sm and em and km):
            continue
        paths.append({"slack": float(km.group(1)), "group": gm.group(1) if gm else None,
                      "startpoint": sm.group(1), "endpoint": em.group(1)})
    return paths


def parse_checklist_metrics(path):
    """checklist_metrics.rpt -> {'top': {key: val}, 'scenarios': {scn: {setup|hold: {g: {...}}}}}
    A '# scenario:' section can be a timing section OR (signoff) a power
    section with the same scenario name: only lines 'Setup|Hold <G> WNS|TNS|NVP'
    are taken, so the power sections cannot overwrite timing."""
    top, scn, cur, cat = {}, {}, None, None
    for line in read(path).splitlines():
        m = re.match(r"^# category: (\S+)", line)
        if m:
            cat, cur = m.group(1), None
            continue
        m = re.match(r"^# scenario: (\S+)", line)
        if m:
            cur = m.group(1)
            continue
        m = re.match(r"^(Setup|Hold) (\S+) (WNS|TNS|NVP) : (\S+)$", line)
        if m and cur:
            chk, g, k, v = m.groups()
            d = scn.setdefault(cur, {}).setdefault(chk.lower(), {}).setdefault(g, {})
            if k == "NVP":
                d["nvp"] = None if v == "N/A" else int(v)
            else:
                d[k.lower()] = r3(num(v))
            continue
        m = re.match(r"^([^:#][^:]*?) : (.*)$", line)
        if m and cur is None and cat in ("timing", "clock"):
            top[m.group(1).strip()] = m.group(2).strip()
    return {"top": top, "scenarios": scn}


def parse_clock_skew(path):
    out = {}
    clk = None
    for line in read(path).splitlines():
        m = re.match(r"^Clock (\S+)", line)
        if m:
            clk = m.group(1)
            out[clk] = {}
            continue
        m = re.match(r"^\s*(-?\d+\.\d+)\s+(source latency|target latency|clock uncertainty|CRPR|setup skew|hold skew)", line)
        if m and clk:
            out[clk][m.group(2).replace(" ", "_")] = float(m.group(1))
    return out


def parse_sdc_clocks(path):
    txt = read(path)
    clocks = {}
    for m in re.finditer(r"create_clock\s+-name\s+(\S+)\s+-period\s+([\d.]+)", txt):
        clocks[m.group(1)] = {"period": float(m.group(2)), "uncertainty": None}
    for m in re.finditer(r"set_clock_uncertainty\s+([\d.]+)\s+\[get_clocks\s+(\S+?)\]", txt):
        if m.group(2) in clocks:
            clocks[m.group(2)]["uncertainty"] = float(m.group(1))
    return clocks


def parse_sta_summary(path):
    """merge_reports1/outputs/sta_summary.rpt: per-scenario rows + the worst-per-group table."""
    txt = read(path)
    rows = {}
    for m in re.finditer(r"^(func_\S+)\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)\s*$", txt, re.M):
        rows[m.group(1)] = {"setup_wns": float(m.group(2)), "setup_tns": float(m.group(3)),
                            "hold_wns": float(m.group(4)), "hold_tns": float(m.group(5))}
    groups = {}
    for chk in ("Setup", "Hold"):
        sec = re.search(chk + r" by path group \(worst scenario\)\n(.*?)\n\n", txt, re.S)
        if not sec:
            continue
        for m in re.finditer(r"^\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+.*)$", sec.group(1), re.M):
            g = m.group(1)
            if g == "group":
                continue
            groups.setdefault(chk.lower(), {})[g] = {
                "wns": num(m.group(2)), "tns": num(m.group(3)),
                "nvp": None if m.group(4) == "N/A" else int(m.group(4)),
                "scenario": None if m.group(5).startswith("(") else m.group(5).strip()}
    return {"scenarios": rows, "groups": groups}


# --------------------------------------------------------------------------
# Reductions
# --------------------------------------------------------------------------
def worst_per_group(per_view):
    """{view:{chk:{g:{wns,tns,nvp}}}} -> {chk:{g:{wns,tns,nvp,scenario,scenarios_tied}}}"""
    out = {}
    for chk in ("setup", "hold"):
        out[chk] = {}
        for g in GROUPS:
            cands = [(v[chk][g], name) for name, v in per_view.items()
                     if chk in v and g in v[chk] and v[chk][g].get("wns") is not None]
            if not cands:
                out[chk][g] = {"wns": None, "tns": None, "nvp": None, "scenario": None,
                               "scenarios_tied": []}
                continue
            best = min(c[0]["wns"] for c in cands)
            tied = sorted(n for e, n in cands if abs(e["wns"] - best) < 0.0005)
            e = [c[0] for c in cands if c[1] == tied[0]][0]
            out[chk][g] = {"wns": best, "tns": e["tns"], "nvp": e["nvp"], "scenario": tied[0],
                           "scenarios_tied": tied}
    return out


def drv_from_qor(q):
    return {"max_tran": int(q["max_tran_violations"]), "max_cap": int(q["max_cap_violations"]),
            "max_fanout": int(q["max_fanout_violations"])}


# --------------------------------------------------------------------------
# Case builders
# --------------------------------------------------------------------------
def build_sta(case, run, findings, notes_extra=None):
    sta = os.path.join(run, "work/STA")
    tdir = os.path.join(sta, "timing1")
    scns = sorted(d for d in os.listdir(tdir)
                  if os.path.isfile(os.path.join(tdir, d, "reports/timing_path_groups.rpt")))
    per_view, scenarios, inconsist = {}, [], []
    for s in scns:
        rep = os.path.join(tdir, s, "reports")
        pv = parse_group_table(os.path.join(rep, "timing_path_groups.rpt"), default_view=s)
        per_view[s] = pv[s]
        q = parse_qor_tcl(os.path.join(rep, "qor.tcl"))
        drv_q = drv_from_qor(q)
        drv_r = parse_drv_counts(os.path.join(rep, "drv.rpt"))
        if drv_q != drv_r:
            inconsist.append("%s: drv.rpt VIOLATED rows %s != qor.tcl counts %s" % (s, drv_r, drv_q))
        sc = {"name": s, "drv": drv_q}
        for chk in ("setup", "hold"):
            wns = r3(q["wns_" + chk])
            tns = r3(q["tns_" + chk])
            nvp = int(q["nvp_" + chk])
            gw = [e["wns"] for e in pv[s][chk].values() if e["wns"] is not None]
            gt = r3(sum(e["tns"] for e in pv[s][chk].values() if e["tns"] is not None))
            gn = sum(e["nvp"] for e in pv[s][chk].values() if e["nvp"] is not None)
            if abs(min(gw) - wns) > 0.0015:
                inconsist.append("%s %s: qor WNS %.3f != min group WNS %.3f" % (s, chk, wns, min(gw)))
            if gn != nvp:
                inconsist.append("%s %s: qor NVP %d != sum group NVP %d" % (s, chk, nvp, gn))
            if abs(gt - tns) > 0.05:
                inconsist.append("%s %s: qor TNS (OpenSTA total_negative_slack) %.3f != sum of "
                                 "group TNS %.3f (delta %.3f)" % (s, chk, tns, gt, tns - gt))
            sc[chk] = {"wns": wns, "tns": tns, "nvp": nvp, "group_tns_sum": gt}
        scenarios.append(sc)

    groups = worst_per_group(per_view)
    worst = {}
    for chk in ("setup", "hold"):
        w = min(scenarios, key=lambda x: x[chk]["wns"])
        worst[chk] = {"wns": w[chk]["wns"], "scenario": w["name"]}

    # cross-check vs merge_reports1 sta_summary.rpt
    summ = parse_sta_summary(os.path.join(sta, "merge_reports1/outputs/sta_summary.rpt"))
    for sc in scenarios:
        row = summ["scenarios"].get(sc["name"])
        if not row:
            inconsist.append("sta_summary: scenario %s missing" % sc["name"])
            continue
        for chk in ("setup", "hold"):
            for k in ("wns", "tns"):
                if abs(row["%s_%s" % (chk, k)] - sc[chk][k]) > 0.0015:
                    inconsist.append("sta_summary %s %s_%s %.3f != qor %.3f"
                                     % (sc["name"], chk, k, row["%s_%s" % (chk, k)], sc[chk][k]))
    for chk in ("setup", "hold"):
        for g, e in summ["groups"].get(chk, {}).items():
            mine = groups[chk].get(g)
            if mine is None:
                continue
            if (e["wns"] is None) != (mine["wns"] is None) or (
                    e["wns"] is not None and abs(e["wns"] - mine["wns"]) > 0.0015):
                inconsist.append("sta_summary %s %s WNS %s != derived %s" % (chk, g, e["wns"], mine["wns"]))
            if e["scenario"] and mine["scenario"] and e["scenario"] not in mine["scenarios_tied"]:
                inconsist.append("sta_summary %s %s scenario %s != derived %s"
                                 % (chk, g, e["scenario"], mine["scenario"]))

    # top paths of the worst scenario
    top = {}
    for chk in ("setup", "hold"):
        ps = parse_paths(os.path.join(tdir, worst[chk]["scenario"], "reports", chk + ".rpt"))
        ps.sort(key=lambda p: p["slack"])
        top[chk] = {"scenario": worst[chk]["scenario"], "report_paths": len(ps),
                    "report_precision_ns": 0.01, "top3": ps[:3]}
        if abs(ps[0]["slack"] - worst[chk]["wns"]) > 0.0051:
            inconsist.append("%s.rpt worst path %.2f vs qor WNS %.3f" % (chk, ps[0]["slack"], worst[chk]["wns"]))

    # clocks from the SDC the run used
    sdcdir = os.path.join(sta, "sdc1/sdc")
    sdc = [f for f in os.listdir(sdcdir) if f.endswith(".sdc")][0]
    clocks = parse_sdc_clocks(os.path.join(sdcdir, sdc))

    endpoints = {chk: {g: max(per_view[s][chk][g]["endpoints"] for s in scns) for g in GROUPS}
                 for chk in ("setup", "hold")}
    groups_in_design = sorted(g for g in GROUPS if any(per_view[s]["setup"][g]["in_design"] for s in scns))
    groups_with_paths = {chk: sorted(g for g in GROUPS if groups[chk][g]["wns"] is not None)
                         for chk in ("setup", "hold")}

    return {
        "case": case, "kind": "STA", "run": run,
        "scenario_names": scns,
        "scenarios": scenarios,
        "groups": groups,
        "groups_with_paths": groups_with_paths,
        "groups_in_design": groups_in_design,
        "endpoints": endpoints,
        "worst": worst,
        "clocks": clocks,
        "top_paths": top,
        "required_findings": findings,
        "inconsistencies": inconsist + (notes_extra or []),
    }


def build_pnr(case, run):
    pnr = os.path.join(run, "work/PNR")
    stages = {}
    for st in PNR_STAGES:
        rep = os.path.join(pnr, st, "reports")
        cm = parse_checklist_metrics(os.path.join(rep, "checklist_metrics.rpt"))
        base = st.rstrip("0123456789")
        pg_path = os.path.join(rep, "%s_path_groups.rpt" % base)
        per_view = cm["scenarios"]
        src = "checklist_metrics.rpt"
        if os.path.isfile(pg_path):
            pg = parse_group_table(pg_path)
            # cross-check the two sources
            for v, d in pg.items():
                for chk, gg in d.items():
                    for g, e in gg.items():
                        c = per_view.get(v, {}).get(chk, {}).get(g)
                        if c is None or c.get("wns") != e["wns"]:
                            raise SystemExit("%s %s: path_groups %s/%s/%s %s != checklist %s"
                                             % (case, st, v, chk, g, e["wns"], c))
            per_view = {v: {chk: {g: {k: e[k] for k in ("wns", "tns", "nvp")} for g, e in gg.items()}
                            for chk, gg in d.items()} for v, d in pg.items()}
            src = "%s_path_groups.rpt (== checklist_metrics.rpt scenario sections)" % base
        top = cm["top"]
        entry = {
            "source": src,
            "scenarios": sorted(per_view),
            "groups": worst_per_group(per_view),
            "per_scenario": per_view,
            "setup_wns": r3(num(top["Setup WNS"])), "setup_tns": r3(num(top["Setup TNS"])),
            "setup_nvp": int(top["Setup NVP"]),
            "hold_wns": r3(num(top["Hold WNS"])), "hold_tns": r3(num(top["Hold TNS"])),
            "hold_nvp": int(top["Hold NVP"]),
            "drv": {"max_tran": int(top["Max slew violations"]), "max_cap": int(top["Max cap violations"]),
                    "max_fanout": int(top["Max fanout violations"])},
            "clock_skew_ps": float(top["Clock skew ps"]) if "Clock skew ps" in top else None,
            "clock_insertion_ps": float(top["Clock insertion delay ps"]) if "Clock insertion delay ps" in top else None,
        }
        sk = os.path.join(rep, "clock_skew.rpt")
        entry["clock_skew_rpt"] = parse_clock_skew(sk) if os.path.isfile(sk) else None
        stages[st] = entry

    regressions, deltas = [], []
    for a, b in zip(PNR_STAGES, PNR_STAGES[1:]):
        for chk in ("setup", "hold"):
            for g in GROUPS:
                wa = stages[a]["groups"][chk][g]["wns"]
                wb = stages[b]["groups"][chk][g]["wns"]
                if wa is None or wb is None:
                    continue
                d = r3(wb - wa)
                deltas.append({"from": a, "to": b, "check": chk, "group": g, "before": wa, "after": wb,
                               "delta": d})
                if (wa >= 0 > wb) or (wa < 0 and wb < wa - REGRESS_NS):
                    regressions.append({"stage": b, "prev_stage": a, "check": chk, "group": g,
                                        "before": wa, "after": wb, "delta": d,
                                        "scenario": stages[b]["groups"][chk][g]["scenario"]})
    return {"case": case, "kind": "PNR", "run": run, "stages": stages, "stage_order": PNR_STAGES,
            "deltas": deltas, "regressions": regressions, "regress_rule_ns": REGRESS_NS}


def compare_views(a_views, b_views, groups=None):
    rows = []
    for s in sorted(set(a_views) & set(b_views)):
        for chk in ("setup", "hold"):
            for g in (groups or GROUPS):
                ea = a_views[s].get(chk, {}).get(g)
                eb = b_views[s].get(chk, {}).get(g)
                if not ea or not eb or ea.get("wns") is None or eb.get("wns") is None:
                    continue
                d = r3(eb["wns"] - ea["wns"])
                if d > COMPARE_MIN_NS:
                    st = "improved"
                elif d < -COMPARE_MIN_NS:
                    st = "regressed"
                elif abs(d) < 0.0005:
                    st = "unchanged"
                else:
                    st = "small"   # direction not asserted
                rows.append({"scenario": s, "check": chk, "group": g, "before": ea["wns"],
                             "after": eb["wns"], "delta": d, "status": st})
    return rows


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "--write"
    out = {}

    out["gcd_sta"] = build_sta("gcd_sta", CASES["gcd_sta"], findings=[
        {"route_to": "timing-eco", "min_severity": "warning", "group": "MEM_IN", "check": "hold",
         "why": "hold MEM_IN -0.011 ns, 5 endpoints, only at func_ff_1p95v_rc_min_m40c: a local hold fix"},
        {"route_to": "timing-eco", "min_severity": "warning", "group": "R2R", "check": "setup",
         "why": "setup R2R -3.644 ns = 18.2 % of the 20 ns period, 32 / 366 R2R endpoints, only at the cold "
                "slow corner (-0.732 at 100C): below the systemic rule (>= 20 % of period or >= 100 NVP) -> local"},
    ])
    out["riscv2_sta"] = build_sta("riscv2_sta", CASES["riscv2_sta"], findings=[
        {"route_to": "rtl-timing", "min_severity": "high", "group": "R2R", "check": "setup",
         "why": "R2R -155.621 ns = 622 % of the 25 ns clk_core period, 10047 NVP, at ideal clocks on the "
                "synth netlist: structural, no PNR / ECO repair closes it"},
        {"route_to": None, "min_severity": "warning", "group": "CG", "check": "setup",
         "why": "CG fails with R2R (-155.206, 553 / 1004 endpoints): must be named in a finding"},
    ], notes_extra=[
        "worst.rpt lists recovery-check paths (Path Group: asynchronous, e.g. _135973_/Q -> RESET_B, "
        "-94.36 ns, fanout 5329) that are in none of the 7 groups, yet timing_path_groups.rpt reports "
        "'(ungrouped) 0' and qor nvp_setup == sum of group NVP: async recovery violations are invisible "
        "in the group table.",
        "Setup R2R endpoints 30416 vs hold R2R endpoints 30326 (same netlist, same scenario).",
    ])
    out["gcd_pnr"] = build_pnr("gcd_pnr", CASES["gcd_pnr"])
    out["gcd_pnr"]["required_regressions"] = [
        {"check": "setup", "group": "MEM_OUT", "stage": "cts_opt1"},
        {"check": "setup", "group": "MEM_OUT", "stage": "pro1"},
    ]
    out["gcd_pnr"]["required_findings"] = [
        {"route_to": None, "min_severity": "warning", "group": "MEM_OUT", "check": "setup",
         "stage": "cts_opt", "why": "MEM_OUT setup goes 3.169 (cts1) -> -1.202 (cts_opt1) at func_ss_1p60v_rc_max_m40c: regression"},
    ]
    out["gcd_pnr"]["inconsistencies"] = [
        "signoff1/checklist_metrics.rpt repeats '# scenario: <name>' headers for a power section after the "
        "timing sections; a parser keyed only on the header would overwrite timing with power.",
        "signoff1 timing == pro1 timing exactly (all groups, all scenarios, DRV counts): signoff re-reports "
        "the pro database.",
        "'Clock skew ps' in checklist_metrics = clock_skew.rpt setup skew minus clock uncertainty "
        "(e.g. cts_opt1: 0.53 - 0.25 = 0.28 ns = 280 ps).",
    ]

    # compare case A: route1 vs signoff1 within gcd_pnr
    st = out["gcd_pnr"]["stages"]
    cmp_a = compare_views(st["route1"]["per_scenario"], st["signoff1"]["per_scenario"])
    # compare case B: two PNR runs at signoff1, common groups only
    opts = parse_checklist_metrics(os.path.join(CASES["gcd_pnr_opts"], "work/PNR/signoff1/reports/checklist_metrics.rpt"))
    opts_groups = sorted({g for v in opts["scenarios"].values() for gg in v.values() for g in gg
                          if g in GROUPS and gg[g].get("wns") is not None})
    pg_groups = sorted({g for v in st["signoff1"]["per_scenario"].values() for gg in v.values() for g in gg
                        if gg[g].get("wns") is not None})
    common = sorted(set(opts_groups) & set(pg_groups))
    cmp_b = compare_views(opts["scenarios"], st["signoff1"]["per_scenario"], groups=common)
    out["compare"] = {
        "case": "compare", "min_delta_ns": COMPARE_MIN_NS,
        "route1_vs_signoff1": {"a": CASES["gcd_pnr"], "a_stage": "route1", "b": CASES["gcd_pnr"],
                               "b_stage": "signoff1", "rows": cmp_a},
        "opts_vs_pathgroups": {"a": CASES["gcd_pnr_opts"], "b": CASES["gcd_pnr"], "stage": "signoff1",
                               "groups_a": opts_groups, "groups_b": pg_groups, "common_groups": common,
                               "rows": cmp_b},
    }

    if mode == "--print":
        print(json.dumps(out, indent=1))
        return 0
    if mode == "--check":
        bad = 0
        for k, v in out.items():
            p = os.path.join(GOLDEN_DIR, k + ".json")
            old = json.load(open(p)) if os.path.isfile(p) else None
            if old != json.loads(json.dumps(v)):
                print("DIFF", k)
                bad += 1
        print("golden up to date" if not bad else "%d golden file(s) differ" % bad)
        return 1 if bad else 0
    os.makedirs(GOLDEN_DIR, exist_ok=True)
    for k, v in out.items():
        with open(os.path.join(GOLDEN_DIR, k + ".json"), "w") as fh:
            json.dump(v, fh, indent=1, sort_keys=False)
            fh.write("\n")
        print("wrote", os.path.join(GOLDEN_DIR, k + ".json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
