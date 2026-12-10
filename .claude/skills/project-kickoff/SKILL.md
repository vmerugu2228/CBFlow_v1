---
name: project-kickoff
description: Kick off a new CBflow project — gather the design and project details (name, technology, phases and exit plans, design hierarchy and top, release / workarea / race paths, library base tag, MMMC corners, tools and enabled flows, DFT / DV targets, owners and dates, per-block RTL / SDC / UPF), ask the user for anything missing, generate the full config set (global project config, PD / DFT / DV overlays, MMMC config, per-node scenarios, view definition, registry entry, workarea user configs per block and flow, project library tag) from a reference project, and validate that runs can launch (configs source, mmmc-manager validate, library-manager check, test-mode SYNTH smoke run). Use when the user asks to create / set up / kick off a new project, a new chip, or a new CBflow project structure.
---

# Project kickoff

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

**Delegate to the `project-kickoff` agent** (`.claude/agents/project-kickoff.md`). It works through the
`cbflow-project-kickoff` MCP server (`.claude/skills/project-kickoff/mcp/server.py`, registered in
`.mcp.json`), whose tools do the multi-step work and return compact results, so the conversation stays
small. Pass it the new project's name, the reference project (open-source sky130 default: `opensky`)
and every fact the user already gave; relay its questions (ASK items, assumed values to confirm) and its
≤ 30-line report.

**Approval.** The agent comes back twice: with the questions (facts only the user knows, and the values
assumed from the reference for confirmation), and with "needs approval" for `apply` (files into the repo
/ workarea, registry entry, view definition, project tag) or the test-mode smoke run. Ask the user;
when they answer or approve, resume the same agent (SendMessage) with their words. It then calls the
tool with `confirm=true, reason=<their words>`. Nothing is written to the repo or launched without that.

Rules the agent follows (details in the agent file):
- Never invent an ASK item; assumed values are shown for confirmation. The chip top is `<name>_top`.
- The spec and the staging tree live in the server's work dir; the repo changes only at `apply`, which
  never overwrites (undo = the paths in `APPLIED.json`). Never overwrite an existing project.
- Workarea / release / race paths absolute; release, race and library tags outside the CBflow tree.
- No hardcoded fallbacks: every value comes from the user or the confirmed reference.

Without the MCP server (not registered or not approved yet), follow [procedure.md](procedure.md)
(the full step-by-step procedure with the scripts) and [reference.md](reference.md).
