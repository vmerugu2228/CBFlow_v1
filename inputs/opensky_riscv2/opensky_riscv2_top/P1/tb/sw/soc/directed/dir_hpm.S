// dir_hpm — the four programmable counters mhpmcounter3..6 of opensky_riscv2 (Ibex,
// MHPMCounterNum = 4, MHPMCounterWidth = 64, spec F7). The events are the core's fixed
// assignment (Ibex documentation: mhpmevent3..6 are read-only one-hot selectors):
//   mhpmcounter3  cycles waiting for data memory      (mhpmevent3 = 0x1)
//   mhpmcounter4  cycles waiting for instruction fetch (mhpmevent4 = 0x2)
//   mhpmcounter5  loads                                (mhpmevent5 = 0x4)
//   mhpmcounter6  stores                               (mhpmevent6 = 0x8)
// Counters are writable, 64 bits, frozen by mcountinhibit[6:3]. The RISC-V spec leaves the
// events to the implementation and Spike's mhpmevent is read-only zero.
// @nospike
#include "dir_common.h"

.macro CHK_RANGE r, lo, hi
  NEXT
  li   t6, \lo
  bltu \r, t6, dir_fail
  li   t6, \hi
  bltu t6, \r, dir_fail
.endm
.macro HPM_ZERO
  csrw mhpmcounter3, x0
  csrw mhpmcounter4, x0
  csrw mhpmcounter5, x0
  csrw mhpmcounter6, x0
  csrw mhpmcounter3h, x0
  csrw mhpmcounter4h, x0
  csrw mhpmcounter5h, x0
  csrw mhpmcounter6h, x0
.endm

DIR_INIT
  .option norvc
  la   s0, dat

  // ------------------------------------------------------------ fixed selectors
  CHK_CSR mhpmevent3, 0x1
  CHK_CSR mhpmevent4, 0x2
  CHK_CSR mhpmevent5, 0x4
  CHK_CSR mhpmevent6, 0x8
  li   t0, 0x5a
  csrw mhpmevent5, t0                   // read-only selector: the write is ignored, no trap
  CHK_CSR mhpmevent5, 0x4
  CHK_CSR mhpmevent7, 0                 // beyond MHPMCounterNum: no event

  // ------------------------------------------------------------ writable, 64 bits, carry
  li   t0, 0x89abcdef
  csrw mhpmcounter5, t0
  csrw mhpmcounter5h, t0
  CHK_CSR mhpmcounter5, 0x89abcdef
  CHK_CSR mhpmcounter5h, 0x89abcdef
  li   t0, -1
  csrw mhpmcounter5, t0                 // loads: one load carries into the high half
  csrw mhpmcounter5h, x0
  lw   t1, 0(s0)
  CHK_CSR mhpmcounter5h, 1
  CHK_CSR mhpmcounter5, 0

  // ------------------------------------------------------------ loads (5) and stores (6), exact
  li   t0, 0x78                         // freeze 3..6 while zeroing (mcountinhibit bits 3..6)
  csrw mcountinhibit, t0
  HPM_ZERO
  csrw mcountinhibit, x0
  lw   t1, 0(s0)
  lw   t1, 4(s0)
  lh   t1, 2(s0)
  lbu  t1, 3(s0)
  lw   t1, 0(sp)
  sw   t1, 8(s0)
  sh   t1, 12(s0)
  sb   t1, 13(s0)
  lw   t1, 8(s0)
  li   t0, 0x78
  csrw mcountinhibit, t0
  csrr a2, mhpmcounter5
  csrr a3, mhpmcounter6
  CHK_EQ a2, 6
  CHK_EQ a3, 3
  // a misaligned (split) load / store counts once
  csrw mhpmcounter5, x0
  csrw mhpmcounter6, x0
  csrw mcountinhibit, x0
  lw   t1, 1(s0)
  sw   t1, 5(s0)
  csrw mcountinhibit, t0
  csrr a2, mhpmcounter5
  csrr a3, mhpmcounter6
  CHK_EQ a2, 1
  CHK_EQ a3, 1
  // an instruction that faults (bus error) is not a completed load
  csrw mhpmcounter5, x0
  csrw mcountinhibit, x0
  EXPECT_TRAP 1f
  li   t2, BUS_ERR_ADDR
  lw   t1, 0(t2)
1:
  csrw mcountinhibit, t0
  csrr a2, mhpmcounter5
  CHK_RANGE a2, 0, 1                    // implementation choice: counted at issue or at completion

  // ------------------------------------------------------------ mcountinhibit freezes each counter
  csrw mhpmcounter5, x0
  li   t0, 0x20                         // bit 5 = mhpmcounter5
  csrw mcountinhibit, t0
  lw   t1, 0(s0)
  lw   t1, 0(s0)
  CHK_CSR mhpmcounter5, 0
  CHK_CSR mcountinhibit, 0x20
  csrw mcountinhibit, x0

  // ------------------------------------------------------------ data-side wait cycles (3)
  // peripheral loads (the GPIO DATA_IN register through the TL-UL bridge) take several cycles
  li   t0, 0x78
  csrw mcountinhibit, t0
  HPM_ZERO
  li   t2, 0x40003010                   // ot_gpio DATA_IN
  csrw mcountinhibit, x0
  lw   t1, 0(t2)
  lw   t1, 0(t2)
  lw   t1, 0(t2)
  lw   t1, 0(t2)
  li   t0, 0x78
  csrw mcountinhibit, t0
  csrr a2, mhpmcounter3
  CHK_RANGE a2, 4, 400                  // at least one wait cycle per peripheral load
  csrr a2, mhpmcounter5
  CHK_EQ a2, 4

  // ------------------------------------------------------------ fetch wait cycles (4): counts, bounded
  HPM_ZERO
  csrw mcountinhibit, x0
  li   t5, 50
1:
  addi t5, t5, -1
  bnez t5, 1b
  li   t0, 0x78
  csrw mcountinhibit, t0
  csrr a2, mhpmcounter4
  CHK_RANGE a2, 0, 1000
  csrw mcountinhibit, x0
  DIR_PASS

  .data
  .balign 16
dat: .word 0x11223344, 0x55667788, 0, 0

DIR_DATA
