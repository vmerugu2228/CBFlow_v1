---
name: openip
description: Find, populate and maintain open-source IP from the CBflow IP pool (CBflow_clone/ip_pool) — permissively licensed (Apache-2.0, BSD, MIT, ISC, Solderpad, CERN-OHL-P), industry-standard digital IP (AXI / APB / AHB / Wishbone interconnect and CDC, UART / SPI / I2C / GPIO / timers / PWM / watchdog / QSPI-XIP / DMA / PLIC / CLINT, RISC-V cores and debug, Ethernet / USB / HyperRAM, AES / SHA, FIFOs) with a silicon tier per IP (proven with cited tape-outs, gray, fpga, none) and qualification results (lint, sky130 area / Fmax, smoke test). Search the pool for a function or protocol, propose IPs for a block spec (interfaces / features -> IP + glue), add the chosen IPs to the spec / filelist for spec2rtl and the spec-to-GDS chain, import a new IP from upstream (licence verified, pinned commit), qualify it, check upstream for new versions, and audit a design's IP licences (BOM). Use when the user asks for an IP, asks whether an open-source block exists, wants to reuse IP in a spec, add / update / import IP into the pool, or needs an IP licence audit.
---

# openIP — the CBflow open-source IP pool

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

`P=RTL/utils/oss/ip_pool.py` (run from the repo root: `python3 $P ...`). Pool layout, rules
and commands: `ip_pool/README.md`. Read [reference.md](reference.md) for the metadata, the
interface -> IP map, the qualification gates and the licence policy.

## 1. Find
```bash
python3 $P search <terms> [--category bus|peripheral|processor|debug|interface|crypto|common]
                          [--protocol apb4|axi4|axi4_lite|axi_stream|wishbone|obi|valid_ready]
                          [--role master|slave] [--tier proven|gray|fpga] [--status qualified]
python3 $P show <function|family>
```
Answer with a table: function, family @ version, status, **silicon tier** (and the evidence in
one line: chip, process, year), licence, area / Fmax (sky130 slow corner), dependencies.
Prefer `qualified`; show a `candidate` with a warning; say "not in the pool" plainly and offer
to import (step 4) — check the "wanted" / rejected lists in reference.md first (e.g. no
permissive 16550 UART beyond PULP apb_uart v0.2.3, no permissive CAN-FD / SD host).

## 2. For a block spec (called by spec2rtl S0b, or on request)
1. `python3 RTL/utils/oss/spec_tool.py check --spec <spec.yaml> -o <work>/spec.json`.
2. Map every interface (protocol + role) and every feature to pool functions with the
   reference.md interface -> IP table and `search`. Add the glue the integration needs
   (bridges such as axi_lite_to_apb, CDC FIFOs between clock domains, arbiters).
3. Propose one list: instance, function @ version, why, tier, licence, area / Fmax, what the
   user still writes (register glue, top-level wiring). Prefer the highest tier per function;
   among equals the qualified one with the smaller area. **Ask the user** — nothing is written
   before approval. A candidate needs explicit approval.

## 3. Populate (after approval)
- Write the `ips:` entries into the block spec (`inst`, `ip`, `version` constraint, `params`,
  `connect` / `bind`; format in reference.md) and resolve the closure:
  `python3 $P resolve <function@ver> ... -o <inputs>/<block>/<phase>/ips.f`.
- `python3 $P audit --filelist <ips.f> --bom <work>/ip_bom.json` — every licence allowed;
  `--require-qualified` unless the user approved candidates.
- Hand over to spec2rtl (ctx / scaffold instantiate the IPs) and the CBflow flows (RTL_SPEC ->
  RTL_LINT -> SYNTH carry the IP files and the BOM).

## 4. Maintain the pool
- **Import**: write `ip_pool/recipes/<family>.yaml` (template: an existing recipe; fields in
  reference.md) — upstream, `ref: latest-tag` (or a commit / `head`), vendor globs, filelist
  (bender / explicit), depends, provides (functions with qual top / params / clock / test),
  silicon tier + evidence (sourced, never guessed). Then `python3 $P import <family>`.
  **Show the user the detected licence** (and any per-file exceptions); `rejected` stays out.
