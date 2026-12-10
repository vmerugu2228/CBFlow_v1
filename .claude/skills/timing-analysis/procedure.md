# Timing analysis — CLI procedure (no MCP server)

Use this when the `cbflow-timing-analysis` MCP server is not loaded. It is the same workflow as the
agent, done with the engine CLI `scripts/ta.py`. The engine is **read-only**: it parses reports,
never writes into run / release dirs, and never launches a tool. A missing report means the run
lacks it. Fixing that is a CBflow run (run rule below), never a direct tool call.

> **Run rule (user 2026-12-06).** Every tool run is a CBflow run in the project workarea
> (`uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`). This skill
> only reads; it never runs or retraces anything. Those are the user's commands, or a handoff skill's
> after approval.

`$SK` = `.claude/skills/timing-analysis`.

## Targets
- An STA run: `workarea/<b>/<P>_run_STA_<b>_<run>`. `--stage` picks the timing node (default `timing1`).
- A PNR run: `workarea/<b>/<P>_run_PNR_<b>_<run>`. The default stage is the last present of signoff /
  pro / route / cts_opt / cts / place; `--stage <stage|node>` overrides it.
- `<run>:<node>`, e.g. `…_run_PNR_gcd_p3_pathgroups:route1`.
- An STA / PNR release: `<release>/<phase>/<block>/<FLOW>/<tag>`.

## 1. Analyze
```bash
python3 $SK/scripts/ta.py analyze <target> [--stage S]          # summary
python3 $SK/scripts/ta.py analyze <target> --json > /tmp/an.json # full dict (large: read with jq / python)
```
Read:
- the scenario table (setup / hold WNS · TNS · NVP, tran / cap);
- the per-group lines (`R2R -3.644(32)` = WNS(NVP); `n/a` = no paths in the design);
- clocks (period / skew / latency / uncertainty), DRV, `check_timing` and the notes.

The CLI prints one macro PVT-mismatch note per scenario lib set. Treat them as one issue (the lib-set
map of the library tag) listing those scenarios.

Then read the findings, most severe first. Each has `[severity] title -> route_to`, its evidence and an
action. Finding ids (in `--json`): `TA-SETUP-SYSTEMIC`, `TA-SETUP-<G>[-CLOCK|-MACRO|-ROUTE|-IO|-LOCAL]`,
`TA-SETUP-CG`, `TA-HOLD[-FAST|-PRECTS]`, `TA-SKEW-<clk>`, `TA-SDC-*`, `TA-MMMC-LIBSET`,
`TA-MMMC-DOMINANT`, `TA-PARASITICS`, `TA-DRV`, `TA-TREND-<stage>-<check>-<G>`, `TA-CLEAN`.

## 2. Paths of the failing groups
```bash
python3 $SK/scripts/ta.py paths <target> --check setup --group R2R -n 5
python3 $SK/scripts/ta.py paths <target> --check hold [--scenario <scn>] -n 5
```
The columns are slack, scenario, group, levels, data delay, clock skew, the dominant cause and
start → end. The dominant cause is one of:
- `cell`: logic depth;
- `wire`: repeater chains / long routes;
- `fanout`: a high-fanout net;
- `clock`: adverse skew;
- `macro`: the SRAM arc.

For the slowest stages of a path, use `--json` and sort its `stages` by `delay`.

## 3. Trend / compare (when relevant)
```bash
python3 $SK/scripts/ta.py trend <pnr_run | pnr_release>          # place -> signoff, REGRESSION lines
python3 $SK/scripts/ta.py compare <a> <b> [--stage S]             # before -> after per group, endpoints
```
- In trend, name the stage that regressed each failing group: place / cts / cts_opt / route / pro.
- In compare, a group with data on one side only is `n/a` (the path-group definitions differ), not a
  regression. Check `--json` → `scenarios` for those rows.
- Violating endpoints come from the path reports (not exhaustive); NVP deltas are exhaustive.

## 4. Decide and hand off
| finding / evidence | route | the call |
|---|---|---|
| local R2R, hold at fast corners, DRV (tens) | timing-eco | `timing-eco analyze(sta_run=<STA run of this release>)` (the agent, or the timing-eco skill's procedure) |
| DRV in the hundreds | PNR repair first | user: `cbflow run retrace --from cts_opt1` in the PNR run; then timing-eco for the remainder |
| systemic setup (≥ 100 endpoints or WNS > 20 % of the period), MEM_* macro-dominated | rtl-timing | `rtl-timing triage(run=<target>)`, then `analyze(source=<STA run>)` |
| MEM_* route-dominated | floorplan | `floorplan inputs(block=<b>, phase=<P>, project=<p>)` |
| macro PVT mismatch, dominant / redundant scenarios | mmmc-manager | `mmmc-manager analyze(targets=[<target>])` |
| CG with R2R clean, clock-dominated paths, large skew | CTS settings | `config-manager locate(project=<p>, key="pnr(oss,cts,*)", run=<pnr run>)`; the override + retrace is the user's |
| I2R / R2O / I2O, unconstrained, check_timing, ideal clocks after CTS | SDC owner | `config-manager locate(project=<p>, key="sta(input,sdc,func)" \| "pnr(input,sdc_func_file)")`; the SDC owner edits the spec / SDC |
| hold before CTS | none | re-check after cts_opt |

For a PNR target, timing-eco starts from the STA run that timed this run's release:
`<block dir>/*_run_STA_*` with `sta(input,release_tag)` = that tag. If there is none, STA signoff is the
user's next command.

## Report (≤ 30 lines)
- The target and the verdict.
- Per path group: WNS · NVP, the worst scenario, and the class (MET / ECO / RTL / CTS / SDC / floorplan).
- The root cause, with 1–2 paths.
- Trend / compare, when run.
- The handoffs in order, with exact calls.
- Data gaps.

Nothing is run or edited.
