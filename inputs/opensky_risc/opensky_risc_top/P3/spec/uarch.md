# SR-E1 micro-architecture (draft for approval)

Block `opensky_risc_top` (top = <project>_top; design name SR-E1), project `opensky_risc`, SKY130 (`sky130_fd_sc_hd`), opensky library
(base tag OSS4, SRAM macro `sky130_sram_1kbyte_1rw1r_32x256_8`). Source: the
internal design specification of 2026-11-28; block spec `spec/opensky_risc_top.spec.yaml`;
decisions in `questions.md`.

## 1. Deviations from the source spec (need your OK)
| # | Spec says | This design | Why |
|---|---|---|---|
| D1 | 4 x 2 KB OpenRAM macros per TCM (2.3 mm², outline <= 3.0 mm²) | 8 x 1 KB macros per TCM, 16 in total = 3.05 mm² of macros | opensky library only carries the 1 KB macro (your instruction). The 3.0 mm² outline cannot hold; the floorplan step sets the real outline (still far inside the 10.3 mm² Caravel user area) |
| D2 | ITCM second (read) port used by the debug module and the Wishbone loader | ITCM read port (p1) = instruction fetch; rw port (p0) = everything else (core loads / stores to ITCM, Wishbone loader, debug system-bus access) | loading needs a write, and the macro's second port is read-only |
| D3 | "1-cycle" TCMs | the macro is synchronous-read: address in one cycle, data the next. Fetch: address from the next-PC mux, data in ID. Data: read address straight from the EX adder, data in MEM. Stores write from MEM | this is what the 5-stage split in the spec assumes (TCM read to load data is listed as a critical path) |
| D4 | — | a load in EX while a store sits in MEM waits 1 cycle (the store must reach the SRAM before the read) | SRAM read and write on the same port; no store-to-load bypass |
| D5 | LibreLane, GF180 | CBflow OpenROAD flow, SKY130 only | opensky flow |
| D6 | RISCOF + Sail, riscv-dv, riscv-formal, OpenOCD | arch tests as signature compares against Spike; directed tests; SymbiYosys protocol / invariant proofs | tools in the container |

## 2. Parameters (top `opensky_risc_top`)
| Parameter | Default | Meaning |
|---|---|---|
| `USER_MODE` | 1 | U-mode present (misa.U) |
| `ZBA_ZBB` | 0 | Zba + Zbb |
| `SMEPMP` | 0 | mseccfg (MML / MMWP / RLB) |
| `FAST_MUL` | 1 | 1 = 2-cycle 33x33 multiplier, 0 = 32-cycle iterative |
| `TCM_WAIT` | 0 | 1 = one wait state on TCM data access |
| `JTAG_IDCODE` | 32'h1000_0001 | DTM IDCODE |
| `MVENDORID` / `MARCHID` / `MIMPID` | 0 / 0 / 1 | machine info CSRs |
TCM size is fixed at 8 KB by the 16 macro instances of the block spec.

