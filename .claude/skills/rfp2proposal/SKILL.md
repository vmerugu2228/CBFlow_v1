---
name: rfp2proposal
description: Turn a customer RFP document (PDF / DOCX / XLSX / MD) and a technology node into a SmartSoC proposal — read the RFP section by section, extract every requirement with a verbatim quote, and present an RFP analysis (scope per discipline RTL / DV / DFT / PD + signoff, design size drivers, tools and licences, IP needs and sourcing options, phases, deliverables, commercial terms) for the user to approve or correct; then ask the user for everything the RFP does not state (no guesses, no assumptions), estimate effort per discipline and phase, staffing curve, EDA licence seats, compute, IP cost, complexity and finances (cost build-up, contingency, margin, price, payment milestones) from the rate card and estimate model, answer every requirement in a compliance matrix, and produce a detailed proposal web page, a SmartSoC-template deck (customer and internal), an estimate workbook with live formulas and a compliance CSV, all gated so every number traces to the RFP, a recorded answer, an owner-set config or measured history. Use when the user asks to respond to an RFP / RFQ / tender, write a proposal or quotation, estimate a chip project's effort, licences, resources, schedule or cost from a customer document.
---

# RFP to proposal

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

**No guesswork.** This proposal sets a price for the company. Every value carries a source — `rfp`
(a requirement with a verbatim quote), `user` (an answer recorded with who and when), `config` (an
owner-set rate-card / estimate-model key) or `history` (measured runs, enough samples). Anything else
is a **question to the user**: never a typical value, an inferred number or an unconfirmed unit
conversion. `rfp.py` computes every number.

**Before starting:** confirm with the user that the NDA allows sending the RFP to the model; check
access (`bin/cbflow flow access check` — chip_lead / cad_admin / discipline leads); if `proposal(root)`
is not set, ask where proposals live.

**Delegate to the `rfp2proposal` agent** (`.claude/agents/rfp2proposal.md`). It works through the
`cbflow-rfp2proposal` MCP server (`.claude/skills/rfp2proposal/mcp/server.py`, registered in `.mcp.json`),
whose tools do the multi-step work and return compact results, so the conversation stays small.
Pass it the work dir (or customer, RFP id, node and the RFP files), and relay its ≤ 30-line report.

**Approvals and answers.** The agent returns with one of:
- a **preview** (intake, approving the analysis, recording answers) — ask the user; on their yes resume
  the same agent (SendMessage) with their words; it calls the tool with `confirm=true, reason=<their words>`;
- the **RFP analysis** to approve or correct — show the summary and the analysis.html path;
- a **question batch** (by topic, with the RFP context) — ask the user (AskUserQuestion for 2–4 choices,
  else a short list) and resume the agent with the answers verbatim;
- a **cross-check request** — start a fresh subagent (Agent tool) given only the RFP file(s) and:
  "list every mandatory requirement as {id, section, quote, level:"must"} JSON → `<W>/crosscheck.json`",
  then resume the agent.

Nothing is recorded, approved or intaken without the user's words. The chip lead reviews the internal
page / deck before anything is shared; sending to the customer is the user's action.

Without the MCP server (not registered or not approved yet), follow [procedure.md](procedure.md)
(the full step-by-step procedure with the scripts) and [reference.md](reference.md).
