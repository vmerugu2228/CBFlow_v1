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

The inverse of spec2rtl: **tools extract, you interpret, gates prove.** `scripts/rev.py` does
everything mechanical; you read the RTL (only the modules you need) and write what tools cannot:
interfaces and their cycle contracts, registers, the micro-architecture, features. Nothing you write
about structure is accepted until a gate checks it against the ORIGINAL RTL. Read
[reference.md](reference.md) for the gate meanings, the uarch template, limits and debug.

Variables:
- `R=.claude/skills/reverse-engineering/scripts/rev.py` (call from the repo root);
- `<W>` = work dir, default `<project(workarea_path)>/<block>/reverse` (facts, elaborated design,
  gate reports — persistent, in the project);
- `<I>` = `inputs/<proj>/<block>/<phase>` — the deliverables (spec/, rtl/, `<block>.f`).

## Before starting
- **Confidentiality.** The RTL and documents you read are sent to the model. For customer / third-party
  IP confirm the owner allows it (NDA) before R2; R0 / R1 / R3 are local tools only.
- **Access.** `bin/cbflow flow access check --action read --project <P>`. No project → project-kickoff.
- Ask once for anything missing: project, block, phase, top module, filelist or RTL dir, SDC, UPF,
  documents. Verilog / SystemVerilog only (VHDL: refuse, say so).

## R0 Intake
`$R intake --project P --block B --phase PH --top T --filelist F [--sdc S] [--upf U] [--docs D…] [--lib-tag TAG]`
(or `--rtl-dir D`; `tb/`, `test/`, `sim/` dirs are skipped). Writes `<W>/ctx.json` + `ctx.md`:
sources (packages first), hashes, the library tag's memory macros.

> **Run rule in this skill:** `rev.py` refuses to launch EDA tools (yosys / slang / verilator …).
> The elaboration of R1, the regeneration check and the register read-back sim of R3 need CBflow
> runs (RTL_LINT / RTL_SPEC compile, TB_SETUP / M1) in the workarea; where no flow node produces
> what a step needs (e.g. the R1 facts JSON), stop and propose the node to the user.
> **Register read-back sim (R3) = the RTL_LINT `tbsim1` node** on the ORIGINAL RTL: `$R regtb`
> writes the testbench (`<W>/rev_regtb.sv`, top `rev_regtb`), then a run in `<WA>` whose user
> config points RTL_LINT at the original filelist and adds the node:
> `set rtl_lint(tool,name) "verilator"`, `set rtl_lint(input,rtl) <original .f>`,
> `set rtl_lint(oss,top) <top>`, `lappend rtl_lint(stages) tbsim1`,
> `set rtl_lint(oss,tbsim,tb) <W>/rev_regtb.sv`, distinct `flow(run_name)` / `project(release,tag)`;
> `cbflow workspace create` + `cbflow run all`; the verdict is
> `work/RTL_LINT/tbsim1/reports/tbsim.rpt` (`Status : PASS|FAIL`, first `FAIL` lines). The lint
> nodes of the same run report the original RTL's findings (not gated here).

## R1 Extract (deterministic)
`$R extract --work <W>` — elaboration → `facts.md` / `facts.json`: ports, module tree
with flop counts, flop clock nets (edge) and reset nets (sync / async, polarity), memory macros with
the block clock on each macro pin, inferred memories, FSM candidates (enum state registers), bus
interface candidates (APB4 / AXI4 / AXI4-Lite / AHB-Lite / valid-ready), the SDC (clocks, IO delays,
exceptions), the UPF (domains, supplies, strategies), document text. Read `facts.md` (short), not
`facts.json`. Elaboration errors: `global/utils/commands/log_triage.py <W>/extract.log`.

`$R index --work <W>` — module → file:line range. Read only the modules you are describing.

## R2 Draft
1. `$R skeleton --work <W>` — writes `<I>/spec/<block>.spec.yaml` (mechanical fields exact, `TBD`
   where only the owner knows), copies the RTL to `<I>/rtl/` + `<block>.f`, and creates `uarch.md`,
   `<block>_questions.md`, `recovery.md` (never overwrites your uarch / questions). Existing spec →
   `--force` (keeps a `.bak`).
2. You, module by module (register block → FSMs → interface logic → datapath), plus the documents:
   - **interfaces**: confirm or correct the candidates; give each its cycle contract in uarch §5. A bus
     the schema lacks → `protocol: custom` with `signals:` and a `desc:`.
   - **registers** → `<I>/spec/<block>_regs.rdl` from the address decoder, field storage, read-back mux
     and hardware use; set `registers:` / `base_address:` on the APB4 interface; `littleendian = true;`
     (or bigendian) on the addrmap; `hw` access from how the core uses each field (`hwif_out.X.value`
     read → `hw = r`). The register block is regenerated by RTL_SPEC: drop the original register
     files from `rtl.sources`. Excel map in the docs →
     `RTL/utils/oss/spec_tool.py xls2rdl`.
   - **uarch.md**: every section of the template; **every structural statement cites `file.sv:line`**.
     Lines marked `(facts)` are the skeleton's; the coverage gate counts only your text.
   - **features** in the spec (id, name, desc with evidence, priority, milestone M1-M4, tests) — the DV
     plan; `parameters:` with the elaborated values.
   - **diagram** `<I>/spec/<block>.diagram.yaml` (flow-diagram skill schema).
   - **questions**: anything ambiguous, or where documents and RTL disagree → table A with evidence;
     defaults you propose → table B. **Never resolve an ambiguity silently; the RTL is the truth, the
     document disagreement is the question.** Replace `TBD` only with evidence.

## R3 Verify
`$R verify --work <W>` → `<W>/verify.json`; exit 1 on any FAIL. Gates: schema, ports + memories vs the
original RTL (0 mismatches), clocks, resets, SDC clock periods, UPF, register read-back (`$R regtb`:
reset values + write / read-back of RW fields, simulated on the original RTL), uarch coverage,
features. Fix and re-run — **at most 3 rounds per gate**, then stop and report what blocks it.
Never edit the original RTL or weaken a gate to pass.

## R4 Hand-off
- Run the real flows as CBflow runs in the workarea (spec2rtl skill, same configs): RTL_SPEC (SPEC_EXIT
  checks pass), RTL_LINT, RTL_CDC (multi-clock), UPF_CHECK.
- `recovery.md`: add the verify verdict and the flow runs.
- `cbflow run summary` in each flow run: verdict, failed stage with its first error.
- Report to the user: gate table, coverage (modules described, registers read back), the open
  table-A questions (these go to the design owner), known limits hit, next steps (DV TB_SETUP from
  the features; SYNTH / rtl2gds).
