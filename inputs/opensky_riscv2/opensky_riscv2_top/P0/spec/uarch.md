# opensky_riscv2_top — micro-architecture (P0)

SR-E2: the opensky_risc subsystem rebuilt from CBflow IP-pool IPs. Same source
document, same memory map and same pins as opensky_risc_top (except where a
decision below says otherwise). **IPs are instantiated, parameterised and wrapped,
never edited**; everything written for this design is *glue* (prefix `osr2_`)
or reused opensky_risc RTL (`sr_*`). Clock 25 ns (40 MHz) at the slow corner.

## 1. Decisions (user, 2026-12-03) and deviations from opensky_risc
| # | Item | opensky_risc | opensky_riscv2 |
|---|---|---|---|
| D1 | Core | SR-E1 (own RTL), RV32IMAC | **Ibex v2.1.0** (pool, silicon-proven): RV32IMC; **A extension dropped** (F3) |
| D2 | PMP / U-mode / triggers / HPM | 8 PMP, U, 2 triggers, 4 HPM | same (Ibex PMPNumRegions 8, DbgHwBreakNum 2, MHPMCounterNum 4 x 64 bit) |
| D3 | MUL / DIV timing | 2-cycle MUL, iterative DIV | Ibex RV32MFast: MUL 3-4 cycles, DIV 37 cycles |
| D4 | Bus | AHB-Lite + APB | OBI crossbar (pulp_obi) + TL-UL socket (OpenTitan) + APB (glue bridges) |
| D5 | UART / SPI / I2C / GPIO | own register maps | IP register maps: 16550 (apb_uart), OpenTitan spi_host (NumCS 4) / i2c / gpio (16 of 32 pins used) |
| D6 | Timers | 2 x 32-bit + PWM | apb_adv_timer: 4 x 16-bit, prescaler, 4 PWM channels each (timer 0 / 1 ch 0 -> gpio 14 / 15) |
| D7 | Watchdog | sr_wdt | **ot_aon_timer** (bark irq, bite reset, wake-up timer) on the RC-oscillator clock |
| D8 | PLIC / loader / boot ROM | sr_plic / sr_wbs + sr_wb2apb / sr_bootrom | same RTL reused (no pool IP fits: the pool PLIC clashes with Ibex's ot_prim) |
| D9 | Analog (new) | — | POR (reset), RC osc 16 MHz (aon clock), DLL (optional core clock) |
| D10 | Pulls / pin-mux / clock control | own GPIO block | new `sysctrl` glue block (SystemRDL) |
| D11 | QSPI controller registers | 0x4000_6000 | none (EF XIP controller has no registers): slot reserved, reads 0 |
| D12 | SPI chip selects | 4 from the SPI block | spi_csn[0] from spi_host (pool NumCS = 1, fixed in its register package); spi_csn[3:1] from sysctrl SPI_CS (software CS) — user, 2026-12-03 |
| D13 | User counters | cycle / instret in U-mode via mcounteren | none (Ibex: mcounteren hardwired 0) |
| D14 | QSPI XIP behaviour | single / dual / quad, 4 x 16-byte prefetch | EF controller: quad EBh reads, continuous mode, 16-line x 16-byte cache; stores fault |

## 2. Module tree
```
opensky_riscv2_top                      glue: pins, pad-side muxes, PLIC source wiring
├── u_clkgen    osr2_clkgen             glue: clk_core = clk or DLL/N (glitch-free), clk_aon = RC osc
│   ├── u_dll    digital_pll            pool HARD (caravel_dll): f = div x f_clk
│   ├── u_clkdiv clk_int_div            pool (common_cells)
│   ├── u_clkmux clk_mux_glitch_free    pool (common_cells)
│   └── u_rcosc  sky130_ef_ip__rc_osc_16M  pool HARD (ef_rc_osc_16m)
├── u_rst       osr2_rstctrl            glue: POR / pin / watchdog / ndmreset -> synchronised resets, cause pulses
│   └── u_por    sky130_ef_ip__simple_por  pool HARD (caravel_simple_por)
├── u_core      osr2_ibex               glue wrapper: ibex_core + ibex_register_file_ff + core clock gate
│   └── u_ibex_core ibex_core                     pool (ibex) — instr + data ports are OBI-compatible req/gnt/rvalid
├── u_dtm       dmi_jtag                pool (riscv_dbg) — tck domain, DMI CDC inside
├── u_dm        dm_top                  pool (riscv_dbg) — slave (program buffer / ROM) + SBA master
├── u_xbar      obi_xbar                pool (pulp_obi) — 3 masters x 7 slaves (section 4)
├── u_tcm       osr2_tcm                glue: ITCM (8 macros, fetch port p1 + data port p0) + DTCM (8 macros)
├── u_rom       sr_bootrom              reuse (opensky_risc): 4 KB boot ROM
├── u_xip       osr2_obi2ahb + EF_QSPI_XIP_CTRL_AHBL   glue bridge + pool (ef_qspi_xip_ctrl)
├── u_pbus      osr2_periph             glue: OBI periph slave -> {TL-UL, APB, CLINT} by address
│   ├── u_tlhost tlul_adapter_host      pool (ot_tlul)
│   ├── u_tlsock tlul_socket_1n         pool (ot_tlul) -> SPI, I2C, GPIO, WDT
│   ├── u_spi    spi_host               pool (ot_spi_host, NumCS 4)
│   ├── u_i2c    i2c                    pool (ot_i2c)
│   ├── u_gpio   gpio                   pool (ot_gpio)
│   ├── u_wdt    aon_timer              pool (ot_aon_timer) — clk_i = clk_core, clk_aon_i = clk_aon
│   ├── u_obi2apb osr2_obi2apb          glue bridge -> u_apbdemux
│   ├── u_apbdemux apb_demux            pool (pulp_apb) -> UART, TIMER, sysctrl, PLIC
│   ├── u_uart   apb_uart               pool (pulp_apb_uart)
│   ├── u_timer  apb_adv_timer          pool (pulp_apb_adv_timer)
│   ├── u_sysctrl sysctrl               glue (generated register block)
│   ├── u_plic   sr_plic                reuse (opensky_risc)
│   └── u_clint  clint                  pool (pulp_clint) via osr2_obi2reg (glue)
└── u_wb        sr_wb2apb + sr_wbs      reuse (opensky_risc): management Wishbone -> loader regs + ITCM port
```
Glue also supplies `osr2_prim_bind.sv`: the OpenTitan abstract prims the pool IPs
instantiate (`prim_clock_gating` -> sky130 ICG `sky130_fd_sc_hd__dlclkp`, `prim_flop`,
`prim_buf`, `prim_flop_2sync`, `prim_ram_1p` -> flops) — the generic bindings of the
pool (CBflow-authored, recipes/ot_prim) with the ICG mapped; and `pulp_clock_gating`
(apb_adv_timer) on the same ICG.

## 3. Memory map (unchanged from opensky_risc)
| Base | Size | Target | Path |
|---|---|---|---|
| 0x0000_0000 | 4 KB | debug module (dm_top slave: halt 0x800, exception 0x808) | OBI S0 |
| 0x0001_0000 | 4 KB | boot ROM (reset vector 0x0001_0000 + 0x80) | OBI S1 |
| 0x0200_0000 | 64 KB | CLINT (pulp clint: msip 0x0, mtimecmp 0x4000, mtime 0xBFF8) | OBI S4 -> reg |
| 0x0C00_0000 | 4 MB | PLIC (sr_plic) | OBI S4 -> APB |
| 0x1000_0000 | 8 KB | ITCM (data side; fetch side through S2i) | OBI S2d / S2i |
| 0x2000_0000 | 8 KB | DTCM | OBI S3 |
| 0x4000_0000 + n x 0x1000 | 4 KB each | n = 0 UART (APB), 1 SPI (TL-UL), 2 I2C (TL-UL), 3 GPIO (TL-UL), 4 TIMER (APB), 5 WDT (TL-UL), 6 reserved (reads 0), 7 sysctrl (APB) | OBI S4 |
| 0x8000_0000 | 16 MB | QSPI flash XIP (read / execute) | OBI S5 -> AHB-Lite |
Unmapped addresses: the crossbar's default slave returns an OBI error -> Ibex load /
store / fetch access fault (F8).

## 4. Bus (OBI crossbar, pulp_obi obi_xbar)
- Masters: M0 Ibex instruction, M1 Ibex data, M2 dm_top system-bus access (SBA).
- Instruction fetches to the ITCM bypass the crossbar: an obi_demux in front of M0 sends ITCM
  fetches straight to the TCM fetch port (p1); everything else goes through the crossbar
  (the crossbar has one address map for all masters, so it cannot steer the ITCM by master).
- Slaves: S0 DM, S1 ROM, S2i ITCM fetch (instruction master only), S2d ITCM data, S3 DTCM,
  S4 peripherals, S5 XIP; default = error.
- Ibex instr / data interfaces are req / gnt / rvalid / err — OBI A/R channels map 1:1
  (osr2_ibex adapts names; no logic).
- Arbitration: round-robin per slave (xbar). The Wishbone loader writes the ITCM through
  sr_wbs ld_* into osr2_tcm port p0, only while the core is held in reset (CTRL[0]), so it
  needs no xbar port (same as opensky_risc).
- Contracts: one outstanding transaction per master per slave in P0 (Ibex issues at most 2);
  TCM read data 1 cycle after the grant (no extra register in P0; the P3 timing register can
  return later if timing needs it); periph path adds 1-2 cycles (bridges).

## 5. Clocks and resets
| Domain | Source | Users |
|---|---|---|
| clk_core | `clk` pin (default) or DLL clockp[0] / CORE_DIV through clk_mux_glitch_free (sysctrl CLKCTRL) | everything but below |
| clk_aon | RC osc 16 MHz (`u_rcosc/dout`, enable = sysctrl RCOSC_EN, reset 1) | aon_timer AON part |
| tck | `tck` pin | dmi_jtag TAP (CDC to clk_core inside riscv_dbg) |
- DLL reference = the `clk` pin; f_dll = DLL_DIV x f_clk (e.g. 10 MHz x 16 = 160 MHz, / 4 = 40 MHz).
  The switch to the DLL happens only after software enables it and waits (clk_ok).
- Resets (osr2_rstctrl, all synchronous de-assertion):
  - por_n = simple_por porb_l (async assert) — resets everything incl. sysctrl reset cause, DM, aon domain;
  - sys_rst = por | pin reset | aon_timer bite (aon_timer_rst_req_o, a 16-cycle pulse) | dm ndmreset — core + peripherals;
  - aon reset (aon_timer always-on part) = sys_rst synchronised to clk_aon: the bite's own reset clears the sticky bite request, so the watchdog can bite again;
  - sysctrl (reset cause, clock setup) = por | pin reset only: survives watchdog / debug resets;
  - the core clock select is forced to the external clock while dm_rst (POR asserts it asynchronously), so a DLL selection cannot stop the clock before reset;
  - core_rst = sys_rst | sr_wbs core_hold (loader) ;
  - dm_rst = por | pin reset (debug survives ndmreset);
  - TAP reset (dmi_jtag trst_ni) = dm_rst | dbg_disable, asserted asynchronously and released
    synchronously to tck (top-level rstgen u_trst_sync, 2 tck edges; 2026-12-06, from the
    structural CDC completeness check: the release was asynchronous to tck). A debugger
    clocks TMS=1 at startup, so the TAP leaves reset into Test-Logic-Reset;
  - reset-cause pulses -> sysctrl RESET_CAUSE (por / ext / wdt / ndm).

## 6. Interrupts
- Ibex `irq_software_i` = CLINT msip, `irq_timer_i` = CLINT mtip, `irq_external_i` = PLIC MEI,
  `irq_nm_i` = aon_timer `nmi_wdog_timer_bark_o` (watchdog bark as NMI); `irq_fast_i` = 0.
- PLIC sources (as opensky_risc): 1 UART, 2 SPI (spi_event | error), 3 I2C (OR of all i2c
  interrupts), 4-11 GPIO[0..7] (ot_gpio intr_gpio_o[7:0]), 12-13 timer 0 / 1 (adv_timer
  events), 14 watchdog bark (also NMI), 15 reserved (no QSPI interrupt), 16 `ext_irq` pin.
- Interrupt latency follows Ibex (F9 bound updated in the spec after measurement).
- Wiring details: adv_timer event 0 -> PLIC 12, event 1 -> 13; CLINT rtc_i = clk_core / 2;
  JTAG IDCODE 0x1000_0001; boot ROM entry 0x0001_0080 (words 0-31 = trap table at the Ibex
  mtvec base), strap word 0x0001_0FFC; Wishbone loader window 0x3000_0000 (harness decode).

## 7. Debug
dmi_jtag (tck domain) -> DMI -> dm_top (clk_core). dm_top debug_req -> Ibex debug_req_i;
ndmreset -> osr2_rstctrl; `dbg_disable` gates the TAP (TDO held, tdo_oe 0) and debug_req.
Ibex DmHaltAddr 0x800 / DmExceptionAddr 0x808 (DM at 0x0000_0000).

## 8. Pins
As opensky_risc_top, except: spi_csn[3:0] from spi_host cio_csb_o; GPIO pins = ot_gpio
cio_gpio[15:0] (bits 31:16 unused), pulls + PWM mux from sysctrl; I2C open-drain from ot_i2c
cio_*_en_o; QSPI from the EF controller; new analog supply pins VDDA / VSSA (3.3 V) for the
POR (vdd3v3) and RC oscillator (avdd) — power pins in the LEF / UPF domain PD_ANA, not signals.

## 9. Glue blocks (written for this design)
| Module | Function |
|---|---|
| osr2_ibex | ibex_core + ibex_register_file_ff, parameters per spec, OBI port naming |
| osr2_tcm | 16 SRAM macros, address decode [12:10], byte masks, fetch on p1, data on p0, loader on p0 |
| osr2_periph | address split S4 -> TL-UL host / APB bridge / CLINT reg bridge; error on reserved |
| osr2_obi2apb, osr2_obi2ahb, osr2_obi2reg | protocol bridges (1 outstanding, error mapping) |
| osr2_clkgen, osr2_rstctrl | clock source / divider / mux wiring, reset synchronisers + cause |
| sysctrl | generated register block (sysctrl_regs.rdl) + pin outputs |
| osr2_prim_bind | OpenTitan abstract prim + pulp_clock_gating bindings to sky130 cells |

## 10. Assertions (osr2_*_sva.sv)
OBI handshake stability (req held until gnt, one rvalid per granted request), TL-UL
a_valid / d_valid stability (OpenTitan tlul assertions bound in sim), APB setup/access,
clock mux select changes only when the mux reports done, reset synchronisers release on
the clock edge, no TCM access while the loader owns p0 except the loader.

## 11. Verification (DV reuse)
- ISA: riscv-arch-test on Ibex (RV32IMC + Zicsr + PMP), Spike reference — as opensky_risc.
- SoC firmware tests: opensky_risc's tb/sw/soc harness (build_soc.py, GPIO result marker)
  with drivers rewritten for the IP register maps (16550, OpenTitan spi_host / i2c / gpio /
  aon_timer, adv_timer, pulp clint); same test names per feature.
- Analog: behavioural models of POR (delay), RC osc (16 MHz) and DLL (div x ref) in simulation.

## 12. Risks
- Ibex timing at 25 ns on sky130 hd: the pool qualification reports 19 MHz (unbuffered,
  pessimistic); OpenTitan-class Ibex usually closes ~50 MHz in similar nodes — first SYNTH +
  rtl-timing analysis decides; options without IP edits: WritebackStage / BranchTargetALU
  parameters, RV32MSlow, a register stage in osr2_tcm.
- Analog macros in a flat digital macro: placement near the edge, PD_ANA supply routing,
  RC osc / POR guard rings — floorplan step.
- spi_host / i2c / gpio register maps differ from opensky_risc: firmware drivers rewritten.
