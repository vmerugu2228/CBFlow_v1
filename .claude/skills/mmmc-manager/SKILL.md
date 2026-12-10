---
name: mmmc-manager
description: Prepare and right-size the MMMC scenarios of a CBflow block on the open-source flow (sky130 opensky) — inventory what the project declares (mmmc_config PVT / RC corners / modes / views / scenario sets, mmmc_node_scenarios per-node setup / hold, the library tag's lib sets and child-block timing models, per-run overrides), analyze timing QoR across scenarios from STA / PNR runs and releases (setup / hold WNS · TNS · NVP, DRV, leakage / power per scenario; dominant, redundant and missing scenarios), propose STA validation runs for candidate critical corners, and recommend the scenario sets for PNR optimization, signoff STA and power. Use when the user asks which corners / scenarios / views to use, to prepare or review MMMC, to find the critical or worst corners, to analyze timing across corners, to add or drop scenarios, or why a scenario is missing or fails.
---

# MMMC scenarios (CBflow mmmc-manager)

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

**Delegate to the `mmmc-manager` agent** (`.claude/agents/mmmc-manager.md`). It works through the
`cbflow-mmmc-manager` MCP server (`.claude/skills/mmmc-manager/mcp/server.py`, registered in `.mcp.json`),
whose tools do the multi-step work and return compact results, so the conversation stays small.
Pass it the STA / PNR run directory or release (or project + block + library tag when there is no run
yet), and relay its ≤ 30-line report.

**Approval.** The agent returns "needs approval" with a preview: a change list, a snippet, or
user configs and commands. Ask the user; when they approve, resume the same agent (SendMessage) with
their words. It then calls the tool with `confirm=true, reason=<their words>`. Nothing is launched,
written or recorded without that.

Rules the agent follows (details in the agent file):
- Inventory ERRORs (lib set missing from the tag, child block without a model) block a view before any run.
- Per path group, the worst scenario stays in the set; redundant views leave PNR sets, never signoff.
- Validation is a new STA run on the same release with its release node bypassed — never the signoff run.
- Never edit `mmmc_config.tcl` / `mmmc_node_scenarios.tcl` or run `mmmc-manager set-node | add-* |
  remove-* | generate*`: the PROPOSAL snippets and commands are the user's.

Without the MCP server (not registered or not approved yet), follow [procedure.md](procedure.md)
(the full step-by-step procedure with the scripts) and [reference.md](reference.md).
