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

**No guesswork.** This proposal sets a price for the company. Every value carries a source:
- `rfp`: a requirement with a verbatim quote;
- `user`: an answer recorded with who and when;
- `config`: an owner-set rate card or estimate-model key;
- `history`: measured runs, with enough samples.

Anything else is a **question to the user**. Never fill a gap with a typical value, never infer a
number the RFP does not state, and never convert units without asking. `rfp.py` computes every
number; you read, interpret and ask. Read [reference.md](reference.md) first.

Variables:
- `R=.claude/skills/rfp2proposal/scripts/rfp.py` and `RR=…/scripts/rfp_render.py` (call from the
  repo root);
- `<W>` = `<proposal(root)>/<customer>/<rfp_id>`, a confidential proposals area outside git.

**Inputs are the RFP document(s) and the tech node only.** Everything else comes from them, the
configs (`global/config/proposal/v1.0.0/`) or the user.

## Before starting
- **Confidentiality:** the RFP is customer data and is sent to the model. Confirm with the user that
  the NDA allows it.
- **Access:** `bin/cbflow flow access check` (chip_lead / cad_admin / discipline leads).
- **Proposals area:** `proposal(root)` not set → ask the user where proposals live (config-manager
  sets it, or pass `--work-root`).

## A0 Intake
`$R intake --customer C --rfp-id ID --node N --files <RFP files>`
- Copies the files with sha256.
- Flags a node with no CBflow tech config or estimate-model multipliers. That becomes a question,
  never a guess.

## A1 Read the RFP
1. `$R extract --work W`, then `--list` for the section index.
2. Read **every** section with `$R extract --work W --section S<n>`. PDFs can also be read directly
   with the Read tool (page ranges).
3. Write `<W>/requirements.json`:
   - `requirements[]`: id, section, page, **quote (verbatim, copied, not paraphrased)**, category
     (scope / deliverable / schedule / ip / tools / quality / commercial / legal), discipline
     (RTL / DV / DFT / PD / all), level (must / should / info), quantities (value + unit exactly as
     in the quote).
   - `sections_without_requirements[]`: only sections the user confirmed, with the answer id.
4. **Independent cross-check:** start a fresh subagent (Agent tool) with only the RFP and this
   instruction:
   > list every mandatory requirement as {id, section, quote, level:"must"} JSON → `<W>/crosscheck.json`
5. `$R trace --work W --crosscheck crosscheck.json` checks:
   - quotes are verbatim;
   - numbers are in their quotes;
   - every section is mapped;
   - nothing the cross-check found is missing.

   Fix and re-run until PASS. A missed item is added, or dismissed by the user (`crosscheck_dismissed`
   with the answer id).

## A2 RFP analysis — the user approves or corrects
1. Write `<W>/proposal.yaml` from `requirements.json` **only**. Each field is
   `{value, source: {type: rfp, req: R<n>}}`; leave `value: null` with a `note` where the RFP is
   silent. Schema: reference.md §proposal.yaml.
   - For IP needs, list options:
     - open pool: `ip_pool/catalog.json` functions, or `RTL/utils/oss/ip_pool.py search <terms>` (tier, licence);
     - internal / commercial: `ip_catalog.yaml`.

     Leave `sourcing` null unless the RFP says.
2. `$R analysis --work W` → `<W>/analysis.md` + `analysis.html`. These hold the requirements table,
   scope per discipline, design, tools, IP, phases, deliverables, commercial terms, risks, and the
   list of what is NOT in the RFP.
3. **Show the analysis to the user** (summarise it in chat, give the file path) and ask them to
   **approve or correct** it.
   - Corrections: fix `requirements.json` / `proposal.yaml` (a correction that adds a value is a
     user answer, `$R answer`), re-run trace + analysis, show it again.
   - Approval: `$R approve --work W [--note …]`. It records who and when and fingerprints the
     content; any later change voids it.

## A3 Ask — never assume
1. `$R questions --work W` lists every unknown, grouped:
   - design sizes / driver counts;
   - scope gaps;
   - tools and who provides the licences;
   - IP sourcing;
   - phases and dates;
   - staffing regions;
   - missing rate-card or model keys;
   - payment milestones.
2. Ask the user **in batches by topic** (AskUserQuestion when there are 2–4 choices, otherwise a
   short list in chat). Quote the RFP context that makes each question necessary.
3. Record each answer:
   - a value: `$R answer --work W --q Q<n> --value <json or text>`;
   - only the customer can answer: `--customer "<clarification>"`. The question stays open until the
     user decides a value, and the clarification is listed in the proposal.
4. Missing config keys: the user either has the owner set them (config-manager skill, reusable) or
   gives a one-off value for this proposal (`answer`).
5. Repeat until `questions` reports 0.

## A4 Estimate
1. `$R calibrate --work W` measures compute from our run history. A factor is usable only with
   ≥ `calibration,min_samples` runs on the same node class and vendor, and the report says why one
   is not used.
2. `$R estimate --work W` → `estimates.json`. It refuses while the analysis is unapproved or any
   question is open. It covers:
   - effort per discipline;
   - staffing per role per month;
   - licence seats per tool per month;
   - compute;
   - IP;
   - complexity;
   - cost → contingency → margin → price;
   - payment milestones.

   Every line has its formula, inputs and their sources.

## A5 Compliance
Write `<W>/compliance.json`:
```
{items: [{req, status: comply|partial|exception|clarify, response, section, commits: [E<n>…]}]}
```
- Every requirement is answered.
- A must is comply, or an exception stated plainly.
- A response that commits a date, quantity or price lists the estimate lines (`commits`) it rests
  on.

## A6 Render and verify
1. `$RR --work W` → `<W>/out/`:
   - `proposal_internal.html` and `proposal_customer.html`;
   - `<C>_<ID>_proposal_{customer,internal}.pptx` (SmartSoC template);
   - `estimates.xlsx` (live formulas);
   - `compliance.csv`.
2. `$R verify --work W` runs every gate:
   - trace;
   - cross-check;
   - approval;
   - provenance;
   - no open questions;
   - estimate basis and currency;
   - compliance;
   - outputs reconcile with the estimate;
   - no placeholders or internal costs in customer outputs.

   At most 3 fix rounds, then report what blocks. Never edit numbers in the outputs by hand.

## Hand-off
- **Report:**
  - the verify table;
  - headline numbers (months, person-months, peak team, price), each with its main sources;
  - the customer clarifications;
  - the output paths.
- **Before anything is shared:** the chip lead reviews the internal page / deck. Sending to the
  customer is the user's action.
- **On a win:** `$R kickoff-spec --work W` → input for the project-kickoff skill.
