---
name: fullchip-explorer
description: Plan the full chip of a CBflow project on the open-source flow (sky130 opensky) — the hierarchy top (DL1, e.g. opensky_chip) with its child blocks as hard macros inside its FIXED die. Partition / place the blocks so each keeps its required utilization and the blocks that talk the most sit closest, assign every child's pins (and the top IO) from the communication so buses face their partner and do not cross, propose feedthroughs through an intermediate block versus routing around it in a channel, and budget the inter-block routes for timing (wire RC of the routing layers, repeaters, the SDC period, STA criticality) with fixes for paths that cannot fit. Use when the user asks to partition the chip, do a full-chip / top-level floorplan, place blocks / subsystems in the top, assign block pins, plan feedthroughs, or check top-level timing between blocks. Candidates are probed in ONE top FP run; each child's own floorplan is handed to the floorplan skill.
---

# Full-chip explorer (open-source CBflow)

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs / override
> files, read reports and decide; they never launch a tool themselves. If a needed analysis has no
> flow or node yet, stop and propose adding it (cmd-manager / flow-manager, user approval).

**Delegate to the `fullchip-explorer` agent** (`.claude/agents/fullchip-explorer.md`). It works through
the `cbflow-fullchip-explorer` MCP server (`.claude/skills/fullchip-explorer/mcp/server.py`, registered in
`.mcp.json`), whose tools do the multi-step work and return compact results. Pass it the project and
phase (and the top if not the hierarchy root), say which children (if any) the user allowed to resize,
and relay its ≤ 30-line report.

**Approval.** The agent returns "needs approval" with a preview (the candidate table, the top FP run's
uc / override files and commands, or the per-block override files, or feedthrough port changes). Ask the
user; when they approve, resume the same agent (SendMessage) with their words. It then calls the tool
with `confirm=true, reason=<their words>`. Nothing is launched or written without that.

Rules the agent follows (details in the agent file and reference.md):
- **Die fixed** (user 2026-12-07): the top's `fp(oss,fp,die_area)`; none → ask, never pick one. Child
  sizes: the LEF (hardened) or, without one, std area / `fp(oss,fp,core_utilization)` + macros + halos;
  missing utilization → ask. Resizing a child only when the user said so for that block.
- Children are hard macros of the top and follow the macro rules: edge bands, aligned, no logic
  channels, spacing only where routes need it, DL2 children R0 on the rail pitch; placement = a
  place_macro FILE. Candidates = branches of ONE top FP run (probe on, export / release bypassed).
- Feedthroughs change a child's ports: proposals only, approved one by one, made in the block's own
  design-local inputs — never in `ip_pool/` or released data. IPs are never edited.
- Full-chip floorplan flow (FCFP, open-source OpenROAD): its commit_blocks partitions the flattened top with
  TritonPart vs the declared hierarchy (`partition` tool decides; a new cut is a proposal), its timing_budget
  reads the `budget` tool's per-child budgets, candidates are branches of ONE FCFP run ranked by `fcfp_compare`.
- No `*/config/**` edits, `project(design_hierarchy)` untouched (partitioning = advice); every number
  comes from config / reports / libraries — a missing one is reported, never defaulted.

Without the MCP server, follow [procedure.md](procedure.md) (the scripts step by step) and
[reference.md](reference.md).
