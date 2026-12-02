# reverse-engineering — reference

## Tools (all in the cbflow-oss container)
- **Elaboration:** yosys `read_slang --top T --keep-hierarchy`, then `hierarchy; proc`; `opt_dff` folds
  sync resets / enables into `$sdff*` / `$adff*` cells, so the reset kind and polarity are read off the
  flops. Memory macro models (`tech(verilog,memory)` of the library tag) are read with `-lib`.
- **RDL:** PeakRDL / systemrdl-compiler from `lsf(oss,tools_dir)/python` (`CBFLOW_OSS_TOOLS`, set by
  rev.py from `global/config/flow/v1.0.0/oss_launch_config.tcl`).
- **Simulation:** Verilator `--binary --timing` (register read-back testbench).
- **Spec checks:** `RTL/utils/oss/spec_tool.py check / ports / upf`, `RTL/utils/oss/rtl_check.py upf-check`.

## facts.json
| key | content |
|---|---|
| `ports` | top ports, dir, width |
| `tree` | instance path, module, flops, cells |
| `clocks` | flop clock net, edge, flops, top_port |
| `resets` | net, `sync`/`async`, active level, flops, top_port; `derived_reset_flops` = resets merged with logic |
| `memories` | macro instances; `clocks` = macro clock pin → block net |
| `inferred_memories` | `$mem_v2` arrays (depth × width, R/W ports) — candidates for macros on the new node |
| `fsm_candidates` | enum-typed or `*state*` registers with file:line and state names (a candidate, not proof) |
| `interfaces` | bus candidates by port names (APB4 / AXI4 / AXI4-Lite / AHB-Lite / valid-ready) |
| `sdc`, `upf` | parsed clocks / IO delays / exceptions; domains / supplies / strategies |

## Gates (`verify.json`)
| gate | PASS means | on FAIL |
|---|---|---|
| schema | `spec_tool check` 0 errors | fix the YAML |
| ports_memories | spec ports + memory instances = original RTL (`spec_tool ports`) | the spec is wrong, never the RTL |
| clocks | every top-port flop clock is a spec clock | add it |
| resets | every top-port reset is declared and matches one of its RTL uses | polarity / kind from facts |
| sdc_clocks | spec periods = original SDC | use the SDC value |
| upf | generated UPF passes `upf-check` against the design | domains / supplies |
| register_readback | after reset every observable field reads its RDL reset; RW fields write / read back | offset, width, access or reset wrong in the RDL |
| regs_regen | the register block regenerated from your RDL fits the core RTL's hwif use, and rtl.sources does not define it again | an hw access (`hw = r / w / na`) or field name differs from the RTL's hwif use; drop the original register files from rtl.sources |
| uarch_coverage | every module named in your text, ≥1 file:line citation | describe the missing modules |
| features | ≥1 feature | write the feature plan |
| questions | INFO: open owner questions | — |

Read-back checks fields with `hw = na | r` (value owned by software). Hardware-driven status fields
(`hw = w`) are covered by DV, not this gate. Mutations (wrong offset, wrong reset) are caught.

## uarch.md template
1 Deviations from documents · 2 Parameters · 3 Module tree · 4 Clocks and resets (domains, reset tree,
synchronisers) · 5 Interfaces and cycle contracts · 6 Datapath / pipeline · 7 FSMs (state table:
state / next / condition, with lines) · 8 Memory system (port use per cycle, latency) · 9 Registers /
CSRs · 10 Interrupts · 11 Reset values · 12 Assertions (properties the RTL relies on) · 13 Verification
plan. Larger designs may add sections (Pipeline hazards, Debug, Boot) — the opensky_risc uarch.md is
the reference for a CPU subsystem.

## Questions file
- Table A — needs the owner: ambiguous RTL, document vs RTL disagreements, mixed sync / async use of a
  reset, internal reset / clock nets, MBIST intent, SDC exceptions the spec does not model.
- Table B — proposed defaults (accepted unless the owner objects).
- The skeleton seeds both; you add to them. A question is closed only by the owner's answer.

## Limits (record in questions.md when hit)
- Verilog / SystemVerilog only. Paths without spaces.
- One register block per spec (APB4). Multiple peripherals → one sub-spec per peripheral (as
  `opensky_risc_top/P3/spec/periph/`), each verified separately.
- Spec SDC models clocks, IO delays and async-reset paths. Generated clocks, false / multicycle paths
  are carried over by hand as a block SDC overlay. IO delays are generated for single-clock blocks only.
- DV uvmgen supports one clock and one reset.
- Wishbone and other buses without a schema entry → `protocol: custom`.
- RTL comments are evidence but not proof: a comment that disagrees with the logic is a table-A question.

## Validation (2026-11-30)
- gcd P3 blind (released RTL + SDC + UPF only): all gates PASS; ports / memories / clock / reset /
  interfaces (APB4 + 2 valid-ready) identical to the golden spec; the 9-register map recovered with
  identical offsets / fields; read-back 5 checks 0 errors; 2 injected RDL mutations caught.
- opensky_risc_top P3 (55 modules, 5,370 flops, 16 SRAMs, 2 clocks): every mechanical gate PASS in
  ~6 s of extraction; found the JTAG-domain flops using `reset` asynchronously (137 flops) while the
  spec declares it synchronous — raised as a question.