- **Qualify** (CBflow runs only — run rule above): write a smoke testbench per function in
  `ip_pool/recipes/<family>/` (real behaviour through the IP's interface, prints `PASS`).
  `python3 $P qualify <family>@<ver> [--function F] --dry-run [--show]` shows the plan, then
  without `--dry-run` it writes the qual block `ipq_<family>_<function>` (inputs in
  `inputs/ippool/<block>/P0/`: flat-port wrapper of `qual.top` with `qual.params`, spec, filelist,
  SDC at `--period-ns`, UPF; user configs `uc_<FLOW>_P0_q_<ver>.tcl` in the ippool workarea) and
  runs `bin/cbflow workspace create` + `run all` (xterms on): RTL_SPEC -> RTL_LINT and SYNTH ->
  STA (synthesis netlist, no SPEF, ideal buffering when the flow has it); hard IP: AL_PV (DRC /
  LVS). A new block exits 2 with the `project(design_hierarchy)` edit it needs — a protected
  config: ask the user, then rerun. A `qual.top` with struct / interface ports needs a recipe
  `qual.wrapper` with flat ports. The smoke test runs only on a CBflow sim node (`TEST_GATES` in
  `RTL/utils/oss/ip_pool_qual.py`); until one exists it is recorded `pending`. Triage a failed run
  with `python3 global/utils/commands/log_triage.py --run <run>`; fix recipe / testbench / qual
  wrapper (never the IP RTL) until they pass.
  `python3 $P record <family>@<ver> [--function F] [--dry-run]` reads the runs (lint sign-off +
  IP findings, SYNTH area / cells, STA worst setup WNS -> Fmax, test) into `ip.yaml`
  `qualification.functions.<f>` with `cbflow_runs`, prints the diff, validates the schema. A
  `qualified` version is immutable: `record` writes it only with `--force` after the user approves
  the re-qualification; pending gates neither promote nor demote the status. Then
  `python3 $P catalog --rebuild` and `python3 $P lint-meta`.
- **Update**: `python3 $P update --check-only` lists newer upstream tags; import the new
  version (a new directory — qualified versions are immutable), re-qualify, compare ports /
  parameters / licence with the old version and report; move designs only on request.
- **Audit**: `python3 $P audit --pool` (whole pool) or `--filelist` / `--spec` (one design).
- **Hard (analog) IP**: recipe `kind: hard` with `tech` + `views` (reference.md "Hard IP");
  write a behavioural Verilog model in `recipes/<family>/` (`cbflow_views`) when upstream has
  none — from the datasheet / pinout, functional only, say so in `notes`. `qualify` checks the
  views (files) and launches an AL_PV run per cell (KLayout + Magic DRC, Netgen LVS;
  `qual.skip_drc|skip_lvs` bypass the node); the model compile is pending a CBflow node. A DRC
  finding is never waived without the user (rule + reason in `qual.drc_waive` and `notes`; it
  becomes the run's `al_pv(oss,waivers)` YAML).

## Rules
- **IPs are reused, never edited (soft and hard)** — the rule block below applies to every skill and agent.
- Only permissive licences (policy.yaml); denied / unknown / ambiguous -> rejected, never
  admitted on the recipe's word. Copyleft (GPL, LGPL, CERN-OHL-S / -W) stays out.
- Silicon tier `proven` / `gray` only with a cited source (chip, process, year, URL).
- Never edit a qualified version directory or `catalog.json` by hand; never modify vendored
  IP RTL (wrap it instead, in `ip_pool/recipes/<family>/`).
- Pool changes are git changes in the user's branch — commit only when the user asks.

## IP — soft and hard: instantiate and reuse, never edit
- **Two kinds of IP.**
  - **Soft IP:** RTL, e.g. pool IPs (`ip_pool/<category>/<family>/<version>/rtl/`, digital) or
    any third-party / vendor RTL the project brings in.
  - **Hard IP:** layout macros with views, e.g. memory macros, analog IPs
    (`ip_pool/analog/<family>/<version>/views/`) or child hard blocks from the library tag. RTL
    sees only their behavioural model / LEF / Liberty and instantiates the cell.
- **Agents instantiate, parameterise (documented parameters only), connect and wrap IPs.** They
  never edit any file inside an IP: RTL, model, views, filelist or include files. That holds
  for fixing lint, timing or a bug, and for adding a port. Glue goes in the design's own RTL
  (wrappers, bridges, CDC, pipeline stages around the IP).
- **When a change inside an IP looks unavoidable:**
  1. Stop and ask the user, showing the file, the exact change (a diff), and why wrapping,
     parameters or another pool IP cannot do it.
  2. **One edit per approval.** An approved edit is one file, made in a design-local copy
     `<I>/rtl/ip_overrides/<family>/<file>`, listed in the spec as
     `ips[].overrides: [{file: <path in the IP version, e.g. rtl/src/x.sv>, with: <copy, relative
     to the spec>, reason, approved_by, approved_on}]`.
  3. Never edit the pool. The next edit needs a new approval.
- **Enforced:**
  - Every pool version is sealed (`SHA256SUMS`).
  - `spec_tool check` (ctx, RTL_SPEC) fails on changed IP internals and on an override missing
    its approval fields.
  - `python3 RTL/utils/oss/ip_pool.py verify --all` checks the whole pool.
- **Findings inside an IP are third-party.** Lint / CDC findings in IP files are reported, never
  "fixed" in the IP. A waiver for an IP finding needs the user like any waiver.
