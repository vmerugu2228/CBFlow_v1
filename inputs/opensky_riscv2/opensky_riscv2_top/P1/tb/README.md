# opensky_riscv2_top P1 — independent verification (P0 testbench, unchanged; RTL P1 = P0 + timing changes A / B / D, uarch section 13)

Test oracle for `opensky_riscv2_top` (spec `../spec/opensky_riscv2_top.spec.yaml` F1-F21,
`../spec/uarch.md`), written from the spec, the IP register maps in the pool and the RISC-V
specifications — **no design RTL was read**. Ported from the opensky_risc P3 testbench (same
features, same memory map); differences: Ibex RV32IMC (no A: F3 / atomics tests dropped),
`-march=rv32imc_zicsr_zifencei`, drivers for the pool IPs' register maps, vectored-only mtvec,
misaligned accesses split by the LSU, reset-pin pulse between programs (the XIP cache has no
flush register), new tests for POR / clocks.

```
sw/soc/build_soc.py     firmware builder (GCC + Spike in the CBflow tool container)
sw/soc/env/             arch-test target (model_test.h), directed-test macros, link scripts, Spike dts
sw/soc/directed/*.S     directed asm tests (Spike-validated except @nospike)
sw/soc/c/*.c            C programs (osr2.h drivers, crt0*.S, trap_common.inc, link_*.ld)
sw/systest/sys_*.c      system tests (ITCM boot, XIP boot)
uvm/                    user-owned UVM files for TB_SETUP (tb_dir): tests, SoC env + pin models, tb top
workarea/uc_*_P1.tcl    CBflow user configs (TB_SETUP, M1-M4_EXEC) to copy into the workarea
run_dv.sh               build firmware -> TB_SETUP -> M1..M3 runs
```

## How to run (once the RTL is at LINT_SIGNOFF)
```sh
tb/run_dv.sh build      # 174 images -> /Users/vmerugu/projects/opensky_riscv2/workarea/opensky_riscv2_top/dv/sw_p1
tb/run_dv.sh setup      # TB_SETUP run (uvmgen + user files, Verilator build, sanity test)
tb/run_dv.sh m1         # M1_EXEC regression (then m2, m3)
```
`build_soc.py build --suite I,M,C,privilege,pmp,hints,directed,c|all|everything --out <dir>`;
riscv-arch-test from `$CBFLOW_ARCH_TEST` (default: the opensky_risc checkout, branch
old-framework-3.x 9bceaf5c0). Spike runs `rv32imc_zicsr_zifencei_zicntr_zihpm_zicclsm`
(Zicclsm = misaligned in hardware, as Ibex), M+U, 8 PMP / G=0, on the SoC map.
A program passes when GPIO OUT[13:8] = 0x2A (0x15 = fail, OUT[7:0] = check number, find
`li gp, n` / the n-th CHECK); arch tests also need their ITCM signature (read back over
Wishbone) to equal Spike's. Requests to the testbench: OUT[13:8] = 0x01..0x0F.

