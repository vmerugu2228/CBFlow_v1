---
name: timing-analysis
description: Analyze and diagnose the timing of a CBflow block on the open-source flow (sky130 opensky), read-only, from STA / PNR runs or releases. Covers the scenario and per-path-group (R2R I2R R2O I2O CG MEM_IN MEM_OUT) setup / hold tables, clocks / skew, DRV, the worst paths with their slowest stages and dominant cause, the trend across PNR stages, before / after comparisons, and whether a failure is an ECO, RTL, CTS, SDC, floorplan or MMMC problem, with the handoff to the skill that fixes it. Use when the user asks to analyze timing, why timing fails, which corner / scenario / path group fails, to compare runs or stages, or for a timing trend. It does not fix: timing-eco closes violations with an ECO, rtl-timing restructures RTL.
---

# Timing analysis (open-source CBflow)

Read-only diagnosis. It reads the reports of STA / PNR runs and releases, never writes into a run
or release dir and never launches anything. Fixes are handed off:
- local R2R / hold / DRV → **timing-eco**;
- systemic setup, or macro-arc-dominated MEM paths → **rtl-timing**;
- scenario sets and macro lib-set gaps → **mmmc-manager**;
- long routes to macros / pins → **floorplan**;
- IO budgets / constraints (SDC) and CTS settings → their owners, via **config-manager**.

**Delegate to the `timing-analysis` agent** (`.claude/agents/timing-analysis.md`). It works through the
`cbflow-timing-analysis` MCP server (`.claude/skills/timing-analysis/mcp/server.py`, registered in
`.mcp.json`), whose tools do the multi-step work and return compact results, so the conversation
stays small. Pass it the target (an STA / PNR run or release dir, `<run>:<node>`, or two targets to
compare) and relay its ≤ 30-line report: the verdict per path group, the root cause, and the handoff
(agent + exact call).

**Approval.** No tool here writes or launches, so nothing needs approval. The handoff agents
(timing-eco, rtl-timing, …) return for approval before they act.

Without the MCP server (not registered or not approved yet), follow [procedure.md](procedure.md), the
same procedure with the `scripts/ta.py` CLI.
