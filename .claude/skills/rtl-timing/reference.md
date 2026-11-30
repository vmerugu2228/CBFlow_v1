# rtl-timing reference

## What the analysis is (and is not)
- Synthesis: yosys, `read_slang --keep-hierarchy` (SystemVerilog) so module boundaries
  survive (the SYNTH flow's netlist is flat and `opt_clean -purge` removes internal
  names — a placed path shows `_087458_` cells, nothing to map back). Mapping like the
  flow: `dfflibmap` + `abc` on the setup corner's library with `tech(<trk>,dont_use)`.
  Without the dont-use list ABC picks `lpflow_isobufsrc` cells (7–11 ns each) and the
  report is wrong.
- Buffering: OpenROAD `repair_design` with no placement, `set_max_fanout 16`, flat link
  (`link_design -hier` is experimental and leaves cross-module nets unbuffered; the flat
  link keeps hierarchical instance names, so modules are still attributed).
- Timing: the block's functional SDC, ideal clocks, no wires (wire-load model "Small").
- Numbers are against the real SDC clock. They rank and attribute; the placed run is
  the measure. Expect the analysis to be optimistic on wires and pessimistic on
  high-fanout nets.

## Reading report.txt
- families: `endpoints  worst  start module -> end module  example (RTL flop names)`.
  One family is usually one chain; many endpoints with one start flop = a broadcast
  (stage enable, redirect, reset).
- paths: `arrival  +delay  cells  module` per module crossed, in order. The module that
  takes most of the delay with many cells is where the logic is; a module with few
  cells and much delay is a load problem.
- flags:
  - `unbuffered fanout (...): placement buffers it` — a net with >= 32 loads and > 1.5 ns
    on one cell (register-file read select, stage enables, reset). Not an RTL fix
    unless it remains after placement.
  - `ripple carry (N majority cells)` — an adder / comparator ABC mapped as a carry chain.
  - `starts on the falling clock edge (macro output)` — the sky130 OpenRAM macros drive
    `dout` after the falling edge: the logic after a TCM read has half a cycle.
  - `lpflow cells` — dont-use list missing.

## Fix catalogue (from opensky_risc P0 -> P1; each one measured)
| Pattern in the path | Fix | Cost |
|---|---|---|
| serial priority scan (`for` loop with `>` compare and running max) | tree of pairwise compares; register the result computed from the next-state inputs so it matches the current state | none (register holds the value of the current state) |
| read data of a slave muxed into a path that never uses it (shared response mux) | separate mux with only the slaves that path can address | none |
| redirect / next-PC computed late in the cycle -> fetch address -> bus -> SRAM | register the redirect; the fetch drops what it delivers in the redirect cycle | +1 bubble per redirect |
| SRAM output (falling edge) -> aligner -> decode -> ... | no flow-through: decode from a registered buffer (size it for one word per cycle: entries >= outstanding + 1) | +1 cycle fetch latency |
| late resolve (branch compare) gating the next stage's enables | let the younger instruction enter, squash it next cycle from a registered flag | none |
| WB-stage read (CSR) forwarded into EX arithmetic | no forwarding of that source; stall one cycle and capture into the held operand | +1 cycle on that dependency |
| legality / permission check in the last stage -> flush -> everything | evaluate one stage earlier, register with the instruction (valid when every state it reads changes only through a flushing instruction) | none |
| protection check (PMP) in MEM -> request / completion -> stage advance | check in EX on the address adder, register into MEM | none |
| request issued only after the next stage is ready | issue speculatively when it has no side effect (TCM read), use the one issued in the advancing cycle | none |
| adder / comparator as ripple (majority-cell chains) | `sr_add`-style Kogge-Stone with `(* keep *)` on the prefix levels (ABC otherwise rebuilds the ripple to save area); compare via subtract + carry | ~60 % more adder area |
| multiplier with its carry-propagate add in the issuing stage | partial products + 3:2 compressor tree to a carry-save pair; add the pair next stage | same latency; ~2 % block area |
| iterative unit's start cycle doing normalise / count / shift | prep cycle on registered operands | +1 cycle per operation |
| event counters incremented from late events | register the events | counts one cycle later |
| slave ready / data from a tag compare in the data phase | compare in the address phase and register; set the match directly when a fill completes (keeps the exact wait states) | none |

**Do not stop at the worst families.** In opensky_risc P1 the divider's per-iteration 33-bit
subtract (ripple carry, about 40 cells) was hidden in the analysis behind high-fanout artefacts
and became the only failing family after placement (-12.8 ns at ss -40 C). Before declaring a
round done, list every non-artefact family (`report --families 40`) and grep `worst.rpt` for
`maj3` chains: every adder / subtractor / negation on a register-to-register path uses `sr_add`.
Check both slow corners (ss 100 C and ss -40 C: sky130 is slower cold).

Verification that caught real bugs while doing these: exact-cycle peripheral tests
(a miss answered one cycle late), lint (unused prefix bits), CDC tool (unpacked
2-D arrays it cannot read: use packed arrays in new RTL).

## Proving restructurings
- Adder: `yosys` SAT on `{co,s} == a + b + ci` for each width used.
- Multiplier: SAT does not finish at 33 x 33; 1 M random + corner pairs against `*`.
- Pipeline: the core's arch + directed tests, fast and slow memory (random delays).
