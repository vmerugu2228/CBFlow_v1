---
name: checklist
description: Run, triage and strengthen CBflow exit-milestone checklists (PD FP_EXIT…BTO/MTO, STA_SIGNOFF, DFT CORE_DFT_EXIT…ATPG_POSTPD_EXIT, DV TB_SETUP_EXIT…DV_SIGNOFF_EXIT, RTL SPEC_EXIT/LINT/CDC/UPF_SIGNOFF) for a run directory — evaluate the checklist with `cbflow flow checklist status`, rank the failures (blocking before optional, tape-out strictest, no-data apart) with report evidence, value vs threshold, cause and remediation, propose concrete fixes (run-local override snippets, reruns, ECOs; waivers only within policy), find checks the milestone is missing for what the run produces, and keep a per-tech / per-block learned store of recurring failures and fixes. Use when the user asks to run / generate / validate an exit checklist, asks why a milestone is BLOCKED, what to fix before an exit or tape-out, whether a waiver is possible, or which checks are missing.
---

# Exit checklist (CBflow checklist)

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

**Delegate to the `checklist` agent** (`.claude/agents/checklist.md`). It works through the
`cbflow-checklist` MCP server (`.claude/skills/checklist/mcp/server.py`, registered in `.mcp.json`),
whose tools do the multi-step work and return compact results, so the conversation stays small.
Pass it the run directory (and the milestone / exit when known), and relay its ≤ 30-line report.

**Approval.** The agent returns "needs approval" with a preview: a change list, a snippet, or
user configs and commands. Ask the user; when they approve, resume the same agent (SendMessage) with
their words. It then calls the tool with `confirm=true, reason=<their words>`. Nothing is launched,
written or recorded without that.

Rules the agent follows (details in the agent file):
- Blockers ranked in tiers 1–6 (tape-out strictest); design problems vs checklist problems.
- Fixes are proposals; a run-local override is written only after the user approves the exact snippet.
- Waivers (never at BTO/MTO, ≤ 90 days), add-check and sign-off are the user's / owner's commands.
- Never edit framework configs (`*/config/**`, `global/config/exit/`) or framework code.

Without the MCP server (not registered or not approved yet), follow [procedure.md](procedure.md)
(the full step-by-step procedure with the scripts) and [reference.md](reference.md).
