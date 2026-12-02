---
name: spec2rtl
description: Generate synthesizable SystemVerilog RTL for a CBflow block from its specification (CBflow block spec YAML + SystemRDL / XLS registers, or a natural-language spec turned into one) — clarify the spec, write a micro-architecture, build an independent reference model and self-checking testbench, scaffold the top (exact spec ports, generated register block, memory macros, protocol assertions), implement the logic and iterate until clean, all inside the CBflow project (files in inputs/<proj>/<block>/<phase>, never a scratch dir) with every check that has a flow run as a CBflow run in the workarea (RTL_SPEC, RTL_LINT, RTL_CDC, UPF_CHECK, SYNTH, DV) and the chip top named <project>_top. Use when the user asks to write / generate RTL from a spec, implement a block, spec-to-RTL, or turn a design document into Verilog.
---

# Spec to RTL

You write the RTL; `scripts/s2r.py` does everything deterministic around it
(brief, scaffold, gates). Read [reference.md](reference.md) first: the RTL
rules, gate meanings, debug method and iteration limits. The pipeline follows
the published agentic systems (`RTL/docs/research/spec2rtl-research.md`): spec
and micro-architecture before code, an independent test oracle, and tool
feedback in a bounded loop.

Variables:
- `K=.claude/skills/spec2rtl/scripts/s2r.py` (executable; call `$K …` from the repo root — works in zsh and bash);
- `<I>` = `inputs/<proj>/<block>/<phase>`: the block's spec (`spec/`), RTL (`rtl/`, flat, plus
  `rtl/gen/` for generated register blocks of sub-blocks) and testbenches (`tb/`);
- `<WA>` = `<project(workarea_path)>/<block>`: the block's CBflow workarea (user configs + runs);
- `<work>` = `<WA>/spec2rtl`: work dir of the `s2r.py` steps (persistent, in the project);
- `<rtl>` = `<I>/rtl`;
- `<lc>` = the library tag's `lib_config.tcl` (memory macro models);
- `export CBFLOW_OSS_TOOLS=<lsf(oss,tools_dir)>` (e.g. `~/eda/tools/oss`) and
  `CBFLOW_OSS_MOUNTS=<project dirs outside the repo>` (workarea, releases, lib tags) for `s2r.py`.

## Where the work happens — always the project, always CBflow runs
- **Never work in a session scratch dir.** Every file goes to `<I>` (repo) or `<WA>` (workarea).
- **The project comes first.** No project yet → project-kickoff skill (it creates the workarea,
  user configs per flow, release / race dirs and the library tag).
- **Every activity a CBflow flow covers is a CBflow run** in `<WA>` (`cbflow workspace create
  --config uc_<FLOW>_<phase>.tcl`, then `cbflow run all`; after an RTL change `cbflow run retrace
  --from <first node>` + `run all` in the same run dir), so it shows on the run dashboard and
  SmartGrid:

  | Activity | CBflow run | Exit |
  |---|---|---|
  | spec check, register block, IP-XACT, SDC / UPF / filelist, RTL ports vs spec | RTL_SPEC (`rtlcheck`) | SPEC_EXIT |
  | lint (verilator + slang + verible), waivers | RTL_LINT (`verilator`) | LINT_SIGNOFF |
  | clock-domain crossings | RTL_CDC (`opencdc`) | CDC_SIGNOFF |
  | power intent | UPF_CHECK (`rtlcheck`) | UPF_SIGNOFF |
  | synthesis check, latches, area | SYNTH (`yosys`) | `<phase>_SYNTH_<run>` |
  | UVM regression, coverage | TB_SETUP, M1-M4_EXEC (`verilator`) | TB_SETUP_EXIT, M1-M4_EXIT |
  | gate-level simulation | GLS_FUNC (`iverilog`) | |

- **Every run is on the dashboard** from `workspace create` on (RTL flows: the RTL dashboard;
  SYNTH / FP / PNR / STA: the PD dashboard); tell the user which one.
- **`s2r.py gate` only for what no flow covers:** the self-checking (non-UVM) testbench
  simulation and SymbiYosys formal (`--only sim` / `--only formal`), with `--work <work>`.
  Say in the report which checks ran outside CBflow.

