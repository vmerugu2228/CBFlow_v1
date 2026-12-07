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

You find the RTL behind the critical paths and fix them in the RTL; the script does
the synthesis / buffering / timing / grouping. Read [reference.md](reference.md)
(how to read the report, artefacts, the fix catalogue) first.

`R=.claude/skills/rtl-timing/scripts/rtt.py` (executable; call it from the repo root).

## 1. Decide it is an RTL problem
- Placed WNS (PNR `place1/reports/checklist_metrics.rpt`, signoff STA) far beyond
  what repair can fix — several gate delays, or a large share of the clock — is
  structural. A few hundred ps is timing-eco territory, not this skill.
- Synthesis does not fix it: the yosys flow already maps for the best delay (ABC
  `&nf` without a target); `synth(oss,synth,abc_delay_ps)` only trades delay back
  for area. An identical netlist checksum after changing it confirms this.
- Margins the user wants (over-constrained clock, uncertainty) are an RTL budget:
  budget = period / (1 + f) - uncertainty. Use it as the goal for step 3.

## 2. Analyse — CBflow runs only (run rule above)
Each analysis round is two CBflow runs in the block's workarea. `$R runs` only writes their
user configs; you launch them:
```bash
$R runs <block> --phase <P> --tag <t>        # base: <workarea>/<block>/uc_SYNTH_yosys_<P>.tcl
#   new RTL: --filelist inputs/<p>/<b>/<P+1>/<b>.f --sdc inputs/<p>/<b>/<P+1>/<b>.func.sdc
#   options: --synth-uc / --synth-run (base config), --lib-tag, --scenario, --max-fanout
cd <workarea>/<block> && bin/cbflow workspace create --config uc_SYNTH_yosys_<P>_rtt_<t>.tcl
cd <P>_run_SYNTH_<block>_rtt_<t> && bin/cbflow run all
cd <workarea>/<block> && bin/cbflow workspace create --config uc_STA_<P>_rtt_<t>.tcl
cd <P>_run_STA_<block>_rtt_<t> && bin/cbflow run bypass --stages extraction1 && bin/cbflow run all
$R collect <STA run> [--scenario S] --report  # work dir <STA run>/rtt/<scenario>
```
(`runs` prints these lines with full paths; a rerun of an existing round is
`bin/cbflow run retrace --from <first stage>` in its run.)
- SYNTH `uc_SYNTH_yosys_<P>_rtt_<t>.tcl`: the block's SYNTH config with
  `synth(oss,synth,flatten) false` (module hierarchy kept; slang `--keep-hierarchy`), run
  `rtt_<t>`, release `<P>_SYNTH_rtt_<t>`.
- STA `uc_STA_<P>_rtt_<t>.tcl`: that release, `sta(oss,allow_no_spef) true`,
  `sta(oss,sta,ideal_buffering) true` with `sta(oss,tool,timing) "openroad"` (OpenROAD
  `repair_design` without placement, `sta(oss,ideal_buffering,max_fanout)` 16, dont-use =
  `dont_use` + `dont_use_pnr`, ideal clocks), one setup scenario (first of `mmmc(place)`).
  Each scenario writes `summary.rpt` (every violating endpoint), `worst.rpt` (worst path per
  endpoint, fanout field) and `buffered.v` to its reports dir.
- `collect` links those into a work dir with `meta.json` (WNS / TNS from the scenario QoR, area
  from the SYNTH run); `$R report <work>` re-prints, `$R path <work> --from <glob> [--to] [--through]`
  shows worst-per-endpoint paths cell by cell, `$R compare <A> <B>` compares rounds.
- Failures: `global/utils/commands/log_triage.py --run <run>`. `$R run` (it launched yosys /
  OpenROAD itself) is disabled.
- Buffering without placement leaves very high fanout nets (async reset, register-file read
  selects) partly unbuffered: they show as `unbuffered fanout` artefacts (often the whole
  async-reset recovery group); read the data families below them. Placed numbers come from
  FP + PNR runs.

## 3. Fix loop (one round = one RTL change set)
1. Take the worst family that is not flagged as an artefact. Read its module
   segments: the module with most of the delay holds the chain; the start / end
   flop names say which signals.
   **If the chain is inside an IP** (soft RTL from the pool / a vendor, or a hard macro's
   timing): never edit the IP. Fix around it — register its inputs / outputs in the design's
   own RTL, use a documented parameter (pipeline depth, fall-through), or pick another pool IP
   (openip). A change inside the IP needs the user's approval, one file per approval, as a
   design-local override (`ips[].overrides`; spec2rtl "IP — soft and hard").
2. Open that RTL and find the combinational chain; pick the fix from the catalogue
   in reference.md (register a decision, compute earlier and register, move a check
   one stage earlier, carry-save + add later, prefix adder with kept levels, drop a
   bypass, restructure a serial scan into a tree).
3. Every fix that changes cycle behaviour (an extra bubble, stall, latency) changes
   the micro-architecture: write it into the phase's `spec/uarch.md` (penalty tables
   + a section listing each change and why) and tell the user what it costs.
   Interface behaviour changes go to the interface doc (e.g. `core_if.md`).
4. Re-verify before re-analysing: the block's independent tests (core arch +
   directed in fast and slow memory modes, peripheral testbenches, system tests),
   equivalence for pure restructurings (SAT for adders, random vectors for
   multipliers). A test that checks exact cycles is the spec: match it, or ask.
5. A new round (`$R runs ... --tag <P>_r<n>`, the four cbflow commands, `$R collect`) and
   `$R compare <previous work dir> <new work dir>`.
Stop when what is left is flagged as artefact (unbuffered fanout) or within the
budget; then run the real flow (SYNTH -> FP -> PNR placement) for placed numbers.

## 4. Hand over
- The RTL version lives in `inputs/<proj>/<block>/<phase>/` (new phase dir: copy the
  previous, repoint the filelist and spec sources; never edit the baseline the
  backend is using). New files go into the filelist and the spec's `rtl.sources`.
- Run the RTL signoff flows on it as CBflow runs (RTL_SPEC, RTL_LINT, RTL_CDC,
  UPF_CHECK); new RTL must be lint-clean (no new waivers without the user).
- Report: rounds (WNS / TNS / endpoints), each fix with the P0 path it removes and
  its cycle cost, verification results, what remains and why it is an artefact.
  The flow-diagram skill draws it.
