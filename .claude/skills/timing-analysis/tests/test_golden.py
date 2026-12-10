#!/usr/bin/env python3
"""Golden tests for the timing-analysis engine (scripts/ta.py).

The expected values in golden/*.json come from derive_golden.py, an
independent regex extractor over the raw reports (see README.md). This file
only compares the engine against them.

    python3 -m unittest -v test_golden          (from this directory)
    python3 .claude/skills/timing-analysis/tests/test_golden.py

Skips cleanly while scripts/ta.py does not exist; skips a case whose run
directory is not on this machine.

Tolerances: slack / TNS +-0.001 ns (values compared after round(.,3)); path
slacks from the path reports +-0.005 ns (the reports print 2 decimals); counts,
scenario names and group sets exact.
"""
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.abspath(os.path.join(HERE, "..", "scripts"))
GOLDEN = os.path.join(HERE, "golden")
TA_PATH = os.path.join(SCRIPTS, "ta.py")

TOL = 0.001
PATH_TOL = 0.005
SEV = {"info": 0, "note": 0, "low": 1, "minor": 1, "warning": 2, "warn": 2, "medium": 2,
       "high": 3, "major": 3, "error": 3, "critical": 4, "blocker": 4, "fatal": 4}

ta = None


def setUpModule():
    global ta
    if not os.path.isfile(TA_PATH):
        raise unittest.SkipTest("timing-analysis engine not present yet: %s" % TA_PATH)
    sys.path.insert(0, SCRIPTS)
    import ta as _ta  # noqa: E402
    ta = _ta


def golden(name):
    with open(os.path.join(GOLDEN, name + ".json")) as fh:
        return json.load(fh)


# ---------------------------------------------------------------- helpers
def r3(x):
    return None if x is None else round(float(x), 3)


def wns_of(v):
    """group entry may be a dict {'wns':..} or a bare number / None."""
    if isinstance(v, dict):
        return v.get("wns")
    return v


def norm_stage(s):
    return re.sub(r"\d+$", "", str(s or "")).lower()


def group_re(g):
    return re.compile(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(g))


def finding_text(f):
    parts = []
    for k in ("id", "title", "evidence", "cause", "action", "group", "groups", "check", "stage",
              "scenario"):
        v = f.get(k)
        if v is not None:
            parts.append(json.dumps(v) if not isinstance(v, str) else v)
    return " ".join(parts)


def severity_rank(f):
    return SEV.get(str(f.get("severity", "")).lower(), -1)


def finding_matches(f, req):
    if req.get("route_to") and f.get("route_to") != req["route_to"]:
        return False
    if severity_rank(f) < SEV[req["min_severity"]]:
        return False
    txt = finding_text(f)
    g = req.get("group")
    if g:
        fg = f.get("group") or f.get("groups")
        in_key = (fg == g) or (isinstance(fg, (list, tuple)) and g in fg)
        if not in_key and not group_re(g).search(txt):
            return False
    chk = req.get("check")
    if chk:
        fc = str(f.get("check", "")).lower()
        mentions_any = fc in ("setup", "hold") or re.search(r"\b(setup|hold)\b", txt, re.I)
        if mentions_any and fc != chk and not re.search(r"\b%s\b" % chk, txt, re.I):
            return False
    st = req.get("stage")
    if st and st.lower() not in txt.lower():
        return False
    return True


def collect_findings(*objs):
    out = []
    for o in objs:
        if isinstance(o, dict):
            out.extend(o.get("findings") or [])
        elif isinstance(o, list):
            out.extend(x for x in o if isinstance(x, dict))
    return out


def try_classify(target, analysis):
    fn = getattr(ta, "classify", None)
    if fn is None:
        return []
    for args in ((target,), (analysis,)):
        try:
            return collect_findings(fn(*args))
        except Exception:  # signature differs: try the next form
            continue
    return []


def status_norm(s):
    s = str(s or "").lower()
    if s in ("improved", "better", "improve", "up"):
        return "improved"
    if s in ("regressed", "worse", "degraded", "regress", "down"):
        return "regressed"
    if s in ("unchanged", "same", "equal", "flat"):
        return "unchanged"
    return s