## 3. Module tree
```
opensky_risc_top            top: reset control, straps, pin wiring, macro instances
├── sr_core                 CPU
│   ├── sr_if               PC, next-PC mux, static predictor (in ID), 2-entry prefetch buffer
│   ├── sr_rvc              aligner + compressed expander
│   ├── sr_decode           decoder, immediate gen
│   ├── sr_regfile          31 x 32 flops, 2R1W
│   ├── sr_alu              add / sub / shift / logic / compare (+ Zba / Zbb when enabled)
│   ├── sr_muldiv           multiplier (EX + MEM) and radix-2 non-restoring divider
│   ├── sr_lsu              load / store unit, AMO sequencer, reservation register
│   ├── sr_pmp              8-region match (2 instances: fetch, data)
│   ├── sr_csr              CSRs, trap / mret / dret logic, counters, triggers
│   └── sr_hazard           forwarding selects, stalls, flushes
├── sr_bus                  address decode, master mux (data > debug SBA > fetch), AHB-Lite to slaves, error slave
├── sr_tcm_if (x2)          macro select / mux for ITCM and DTCM (8 macros each)
├── sr_bootrom              4 KB synchronous ROM from a hex file
├── sr_clint                msip, mtimecmp, mtime, tick divider
├── sr_plic                 16 sources, 7 priorities, threshold, claim / complete
├── sr_ahb2apb              AHB-Lite to APB4 bridge, 8 selects
├── sr_uart / sr_spi / sr_i2c / sr_gpio / sr_timer / sr_wdt        APB peripherals (generated register blocks)
├── sr_qspi                 flash controller: APB registers + AHB XIP read port
├── sr_dm                   debug module (clk domain): dmcontrol / dmstatus / abstract / progbuf / SBA
├── sr_dtm                  JTAG TAP + DTM (tck domain) and the DMI request / response CDC
└── sr_wbs                  Wishbone slave: control / status + ITCM loader
```
Each APB peripheral, CLINT, PLIC and the Wishbone block has its own SystemRDL
file and generated register block (PeakRDL); no hand-written register decoders.
CSRs are architectural state inside `sr_csr`, not a bus register block.

## 4. Pipeline
Single issue, in order, 6 stages (P3; 5 up to P1: ID and RR were one stage). One
instruction per stage; every stage register has a valid bit.

| Stage | Work | Timing-critical content |
|---|---|---|
| IF | next-PC mux -> ITCM p1 address / AHB fetch request; PMP fetch check on the PC | PC mux, ITCM address |
| ID | prefetch buffer + aligner, RVC expand, decode, static prediction (JAL and backward branches redirect from here), interrupt / fetch-fault tagging | aligner + decode |
| RR (P3) | register-file read from the registered instruction (write-first bypass of the WB result; a CSR result is not bypassed: the reader waits one cycle) | regfile read mux |
| EX | operand forwarding, ALU, branch compare + redirect, JALR target, multiplier stage 1, divider (holds the pipe), CSR read, DTCM / ITCM-data read address | forwarding mux -> adder -> SRAM address |
| MEM | load data capture, store write, AHB data access (holds the pipe), AMO read-modify-write, PMP data check, multiplier stage 2. P3: a TCM load takes two cycles (the read data is registered next to the macros) | registered TCM data -> align / sign-extend -> register |
| WB | register-file write, CSR write, trap / interrupt / mret / dret / debug entry, retire (RVFI under `ifdef RVFI`) | — |

**Forwarding:** EX operands from the EX/MEM register (ALU results) and the
MEM/WB register (ALU, load, multiply, CSR results). The register file is
write-first (WB write visible to an ID read in the same cycle).

**Stalls**
| Condition | Penalty |
|---|---|
| load in EX/MEM, dependent instruction next | 1 cycle (P3: 2 for a TCM load; every TCM load takes 2 cycles in MEM) |
| MUL in EX/MEM, dependent instruction next | 1 cycle |
| CSR read in EX/MEM, dependent instruction next (P1) | 2 cycles (no CSR read data in the forwarding mux) |
| DIV / REM | pipe held until done: 3 + number of significant quotient bits, max 35 (P1: + operand-prep cycle; P3: + abs cycle, and divide by zero / overflow go through the divider: 3 cycles) |
| CSR result read by the next instruction in RR (P3) | 1 cycle |
| load in EX while a store is in MEM (D4) | 1 cycle |
| AHB data access (peripheral, boot ROM, XIP data) | pipe held: 2 cycles AHB, + 2 through the APB bridge (P3: + 3, registered read data) |
| AMO | 2 bus transactions, bus locked between them |
| fetch not ready (XIP miss, AHB fetch) | bubbles until data arrives |
| CSR write, mret, FENCE.I, WFI in the pipe | later instructions refetched after it retires (flush from WB) |

**Control flow**
| Event | Redirect from | Bubbles (P0 → P1 → P3) |
|---|---|---|
| JAL, backward conditional branch (predicted taken) | ID | 1 → 3 → 4 |
| branch mispredict (either direction) | EX | 2 → 4 → 6 |
| JALR | EX | 2 → 4 → 6 |
| trap, interrupt, mret, dret, FENCE.I, CSR-write refetch | WB | 4 → 6 → 8 |

