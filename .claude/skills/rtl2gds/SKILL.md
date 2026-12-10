---
name: rtl2gds
description: Take a CBflow project's blocks from RTL to signed-off, released GDS on the open-source flow — given the release tag to reach (PRO_EXIT, BTO, MTO …), plan the hierarchy bottom-up, generate each run's user config, launch SYNTH -> FP -> PNR -> signoff (STA / PV / LEC) for every block with parallelism, release each exit, run the exit checklist, lock each child's exit and roll its release into a new project library tag for its parent, and stream live progress. Calls the library-manager, checklist, mmmc-manager, floorplan, timing-eco and drc-fix skills when a step needs them. Use when the user asks to run the backend, RTL-to-GDS, implement / sign off / release blocks or the chip, or reach an exit milestone across the hierarchy.
---

# RTL to GDS (backend orchestration)

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

**Ask first (one batch, AskUserQuestion):** the **release tag** to reach (an exit of the phase from
`project(phase_exits)`, e.g. PRO_EXIT, BTO, MTO) — the only thing you must ask. Confirm the defaults
(phase, blocks / top, signoff STA PV LEC, bottom library tag, base tag, lock child exits yes, publish no)
and pass on only what the user changes.

**Delegate to the `rtl2gds` agent** (`.claude/agents/rtl2gds.md`). It works through the
`cbflow-rtl2gds` MCP server (`.claude/skills/rtl2gds/mcp/server.py`, registered in `.mcp.json`),
whose tools plan, preflight, launch, follow (`board` with a wait — no Monitor needed), triage and
report, so the conversation stays small. Pass it the project, the tag and the user's choices, and relay
its ≤ 30-line report.

**Approval.** The agent returns "needs approval" with the plan, the preflight verdicts and the launch
preview. Ask the user; when they approve, resume the same agent (SendMessage) with their words. It then
calls `launch` with `confirm=true, reason=<their words>`. Nothing is launched without that; a plan with
PROBLEMs is never launched.

**Failures.** The agent returns the triage evidence and the skill to call (floorplan, timing-eco,
drc-fix, checklist, library-manager, mmmc-manager). Run that skill; then resume the agent to
`launch(resume=true)` with the user's yes. Gate waivers, unlocks, publishing and `project-tag freeze`
are the user's commands — the agent offers them.

Without the MCP server (not registered or not approved yet), follow [procedure.md](procedure.md)
(the full step-by-step procedure with the scripts) and [reference.md](reference.md).
