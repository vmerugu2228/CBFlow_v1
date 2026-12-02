# rfp2proposal — reference

## Provenance
| source.type | fields | verified by |
|---|---|---|
| `rfp` | `req: R<n>` | the requirement's quote is verbatim in the RFP text (`trace`); a number in the value appears in that quote |
| `user` | `answer: A<n>` | `answers.yaml` holds the question, answer, login and time |
| `config` | `key` | the key is set in `rate_card.tcl` / `estimate_model.tcl` |
| `history` | `key, samples, runs` | `calibrate` found ≥ `calibration,min_samples` runs, same node class and vendor |

**Not sources:** the model's judgement, "typical" values, defaults, other projects' numbers not
measured by `calibrate`, or a converted RFP number (e.g. "2 million gates" → 2000 kgates). A
conversion needs a user answer that confirms it.

## proposal.yaml
Every leaf is `{value, source}` (or `{value: null, note: <what is missing>}`).
```yaml
summary: {value: <our understanding, 3-5 sentences from the RFP>, source: {type: rfp, req: R1}}
project_name: {value, source}
scope:
  RTL: {in_scope: {value: true|false, source}, flows: {value: [RTL_SPEC, RTL_LINT, ...], source},
        deliverables: {value: "<text>", source}}
  DV:  {...}  DFT: {...}  PD: {...}        # signoff flows (STA PV LEC EMIR) under PD
design:
  <item>: {value, source}                  # e.g. target_frequency_mhz, clocks, power_domains, memories
  blocks: {value: [{name: <block>, kcells: <number>}], source}   # one sourced list; compute is per block
compute:                                   # priced compute: in scope? for which flows (RFP / user)
  in_scope: {value: true|false, source}
  flows: {value: [PNR, STA, ...], source}
drivers:                                   # counts for the estimate model's drivers (model,<DISC>,drivers)
  RTL: {<driver>: {value, source}}
tools:
  PD: {stack: {value: [innovus, tempus, calibre], source}, provided_by: {value: us|customer, source},
       vendor: {value, source}}
ip:
  - {name: <need>, function: {value, source}, sourcing: {value: internal|customer|open_pool|buy, source},
     cost: {value, source},               # only internal / buy
     options: [{name, origin: open_pool|internal|commercial, tier, licence}]}   # options considered
phases:
  - {name: P1, start_month: {value, source}, end_month: {value, source},
     disciplines: {value: [RTL, DV], source}, exits: {value: [SPEC_EXIT], source}}
deliverables: [{value: "<text>", source}]
commercial: {<term>: {value, source}}      # e.g. currency asked, payment terms, penalties
staffing: {<role>: {value: <region>, source}}   # roles from the model's role mix
payment_milestones: [{name: {value, source}, at: {value, source}, pct: {value, source}}]
risks: [{value: "<text>", source}]
clarifications: [{path, question, answer}]      # written by `answer --customer`
overrides: {<config key>: {value, source: {type: user, answer}}}   # written by `answer`
```

## Estimate equations (all factors from config / answers / history)
- **Effort:** effort_pm(D) = Σ_driver count × `model,D,<driver>,pw_per_unit` × `model,node,<node>,D` /
  `model,weeks_per_month`.
- **Staffing:** spread `uniform` over the months of the phases listing D; role split by
  `model,D,role_mix`.
- **Licences:** seats(tool, month) = ceil(FTE_D(month) × `model,seats_per_engineer,tool`) +
  `model,regression_seats,tool`, in D's active months. Cost = seat-months ×
  `license,tool,cost_per_seat_year` / 12. Licences provided by the customer cost 0.
- **Compute:** core-h = Σ_blocks kcells × `model,compute,F,core_hours_per_kcell` ×
  `model,compute,F,iterations` (GB-h likewise); cost = core-h × `compute,cost_per_core_hour` + GB-h ×
  `compute,cost_per_gb_hour`.
- **Price:** subtotal = labour + licences + compute + IP; cost = subtotal × (1 + `contingency_pct`/100);
  price = cost × (1 + `margin_pct`/100) (markup) or cost / (1 − `margin_pct`/100) (margin).
- **Payments:** amount = price × pct / 100; the milestones must sum to 100%.
- **Complexity:** Σ count × `model,complexity,D,<driver>`, banded by `model,complexity,thresholds`.

## Gates (`verify.json`)
| gate | PASS means |
|---|---|
| trace | every requirement has id / section / verbatim quote / level; quantities are in their quotes; every section is mapped or confirmed empty |
| crosscheck | an independent extraction was diffed and every missed must-requirement was added or dismissed by the user |
| analysis_approved | the user approved this exact analysis (fingerprint) |
| provenance | every proposal value has an allowed source |
| questions | nothing open |
| estimate_basis / estimate_current | every estimate input has a source; the estimate is newer than the proposal and its approval |
| totals | the cost build-up adds up |
| compliance | all requirements answered; musts comply or have a stated exception; commitments cite estimate lines |
| outputs | HTML / PPTX KPIs, the XLSX formulas (evaluated) and the CSV match `estimates.json`; customer outputs have no internal costs or sources and no placeholders; no shape off-slide |

## Outputs
- **Web page (internal / customer), sections in order:**
  1. summary KPIs;
  2. understanding (requirements);
  3. scope per discipline;
  4. complexity;
  5. IP sourcing;
  6. timeline Gantt;
  7. staffing;
  8. licences;
  9. compute;
  10. finances (the internal version adds the cost build-up and labour detail);
  11. risks;
  12. compliance matrix;
  13. open clarifications;
  14. basis of estimate (internal only).
- **Deck (SmartSoC template, layouts 7 / 4, slides in order):**
  1. cover;
  2. executive summary KPIs;
  3. scope and complexity;
  4. IP;
  5. timeline;
  6. staffing;
  7. licences;
  8. price and payments (the internal version adds the cost build-up);
  9. compliance (12 per slide);
  10. clarifications.
- **Workbook sheets:** Summary (formulas), Inputs (rates and percentages, editable), Labour, Licences,
  Compute, IP, Effort, Staffing, Compliance, Sources.

## Configs (owner-gated, empty until set)
All in `global/config/proposal/v1.0.0/`: `rate_card.tcl`, `estimate_model.tcl`, `ip_catalog.yaml`.
- Keys are documented in each file.
- Set them through the config-manager skill.
- Tests use `RFP_CONFIG_DIR=<dir>` with their own copies; never edit the real ones for a test.
