---
name: timing-eco
description: Close setup / hold / max-transition violations of a routed CBflow block with a timing ECO on the open-source flow (OpenROAD / OpenSTA, sky130 opensky). Use when the user asks to fix timing, do a timing ECO, close STA violations, or fix setup / hold after an STA run. Starts from an STA run directory, proposes a minimal change list (resize, buffer, hold delay cells), runs it through the CBflow ECO flow and signoff STA, and accepts or rejects it against a no-regression gate.
---

# Timing ECO (open-source CBflow)

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

**Delegate to the `timing-eco` agent** (`.claude/agents/timing-eco.md`). It works through the
`cbflow-timing-eco` MCP server (`.claude/skills/timing-eco/mcp/server.py`, registered in `.mcp.json`),
whose tools do the multi-step work and return compact results, so the conversation stays small.
Pass it the run directory (and the milestone / exit when known), and relay its ≤ 30-line report.

**Approval.** The agent returns "needs approval" with a preview: a change list, a snippet, or
user configs and commands. Ask the user; when they approve, resume the same agent (SendMessage) with
their words. It then calls the tool with `confirm=true, reason=<their words>`. Nothing is launched,
written or recorded without that.

Rules the agent follows (details in the agent file):
- Per path group: R2R / hold → ECO; CG → enable logic or CTS / ICG placement; MEM_IN / MEM_OUT → macro
  arcs, floorplan or rtl-timing; IO → SDC budgets. A systemic failure is not an ECO.
- Gate: no scenario and **no path group** worse, NVP / DRV not up, no new violating endpoint, DRC 0,
  floating inputs unchanged, LEC EQUIVALENT. A REJECT never seeds the next ECO; at most ECO1..ECO3.
- Promotion / publishing of the ECO release is the user's command — offer it.

Without the MCP server (not registered or not approved yet), follow [procedure.md](procedure.md)
(the full step-by-step procedure with the scripts) and [reference.md](reference.md).
