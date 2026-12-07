---
name: floorplan
description: Floorplan a CBflow block on the open-source flow (sky130 opensky) — inside a fixed die by default (die sizing / resizing only when the user asks), area estimation, rule-driven macro placement (corner / edge, halo, channels, pins facing the logic, rail pitch for DL2 children), port placement, partitioning advice, routing-track and early congestion estimation. Use when the user asks to floorplan a block, size or resize a die, place macros or ports, decide partitioning, or estimate congestion / tracks before committing to an area. Proposes candidates from the SYNTH release + library tag, probes the shortlist with a quick global placement + global route, checks every floorplan rule, and recommends the cleanest floorplan in the fixed die (or the smallest clean die when resizing is allowed).
---

# Floorplan (open-source CBflow)

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

You turn a synthesized block into a checked, probed floorplan proposal — or a
clear statement of what blocks it (missing child LEF, pins that cannot fit).
**Everything that creates or runs work is a `bin/cbflow` command**; the
scripts in `scripts/` only read. Per-run settings go in the run's `uc_FP_*.tcl`;
never edit framework configs or `project(design_hierarchy)`.
Read [reference.md](reference.md) (rules, numbers, keys, probe metrics) first.

> **Area rule (user, 2026-12-07).** The die is **fixed by default**. Candidates and probe rounds
> never grow or shrink the die to chase overflow or headroom; they differ only in what goes
> inside it: macro placement / orientation, pin constraints, `macro_channel` / channel widths,
> `blockage_sides` / `open_channels`, probe density. Resizing (die area, band height, aspect) is
> allowed **only when the user says so** for this block. The fixed die is the block's
> `fp(oss,fp,die_area)` (uc / spec floorplan section) or what the user gives; if neither exists,
> ask the user for it (or for permission to size) — never pick one.

`$SK` = `.claude/skills/floorplan`, `$CB` = repo root, `<work>` = `workarea/<block>/fp/<n>/`.

## 1. Ingest
```bash
python3 $SK/scripts/fp_inputs.py <block> --phase <P> -o <work>/inputs.json
```
Reads the block's `uc_FP_openroad_<P>.tcl` → SYNTH release (std-cell area,
cells, port bits), the library tag (child-block LEFs: size + which edge their
pins are on; memory LEFs), the hierarchy, the tech (site / row / grid, layer
directions + pitches, straps, rail pitch) and the FP defaults. Tell the user
the std-cell area, every hard macro (size, pin side, DL2 or not), the IO count, and the
**fixed die** (with its utilization) — or ask for it when none is set (area rule above).
A child without a LEF in the tag → stop: the child must be released and added
to the tag (`cbflow flow library-manager add …`) first.

## 2. Partitioning (when asked, or when a child is tiny / dominant)
```bash
python3 $SK/scripts/fp_partition.py <work>/inputs.json --rtl inputs/opensky/<b>/[<P>/]<b>.f
```
Advice only (flatten candidates, keep-hard, RTL modules reused or register
heavy). The hierarchy is the user's decision.

## 3. Estimate a shortlist
**Fixed die (default):** every candidate has that die. Build the shortlist from placements inside
it (macro columns / orientation, which edges carry which macros, pin sides, channel widths,
blockage / open-channel choices); `fp_estimate.py` sizing is not used — use its track model only
to rank the arrangements. If the macros + logic cannot fit the fixed die at a sane utilization,
stop and tell the user (numbers) instead of resizing.

**Resize allowed (user said so):**
```bash
python3 $SK/scripts/fp_estimate.py <work>/inputs.json -o <work>/estimate.json
```
Candidates = utilization × aspect × macro arrangement (`bottom_row` |
`left_column`), on the grids, macro pins facing the logic, the logic band
grown until the analytic H / V track use is within `--target` (50 %).
The analytic model is first order: its % is not the router's average usage,
but its band sizing tracks the clean edge (reference.md calibration) — it
sizes and ranks; the probe decides. Shortlist 2–3: the
recommended candidate, one smaller (`--target` higher or `--min-band-rows`
lower) and, when a hand-made floorplan exists, that one for comparison.
Ports per candidate:
```bash
python3 $SK/scripts/fp_pins.py <work>/inputs.json --die "<die>" --arrangement <arr> [--parent-def <parent FP DEF>]
```
Show the table (die, utilization, band, H/V %, macro placement, blockage
sides, pin sides) and **wait for the user's approval** before running.