P1: every redirect is registered (+1) and fetch data passes the prefetch
buffer before ID (+1); see section 14. P3: the ITCM answers two cycles after the
request (+1 per redirect) and RR sits between ID and EX (+1 for EX / WB redirects);
see section 15.

**Traps** are collected along the pipe (fetch fault / illegal / ecall / ebreak in
ID, misaligned and access faults in MEM) and taken in WB, oldest first, so they
are precise. Interrupts are attached to the instruction in ID when
`mip & mie` and the global enable allow it; that instruction does not execute
and its PC goes to `mepc`. Not attached while a DIV or bus access holds the pipe
(taken as soon as it releases).

## 5. Memory system
### 5.1 TCM port use (cycle contract)
| Macro port | Cycle n (address phase) | Cycle n+1 |
|---|---|---|
| ITCM p1 (r) | `csb1=0`, `addr1 = next_pc[12:2]` when the next PC is in ITCM and IF advances | `dout1` -> prefetch buffer / aligner |
| ITCM p0 (rw) | data-side read or write (core MEM-stage store, EX-stage load address, Wishbone loader while the core is held in reset, debug SBA while no core access) | `dout0` -> load data |
| DTCM p0 (rw) | EX: read address (`csb0=0, web0=1`); MEM: store (`web0=0`, `wmask0` = byte enables) | `dout0` -> load data in MEM |
| DTCM p1 (r) | `csb1 = 1` always | — |
Address bits [12:10] select 1 of 8 macros (registered select for the read mux);
`csb` is asserted only for the selected macro and only on a real access. A PMP
or alignment fault found in MEM blocks the store; a faulted load has no side
effect.

### 5.2 Address map (source spec section 4)
| Base | Size | Region | Reached by |
|---|---|---|---|
| 0x0000_0000 | 4 KB | debug module (program buffer, debug-mode only; access fault otherwise) | AHB |
| 0x0001_0000 | 4 KB | boot ROM (reset vector) | AHB, read / execute |
| 0x0200_0000 | 64 KB | CLINT | AHB |
| 0x0C00_0000 | 4 MB | PLIC | AHB |
| 0x1000_0000 | 8 KB | ITCM | native |
| 0x2000_0000 | 8 KB | DTCM | native |
| 0x4000_0000 + n x 0x1000 | 4 KB each | UART0, SPI0, I2C0, GPIO, TIMER, WDT, QSPI registers (n = 0..6) | AHB -> APB |
| 0x8000_0000 | 16 MB | QSPI flash XIP | AHB, read / execute |
Anything else: AHB error -> instruction / load / store access fault. Stores to
read-only regions and execution from non-executable regions also fault.

### 5.3 System bus
One AHB-Lite bus, 32-bit, one transfer at a time. Three requesters with fixed
priority: core data port > debug system-bus access > core fetch port. The
default slave answers a 2-cycle ERROR. AMO and LR / SC only on the TCMs;
elsewhere they fault (source spec).

## 6. CSRs, privilege, PMP
- CSR list: exactly the table of the source spec (section 2). Unimplemented CSR
  numbers, writes to read-only CSRs and M-mode CSRs from U-mode raise illegal
  instruction. `misa` is read-only 0x4010_1105 (U bit cleared when `USER_MODE=0`).
- `mstatus`: MIE, MPIE, MPP (M / U only), MPRV, TW. `mtvec`: direct and vectored.
- Counters: `mcycle`, `minstret` 64-bit; `mhpmcounter3-6` 64-bit with
  `mhpmevent3-6` selecting one of: 0 none, 1 branch, 2 branch mispredict,
  3 load-use stall, 4 trap, 5 interrupt, 6 mul/div, 7 bus wait cycle. The event
  list is not in the source spec (proposed).
