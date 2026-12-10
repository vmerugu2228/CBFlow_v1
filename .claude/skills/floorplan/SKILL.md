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

**Delegate to the `floorplan` agent** (`.claude/agents/floorplan.md`). It works through the
`cbflow-floorplan` MCP server (`.claude/skills/floorplan/mcp/server.py`, registered in `.mcp.json`),
whose tools do the multi-step work and return compact results, so the conversation stays small.
Pass it the run directory (and the milestone / exit when known), and relay its ≤ 30-line report.
For this skill pass the block and phase, and say whether the user allowed resizing the die.

**Approval.** The agent returns "needs approval" with a preview: a change list, a snippet, or
user configs and commands. Ask the user; when they approve, resume the same agent (SendMessage) with
their words. It then calls the tool with `confirm=true, reason=<their words>`. Nothing is launched,
written or recorded without that.

Rules the agent follows (details in the agent file):
- **Area rule (user 2026-12-07):** the die is fixed by default; candidates and refine rounds change only
  what is inside it. Resizing only when the user says so; no die → ask, never pick one.
- All candidates are branches of ONE FP run (override file per candidate, the same keys in each),
  probe stage on, export / release bypassed; `fp(oss,macro,placement)` is a place_macro file path.
- Macro rules (reference.md): no logic channels, macros at the edges in aligned columns, pins face the
  core, spacing only where pins are. Pick = 0 overflow + all rules PASS; look at it before accepting.
- The chosen keys into `uc_FP_openroad_<P>.tcl`, FP_EXIT release and publishing are the user's call.

Without the MCP server (not registered or not approved yet), follow [procedure.md](procedure.md)
(the full step-by-step procedure with the scripts) and [reference.md](reference.md).
