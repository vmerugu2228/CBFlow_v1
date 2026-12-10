# Full-chip explorer — procedure

> **Run rule (user 2026-12-06).** Every tool run is a CBflow run in the project workarea, xterms on.
> The scripts below only read configs / releases / libraries / reports and write plan files into the
> work dir `<workarea>/<top>/fce/<n>/`. The only runs are the top FP probe run (step 7) and, after the
> hand-off, each child's floorplan (floorplan skill). Never `/tmp` or a scratch dir.

`$SK` = `.claude/skills/fullchip-explorer/scripts`, `<work>` = `workarea/<top>/fce/<n>/`. Read
[reference.md](reference.md) first (formulas, keys, rules).

## 1. Inputs
```bash
python3 $SK/fce_inputs.py --project <p> --phase <P> [--top <b>] [--resize b1,b2] \
        -o <work>/fce_inputs.json --fp-inputs <work>/inputs.json
```
The top = the `project(design_hierarchy)` block without a parent (opensky: `opensky_chip`; new projects
`<project>_top`). Collected via the floorplan skill's `fp_inputs.collect` (top + every child) plus timing
data. Tell the user: the top's **fixed die** (`fp(oss,fp,die_area)` of `uc_FP_openroad_<P>.tcl`), each
child's size and sizing source (LEF fixed / uc die / planned from utilization / resize allowed), its std
area, target utilization and achieved utilization, the period and setup views, the repeater, the wire
layer, the STA reports used. Every `missing` entry (variable + file) → **stop and ask**; nothing is
defaulted (no die is ever picked; no utilization assumed).

## 2. Connectivity
```bash
python3 $SK/fce_connect.py <work>/fce_inputs.json [--sta <dir>] [--timing-weight 4] -o <work>/connectivity.json
```
Buses child↔child and child↔IO (bits), glue (reset synchronizers, tie cells, assigns) traced
(`via_glue`), clock nets apart. With STA reports of the top: worst setup slack per node pair → bus
criticality → weight `bits × (1 + W × crit)`.

## 3. Candidates
```bash
python3 $SK/fce_plan.py <work>/fce_inputs.json <work>/connectivity.json -n 4 --write <work> -o <work>/plan.json
```
Bands of children along the core edges (rows: bottom then top; columns: left then right; interior bands
only when the edges are full — flagged), all block orders (≤ 6 blocks; connectivity-greedy chains
beyond), packed to one end or split to both. Gaps = the halo, widened to the channel the routes through
them need. A quick wirelength screen, then the best are routed on a coarse grid and timed. The present
placement (uc `fp(oss,macro,placement)`) is evaluated as `current` for comparison. No arrangement fits
the fixed die → report the numbers; resizing is the user's call.

## 4. Pins
```bash
python3 $SK/fce_pins.py <work>/fce_inputs.json <work>/connectivity.json <work>/plan.json --candidate A --write <work>
```
Per child: each bus on the side facing its partner, groups ordered by the partner's position along the
side (no crossing), spans of `bits × 2` pin-layer tracks; the top IO on the die edge nearest the
consuming block, off the corners. `repin` = ports whose LEF side differs (those children need their own
FP rerun with the new `fp(oss,pins,constraints)`).

## 5. Feedthroughs
```bash
python3 $SK/fce_feedthrough.py <work>/fce_inputs.json <work>/connectivity.json <work>/plan.json --candidate A
```
For each connection whose straight route crosses a third block: channel route vs feedthrough by added
length and timing. A feedthrough = a port pair on the crossed block (`<port>_ft_in/_ft_out`, bits, sides
+ offsets, length inside, repeaters). **Proposal only** — it changes that block's ports; with the user's
approval the change is made in the block's design-local RTL / netlist inputs
(`inputs/<proj>/<block>/<phase>/`), never in `ip_pool/` or released data.

## 6. Timing budget
```bash
python3 $SK/fce_timing.py <work>/fce_inputs.json <work>/connectivity.json <work>/plan.json --candidate A
python3 $SK/fce_timing.py <work>/fce_inputs.json --wire 4000          # one repeated wire, per setup view
```
Per bus: route length, repeated-wire delay, slack against the launch / capture of the children's timing
models (or SDC budgets), `l_max`, and the fix for a FAIL (move closer / re-pin so the bus pins face each
other / pipeline).