- PMP: 8 entries, G = 0, OFF / TOR / NA4 / NAPOT, lock bit, M-mode enforced on
  locked entries, MPRV honoured for data. Two parallel match units (fetch on the
  PC in IF, data on the registered address in MEM). Lowest-numbered matching
  entry wins; an access must lie wholly inside the entry.
- WFI: holds fetch until an interrupt is pending (taken or not); illegal in
  U-mode when TW = 1.

## 7. Interrupts
- CLINT at standard offsets: `msip` 0x0000, `mtimecmp` 0x4000 / 0x4004, `mtime`
  0xBFF8 / 0xBFFC, plus `tickdiv` 0xC000 (reset 50: 1 MHz tick from 50 MHz).
  `mtime` counts tick enables on `clk`.
- PLIC at standard offsets: priority[1..16] 0x0004.., pending 0x1000, enable
  0x2000, threshold 0x20_0000, claim / complete 0x20_0004. 3-bit priority (0 =
  never, 7 levels), one context (M). Sources: 1 UART, 2 SPI, 3 I2C, 4-11
  GPIO[0..7], 12-13 timer 0 / 1, 14 watchdog, 15 QSPI, 16 `ext_irq` pin.
  Level-sensitive gateways.
- Priority MEI > MSI > MTI. Latency target <= 6 cycles from the interrupt at the
  core to the first handler instruction in ID (vectored mode, ITCM handler).

## 8. Debug (RISC-V External Debug 0.13.2)
- `sr_dtm` (tck domain): TAP with IDCODE, BYPASS, DTMCS, DMI; 7-bit DMI address.
  `dbg_disable = 1` forces BYPASS for every instruction.
- **Clock crossing (the only one in the block):** DMI request and response each
  cross as a 41-bit / 34-bit data bundle held stable, with a toggle handshake
  through 2-flop synchronisers (req: tck -> clk, ack: clk -> tck). Declared
  asynchronous in the SDC with a max-delay on the bundles. All pad inputs
  (UART RX, SPI MISO, I2C, GPIO, QSPI IO, ext_irq, straps) pass 2-flop
  synchronisers.
- `sr_dm` (clk domain): dmcontrol (haltreq, resumereq, ndmreset, dmactive),
  dmstatus, hartinfo, abstractcs, command, data0, progbuf0-1, sbcs, sbaddress0,
  sbdata0. One hart.
- Halt: the core enters debug mode at an instruction boundary (WB), `dpc` /
  `dcsr.cause` set, pipeline empty. Causes: haltreq, single step, ebreak (per
  `dcsr.ebreakm / ebreaku`), trigger, reset-halt.
- Abstract "access register": GPRs and CSRs read / written directly through a
  debug port on the register file / CSR unit while halted (no instruction
  execution). `postexec` runs the program buffer: the halted core fetches
  progbuf0, progbuf1 and an implicit ebreak from 0x0000_0000 in debug mode, then
  parks again. Exceptions in the program buffer set `cmderr = 3`.
- Triggers: 2 x `mcontrol` (type 2): execute-address match, or load / store
  address match; action = enter debug mode or breakpoint exception; timing =
  before.
- `ndmreset` resets core, bus and peripherals; not `sr_dm` / `sr_dtm`.

## 9. Peripherals (register maps are proposals: not in the source spec)
All registers 32-bit, offsets in the 4 KB page, reset 0 unless noted.

**UART0 (0x4000_0000)** 16550-style subset, 8N1 / parity / 1-2 stop, 8-byte FIFOs
| Off | Name | Fields |
|---|---|---|
| 0x00 | RBR / THR (DLL when LCR.DLAB) | rx data (read pops) / tx data (write pushes) |
| 0x04 | IER (DLM when LCR.DLAB) | [0] rx available, [1] tx empty, [2] line status |
| 0x08 | IIR (r) / FCR (w) | IIR: [0] none pending, [3:1] id; FCR: [0] enable, [1] rx clear, [2] tx clear, [7:6] rx trigger 1 / 2 / 4 / 6 |
| 0x0C | LCR | [1:0] word length 5-8, [2] stop, [3] parity en, [4] even, [7] DLAB |
| 0x14 | LSR (r) | [0] data ready, [1] overrun, [2] parity err, [3] framing err, [5] THR empty, [6] tx idle |
16x oversampling; baud = clk / (16 x divisor) (3.125 Mbaud max at 50 MHz).