## Feature -> test -> what it checks -> pass criterion
| F | test (UVM class) | programs / sequence | checks | pass |
|---|---|---|---|---|
| F1 | arch_rv32i | arch I + hints (60) | RV32I semantics | signatures = Spike |
| F1 | dir_hazards | directed/dir_hazards | forwarding, load-use, mul/div-use, x0 | marker 0x2A |
| F2 | arch_rv32m / dir_muldiv | arch M (8) / directed | MUL/DIV/REM corners, div by 0, overflow | Spike sig / 0x2A |
| F4 | arch_rv32c / dir_rvc_align | arch C (27) / directed | RVC, misaligned 32-bit fetch, illegal RVC | Spike sig / 0x2A |
| F5 | arch_zicsr (dir_csr), arch_privilege (18), dir_traps | | Zicsr, misa 0x40101104, mstatus/mie/mtvec WARL, exceptions, mepc/mcause/mtval, no-A illegal, misaligned split, U-mode, WFI/TW, MPRV | 0x2A / Spike sig |
| F6 | arch_pmp (33) / dir_pmp | | TOR/NA4/NAPOT, lock, priority, partial fetch, MPRV | Spike sig / 0x2A |
| F7 | dir_counters | directed/dir_hpm, dir_counters | mhpmcounter3-6 = Ibex events (dside wait, iside wait, loads, stores; exact load/store counts), 64-bit, mcountinhibit, minstret exact; LAST: Zicntr user view gated by mcounteren | 0x2A both |
| F8 | dir_memmap | c/dir_memmap | every region reach/size, ROM/XIP stores fault, slot 6 reads 0, 0x4000_8000 / 0x3000_0000 / 0xA000_0000 fault (mcause/mtval), misaligned split | 0x2A |
| F8/F11 | sys_boot | c/sys_basic (ITCM), c/sys_xip (flash) | every block once; boot from both straps | both 0x2A + UART lines |
| F9 | dir_clint | directed/dir_irq_clint | msip / mtimecmp, masking, priority, vectored, U-mode, exactly-once sweep | 0x2A |
| F9 | dir_plic | c/dir_plic | gateway sticky pending, priority/ties, threshold, nested claim, complete rules, ext_irq (src 16) | 0x2A |
| F9 | dir_irq_latency | c/dir_irq_latency | mtvec MODE fixed 1 / BASE[31:8], vector slots MSI/MTI/MEI, latency (UART) | 0x2A, latency <= 32 (sanity) |
| F10 | dir_debug_halt | JTAG sequence + c/dbg_target | IDCODE[0]=1, DTMCS 0.13/abits 7, halt / step / resume, reset-halt via haltreq+ndmreset (dpc 0x10080, havereset, RESET_CAUSE.ndm), dbg_disable (tdo_oe 0, no halt) | no UVM_ERROR |
| F10 | dir_debug_abstract | | 31 GPRs, misa, CSRs, progbuf, transfer+postexec, cmderr 2/3/4 | no UVM_ERROR |
| F10 | dir_debug_sba | | sbcs caps (8/16/32), DTCM/ITCM/periph access, autoincrement, byte write, sberror 2/3/4 | no UVM_ERROR |
| F10 | dir_debug_trigger | | 2 execute triggers (tselect 2 refused), cause 2, ebreakm cause 1 | no UVM_ERROR |
| F11 | dir_qspi_xip | c/dir_qspi_xip + flash model | data (all sizes, misaligned), line fills 8..16 per 256 B, 0 on re-read, 2 on conflict, only 66/99/EB, continuous mode, store faults | 0x2A + counts |
| F12 | per_uart | c/per_uart | 16550: DLL/DLM, FIFO off/on (16), overrun, 5-8 bits, parity/stop, FE/PE injected, IIR ids 2/4/C/6, PLIC src 1 | 0x2A + UART lines |
| F13 | per_spi | c/per_spi | spi_host: CONTROL/CONFIGOPTS/CSID/COMMAND, bidir loopback, TX/RX/dummy segments + CSAAT, dual/quad SCK counts, mode 3, spi_event (src 2), CMDINVAL | 0x2A + frame list |
| F14 | per_i2c | c/per_i2c + target model | 400/100 kHz, writes, repeated-START reads, RCONT, stretch, NAKOK, controller_halt + recovery, cmd_complete (src 3) | 0x2A + target memory |
| F15 | per_gpio | c/per_gpio | OE/OUT masked, DATA_IN, sysctrl pulls (pins + gpio_pu/pd), level / edge intr, INTR_TEST, PLIC 4-11 priority, PWM pins 14/15 via PINMUX | 0x2A + pull pins |
| F16 | per_timer | c/per_timer | 4 timers x 4 channels -> events -> PLIC 12/13, start/stop/reset, prescaler, TH range | 0x2A |
| F17 | per_wdt | c/per_wdt (runs twice) | wake-up timer, count on aon clock, bark -> NMI + PLIC 14, petting, bite -> reset + RESET_CAUSE.wdt, REGWEN lock | 0x2A |
| F18 | dir_wb_loader | Wishbone sequence | hold / STATUS bits (core_reset, halted, wdt, wfi), whole ITCM write/read, ITCM_ADDR wrap, release via CTRL, ITCM_DATA ignored/0 while running | no UVM_ERROR |
| F19 | arch_zba_zbb / dir_smepmp | c/ | default build: Zba/Zbb illegal; mseccfg 0 (or absent) + classic PMP rules | 0x2A |
| F20 | dir_por | c/dir_por (runs twice) | RESET_CAUSE por+ext after power-up, W1C, ext only after a pin reset, sysctrl regs reset | 0x2A |
| F21 | dir_clk_switch | c/dir_clk_switch + PWM period | ext clk -> DLL x4 / 8 -> ext, clk_ok, RC osc on | 0x2A + periods 2500/5000/2500 ns +-5 % |
| — | opensky_riscv2_top_sanity_test | directed/dir_csr | TB_SETUP sanity | 0x2A |

Not runnable on the SoC (as opensky_risc): arch Zifencei/Fencei and 19 PMP arch tests that write
their own code region (code in read-only XIP; > 8 KB ITCM).

## What the testbench needs from the RTL
Only the spec ports (no hierarchical references). Plus: the pool behavioural views of the POR /
RC oscillator / DLL in the simulation filelist; sr_wbs at 0x3000_0000 on Wishbone; the boot ROM
strap word at 0x0001_0FFC (= boot_sel) as in opensky_risc; ot_gpio pins 13:8 = result marker;
`qspi_io_oe` = 1 when the controller drives; Ibex boot address 0x0001_0000 (+0x80).

## Open questions (spec ambiguous / spec vs IP) — see the agent report
Zicntr user CSRs (Ibex has none; mcounteren hardwired 0), Smepmp "off" vs Ibex mseccfg,
spi_host NumCS = 4 with a reg top generated for 1 CONFIGOPTS, F11 text (single/dual/quad,
4 x 16 B, registers) vs the EF controller, CLINT rtc_i rate, adv_timer events -> PLIC 12/13
mapping, IDCODE value, DM window access outside debug mode, XIP store behaviour, dm_top
ndmreset_ack / havereset wiring, aon_timer reset domain on a bite, EF douten polarity.
