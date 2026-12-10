---
name: rtl-timing
description: Find which RTL chains make a CBflow block's critical paths, module by module, and fix them in the RTL — on the open-source flow (sky130 opensky). Synthesizes the block with its hierarchy kept (flow libraries, dont-use cells, the placement setup corner), buffers and times it with the block's SDC, groups the violating endpoints into families (start module -> end module), prints each family's worst path as delay per module with RTL flop names, flags analysis artefacts (unbuffered fanout) and known structures (ripple-carry adders, SRAM outputs on the falling edge), and compares fix rounds. Use when placement / STA shows large setup violations that look structural (tens of ns, or far beyond what PNR repair can fix), when the user asks which RTL to fix for timing, to prepare a timing-fixed RTL version for the next phase, or whether synthesis settings can close the gap.
---

# RTL timing triage (open-source CBflow)

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

**Delegate to the `rtl-timing` agent** (`.claude/agents/rtl-timing.md`). It works through the
`cbflow-rtl-timing` MCP server (`.claude/skills/rtl-timing/mcp/server.py`, registered in `.mcp.json`),
whose tools do the multi-step work and return compact results, so the conversation stays small.
Pass it the run directory (and the milestone / exit when known), and relay its ≤ 30-line report.
For this skill also pass the block, the phase and the target (budget / next phase).

**Approval.** The agent returns "needs approval" with a preview: a change list, a snippet, or
user configs and commands. Ask the user; when they approve, resume the same agent (SendMessage) with
their words. It then calls the tool with `confirm=true, reason=<their words>`. Nothing is launched,
written or recorded without that. Here that covers the analysis rounds (SYNTH + STA runs), the new
RTL phase dir and the RTL fix set (with its cycle cost) before the agent edits the RTL.

Rules the agent follows (details in the agent file):
- Structural only: per path group, a few hundred ps is timing-eco, IO groups are SDC budgets first;
  synthesis settings do not close a structural gap.
- Every analysis is CBflow runs (SYNTH hierarchy kept + STA ideal buffering); unbuffered-fanout
  families are artefacts; every unflagged family and ripple-carry path is checked, both slow corners.
- RTL changes only in a new phase dir (never the baseline in use), never inside an IP without a
  per-file approval; every cycle change goes into `spec/uarch.md` with its cost; re-verify (tests,
  lint, equivalence) before the next round.

Without the MCP server (not registered or not approved yet), follow [procedure.md](procedure.md)
(the full step-by-step procedure with the scripts) and [reference.md](reference.md).
