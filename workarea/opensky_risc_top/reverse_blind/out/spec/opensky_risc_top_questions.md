# opensky_risc_top — questions for the design owner

## A — needs the owner (RTL ambiguous, or documents and RTL disagree)
| # | item | evidence | answer |
|---|---|---|---|
| A1 | vendor / library / description / version of the block | facts.md | |
| A2 | reset reset is used sync (472 flops) and async (137 flops) — which clock domains, and is the mixed use intended (CDC / RDC)? | facts.md | |
| A3 | 14 internal reset nets (sys_rst, rst_ahb2apb, rst_bootrom, rst_bus, rst_clint, rst_core, rst_gpio, rst_i2c, rst_plic, rst_qspi, rst_spi, rst_timer …): reset tree — synchronisers / soft resets / per-block resets? describe in uarch §4 | facts.md | |
| A4 | 16 x sky130_sram_1kbyte_1rw1r_32x256_8 (u_dtcm_0, u_dtcm_1, u_dtcm_2, u_dtcm_3, u_dtcm_4, u_dtcm_5 …): MBIST algorithm / groups; port use per cycle (uarch §8) | facts.md | |
| A5 | 2 SDC clocks: CBflow generates IO delays for single-clock blocks only — keep the original IO delays as a block SDC overlay | facts.md | |
| A6 | SDC exceptions to carry over by hand: 0 generated clocks, 3 false paths (spec SDC models clocks / IO / async-reset paths only) | facts.md | |
| A7 | more than one clock: DV uvmgen supports one clock + one reset — DV environment needs per-domain agents (note for TB_SETUP) | facts.md | |

## B — proposed defaults (accepted unless the owner objects)
| # | item | default | owner |
|---|---|---|---|