**SPI0 master (0x4000_1000)**
| Off | Name | Fields |
|---|---|---|
| 0x00 | CTRL | [0] enable, [1] CPOL, [2] CPHA, [3] LSB first, [5:4] frame 8 / 16 / 32, [9:8] chip select, [10] hold CS between frames |
| 0x04 | DIV | [15:0]: SCK = clk / (2 x (DIV + 1)) |
| 0x08 | TXDATA (w) | push to the 8-entry TX FIFO |
| 0x0C | RXDATA (r) | pop from the 8-entry RX FIFO |
| 0x10 | STATUS (r) | [0] busy, [1] tx full, [2] tx empty, [3] rx full, [4] rx empty |
| 0x14 | IE | [0] tx empty, [1] rx not empty, [2] rx overflow |
| 0x18 | IP (W1C) | same bits |

**I2C0 master (0x4000_2000)**
| Off | Name | Fields |
|---|---|---|
| 0x00 | CTRL | [0] enable, [1] interrupt enable |
| 0x04 | DIV | [15:0]: SCL = clk / (4 x (DIV + 1)) |
| 0x08 | CMD (w, single pulse) | [0] start, [1] stop, [2] read, [3] write, [4] nack on read |
| 0x0C | TXDATA | byte to send |
| 0x10 | RXDATA (r) | byte received |
| 0x14 | STATUS | [0] busy, [1] transfer in progress, [2] rx ack (0 = acked), [3] arbitration lost (W1C), [4] done (W1C, irq) |
SCL low stretched by the slave is honoured (the master samples `scl_i`).

**GPIO (0x4000_3000)**
| Off | Name | Fields |
|---|---|---|
| 0x00 | IN (r) | [15:0] synchronised pins |
| 0x04 | OUT | [15:0] |
| 0x08 | OE | [15:0] |
| 0x0C | PU | [15:0] pull-up |
| 0x10 | PD | [15:0] pull-down |
| 0x14 | IE | [7:0] interrupt enable, pins 0-7 |
| 0x18 | ITYPE | [7:0] 0 level, 1 edge |
| 0x1C | IPOL | [7:0] 0 low / falling, 1 high / rising |
| 0x20 | IP (W1C for edge) | [7:0] |
| 0x24 | PINMUX | [0] gpio[14] = PWM0, [1] gpio[15] = PWM1 |

**TIMER (0x4000_4000)**, n = 0, 1 at 0x00 + n x 0x20
| Off | Name | Fields |
|---|---|---|
| +0x00 | CTRL | [0] enable, [1] one-shot, [2] PWM enable, [3] interrupt enable |
| +0x04 | PRESCALE | [15:0]: count rate = clk / (PRESCALE + 1) |
| +0x08 | COUNT | [31:0] (writable) |
| +0x0C | RELOAD | [31:0] period: counter wraps to 0 after RELOAD |
| +0x10 | CMP | [31:0]: PWM high while COUNT < CMP; match sets IP |
| +0x14 | IP (W1C) | [0] compare match, [1] wrap |

**WDT (0x4000_5000)**
| Off | Name | Fields |
|---|---|---|
| 0x00 | CTRL | [0] enable, [1] window mode, [2] interrupt before reset (at half count) ; writable only after KEY unlock |
| 0x04 | LOAD | [31:0] timeout in clk cycles |
| 0x08 | WINDOW | [31:0]: in window mode a kick while COUNT > WINDOW resets |
| 0x0C | COUNT (r) | [31:0] down counter |
| 0x10 | KEY (w) | 0x5AFE_C0DE unlocks CTRL / LOAD / WINDOW for one write; 0xFEED_D06 kicks |
| 0x14 | STATUS | [0] reset cause = watchdog (sticky, W1C; survives the watchdog reset) |
Expiry asserts the subsystem reset for 16 cycles (core, bus, peripherals; not
the debug module, not STATUS[0]).