## Top cell name — `<project>_top`
The chip top (the DL1 block of `project(design_hierarchy)`, `project(top_module)`) is always
named `<project(name)>_top`, e.g. project `opensky_risc` → `opensky_risc_top`: the spec's
`block` and `rtl.top`, the top module, `<I>`, `<WA>` and every run use that name. The design's
own name (a working name in the spec document) goes in the description only. If the project's
top is named otherwise, stop and ask the user before writing anything (renaming touches the
project config hierarchy, inputs and workarea). Blocks below the top keep their own names.

## S0. Spec — clarify before anything else
- **With a spec YAML** (`<I>/spec/<block>.spec.yaml`):
  `$K ctx --spec <yaml> --work <work> --lib-config <lc>` validates it (spec_tool
  check), generates the register block, and writes `<work>/ctx.md`. Read the brief.
- **Without one** (only a document or description): write the YAML at
  `<I>/spec/<block>.spec.yaml` in the CBflow schema (copy the structure of
  `inputs/opensky/gcd/P3/spec/`):
  - block, clocks, resets, ports, interfaces (protocols);
  - registers (SystemRDL; `littleendian = true;`);
  - memories, features with test names and milestones.

  Then run `ctx`.
- **Ambiguities:** list them in `<I>/spec/<block>_questions.md`, then ask the user once, in
  one batch. Typical ones:
  - reset polarity and sync / async;
  - latency and throughput;
  - back-pressure;
  - widths, overflow and wrap behaviour;
  - register side effects (W1C, single-pulse);
  - memory port use and read latency;
  - error responses;
  - what happens on simultaneous events.

  Record the answers in the spec, not only in chat. **Never invent behaviour
  the spec doesn't give.**

## S0b. Reuse IP — the CBflow open-source IP pool (`ip_pool/`, openip skill)
Before the micro-architecture, run the **openip** skill on the spec ("For a block spec"):
every interface / feature a pool IP covers (FIFOs and CDC, AXI / APB / AHB / Wishbone
interconnect and bridges, UART / SPI / I2C / GPIO / timers / PWM / watchdog / QSPI-XIP,
CLINT / PLIC, RISC-V cores and debug, AES / SHA, ...) gets a proposed IP with its licence,
silicon tier and sky130 area / Fmax. **The user approves the list**; then the approved IPs go
into the spec as `ips:` (`inst`, `ip`, `version`, `params`, `connect`) and `ctx` lists them
(ports, closure). Rule: logic a qualified pool IP covers is instantiated, not re-written;
a candidate IP needs the user's explicit approval (`allow_candidate: true`). `scaffold`
instantiates the IPs (named ports, TODO where the spec does not connect them); `gate` and the
CBflow flows (RTL_SPEC → RTL_LINT → SYNTH, releases under `rtl/ip/<family>/<version>/` with
their licences) carry the IP files, include dirs and defines automatically; IP lint messages
are reported as third-party, not counted against the block.

## S1. Micro-architecture (`<I>/spec/uarch.md`) — the user approves it
Write it before any RTL. It covers:
- module tree;
- per-interface cycle contracts;
- datapath widths;
- FSM state / transition table;
- latency per operation;
- reset values;
- a table of which logic drives or reads each `hwif_in` / `hwif_out` field;
- the cycle-by-cycle use of each memory port;
- arbitration / priority;
- the assertions to add.

Check it against `ctx.md`: every port and feature must be covered. Show it to the
user and get approval, or their changes, before S3.

## S2. Independent reference model + tests (separate agent)
Spawn a subagent that gets **only** the spec, `ctx.md` and `uarch.md`, never your
RTL. It writes the test oracle:
- a Python (or SV) reference model;
- a self-checking testbench, either an SV file (`module tb`, Verilator `--timing`)
  or a cocotb directory with a Makefile;