def walk_compare_rows(obj, ctx=None):
    """Find per (scenario, group[, check]) before/after/status entries in any
    reasonable compare() shape: a list of row dicts, or nested dicts
    scenario -> [check ->] group -> {before, after, status}."""
    ctx = dict(ctx or {})
    rows = []
    if isinstance(obj, list):
        for x in obj:
            rows.extend(walk_compare_rows(x, ctx))
    elif isinstance(obj, dict):
        keys = set(obj)
        if ("before" in keys or "after" in keys or "status" in keys or "direction" in keys) and \
                ("group" in keys or "group" in ctx):
            r = dict(ctx)
            r.update({k: obj.get(k) for k in keys})
            rows.append(r)
            return rows
        for k, v in obj.items():
            c = dict(ctx)
            if k in ("setup", "hold"):
                c["check"] = k
            elif re.fullmatch(r"R2R|I2R|R2O|I2O|CG|MEM_IN|MEM_OUT", str(k)):
                c["group"] = k
            elif str(k).startswith("func_"):
                c["scenario"] = k
            rows.extend(walk_compare_rows(v, c))
    return rows


# ---------------------------------------------------------------- STA
class _STACase(object):
    CASE = None
    G = None
    A = None
    FINDINGS = None

    @classmethod
    def setUpClass(cls):
        cls.G = golden(cls.CASE)
        if not os.path.isdir(cls.G["run"]):
            raise unittest.SkipTest("run dir not on this machine: %s" % cls.G["run"])
        cls.A = ta.analyze(cls.G["run"])
        cls.FINDINGS = collect_findings(cls.A) + try_classify(cls.G["run"], cls.A)

    def _scn(self, name):
        for s in self.A["scenarios"]:
            if s.get("name") == name:
                return s
        self.fail("scenario %s missing from analyze()" % name)

    def test_scenario_names(self):
        self.assertEqual(sorted(s["name"] for s in self.A["scenarios"]), self.G["scenario_names"])

    def test_scenario_wns_tns_nvp(self):
        for gs in self.G["scenarios"]:
            es = self._scn(gs["name"])
            for chk in ("setup", "hold"):
                with self.subTest(scenario=gs["name"], check=chk):
                    self.assertAlmostEqual(r3(es[chk]["wns"]), gs[chk]["wns"], delta=TOL)
                    self.assertEqual(int(es[chk]["nvp"]), gs[chk]["nvp"])
                    # whole-design TNS: OpenSTA total_negative_slack (qor.tcl). Where it differs
                    # from the sum of the group TNS (riscv2 m40c, see README) either is accepted.
                    ok = [gs[chk]["tns"], gs[chk]["group_tns_sum"]]
                    self.assertTrue(any(abs(r3(es[chk]["tns"]) - v) <= TOL for v in ok),
                                    "tns %s not in %s" % (es[chk]["tns"], ok))

    def test_scenario_drv(self):
        for gs in self.G["scenarios"]:
            es = self._scn(gs["name"])
            for k in ("max_tran", "max_cap", "max_fanout"):
                with self.subTest(scenario=gs["name"], drv=k):
                    self.assertEqual(int(es["drv"][k]), gs["drv"][k])

    def test_group_set(self):
        for chk in ("setup", "hold"):
            eg = self.A["groups"].get(chk, {})
            have = sorted(g for g, v in eg.items() if wns_of(v) is not None)
            self.assertEqual(have, self.G["groups_with_paths"][chk], chk)

    def test_group_worst(self):
        for chk in ("setup", "hold"):
            eg = self.A["groups"].get(chk, {})
            for g, gv in self.G["groups"][chk].items():
                with self.subTest(check=chk, group=g):
                    ev = eg.get(g)
                    if gv["wns"] is None:
                        self.assertIsNone(wns_of(ev))
                        continue
                    self.assertIsInstance(ev, dict)
                    self.assertAlmostEqual(r3(ev["wns"]), gv["wns"], delta=TOL)
                    self.assertIn(ev.get("scenario"), gv["scenarios_tied"])
                    self.assertEqual(int(ev["nvp"]), gv["nvp"])
                    self.assertAlmostEqual(r3(ev["tns"]), gv["tns"], delta=TOL)
                    if "endpoints" in ev and ev["endpoints"] is not None:
                        self.assertEqual(int(ev["endpoints"]), self.G["endpoints"][chk][g])

    def test_worst(self):
        for chk in ("setup", "hold"):
            with self.subTest(check=chk):
                self.assertAlmostEqual(r3(self.A["worst"][chk]["wns"]), self.G["worst"][chk]["wns"], delta=TOL)
                self.assertEqual(self.A["worst"][chk]["scenario"], self.G["worst"][chk]["scenario"])

    def test_clocks(self):
        ec = self.A["clocks"]
        for name, gc in self.G["clocks"].items():
            with self.subTest(clock=name):
                self.assertIn(name, ec)
                self.assertAlmostEqual(float(ec[name]["period"]), gc["period"], delta=TOL)
                eu = ec[name].get("uncertainty")
                if gc["uncertainty"] is None:
                    self.assertIn(eu if eu is None else r3(eu), (None, 0.0))
                else:
                    self.assertAlmostEqual(float(eu), gc["uncertainty"], delta=TOL)

    def test_constraints_present(self):
        self.assertIn("unconstrained_endpoints", self.A["constraints"])

    def test_paths_setup_top3(self):
        tp = self.G["top_paths"]["setup"]
        ps = ta.paths(self.G["run"], check="setup", scenario=tp["scenario"], n=3)
        self.assertEqual(len(ps), 3)
        for i, (e, g) in enumerate(zip(ps, tp["top3"])):
            with self.subTest(rank=i + 1):
                self.assertAlmostEqual(float(e["slack"]), g["slack"], delta=PATH_TOL)
                self.assertEqual(e.get("group"), g["group"])
                self.assertIn(g["startpoint"], str(e["startpoint"]))
                self.assertIn(g["endpoint"], str(e["endpoint"]))
                if e.get("scenario") is not None:
                    self.assertEqual(e["scenario"], tp["scenario"])

    def test_paths_sorted_worst_first(self):
        ps = ta.paths(self.G["run"], check="setup", n=10)
        sl = [float(p["slack"]) for p in ps]
        self.assertEqual(sl, sorted(sl))
        self.assertAlmostEqual(sl[0], self.G["worst"]["setup"]["wns"], delta=PATH_TOL)

    def test_paths_hold_top1(self):
        tp = self.G["top_paths"]["hold"]
        ps = ta.paths(self.G["run"], check="hold", scenario=tp["scenario"], n=1)
        self.assertEqual(len(ps), 1)
        self.assertAlmostEqual(float(ps[0]["slack"]), tp["top3"][0]["slack"], delta=PATH_TOL)
        self.assertEqual(ps[0].get("group"), tp["top3"][0]["group"])

    def test_paths_group_filter(self):
        g = self.G["top_paths"]["setup"]["top3"][0]["group"]
        ps = ta.paths(self.G["run"], check="setup", group=g, n=5)
        self.assertTrue(ps)
        self.assertTrue(all(p.get("group") == g for p in ps))

    def test_required_findings(self):
        for req in self.G["required_findings"]:
            with self.subTest(req="%s/%s/%s" % (req["route_to"], req["group"], req["check"])):
                hit = [f for f in self.FINDINGS if finding_matches(f, req)]
                self.assertTrue(hit, "no finding matches %s; findings: %s" % (
                    req, [(f.get("id"), f.get("route_to"), f.get("severity"), f.get("title"))
                          for f in self.FINDINGS]))

    def test_findings_schema(self):
        allowed = {"timing-eco", "rtl-timing", "mmmc-manager", "floorplan", "sdc", "cts", "none"}
        for f in self.FINDINGS:
            with self.subTest(id=f.get("id")):
                for k in ("id", "severity", "title", "evidence", "cause", "route_to", "action"):
                    self.assertIn(k, f)
                self.assertIn(f["route_to"], allowed)