**Return for approval** here: the candidate table (placement, wwl, timing fails, overflow, rules), the
pins summary, feedthrough proposals, timing flags, and the probe-run preview (step 7).

## 7. Probe the shortlist — ONE top FP run
With the user's approval (MCP `probe_run`, or by hand):
```tcl
# <workarea>/<top>/uc_FP_<P>_<run>.tcl — copy of uc_FP_openroad_<P>.tcl minus the per-candidate keys, plus:
set flow(run_name)               "<p>_fce_cands"
lappend fp(stages)               probe1
set fp(dependencies,probe1)      {powerplan1}
set fp(oss,probe,enable)         true
```
```tcl
# setup/override_config.tcl (trunk = first candidate) and setup/override_config.fce_<c>.tcl per branch
set fp(oss,macro,placement)      <work>/macro_placement_<c>.tcl
set fp(oss,fp,macro_channel)     <candidate's>
set fp(oss,pins,constraints)     {<top IO value from fce_pins>}
```
```bash
cd <workarea>/<top> && bin/cbflow workspace create --config uc_FP_<P>_<run>.tcl && cd <P>_run_FP_<top>_<run>
bin/cbflow run create-branch --branch fce_<c> --from floorplan1        # per extra candidate
cp <work>/<run>.override_config*.tcl setup/
bin/cbflow run bypass --stages export_data1,release_data1,...         # exploration: no FP_EXIT
bin/cbflow run all
```
The probe sees the children's **present** LEF pins; the planned re-pin applies after each child's FP rerun.

## 8. Compare
MCP `compare(run, work)` (floorplan skill's `compare_fp.py` + `fp_check.py` on the run, next to the plan's
prediction). Pick: 0 global-route overflow + rules PASS, then fewest predicted timing failures, then
wirelength. Look at the probe placement (SmartGrid Floorplan tab) before accepting.

## 9. Apply + hand-off
MCP `apply(work, c)` (gated) writes `<work>/apply_<c>/`: `<top>.override_config.tcl` (placement file, top IO
pins, macro_channel) and `<child>.override_config.tcl` per child (its `fp(oss,pins,constraints)`; its
`fp(oss,fp,die_area)` only when it was sized with the user's permission) + `handoff.json`. Then, per child
that needs a re-pin or sizing: the **floorplan** agent (block, phase, the pins file, die fixed / sized).
Moving the keys into any `uc_FP_openroad_<P>.tcl`, releasing FP_EXIT and publishing are the user's call.
Partition changes (`project(design_hierarchy)`) are advice to the user only.

## 10. Full-chip floorplan run (FCFP, open-source) — partition, budgets, candidates
The FCFP flow (`fcfp(tool,name) "openroad"`, `PD/cmds/FCFP/opensource/openroad/v1.0.0/`) consumes this plan:
`fcfp(oss,macro,placement)` = `macro_placement_<c>.tcl`, `fcfp(oss,pins,constraints)` = `pins_top_<c>.tcl`,
`fcfp(oss,pins,child_plan)` = `{<inst> pins_<child>_<c>.tcl ...}`, `fcfp(oss,budget,file)` = `budgets_<c>.tcl`.
```bash
python3 $SK/fce_budget.py <work>/fce_inputs.json <work>/connectivity.json <work>/plan.json <work>/timing_<c>.json -o <work>/budgets_<c>.tcl
# after the run's commit_blocks (top flattened + TritonPart vs the declared hierarchy):
python3 $SK/fce_partition.py <FCFP run> -o <work>/partition.json --md <work>/partition.md
# after the probes (trunk = candidate in the uc, one branch per other candidate, --from shaping1):
python3 $SK/fce_fcfp.py <FCFP run> --plan <work>/plan.json
```
Partition: keep the declared hierarchy unless TritonPart cuts >= `--cut-gain` (0.2) fewer nets AND every part
fits its child at the target utilization — even then it is a proposal (re-hardening, design_hierarchy: the user's).
Candidate run: `uc_FCFP_openroad_<P>.tcl` with `lappend fcfp(stages) probe1`, `fcfp(dependencies,probe1) {place_pins1}`,
`fcfp(oss,probe,enable) true`; `cbflow run create-branch --branch fce_<c> --from shaping1` per extra candidate,
`setup/override_config.fce_<c>.tcl` with its four keys, export / release of the branches bypassed.
