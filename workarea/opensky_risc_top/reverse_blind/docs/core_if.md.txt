# sr_core — interface contract (derived from uarch.md sections 4-8)

`sr_core` is the CPU without memories or address decode. The block top (`opensky_risc_top`)
and any testbench attach memory to these ports. All signals synchronous to
`clk`, reset `rst` synchronous active high.

## Parameters
| Name | Default | |
|---|---|---|
| `RESET_PC` | 32'h0001_0000 | PC after reset |
| `USER_MODE` | 1 | |
| `ZBA_ZBB` | 0 | |
| `SMEPMP` | 0 | |
| `FAST_MUL` | 1 | |
| `MVENDORID`, `MARCHID`, `MIMPID` | 0, 0, 1 | |
| `DM_BASE` | 32'h0000_0000 | program buffer address (debug) |

## Ports
```
input         clk, rst

// ---- instruction fetch: request / grant, then response -------------------
output        if_req        // request a 32-bit word
output [31:0] if_addr       // word aligned ([1:0] = 0); stable while if_req && !if_gnt
input         if_gnt        // request accepted this cycle (may be combinational 1)
input         if_rvalid     // response for the oldest accepted request (>= 1 cycle after its grant)
input  [31:0] if_rdata      // little endian word at that address
input         if_err        // bus error for that word (-> instruction access fault when executed)
// Responses come in request order. The core may have up to 2 requests
// outstanding. After a redirect the core discards responses of older requests
// itself; the memory must still answer every granted request exactly once.

// ---- fast data read (speculative, issued from EX) ------------------------
output        dr_req        // a load / LR / AMO wants to read this cycle
output [31:0] dr_addr       // byte address (combinational from the EX adder)
input         dr_tcm        // combinational on dr_addr: 1 = single-cycle memory; the read is launched when dr_req && dr_tcm
input  [31:0] dr_rdata      // the aligned 32-bit word containing dr_addr, valid two cycles after dr_req && dr_tcm (P3: registered TCM read data; P1: the cycle after)
// A fast read has no side effect; the core may drop the data.

// ---- data port (issued from MEM) -----------------------------------------
output        dm_req        // stable with dm_addr / dm_we / dm_be / dm_wdata while dm_req && !dm_gnt
output [31:0] dm_addr       // byte address
output        dm_we
output  [3:0] dm_be         // byte lanes of the aligned word
output [31:0] dm_wdata      // data already in its byte lanes
input         dm_tcm        // combinational on dm_addr: 1 = single-cycle memory
input         dm_gnt        // accepted. A write with dm_tcm = 1 is complete on the grant (no response).
input         dm_rvalid     // response for every other granted access (>= 1 cycle after the grant)
input  [31:0] dm_rdata      // aligned word (byte lanes), for reads
input         dm_err        // bus error -> load / store access fault
// Loads with dr_tcm = 1 never use the data port. Stores always do. Loads to a
// non-TCM address use the data port (dm_we = 0).
// LR / SC / AMO to an address with dm_tcm = 0 raise a store/AMO access fault
// (LR: load access fault) without any request.

// ---- interrupts and time ---------------------------------------------------
input         irq_msi, irq_mti, irq_mei   // level, synchronous
input  [63:0] mtime                        // for the time / timeh CSRs

// ---- debug (from the debug module, clk domain) -----------------------------
input         dbg_haltreq       // level: enter debug mode at the next instruction boundary
input         dbg_resumereq     // pulse: leave debug mode (pc = dpc)
input         dbg_reset_halt    // level, sampled when rst falls: halt before the first instruction
output        dbg_halted        // in debug mode and parked
input         dbg_reg_req       // pulse while halted: access one register
input         dbg_reg_we
input  [15:0] dbg_reg_addr      // 0x1000-0x101f GPR, 0x0000-0x0fff CSR (abstract command regno)
input  [31:0] dbg_reg_wdata
output        dbg_reg_ack       // pulse, same or later cycle
output [31:0] dbg_reg_rdata
output        dbg_reg_err       // register does not exist
input         dbg_exec_req      // pulse while halted: run the program buffer at DM_BASE
output        dbg_exec_done     // pulse: parked again
output        dbg_exec_err      // exception while running the program buffer

// ---- status ----------------------------------------------------------------
output        core_wfi          // waiting in WFI
output        debug_mode        // qualifies fetch / data accesses to the debug module region
output  [1:0] priv              // current privilege (3 = M, 0 = U)
```

## Timing summary a memory model needs
- Fetch from a single-cycle memory: `if_gnt = 1`, `if_rvalid` one cycle after
  each granted request.
- Fast read: data one cycle after `dr_req && dr_tcm`.
  P1: `dr_req` no longer waits for MEM to be ready, so while the pipe is held the
  same read can repeat on consecutive cycles; MEM uses the data of the read issued
  in the cycle EX advances (a TCM read has no side effect).
- TCM store: `dm_gnt = 1` in the cycle of `dm_req`; the write happens at that
  clock edge. A fast read issued in the same cycle as a store to the same word
  never happens (the core holds the load one cycle).
- Slow memory / peripherals: any number of cycles before `dm_gnt`, then
  `dm_rvalid` at least one cycle later, with `dm_err` for a bus error.

## RVFI (only with `` `define RVFI ``)
Standard riscv-formal names on `sr_core`: `rvfi_valid, rvfi_order[63:0], rvfi_insn[31:0],
rvfi_trap, rvfi_halt, rvfi_intr, rvfi_mode[1:0], rvfi_ixl[1:0], rvfi_rs1_addr[4:0],
rvfi_rs2_addr[4:0], rvfi_rs1_rdata, rvfi_rs2_rdata, rvfi_rd_addr[4:0], rvfi_rd_wdata,
rvfi_pc_rdata, rvfi_pc_wdata, rvfi_mem_addr, rvfi_mem_rmask[3:0], rvfi_mem_wmask[3:0],
rvfi_mem_rdata, rvfi_mem_wdata`. One retired (or trapped) instruction per `rvfi_valid` cycle.