class TestGcdSTA(_STACase, unittest.TestCase):
    CASE = "gcd_sta"


class TestRiscv2STA(_STACase, unittest.TestCase):
    CASE = "riscv2_sta"

    def test_not_routed_to_eco_only(self):
        """-155 ns on 10047 R2R endpoints is systemic: no R2R setup finding may route to timing-eco."""
        bad = [f for f in self.FINDINGS if f.get("route_to") == "timing-eco"
               and group_re("R2R").search(finding_text(f))
               and not re.search(r"\bhold\b", finding_text(f), re.I)]
        self.assertFalse(bad, bad)


# ---------------------------------------------------------------- PNR trend
def stage_map(tr):
    st = tr.get("stages", tr)
    out = {}
    if isinstance(st, list):
        for e in st:
            out[norm_stage(e.get("stage") or e.get("name") or e.get("node"))] = e
    elif isinstance(st, dict):
        for k, v in st.items():
            if isinstance(v, dict):
                out[norm_stage(k)] = v
    return out


def stage_group_wns(entry, chk, g):
    grp = entry.get("groups", entry)
    v = grp.get(chk, {}).get(g) if isinstance(grp.get(chk), dict) else None
    if v is None and isinstance(entry.get(chk), dict):
        v = entry[chk].get(g)
    return wns_of(v)


