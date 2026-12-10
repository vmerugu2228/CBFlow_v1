---
name: spec2rtl
description: Generate synthesizable SystemVerilog RTL for a CBflow block from its specification (CBflow block spec YAML + SystemRDL / XLS registers, or a natural-language spec turned into one) — clarify the spec, write a micro-architecture, build an independent reference model and self-checking testbench, scaffold the top (exact spec ports, generated register block, memory macros, protocol assertions), implement the logic and iterate until clean, all inside the CBflow project (files in inputs/<proj>/<block>/<phase>, never a scratch dir) with every check that has a flow run as a CBflow run in the workarea (RTL_SPEC, RTL_LINT, RTL_CDC, UPF_CHECK, SYNTH, DV) and the chip top named <project>_top. Use when the user asks to write / generate RTL from a spec, implement a block, spec-to-RTL, or turn a design document into Verilog.
---

# Spec to RTL

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

**Delegate to the `spec2rtl` agent** (`.claude/agents/spec2rtl.md`). It works through the
`cbflow-spec2rtl` MCP server (`.claude/skills/spec2rtl/mcp/server.py`, registered in `.mcp.json`),
whose tools do the multi-step work and return compact results, so the conversation stays small.
Pass it the block spec YAML (or the design document and the project / block / phase
when there is no spec yet), and relay its ≤ 30-line report.

**Approval.** The agent returns "needs approval" with a preview: a change list, a snippet, or
user configs and commands. Ask the user; when they approve, resume the same agent (SendMessage) with
their words. It then calls the tool with `confirm=true, reason=<their words>`. Nothing is launched,
written or recorded without that.

Rules the agent follows (details in the agent file):
- Spec and micro-architecture first: ambiguities go to the user in one batch and into the spec; the user approves `uarch.md` before any RTL.
- An independent reference model + self-checking testbench (S2): the agent returns "needs oracle" with the
  spec, `ctx.md` and `uarch.md` paths; spawn a separate agent given **only** those files (never the RTL) to
  write it into `<I>/tb/`, then resume the spec2rtl agent with the testbench path. When RTL and tests
  disagree the spec decides.
- Files only in `inputs/<proj>/<block>/<phase>` (spec/, rtl/, tb/) and the block workarea; the chip top is `<project>_top`; the spec's port list is exact.
- Every check is a CBflow run (RTL_SPEC → RTL_LINT (+ tbsim1 / formal1) / SYNTH, then RTL_CDC / UPF_CHECK); 5 lint / synth and 10 functional rounds per module, then escalate.
- IPs (soft and hard) are instantiated, never edited; a change inside an IP needs the user's approval per edit (`ips[].overrides`).

Without the MCP server (not registered or not approved yet), follow [procedure.md](procedure.md)
(the full step-by-step procedure with the scripts) and [reference.md](reference.md).