**QSPI (0x4000_6000 registers, 0x8000_0000 XIP)**
| Off | Name | Fields |
|---|---|---|
| 0x00 | CTRL | [0] XIP enable (reset 1), [2:1] line mode 0 single / 1 dual / 2 quad (reset 0), [7:4] dummy cycles (reset 0), [15:8] read command (reset 0x03), [16] 4-line address |
| 0x04 | DIV | [7:0]: SCK = clk / (2 x (DIV + 1)), reset 0 (25 MHz) |
| 0x08 | STATUS (r) | [0] busy, [1] buffer hit on the last access |
| 0x0C | IE / 0x10 IP | [0] manual transfer done |
| 0x14 | MANUAL | [7:0] tx byte, [8] start, [9] keep CS; with XIP disabled: byte-wise flash commands (write enable, erase, program, read ID) |
| 0x18 | MANUAL_RX (r) | [7:0] |
XIP: 4 lines x 16 bytes prefetch buffer (4 tags, round-robin replace); a miss
reads 16 bytes from the 16-byte-aligned address; AHB waits until the word is in
the buffer. FENCE.I does not flush it (flash contents are not written through
XIP); a manual transfer does.

**Wishbone slave (`sr_wbs`)**, word offsets on `wbs_adr_i[7:0]`
| Off | Name | Fields |
|---|---|---|
| 0x00 | CTRL | [0] core reset hold (reset value 0: the core boots by itself) |
| 0x04 | STATUS (r) | [0] core in reset, [1] halted (debug), [2] watchdog reset seen, [3] WFI |
| 0x08 | ITCM_ADDR | [12:2] word address, auto-increment on each ITCM_DATA access |
| 0x0C | ITCM_DATA | write / read one ITCM word; only while CTRL[0] = 1, otherwise ack with no effect (read 0) |

## 10. Reset
`reset` (pin) -> everything. `core_rst = reset | wdt_rst | dm.ndmreset |
wbs.hold` -> core; `sys_rst = reset | wdt_rst | dm.ndmreset` -> bus and
peripherals. All synchronous, active high. Reset PC = 0x0001_0000. Boot ROM:
set `mtvec` to a ROM trap loop, then jump to 0x8000_0000 (`boot_sel = 0`) or
0x1000_0000 (`boot_sel = 1`); `boot_sel` is readable through a boot ROM-mapped
status word at 0x0001_0FFC.

## 11. Assertions (immediate, `$past`)
- AHB master: HTRANS / HADDR / HWRITE / HSIZE stable while HREADY is low; no
  transfer starts while one is pending.
- APB bridge: PSEL before PENABLE, signals stable through the access phase,
  one select at a time.
- TCM: at most one macro `csb0` (and one `csb1`) low per TCM; never a write with
  a fault flagged; no p0 access from two requesters in one cycle.
- Pipeline: a stage's valid payload is unchanged while it is stalled; x0 never
  written; at most one redirect source wins per cycle with WB > EX > ID;
  a trap in WB kills every younger stage.
- Privilege: `mstatus.MPP` never holds a non-implemented mode; debug mode only
  entered at WB.
- PLIC: a claimed source stays masked until completed. FIFOs: no push when full,
  no pop when empty.
- DMI CDC: the data bundle is stable while its request toggle is unacknowledged.

## 12. Verification plan (independent oracle)
| Layer | Oracle | Covers |
|---|---|---|
| ISA | riscv-arch-test sources assembled with the container's GCC; signatures compared against Spike | F1-F6 (and F19 in a second build) |
| Directed core | self-checking assembly programs written by a separate agent from the spec only | hazards, mul / div corners, atomics, traps, PMP, counters, interrupt latency |
| Peripherals | separate agent: bus-functional models (UART, SPI slave, I2C slave, QSPI flash) + self-checking tests per block spec | F9, F11-F18 |
| Debug | JTAG driver model in the testbench: halt, step, abstract, progbuf, SBA, triggers | F10 |
| System | boot ROM -> XIP -> copy to ITCM -> UART "hello" | F8, F11 |
| Formal | SymbiYosys on the section 11 properties, per module | protocols, invariants |
The gate tooling is single-clock; `sr_dtm` and the CDC get a separate two-clock
simulation and then the RTL_CDC flow.

