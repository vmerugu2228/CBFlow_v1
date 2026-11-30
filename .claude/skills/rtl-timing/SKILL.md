---
name: rtl-timing
description: Find which RTL chains make a CBflow block's critical paths, module by module, and fix them in the RTL — on the open-source flow (sky130 opensky). Synthesizes the block with its hierarchy kept (flow libraries, dont-use cells, the placement setup corner), buffers and times it with the block's SDC, groups the violating endpoints into families (start module -> end module), prints each family's worst path as delay per module with RTL flop names, flags analysis artefacts (unbuffered fanout) and known structures (ripple-carry adders, SRAM outputs on the falling edge), and compares fix rounds. Use when placement / STA shows large setup violations that look structural (tens of ns, or far beyond what PNR repair can fix), when the user asks which RTL to fix for timing, to prepare a timing-fixed RTL version for the next phase, or whether synthesis settings can close the gap.
---

# RTL timing triage (open-source CBflow)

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

## 2. Analyse (an analysis run in the workarea, not a CBflow flow)
```bash
$R run <block> --phase <P>                                   # RTL of the block's SYNTH run
$R run <block> --phase <P+1> --synth-run <a SYNTH run of the block> \
   --filelist inputs/<p>/<b>/<P+1>/<b>.f --sdc inputs/<p>/<b>/<P+1>/<b>.func.sdc --tag <P+1>_r1   # new RTL
```
Work dir `<workarea>/<block>/timing/<tag>`: `report.txt`, `summary.rpt` (every
violating endpoint), `worst.rpt`, `buffered.v`, `meta.json`. `$R report <work>`
re-prints; `$R path <work> --from <cell> --to <cell>` shows one path cell by cell.

## 3. Fix loop (one round = one RTL change set)
1. Take the worst family that is not flagged as an artefact. Read its module
   segments: the module with most of the delay holds the chain; the start / end
   flop names say which signals.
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
5. `$R run ... --tag <P>_r<n>` and `$R compare <previous> <new>`.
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
