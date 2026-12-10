---
name: reverse-engineering
description: Recover the specification, architecture and micro-architecture of an existing design for porting it into CBflow — from its RTL + filelist, the old flow's SDC / UPF and any documents (old specs, datasheets, register maps), produce the CBflow block spec (ports, clocks, resets, interfaces, memories, power, IO timing, features), SystemRDL registers, uarch.md (module tree, datapath, FSM tables, interface cycle contracts, memory use, reset values, interrupts, assertions) with file:line evidence, a block diagram, a DV feature plan and a questions file for the design owner, all in inputs/<proj>/<block>/<phase> — and prove it against the original RTL (port / memory round trip, register read-back simulation, clock / reset / SDC / UPF checks) before handing it to RTL_SPEC, LINT, CDC, SYNTH and DV. Use when the user asks to reverse-engineer, port, learn, document or recover the spec / architecture / micro-architecture of a design, IP or legacy RTL.
---

# Reverse engineering (design → CBflow spec)

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

**Delegate to the `reverse-engineering` agent** (`.claude/agents/reverse-engineering.md`). It works through the
`cbflow-reverse-engineering` MCP server (`.claude/skills/reverse-engineering/mcp/server.py`, registered in `.mcp.json`),
whose tools do the multi-step work and return compact results, so the conversation stays small.
Pass it the project, block, phase, top and the filelist / RTL dir (+ SDC, UPF, documents),
and relay its ≤ 30-line report.

**Approval.** The agent returns "needs approval" with a preview: a change list, a snippet, or
user configs and commands. Ask the user; when they approve, resume the same agent (SendMessage) with
their words. It then calls the tool with `confirm=true, reason=<their words>`. Nothing is launched,
written or recorded without that.

Rules the agent follows (details in the agent file):
- Confidentiality: for customer / third-party RTL the owner must allow it to be read (NDA) before R2.
- Tools extract, the agent interprets, gates prove: every structural statement in uarch.md cites `file.sv:line`; the RTL is the truth, a document disagreement is a question.
- Never edit the original RTL or weaken a gate; at most 3 rounds per gate, then stop and report.
- EDA steps (elaboration, register read-back sim, register regeneration) are CBflow runs; where no node exists, stop and propose one.
- Open table-A questions go to the design owner; nothing ambiguous is resolved silently.

Without the MCP server (not registered or not approved yet), follow [procedure.md](procedure.md)
(the full step-by-step procedure with the scripts) and [reference.md](reference.md).
