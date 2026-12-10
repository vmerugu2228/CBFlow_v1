---
name: flow-manager
description: Maintain CBflow framework (flow) releases — see which flow release each project runs and whether it is current, detect released components edited since release (drift) and what a new release would capture (stale), cut releases, patch one component (e.g. a tool's command files) in a new version and retag a project to a release that carries it, watch for newer releases and framework commits, and surface flow issues (failing jobs grouped by flow / stage / error, command-file gaps). Use when the user asks about flow / framework releases or versions, tagging a project to a flow release, updating part of the flow for a project, release drift, new releases, or recurring flow failures.
---

# Flow releases (CBflow framework)

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

**Delegate to the `flow-manager` agent** (`.claude/agents/flow-manager.md`). It works through the
`cbflow-flow-manager` MCP server (`.claude/skills/flow-manager/mcp/server.py`, registered in
`.mcp.json`), whose tools do the multi-step work and return compact results, so the conversation stays
small. Pass it the question (which release a project runs, drift, what a new release captures, flow
failures, a patch / cut / retag) and the project when known; relay its ≤ 30-line report.

**Approval.** The agent returns "needs approval" with a preview: the version copy, the release cut
(components copied / frozen) or the project pin (config-manager's old → new). Ask the user; when they
approve, resume the same agent (SendMessage) with their words. It then calls the tool with
`confirm=true, reason=<their words>`. Nothing is copied, cut or pinned without that.

Rules the agent follows (details in the agent file):
- Released = frozen when `flow(release,freeze)` is true (currently **false**: released versions are
  edited in place and show as drift until the next release). Frozen code is changed only in a new
  version; never chmod a frozen file.
- Never "fix" drift by editing a released version in place while freezing is on; branch a version,
  cut a release, pin the projects.
- A project pin goes through config-manager (owner gate, backup, log); releases, patches and pins each
  need the user's explicit yes. No git commits unless the user asks.

Without the MCP server (not registered or not approved yet), follow [procedure.md](procedure.md)
(the full step-by-step procedure with the scripts) and [reference.md](reference.md).