## 13. Build order
1. `sr_core` + TCMs + bus skeleton: arch tests (I, M, A, C, Zicsr, privilege).
2. PMP, counters, CLINT, PLIC.
3. APB bridge and peripherals, each with its own block spec, register RDL and gates.
4. QSPI XIP and boot ROM; system boot test.
5. Debug module and DTM.
6. Wishbone slave, top integration, full gate run, then RTL_SPEC / RTL_LINT / RTL_CDC / UPF_CHECK.

## 14. P1 timing changes
P0 placed at -68 ns setup WNS against the 20 ns clock (ss 1.60 V 100 C). Synthesis
was already delay-driven (ABC `&nf` maps for the best delay; a delay target only
trades delay back for area), so the fixes are in the RTL. Analysis: the P0 / P1
RTL synthesized with the hierarchy kept (`read_slang --keep-hierarchy`, the flow's
dont-use cells), buffered with OpenROAD and timed with OpenSTA, paths reported per
module (`workarea/opensky_risc_top/timing_p0`, `timing_p1`).

| # | P0 path (worst) | P1 change |
|---|---|---|
| 1 | PLIC claim candidate: 16-step serial priority scan (23 ns) -> CLAIM read data | 4-level compare tree, candidate registered from the next-state pending bits (`best_q`); claim reads see the candidate of the current pending bits |
| 2 | APB / PLIC read data -> bus fetch response mux -> fetch -> decode | fetch response mux covers only the executable slaves (debug module, boot ROM, XIP) |
| 3 | fetch response -> RVC -> decode -> redirect -> next fetch address -> bus, same cycle | redirect registered (`redir_q`); fetch drops what it delivers in the cycle the redirect arrives |
| 4 | TCM macro output (driven after the falling clock edge: half a cycle left) -> aligner -> RVC -> decode -> target adder | no flow-through: ID reads the 3-entry prefetch buffer only (one word per cycle sustained) |
| 5 | EX branch compare -> `id_fire` -> ID -> EX enables | `id_fire` does not wait for an EX redirect; the instruction that entered EX in that cycle is squashed next cycle (`ex_sq_q`) |
| 6 | CSR read (WB) -> forwarding -> ALU / multiplier / divider / fast-read address | no CSR read data in the forwarding mux; a consumer waits one cycle and takes the value into its held operand |
| 7 | `csr_illegal` (WB decode) -> trap / flush -> MEM request -> completion | CSR legality checked in MEM (`sr_csr` check port, one shared `csr_ill` function) and registered into WB; every state it reads changes only through a pipe-flushing instruction |
| 8 | data PMP (8 range compares, MEM) -> request / completion -> `ex_advance` -> stage enables | data PMP in EX on the address adder, registered into MEM; PMP / privilege changes flush the pipe |
| 9 | MEM completion -> `ex_advance` -> fast-read request -> TCM | the fast read no longer waits for MEM: a TCM read repeats while the pipe is held (no side effect; never with a store / AMO write in MEM) |
| 10 | 32-bit adders mapped as ripple-carry chains of majority cells (ABC restructures prefix adders for area) | `sr_add`: Kogge-Stone with (* keep *) prefix levels (log2 W levels; 32-bit 3.9 ns vs 12.6 ns) for the ALU add / subtract (SLT from the carry), branch compare and target, ID target, product sum; proven equal to a + b + ci (SAT, W = 13 / 32 / 33) |
| 11 | multiplier 33 x 18 + 33 x 16 in EX, each with its carry-propagate adder (47 cells) | `sr_mul`: 34 partial-product rows, 8 levels of 3:2 compressors to a carry-save pair in EX; MEM adds the pair (`sr_add`, 66 bits); still 2 cycles; checked against the signed product on 1,000,144 operand pairs |
| 12 | divider start: negate + leading-zero count + normalising shift behind the forwarding mux | prep cycle: |a| / |b| registered at start, count and shift on the registered value (+1 cycle per divide) |
| 13 | HPM event (MEM completion) -> 64-bit counter increment | events registered; counters count one cycle later |
| 14 | QSPI XIP tag compares -> `hreadyout` -> bus -> MEM completion / fetch | line match registered from `haddr` in the address phase (re-checked while a line read is in progress: a miss answers one cycle later) |

