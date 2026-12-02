// dir_hpm — the four programmable counters mhpmcounter3..6 with the sr_core event selectors
// of uarch.md section 6 (0 none, 1 branch, 2 branch mispredict, 3 load-use stall, 4 trap,
// 5 interrupt, 6 mul/div, 7 bus wait cycle). The RISC-V spec leaves events to the
// implementation and Spike's mhpmevent is read-only zero.
// @nospike
// @fast_only  (the load-use and bus-wait counts assume single-cycle fetch; a fetch bubble
//             between a load and its use removes the stall, so slow mode counts fewer)
//
// Assumptions where uarch.md does not say more (range checks are used for those):
//   event 6 counts one per MUL* / DIV* / REM* instruction; event 4 counts synchronous
//   exceptions (interrupts may or may not be included); event 1 counts at least the
//   conditional branches executed.
#include "dir_common.h"

// counter 3 = 0, event = ev, run body, a2 = counter 3 afterwards (event set back to 0)
.macro HPM_BEGIN ev
  csrw mhpmevent3, x0
  csrw mhpmcounter3, x0
  csrw mhpmcounter3h, x0
  li   t6, \ev
  csrw mhpmevent3, t6
.endm
.macro HPM_END
  csrw mhpmevent3, x0
  csrr a2, mhpmcounter3
.endm
.macro CHK_RANGE r, lo, hi
  NEXT
  li   t6, \lo
  bltu \r, t6, dir_fail
  li   t6, \hi
  bltu t6, \r, dir_fail
.endm

DIR_INIT
  .option norvc
  la   s0, dat

  // ------------------------------------------------------------ selector 0: nothing is counted
  csrw mhpmevent3, x0
  csrw mhpmevent4, x0
  csrw mhpmevent5, x0
  csrw mhpmevent6, x0
  csrw mhpmcounter3, x0
  csrw mhpmcounter4, x0
  csrw mhpmcounter5, x0
  csrw mhpmcounter6, x0
  li   t0, 3
  li   t5, 20
1:
  mul  t1, t0, t0
  div  t1, t0, t0
  lw   t2, 0(s0)
  addi t2, t2, 1
  addi t5, t5, -1
  bnez t5, 1b
  CHK_CSR mhpmcounter3, 0
  CHK_CSR mhpmcounter4, 0
  CHK_CSR mhpmcounter5, 0
  CHK_CSR mhpmcounter6, 0
  CHK_CSR mhpmcounter3h, 0
  // selectors hold 0..7; counters are writable, 64 bits
  li   t0, 6
  csrw mhpmevent4, t0
  CHK_CSR mhpmevent4, 6
  csrw mhpmevent4, x0
  li   t0, 0x89abcdef
  csrw mhpmcounter5, t0
  csrw mhpmcounter5h, t0
  CHK_CSR mhpmcounter5, 0x89abcdef
  CHK_CSR mhpmcounter5h, 0x89abcdef
  CHK_CSR hpmcounter5, 0x89abcdef
  csrw mhpmcounter5, x0
  csrw mhpmcounter5h, x0

  // ------------------------------------------------------------ 6: mul / div
  li   t0, 1000
  li   t1, 7
  HPM_BEGIN 6
  mul  t2, t0, t1
  mulh t2, t0, t1
  mulhu t2, t0, t1
  mulhsu t2, t0, t1
  mul  t2, t0, t1
  div  t2, t0, t1
  rem  t2, t0, t1
  divu t2, t0, x0
  add  t2, t0, t1                       // not counted
  HPM_END
  CHK_EQ a2, 8
  HPM_BEGIN 6                           // none executed
  add  t2, t0, t1
  lw   t2, 0(s0)
  HPM_END
  CHK_EQ a2, 0
  // counts on: carry into the high half
  csrw mhpmevent3, x0
  li   t6, -2
  csrw mhpmcounter3, t6
  csrw mhpmcounter3h, x0
  li   t6, 6
  csrw mhpmevent3, t6
  mul  t2, t0, t1
  mul  t2, t0, t1
  mul  t2, t0, t1
  csrw mhpmevent3, x0
  CHK_CSR mhpmcounter3, 1
  CHK_CSR mhpmcounter3h, 1
  // mcountinhibit bit 3 freezes counter 3 only
  li   t6, 6
  csrw mhpmevent4, t6
  csrw mhpmcounter4, x0
  li   t6, 8
  csrw mcountinhibit, t6
  HPM_BEGIN 6
  mul  t2, t0, t1
  mul  t2, t0, t1
  HPM_END
  csrw mcountinhibit, x0
  csrw mhpmevent4, x0
  CHK_EQ a2, 0
  CHK_CSR mhpmcounter4, 2
  // two counters on different events at once
  csrw mhpmcounter4, x0
  li   t6, 4
  csrw mhpmevent4, t6                   // traps
  HPM_BEGIN 6
  mul  t2, t0, t1
  EXPECT_TRAP 1f
  ecall
