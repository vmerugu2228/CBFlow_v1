---
name: cmd-manager
description: Audit, create, update and retire CBflow command files and subnode handlers (<DISC>/cmds/<FLOW>/<vendor>/<tool>/<version>/) — find node types of every flow / tool without a handler or command file, orphan handlers, and bootstrap / naming problems; scaffold a new stage's handler + command file from a sibling; edit command files safely (flow_proc hooks, lint after); retire unused ones reversibly; suggest what is missing. Use when the user asks to add / create / change / delete a command file or handler, add a stage or tool to a flow, check which command files are missing, or fix a command file.
---

# Command files (CBflow cmds)

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

**Delegate to the `cmd-manager` agent** (`.claude/agents/cmd-manager.md`). It works through the
`cbflow-cmd-manager` MCP server (`.claude/skills/cmd-manager/mcp/server.py`, registered in `.mcp.json`),
whose tools do the multi-step work and return compact results, so the conversation stays small.
Pass it the discipline / flow / tool and what the user wants (audit, new stage, change, new tool, retire), and relay its ≤ 30-line report.

**Approval.** The agent returns "needs approval" with a preview: a change list, a snippet, or
user configs and commands. Ask the user; when they approve, resume the same agent (SendMessage) with
their words. It then calls the tool with `confirm=true, reason=<their words>`. Nothing is launched,
written or recorded without that.

Rules the agent follows (details in the agent file):
- Command files and handlers are framework code used by every project: no scaffold, edit or retire without the user's explicit yes.
- A new stage starts in the node config (config-manager, user's yes); a stage is retired only after it left the node config (moves are reversible).
- Edits pass flow-manager's versioning gate first (frozen / released → a new version, then a release and project pins); per-project changes go in `flow_proc_prepend` / `append` hooks, not the shared file.
- Never bypass the 14-line bootstrap; no hardcoded tool paths or values (`cbflow_require` / `oss_get`); lint after every change, then `cbflow test --static` and the flow's e2e.

Without the MCP server (not registered or not approved yet), follow [procedure.md](procedure.md)
(the full step-by-step procedure with the scripts) and [reference.md](reference.md).