Interrupt latency (section 7 target <= 6 cycles from the interrupt at the core to
the first handler instruction in ID): the instruction in ID takes the interrupt
(cycle 0), traps in WB (3), the registered redirect reaches fetch (4), the ITCM
answers (5), the handler's first instruction is in ID (6): at the target (P0: 4).

P1 hierarchical analysis (ss 1.60 V 100 C, no wires): WNS -47.45 ns (P0) -> -6.8 ns
with the remaining paths on nets the analysis leaves unbuffered (register-file
read select, stage enables, reset); placement buffers them (P1 SYNTH / FP / PNR
runs give the placed numbers).

## 15. P3 timing changes
P1 after place and route (floorplan J1, ECO1 repair, corrected async SDC) missed setup by
4.9 ns at ss 1.60 V −40 °C on the 20 ns clock (1,470 endpoints); hold, slew and capacitance
were clean. The macros sit at the die edge, so routed wires add about 5–6 ns to every
path that crosses the die. The P3 changes register the paths that cross it and split the
deepest stage (analysis budget: 12.5 ns of logic at ss −40 °C).

| # | P1 path | P3 change | Cost |
|---|---|---|---|
| A | fetch buffer → aligner / RVC expand → decode → register-file read (32:1 mux on 280+ select loads) → EX operand register, one cycle | ID decodes; **RR** (new stage) reads the register file from the registered instruction. EX forwarding is unchanged: an RR reader sees a WB write on the bypass, then MEM / WB forwarding in EX | +1 bubble on EX / WB redirects |
| B | TCM macro output (after the falling edge: half a cycle) → TCM mux → bus → core load align / fetch buffer, across the die | read data registered in `sr_tcm_if` next to the macros; the bus delays its TCM response flags one cycle; fetch: 3 requests outstanding, 4-entry buffer (one word per cycle sustained); the fetch error response and AHB fetches are ordered behind ITCM responses | TCM load 2 cycles in MEM, load-use 2; fetch +1 per redirect; Wishbone ITCM read 2 wait states |
| C | one `sys_rst` flop / one `core_rst` flop driving every reset in the chip | one registered copy per block (`rst_<block>`, `rst_core`; same equation and cycle), each in its own `(* keep *) always_ff` (yosys merges identical flops otherwise) | none |
| D | WB `rd` field → 31 write decoders → 992 register-file flops; WB CSR read data → register-file bypass → operand | write enables decoded one-hot in MEM and registered (`wb_rd_oh`); the bypass carries the registered WB result only (CSR results: RR waits one cycle) | 1 cycle for a CSR result read by the next instruction |
| E | APB / CLINT / PLIC read data and PREADY → AHB → core completion → stage enables; divider start and divide-by-zero / overflow compare behind the forwarding mux, in the EX stall logic | APB bridge registers PRDATA and the completion (`B_DATA`); the divider registers the raw operands, computes \|a\| / \|b\| and the special cases in its own cycle; the core starts it for every divide | +1 wait state per peripheral access; +1 cycle per divide |

Interrupt latency: the deeper pipe and the registered ITCM read add 2 cycles; the block
spec's F9 target is ≤ 8 cycles from P3 (was ≤ 6). TCM data access is no longer
single-cycle: loads take 2 cycles in MEM (F8 updated). Both accepted by the user on
2026-11-30.
