---
name: drc-fix
description: Clear DRC violations of a routed CBflow block on the open-source flow (sky130 opensky) — signoff DRC from the PV run (KLayout / Magic on the released GDS) first, plus the OpenROAD detailed-route markers. Use when the user asks to fix DRC, clean up DRC, repair PV DRC errors, or get a cleaner DRC run. Reads the DRC report, classifies each violation by rule and hotspot, maps it to the nets / cells under it, proposes a local repair (re-route the nets involved, padding / small moves, routing-layer adjustment, antenna repair, stream-out min-area patches), runs it through the CBflow ECO flow and re-checks with PV.
---

# DRC fix (open-source CBflow)

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

**Delegate to the `drc-fix` agent** (`.claude/agents/drc-fix.md`). It works through the
`cbflow-drc-fix` MCP server (`.claude/skills/drc-fix/mcp/server.py`, registered in `.mcp.json`),
whose tools do the multi-step work and return compact results, so the conversation stays small.
Pass it the run directory (and the milestone / exit when known), and relay its ≤ 30-line report.

**Approval.** The agent returns "needs approval" with a preview: a change list, a snippet, or
user configs and commands. Ask the user; when they approve, resume the same agent (SendMessage) with
their words. It then calls the tool with `confirm=true, reason=<their words>`. Nothing is launched,
written or recorded without that.

Rules the agent follows (details in the agent file):
- Local fixes only: stream-out min-area patches, rerouting the hotspot nets, antenna repair, small
  moves / padding — never a new floorplan or placement.
- Not ECO-fixable (FEOL / cell geometry, power grid, systemic congestion) and child-block violations
  are reported with where they must be fixed (PNR / FP / the child's release), not chased here.
- Gate: own total down, no rule up, no new rule, LVS match, router DRC 0, timing not regressed when
  rerouted; new hotspots go to the user. A REJECT never seeds the next iteration; at most 3.
- Promotion / publishing of the repair release is the user's command — offer it.

Without the MCP server (not registered or not approved yet), follow [procedure.md](procedure.md)
(the full step-by-step procedure with the scripts) and [reference.md](reference.md).