## 4. Probe — ONE FP run, one branch per candidate (cbflow only)
All candidates run in parallel in a **single** FP run (user, 2026-12-07); never one run per candidate.
Floorplan parameters are never in the uc — each candidate's are an override file.
1. The run's uc = the block's `uc_FP_openroad_<P>.tcl` with a new `flow(run_name)` (e.g. `<p>_fp_cands`),
   the shared keys (halo, macro_channel, `blockage_sides`, `extra_supply_edge`; the fixed
   `fp(oss,fp,die_area)` unless resizing is allowed) and the probe stage
   (not a default FP stage: `lappend fp(stages) probe1`, `fp(dependencies,probe1) {powerplan1}`,
   `fp(oss,probe,enable) true`) — no die / placement / pins (template in reference.md).
2. Create it, then per extra candidate a branch from floorplan1 (each clone depends on the clones of its
   stage's own dependencies: probe2 <- powerplan2), and bypass the export / release nodes:
```bash
cd <project(workarea_path)>/<block> && $CB/bin/cbflow workspace create --config uc_FP_<P>_cands.tcl
cd <P>_run_FP_<block>_<run>
$CB/bin/cbflow run create-branch --branch fp_b --from floorplan1    # floorplan2 powerplan2 export_data2 release_data2 probe2
$CB/bin/cbflow run bypass --stages export_data1,release_data1,export_data2,release_data2   # exploration: no FP_EXIT
```
3. Candidate values (`fp(oss,macro,placement)` = a placement file `<work>/macro_placement_<cand>.tcl` of
   `place_macro` lines — never coordinates in the variable; `fp(oss,pins,constraints)`, `macro_channel`, any
   per-candidate `blockage_sides` / `open_channels`; `fp(oss,fp,die_area)` only when resizing is
   allowed): the trunk's in `setup/override_config.tcl`, each branch's in
   `setup/override_config.<branch>.tcl` (cascade: run → `.<stage>` → `.<branch>` → `.<node>`, last wins).
   Every candidate file sets the **same keys**, so no branch inherits the trunk's values.
4. `$CB/bin/cbflow run all` — the branches run in parallel (`flow(max_parallel_jobs)`). A fix to one
   candidate = edit its override file, `cbflow run retrace --from floorplan<N>` (clears that branch only —
   the dependency-graph downstream — and keeps the bypasses), `run all`.
`probe<N>` (off the release chain) writes `work/FP/probe<N>/reports/probe.rpt`:
per-layer usage / overflow, total overflow, wirelength — minutes, nothing saved.

## 5. Check and compare
```bash
python3 $SK/scripts/compare_fp.py <run> --inputs <work>/inputs.json [--die <x1>,<y1>]   # --resize only if the user allowed it
```
Finds every candidate of the run (each probe node → its powerplan / floorplan nodes, the branch name
from `setup/runtime_flow_config.tcl`) and runs `fp_check.py --floorplan-node / --powerplan-node` on each
(keys = user_config + that node's override files) (macros in core, site / row grid, DL2 on the rail
pitch, no overlaps, channels, pins facing the logic, blockages on the
declared sides, IO pins on their constraint side, the flow's own floorplan
rules, and the area checks: no free rows in channels / junctions / macro-to-edge
strips, none behind a macro, no islands). Fixed die (default): candidates with another die are
flagged `DIE≠` and never recommended; the pick is **0 global-route overflow and all rules PASS**
with the least usage (else the least overflow). With `--resize`: the smallest die with 0
overflow and all rules PASS.

Then **look at it**: the probe's placement (where cells landed) and the
floorplan with blockages (SmartGrid Floorplan tab, `blockages` switch, once
published). A rule PASS is necessary, not sufficient — H6 passed the old checks
and still had logic pockets at the edge (reference.md "Look at it").

## 6. Refine (resize only if allowed)
Up to 3 rounds, in the same run: edit the override files, retrace the branches, or add a branch
for a new candidate.
- **Fixed die (default):** overflow > 0 → change what is inside the die: move / reorient macros,
  widen the congested channel (narrow another), open a stacked channel (when approved), spread
  or move pins, lower probe density. Low average usage with overflow = a local hotspot (usually
  the macro-pin edge): give that edge more room by moving macros, not by growing the die. If 3
  rounds cannot reach 0, report the best candidate and its hotspots and ask the user whether to
  accept it or allow a resize — never resize on your own.
- **Resize allowed:** overflow 0 with lots of headroom → probe a smaller die; overflow > 0 →
  grow the band where the hotspot is, not the die everywhere.

## 7. Report
The chosen uc settings, the comparison table, the rule check, and what the
next step is (PNR from this floorplan). Releasing FP_EXIT
(`cbflow run release`, publish) is the user's call; the probe runs are
exploration only.
