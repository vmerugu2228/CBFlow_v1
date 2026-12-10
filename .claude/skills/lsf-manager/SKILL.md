---
name: lsf-manager
description: Track and watch CBflow compute — stuck runs (orphaned / stalled / idle / overrunning RUNNING jobs) and interactive sessions left open (GUIs, tool shells, xterms, LSF -Is), every job's requested vs used memory, CPU and wall time (LSF via bjobs / bacct, local and container runs via the tool's measured peak), compute-efficiency stats per project and company-wide (memory efficiency in GB-hours, CPU efficiency, waste, compute lost to failed jobs, by project / block / flow / stage / user), right-sizing recommendations per block × flow × stage from measured peaks (reduce over-requests, raise near-OOM requests), and applying the per-block LSF sizing to the project config. Use when the user asks about LSF / compute / memory usage, stuck or hung runs, forgotten GUI / interactive sessions, queues or tiers, why a job was killed for memory, how efficient a project's or the company's compute is, or to right-size the memory of blocks or stages.
---

# LSF manager (compute tracking and right-sizing)

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

**Delegate to the `lsf-manager` agent** (`.claude/agents/lsf-manager.md`). It works through the
`cbflow-lsf-manager` MCP server (`.claude/skills/lsf-manager/mcp/server.py`, registered in `.mcp.json`),
whose tools do the multi-step work and return compact results, so the conversation stays small.
Pass it the scope (a project, your own runs, or company-wide for cad_admin) and the question, and relay its ≤ 30-line report.

**Approval.** The agent returns "needs approval" with a preview: a change list, a snippet, or
user configs and commands. Ask the user; when they approve, resume the same agent (SendMessage) with
their words. It then calls the tool with `confirm=true, reason=<their words>`. Nothing is launched,
written or recorded without that.

Rules the agent follows (details in the agent file):
- Measured data only: never invent a peak or extrapolate from another block without saying so; runs older than the measurement have no data.
- Stuck jobs (ORPHAN / STALLED) first, then sessions left open; nothing is stopped or killed unasked, and only the user's own sessions — others' go to their owner or lead.
- INCREASE (OOM risk) before reduce; never a reduce on a stage whose last run failed; applying sizing is a project-config change by its owners (config-manager gate).
- Company-level output is aggregate (project / flow); tier tables in `lsf_config.tcl` are framework config — suggest, never edit.

Without the MCP server (not registered or not approved yet), follow [procedure.md](procedure.md)
(the full step-by-step procedure with the scripts) and [reference.md](reference.md).