- one test per spec feature (the feature's `tests` names), with random plus
  corner cases;
- `PASS` when everything passes, `FAIL <test> <cycle> <signal> exp=<> got=<>` per
  mismatch.

Its testbench goes to `<I>/tb/` (never `<rtl>`). When the RTL and the tests disagree
later, **the spec decides** who is wrong. If the spec can't decide, ask the user.

## S3. Scaffold
```bash
$K scaffold --spec <yaml> --work <work> --rtl <rtl> --lib-config <lc>
```
It writes `<rtl>/<top>.sv` with:
- the exact spec ports;
- the generated register block instance and `hwif` structs;
- memory macro instances with their pins.

It also writes `<rtl>/<top>_sva.sv` (valid / ready + APB protocol checks: asserts
on outputs, assumes on inputs; bound for simulation), plus `<work>/<top>_ftop.sv`
and `<work>/<top>.sby` for formal. It never overwrites a file. Keep the port list
exactly as generated. Add properties from `uarch.md` to `<top>_sva.sv`
(immediate assertions with `$past` only — see reference.md).

## S4. Implement + check loop
Implement bottom-up in `<rtl>`, following the RTL rules (reference.md). After each
meaningful change:
1. **CBflow runs** in `<WA>`: RTL_SPEC (spec, registers, ports), then RTL_LINT; SYNTH for the
   synthesis check. Re-use the run dir: `cbflow run retrace --from <first node>` + `run all`.
   Read the run's reports (`work/<FLOW>/<node>/reports/`, `violations_final.csv`).
2. **Simulation of the self-checking testbench and formal** (no CBflow flow):
   ```bash
   $K gate --spec <yaml> --work <work> --rtl <rtl> --lib-config <lc> --tb <I>/tb/<tb.sv|cocotb dir> --sby <work>/<top>.sby --only sim,formal
   ```
   The gate reads `<rtl>/*.sv` (not sub-directories) plus `<work>/regs/rtl/*.sv` as generated
   code: link `<rtl>/gen/*.sv` there so generated register blocks are counted apart.

On FAIL:
- **Read the first error**, not the whole log: the run's report / failing node log, or
  `<work>/gate_<stages>.json` and the stage log.
- **Simulation:** take the first mismatching cycle and trace the failing output
  back through its drivers to the cause.
- **Formal:** read `<work>/<top>_run/engine_0/trace.vcd` (the counterexample).

Fix the cause, not the symptom. Limits per module: 5 lint / synth fix rounds and
10 functional debug rounds. Escalate to the user right away when:
- the same failure repeats 3 times;
- the fix needs a spec or uarch change;
- a test and the RTL disagree and the spec can't decide;
- a waiver is needed;
- clock-domain crossing appears.

Done = RTL_SPEC and SYNTH PASS, RTL_LINT clean (or waived), sim + formal PASS, and every spec
feature has a passing test.

## S5. Signoff runs
The user's approval of the spec and micro-architecture (S1) covers writing this block's
files under `<I>` and running its flows in `<WA>`; ask before touching other blocks' inputs
or project configs.
1. Keep the spec's `rtl.sources` complete (every file in `<rtl>` and `<rtl>/gen`, packages
   first) and the block's `<block>.f` / `.func.sdc` / `.upf` (SYNTH inputs) at `<I>/`.
2. Final RTL_SPEC, then RTL_LINT, RTL_CDC and UPF_CHECK runs, either `workarea/run_spec2gds.sh
   <block> <phase> UNTIL=2` (if the phase has a signoff chain) or workspace create + `run all`
   per flow. The exits are SPEC_EXIT, LINT_SIGNOFF, CDC_SIGNOFF and UPF_SIGNOFF.
3. Fix what they report: those flows are the signoff. Propose waivers in
   `<I>/rtl/<block>_rtl_waivers.yaml` (reason, owner, expiry); the user approves them before
   they are used.
4. Optionally go on to DV: TB_SETUP (uvmgen) and M1 runs.

## S6. Report
Report:
- the files (under `<I>`);
- the CBflow runs (run dirs in `<WA>`, results) and the checks that ran outside CBflow;
- feature → test → result;
- the formal property list and its result;
- the CBflow flow exits reached;
- open questions or waivers;
- anything the spec left to an assumption (state each one).
