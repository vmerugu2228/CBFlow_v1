---
name: config-manager
description: Find, explain and change CBflow configs for a project and the disciplines the user works in (PD / DFT / DV / RTL / project-global) — where a key is set across the config cascade and which setting wins, the effective value for a flow / tool, text search, and safe edits with an ownership gate (only the project's owners edit its project configs; framework / tech / exit configs need explicit approval), restricted-variable protection, backups, a syntax + cascade check with automatic revert, and a change log. Use when the user asks to find / show / explain / change / update / add a config variable, asks why a value is what it is, or wants config history.
---

# Config manager

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

**Delegate to the `config-manager` agent** (`.claude/agents/config-manager.md`). It works through the
`cbflow-config-manager` MCP server (`.claude/skills/config-manager/mcp/server.py`, registered in
`.mcp.json`), whose tools do the multi-step work and return compact results, so the conversation stays
small. Pass it the project, the disciplines the user works in, the key (and flow / tool / run when they
matter) and, for a change, the new value and the reason; relay its ≤ 30-line report.

**Approval.** The agent returns "needs approval" with a preview: the file, scope, old → new and the
checks that will run. Ask the user; when they approve, resume the same agent (SendMessage) with their
words. It then calls the tool with `confirm=true, reason=<their words>`. Nothing is written without that.

Rules the agent follows (details in the agent file):
- The narrowest scope that does the job: run override → user config → project overlay → framework / tech.
- The gates are never bypassed: project owners only; framework / tech / exit / registry and
  edit-restricted variables only on the user's explicit yes; a refused change becomes a change request
  for the owner, never an edit by other means (Edit / sed).
- Every applied change is backed up, source- and cascade-checked (auto-revert) and logged.
- No hardcoded defaults or fallbacks; one variable in one place (`locate` before adding a key).

Without the MCP server (not registered or not approved yet), follow [procedure.md](procedure.md)
(the full step-by-step procedure with the scripts) and [reference.md](reference.md).
