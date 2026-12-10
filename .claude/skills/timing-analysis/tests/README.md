# timing-analysis golden tests

Independent expected values for `scripts/ta.py`. `derive_golden.py` parses the raw
reports with plain regexes. It never imports or reads `ta.py`, `timing_summary.py`,
`run_summary.py` or `mmmc_qor.py`. So the golden numbers check the engine instead of
copying it.

```
python3 derive_golden.py           # regenerate golden/*.json (read-only on the runs)
python3 derive_golden.py --check   # confirm the committed JSON still matches the reports
python3 -m unittest -v test_golden # run the tests (skips while scripts/ta.py is missing)
```

Regenerate the golden files only when a source run has changed on purpose. After
regenerating, read the diff and check it by hand: if the engine and the extractor were
updated together, a shared bug would pass unnoticed.

## Cases and sources

| golden | run | where the numbers come from |
|---|---|---|
| `gcd_sta` | `workarea/gcd/P3_run_STA_gcd_p3_pathgroups` | see STA below |
| `riscv2_sta` | `opensky_riscv2/.../P2_run_STA_opensky_riscv2_top_p2_synth_pathgroups` | same as gcd_sta |
| `gcd_pnr` | `workarea/gcd/P3_run_PNR_gcd_p3_pathgroups` | see PNR below |
| `compare` | route1 vs signoff1 of `gcd_pnr`; `P3_run_PNR_gcd_p3_opts` vs `..._pathgroups` at signoff1 | the per-scenario group tables above |

**STA**. Each scenario has one directory `work/STA/timing1/<scn>/reports/`:
- Group WNS / TNS / NVP / endpoints come from `timing_path_groups.rpt`, using rows that match
  `<view> <Setup|Hold> <group> WNS TNS NVP <endpoints|none in design>`. A view of `-` means
  the scenario of the directory. `N/A` maps to `None`.
- Scenario WNS / TNS / NVP and the DRV counts come from `qor.tcl` (`set qor(<key>) <value>`).
  TNS is OpenSTA `total_negative_slack`.
- The DRV counts are cross-checked by counting `(VIOLATED)` rows in the last `max slew` /
  `max capacitance` / `max fanout` section of `drv.rpt`. The first section is a worst-only
  summary.
- Per-group worst is the minimum WNS over scenarios. TNS and NVP are taken from that same
  scenario. Ties are kept in `scenarios_tied`.
- Top paths come from `setup.rpt` / `hold.rpt` of the worst scenario. Each block is split on
  `Startpoint:` and the parser reads `Startpoint:`, `Endpoint:`, `Path Group:` and
  `<x.xx> slack (...)`, then sorts by slack. The report is grouped by path group, not
  sorted, and slacks have only 2 decimals, so path slacks get ±0.005.
- Clocks come from `create_clock -period` and `set_clock_uncertainty` in `sdc1/sdc/*.sdc`.
- Everything is cross-checked against `merge_reports1/outputs/sta_summary.rpt`.

**PNR**. For each of place1, cts1, cts_opt1, route1, pro1 and signoff1:
- Groups come from `<stage>_path_groups.rpt`. They are asserted equal to the
  `# scenario:` sections of `checklist_metrics.rpt`; only `Setup|Hold <G> WNS|TNS|NVP` lines
  are used, because signoff repeats the scenario headers for power.
- Stage WNS and DRV come from `# category: timing`.
- Skew comes from `Clock skew ps` and from `clock_skew.rpt`.
- A regression is a group WNS that crosses from ≥ 0 to < 0 between consecutive stages, or
  an already-negative WNS that gets worse by more than 0.1 ns.

**compare**. Directions are asserted only when |Δ| > 0.05 ns. Rows with smaller changes
are stored as `small` and not asserted. Runs are compared only on the groups both have.
The opts run predates the MEM groups: it has R2R, I2R and R2O.

## Key golden numbers

- **gcd STA**:
  - Setup R2R is -3.644 / -103.623 / 32 NVP at `func_ss_1p60v_rc_max_m40c`; the same group is
    -0.732 / 27 at 100C.
  - Hold MEM_IN is -0.011 / -0.038 / 5 at `func_ff_1p95v_rc_min_m40c`.
  - Setup MEM_OUT is 0.430. MEM_IN setup is 14.970.
  - I2O and CG are None: there are no I2O paths and no CG cells in the design.
  - Top setup paths: `_2147_` → `_2132_` / `_2131_` / `_2144_` at -3.64 / -3.63 / -3.61.
  - Clock `core_clock` has a 20 ns period and 0.25 ns uncertainty.
