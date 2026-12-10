---
name: library-manager
description: Build, update and check CBflow library tags (the versioned library sets the flows read via project(lib_config_tag)) on the open-source flow (sky130 opensky) — create a new tag, add the standard cells / memory macros / hard blocks from their latest releases, check every category's required views (lib per MMMC corner, lef, gds, cdl, verilog, netlist, def, sdc, spef), check a design's instantiated cells against a tag, check hard blocks' ports against their parents, and switch runs to the tag. Use when the user asks to create or refresh a library tag, add blocks / memories / IPs to a tag, find the latest block releases, check a tag or a netlist / RTL against a tag, or asks why a tag fails a check.
---

# Library tags (CBflow library-manager)

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

**Delegate to the `library-manager` agent** (`.claude/agents/library-manager.md`). It works through the
`cbflow-library-manager` MCP server (`.claude/skills/library-manager/mcp/server.py`, registered in `.mcp.json`),
whose tools do the multi-step work and return compact results, so the conversation stays small.
Pass it the project (and the tag / blocks / design when known), and relay its ≤ 30-line report.

**Approval.** The agent returns "needs approval" with a preview: a change list, a snippet, or
user configs and commands. Ask the user; when they approve, resume the same agent (SendMessage) with
their words. It then calls the tool with `confirm=true, reason=<their words>`. Nothing is launched,
written or recorded without that.

Rules the agent follows (details in the agent file):
- Never modify a tag that runs use (project default, workarea user configs, runs): build a new tag and let the user switch; changing a used tag needs the user's explicit yes.
- Cells go into a base tag (`generate`, compared with the reference tag), blocks into a project tag (`project-tag create --base [--from]`); a FROZEN tag is never changed.
- Blocks come from their latest release (newest phase, latest exit, ECO above its exit); no PV release → `--pv-pending`.
- A check MISSING is a real gap or a stale tag (say which); `*` / `†` are expected; a port-compatibility ERROR means a parent must be rebuilt or the tag must carry the matching release (the user's call).
- Switching runs (`project(lib_config_tag)`), freezing and release locks are offered to the user, never done unasked.

Without the MCP server (not registered or not approved yet), follow [procedure.md](procedure.md)
(the full step-by-step procedure with the scripts) and [reference.md](reference.md).