1:
  mul  t2, t0, t1
  HPM_END
  csrw mhpmevent4, x0
  CHK_EQ a2, 2
  csrr a3, mhpmcounter4
  CHK_EQ a3, 1

  // ------------------------------------------------------------ 4: traps
  HPM_BEGIN 4
  EXPECT_TRAP 1f
  ecall
1:
  EXPECT_TRAP 1f
  .4byte 0x40001033
1:
  EXPECT_TRAP 1f
  lw   t2, 1(s0)
1:
  HPM_END
  CHK_EQ a2, 3
  HPM_BEGIN 4
  nop
  HPM_END
  CHK_EQ a2, 0

  // ------------------------------------------------------------ 1: branches, 2: mispredicts
  HPM_BEGIN 1
  li   t5, 10
1:
  addi t5, t5, -1
  bnez t5, 1b                           // 10 conditional branches
  HPM_END
  CHK_RANGE a2, 10, 12
  HPM_BEGIN 1
  nop
  nop
  HPM_END
  CHK_EQ a2, 0
  // static prediction: backward taken, forward not taken
  HPM_BEGIN 2
  li   t5, 10
1:
  addi t5, t5, -1
  bnez t5, 1b                           // 9 predicted right, the exit is a mispredict
  HPM_END
  CHK_RANGE a2, 1, 2
  HPM_BEGIN 2
  beq  x0, x0, 1f                       // forward taken: mispredict
1:
  beq  x0, x0, 1f
1:
  beq  x0, x0, 1f
1:
  bne  x0, x0, 1f                       // forward not taken: predicted right
1:
  HPM_END
  CHK_RANGE a2, 3, 4

  // ------------------------------------------------------------ 3: load-use stalls
  HPM_BEGIN 3
  lw   t2, 0(s0)
  addi t2, t2, 1
  lw   t2, 0(s0)
  addi t2, t2, 1
  lw   t2, 0(s0)
  addi t2, t2, 1
  lw   t2, 0(s0)
  addi t2, t2, 1
  HPM_END
  CHK_RANGE a2, 4, 5
  HPM_BEGIN 3
  lw   t2, 0(s0)
  nop
  nop
  addi t2, t2, 1                        // no stall
  HPM_END
  CHK_EQ a2, 0

  // ------------------------------------------------------------ 5: interrupts (CLINT msip)
  la   t0, irq_h
  csrw mtvec, t0
  li   t0, MIP_MSIP
  csrw mie, t0
  li   s1, 0
  HPM_BEGIN 5
  csrsi mstatus, MSTATUS_MIE
  li   t1, CLINT_MSIP
  li   t0, 1
  sw   t0, 0(t1)
  li   t5, 1000
1:
  bnez s1, 2f
  addi t5, t5, -1
  bnez t5, 1b
2:
  csrci mstatus, MSTATUS_MIE
  EXPECT_TRAP 3f                        // an exception is not an interrupt
  la   t0, dir_mtvec
  csrw mtvec, t0
  ecall
3:
  HPM_END
  CHK_EQ s1, 1
  CHK_EQ a2, 1
  csrw mie, x0
  DIR_PASS

  .balign 4
irq_h:                                  // msip handler: clear it, count in s1
  li   t1, CLINT_MSIP
  sw   x0, 0(t1)
  addi s1, s1, 1
  mret

  .data
  .balign 16
dat: .word 0, 0, 0, 0

DIR_DATA
