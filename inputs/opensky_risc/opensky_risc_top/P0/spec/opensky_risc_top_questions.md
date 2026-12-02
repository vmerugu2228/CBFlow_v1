# SR-E1 — open questions before the spec YAML / micro-architecture

Source: "RV32IMAC Embedded Core — Internal Design Specification" (13 pages, 2026-11-28).
Project `opensky_risc`, SKY130 only, single flat block, backend target PRO_EXIT.

## A. Decisions (asked)
| # | Question | Answer |
|---|---|---|
| A1 | TCM SRAM macros: spec says 4 x 2 KB OpenRAM per TCM; base tag OSS4 only carries the 1 KB 32x256 macro | REVISED 2026-11-29: use the opensky project's libraries and macros ("use the spec only for the design"). 16 x sky130_sram_1kbyte_1rw1r_32x256_8 from base tag OSS4 (8 per TCM); no new base tag |
| A2 | Top-level boundary: Caravel wrapper ports or named functional pins | named functional pins (in / out / oe) + Wishbone slave; Caravel wrapper later |
| A3 | Verification bar before the backend run | spec M1 gate: riscv-arch-test vs Spike signatures, directed tests (hazards, interrupts, debug, peripherals), boot test, lint / synth / formal gates |
| A4 | Zba/Zbb and Smepmp: implement, and default on or off | both implemented as parameters and tested; default off in the hardened configuration |

## B. Proposed defaults (spec is silent). Shown to the user 2026-11-29; no changes requested; carried into uarch.md for approval
| # | Item | Proposed |
|---|---|---|
| B1 | Block / top module name | `sr_e1`, superseded 2026-11-29: top = `<project>_top` = `opensky_risc_top` |
| B2 | Reset | one input, active high, synchronous (Caravel `wb_rst_i`); `ndmreset` and watchdog reset OR-ed into the core + peripheral reset, not the debug module |
| B3 | Clocks | `clk` (50 MHz) and `tck` (JTAG, async, <= 10 MHz). QSPI SCK generated as a registered output from `clk` with a clock enable (no third clock domain). mtime tick = enable from a programmable divider |
| B4 | mvendorid / marchid / mimpid | 0 / 0 / 1 (unregistered, non-commercial) until the spec's open question is closed |
| B5 | JTAG IDCODE | parameter, default 0x1000_0001 placeholder (version 1, part 0, manufacturer 0) |
| B6 | Build parameters and defaults | U-mode on; 2-cycle multiplier; TCM_WAIT = 0; TCM size 8 KB each |
| B7 | Peripheral register maps (UART, SPI, I2C, GPIO + pin-mux, timers/PWM, watchdog, QSPI controller) | not in the spec: I draft them in SystemRDL with the micro-architecture and you review them there |
| B8 | UART "16550-style subset" | RBR/THR, IER, IIR/FCR, LCR, LSR, DLL/DLM (no modem control), 8-byte FIFOs |
| B9 | PLIC source numbering | 1 UART, 2 SPI, 3 I2C, 4-11 GPIO[0..7], 12-13 timer 0/1, 14 watchdog, 15 QSPI, 16 spare (input pin tied low) |
| B10 | mtime tick divider register | extra register in the CLINT page at offset 0xC000 (outside the standard msip / mtimecmp / mtime offsets); reset value 50 (1 MHz at 50 MHz) |
| B11 | Boot ROM contents (4 KB) | synthesised ROM from a hex file; minimal boot code: set up mtvec, then jump to XIP flash (0x8000_0000) or ITCM (0x1000_0000) by a strap; no loader protocol |
| B12 | Boot strap + DBG_DISABLE inputs | 2 extra inputs (`boot_sel`, `dbg_disable`), not counted in the 37 signal pins (harness logic-analyser / tie-offs) |
| B13 | Wishbone slave (Caravel) register map | not in the spec: CTRL (core reset hold, run), STATUS (halted, wdt fired, in reset), ITCM window (address + data write / read through the ITCM second port, only while the core is held in reset) |
| B14 | QSPI XIP read command | 0xEB quad I/O fast read by default; command, dummy cycles and single / dual / quad selectable in the QSPI controller registers; reset default = 0x03 single read so any flash boots |
| B15 | RVFI | exported only under `ifdef RVFI` (simulation / formal), not on the hardened block's ports |
| B16 | Watchdog expiry | resets core + peripherals (not the debug module); a sticky reset-cause bit readable in the watchdog block |
| B17 | AMO / LR / SC to peripheral space | access fault, as the spec says; the reservation is cleared by any trap and any store to the granule |
| B18 | Unmapped APB addresses inside a mapped 4 KB page | read 0, write ignored, no error (PeakRDL default) |

## C. Known gaps against the spec (not blocking RTL)
- GF180MCU: no CBflow tech config; SKY130 only in this pass.
- Spec names LibreLane; the backend here is the CBflow OpenROAD flow.
- riscv-arch-test: no RISCOF / Sail in the tool container. Spike and riscv64-unknown-elf-gcc are
  there, so arch tests run as signature compares against Spike.
- riscv-dv, riscv-formal, OpenOCD: not installed.
- The 2 KB OpenRAM macro in the PDK has a TT Liberty only (no ss / ff).