- **riscv2 STA** (synth netlist, ideal clocks):
  - Setup R2R is -155.621 / 10047 NVP and CG is -155.206 / 553 of 1004 endpoints, both at m40c.
  - MEM_OUT is -1.126 / 5. Hold R2R is -0.053 / 4.
  - `clk_core` has a 25 ns period and `clk_jtag` a 100 ns period.
- **gcd PNR**, worst setup MEM_OUT by stage: place 4.484, cts 3.169, cts_opt **-1.202**,
  route -0.597, pro **-2.894**, signoff -2.894. R2R ends at +0.373. Hold R2R is -0.011 at place
  and is fixed from cts_opt on.
- **compare route1 → signoff1**: R2R, I2R and R2O setup improve; MEM_IN and MEM_OUT setup
  regress (ss_100c MEM_OUT 0.428 → -1.779).
- **compare opts → pathgroups (signoff1)**: R2R and R2O setup improve, by up to +10 ns on R2O.
  I2R setup and R2O hold regress at ss.

## Classification expectations (`required_findings`)

These are encoded as `(route_to, min severity, group, check[, stage])`, not as wording.
Severity order: info < low < warning/medium < high/error < critical.

Systemic rule: a setup failure is systemic (route to `rtl-timing`) when |WNS| ≥ 20 % of the
clock period, or when NVP is in the hundreds (≥ 100). Below both, it is local (route to
`timing-eco`).

- **gcd STA**:
  - R2R setup → `timing-eco`, warning or higher. -3.644 is 18.2 % of 20 ns, and the 32 NVP
    are 8.7 % of the 366 R2R endpoints. It fails only at the cold slow corner. This is
    borderline: the path is a 15-stage `maj3` ripple-carry chain, so if an ECO cannot close
    it, rtl-timing is the next step.
  - MEM_IN hold → `timing-eco`, warning or higher.
- **riscv2 STA**:
  - R2R setup → `rtl-timing`, high or higher: 622 % of the period, 10047 NVP. These are ideal
    clocks on a synth netlist, so no placement or CTS fix can recover it.
  - CG must be named in some finding at warning or higher.
  - No R2R setup finding may route to `timing-eco`.
- **gcd PNR**:
  - A MEM_OUT setup regression must name cts_opt, either as a finding or in
    `trend()['regressions']`.
  - Required regressions are (setup, MEM_OUT, cts_opt1) and (setup, MEM_OUT, pro1).
  - R2R at pro1 must *not* be flagged.

## Inconsistencies found in CBflow's own reports

1. **riscv2 m40c setup TNS.** `qor.tcl` and `sta_summary` give -581025.337. The sum of the
   group TNS is -581028.289. The gap of 2.952 is about the MEM_OUT TNS of -2.930, so OpenSTA
   `total_negative_slack` seems to leave out the SRAM-pin (MEM_OUT) endpoints, while NVP
   (10605 = 10047 + 553 + 5) includes them. The test accepts either value for the
   scenario-level TNS.
2. **riscv2 recovery paths.** `worst.rpt` has recovery paths (`Path Group: asynchronous`,
   `_135973_/Q` → `RESET_B` at -94.36 with fanout 5329). They belong to none of the 7 groups,
   yet the group table says `(ungrouped) 0`. Async violations are invisible in the group view.
3. **riscv2 endpoint counts.** There are 30416 setup R2R endpoints and 30326 hold R2R
   endpoints on the same netlist.
4. **gcd PNR signoff = pro.** The signoff1 timing equals the pro1 timing exactly. In
   `checklist_metrics.rpt`, signoff repeats `# scenario:` headers for a power block.
5. **Two definitions of skew.** `Clock skew ps` (280) is the `clock_skew.rpt` setup skew (0.53)
   minus the uncertainty (0.25).
6. **gcd STA has no inconsistencies.** `sta_summary`, `qor.tcl`, `timing_path_groups.rpt` and
   `drv.rpt` all agree.

## Interface assumptions

These are where the test adapts to the engine's API:
- `trend()` stages can be a list or a dict. Stage names are matched without the trailing
  index (`cts_opt1` ≈ `cts_opt`).
- `compare()` rows are found by walking the result for entries with
  `group`/`scenario`/`before`/`after`/`status`.
- The same-run stage compare tries the target forms `<run>/work/PNR/<node>` and
  `<run>:<node>`. If the engine accepts neither, that test skips with a message.
- `classify` is tried as `classify(target)`, then as `classify(analysis)`.