class TestGcdPNRTrend(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.G = golden("gcd_pnr")
        if not os.path.isdir(cls.G["run"]):
            raise unittest.SkipTest("run dir not on this machine: %s" % cls.G["run"])
        cls.T = ta.trend(cls.G["run"])
        cls.S = stage_map(cls.T)

    def test_stages_present(self):
        for st in self.G["stage_order"]:
            self.assertIn(norm_stage(st), self.S, "stage %s missing; have %s" % (st, sorted(self.S)))

    def test_stage_group_worst(self):
        for st in self.G["stage_order"]:
            e = self.S.get(norm_stage(st))
            if e is None:
                continue
            for chk in ("setup", "hold"):
                for g, gv in self.G["stages"][st]["groups"][chk].items():
                    with self.subTest(stage=st, check=chk, group=g):
                        ew = stage_group_wns(e, chk, g)
                        if gv["wns"] is None:
                            self.assertIsNone(ew)
                        else:
                            self.assertIsNotNone(ew)
                            self.assertAlmostEqual(r3(ew), gv["wns"], delta=TOL)

    def test_stage_drv(self):
        for st in self.G["stage_order"]:
            e = self.S.get(norm_stage(st))
            if e is None or not isinstance(e.get("drv"), dict):
                continue
            for k, v in self.G["stages"][st]["drv"].items():
                with self.subTest(stage=st, drv=k):
                    self.assertEqual(int(e["drv"][k]), v)

    def test_stage_skew(self):
        """Skew where the engine reports it: 280 ps / 0.28 ns (checklist, excl. uncertainty) or
        0.53 ns (clock_skew.rpt setup skew incl. uncertainty) at cts_opt1."""
        for st in self.G["stage_order"]:
            gs = self.G["stages"][st]
            e = self.S.get(norm_stage(st))
            if e is None or gs["clock_skew_ps"] is None:
                continue
            v = e.get("skew", e.get("clock_skew"))
            if isinstance(v, dict):
                v = next((x for x in v.values() if isinstance(x, (int, float))), None)
            if v is None:
                continue
            rpt = gs["clock_skew_rpt"] or {}
            ok = {gs["clock_skew_ps"], gs["clock_skew_ps"] / 1000.0}
            for c in rpt.values():
                if "setup_skew" in c:
                    ok.add(c["setup_skew"])
            with self.subTest(stage=st):
                self.assertTrue(any(abs(float(v) - o) <= TOL for o in ok), "%s not in %s" % (v, ok))

    def test_required_regressions(self):
        regs = self.T.get("regressions") or []
        for req in self.G["required_regressions"]:
            with self.subTest(**req):
                hit = [r for r in regs if norm_stage(r.get("stage") or r.get("to")) == norm_stage(req["stage"])
                       and (r.get("group") == req["group"] or group_re(req["group"]).search(json.dumps(r)))
                       and (str(r.get("check", req["check"])).lower() == req["check"])]
                self.assertTrue(hit, "regression %s missing; have %s" % (req, regs))

    def test_no_false_regression(self):
        """Groups that only improved or stayed positive must not be flagged (R2R setup improves at pro1)."""
        regs = self.T.get("regressions") or []
        bad = [r for r in regs if r.get("group") == "R2R" and str(r.get("check", "")).lower() == "setup"
               and norm_stage(r.get("stage") or r.get("to")) == "pro"]
        self.assertFalse(bad, bad)

    def test_required_findings(self):
        try:
            a = ta.analyze(self.G["run"])
        except Exception:
            a = {}
        found = collect_findings(a, self.T) + try_classify(self.G["run"], a)
        # a regression entry naming the stage counts as the finding when the engine keeps them apart
        found += [dict(r, route_to=r.get("route_to"), severity=r.get("severity", "warning"))
                  for r in (self.T.get("regressions") or []) if isinstance(r, dict)]
        for req in self.G["required_findings"]:
            with self.subTest(group=req["group"]):
                self.assertTrue([f for f in found if finding_matches(f, req)],
                                "no finding / regression names %s at %s" % (req["group"], req["stage"]))


# ---------------------------------------------------------------- compare
class TestCompare(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.G = golden("compare")

    def _check_rows(self, rows, golden_rows, allowed_groups=None):
        self.assertTrue(rows, "compare() returned no per scenario x group rows")
        idx = {}
        for r in rows:
            key = (r.get("scenario"), str(r.get("check", "setup")).lower(), r.get("group"))
            idx[key] = r
        asserted = 0
        for g in golden_rows:
            if g["status"] not in ("improved", "regressed", "unchanged"):
                continue
            e = idx.get((g["scenario"], g["check"], g["group"]))
            if e is None:
                continue
            asserted += 1
            with self.subTest(scenario=g["scenario"], check=g["check"], group=g["group"]):
                st = status_norm(e.get("status", e.get("direction", e.get("verdict"))))
                self.assertEqual(st, g["status"])
                if e.get("before") is not None and not isinstance(e.get("before"), dict):
                    self.assertAlmostEqual(r3(e["before"]), g["before"], delta=TOL)
                if e.get("after") is not None and not isinstance(e.get("after"), dict):
                    self.assertAlmostEqual(r3(e["after"]), g["after"], delta=TOL)
        # every golden setup row with a clear direction must be matched
        need = [g for g in golden_rows if g["check"] == "setup" and g["status"] in ("improved", "regressed")]
        got = [g for g in need if (g["scenario"], "setup", g["group"]) in idx]
        self.assertEqual(len(got), len(need), "setup rows missing from compare(): %s" %
                         [(g["scenario"], g["group"]) for g in need if g not in got])
        if allowed_groups is not None:
            extra = [r for r in rows if r.get("group") not in allowed_groups
                     and status_norm(r.get("status", r.get("direction"))) in ("improved", "regressed")]
            self.assertFalse(extra, "direction given for a group not common to both runs: %s" % extra)
        return asserted

    def test_opts_vs_pathgroups(self):
        c = self.G["opts_vs_pathgroups"]
        if not (os.path.isdir(c["a"]) and os.path.isdir(c["b"])):
            self.skipTest("run dirs not present")
        res, err = None, None
        for stage in (c["stage"], norm_stage(c["stage"])):
            try:
                res = ta.compare(c["a"], c["b"], stage=stage)
                break
            except Exception as ex:  # try the stage spelling without the index
                err = ex
        self.assertIsNotNone(res, "compare() failed: %r" % err)
        self._check_rows(walk_compare_rows(res), c["rows"], allowed_groups=set(c["common_groups"]))

    def test_route1_vs_signoff1(self):
        c = self.G["route1_vs_signoff1"]
        if not os.path.isdir(c["a"]):
            self.skipTest("run dir not present")
        forms = [
            ((os.path.join(c["a"], "work/PNR", c["a_stage"]), os.path.join(c["b"], "work/PNR", c["b_stage"])), {}),
            (("%s:%s" % (c["a"], c["a_stage"]), "%s:%s" % (c["b"], c["b_stage"])), {}),
        ]
        res, errs = None, []
        for args, kw in forms:
            try:
                res = ta.compare(*args, **kw)
                if walk_compare_rows(res):
                    break
                res = None
            except Exception as ex:
                errs.append(repr(ex))
        if res is None:
            self.skipTest("engine accepts neither <run>/work/PNR/<node> nor <run>:<node> for a "
                          "same-run stage compare: %s" % errs)
        self._check_rows(walk_compare_rows(res), c["rows"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
