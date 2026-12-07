// dir_ebreak — ebreak / c.ebreak / ecall from M and U (replaces the arch tests privilege/ebreak,
// privilege/ecall and C/cebreak-01, excluded in build_soc.py: the old-framework-3.x handler treats
// mtval as an address — Ibex writes 0 on a breakpoint — and records the mtvec MODE bits, which
// Ibex fixes to 01). mcause, mepc = the instruction, mtval 0 or the instruction's address, and the
// resume after the instruction through mret (mepc + 4 / + 2).
// Uses only the RAM and the CLINT (present in Spike): validated on Spike.
#include "dir_common.h"

// `insn` must raise exception `cause` with mepc = its address; leaves mtval in a1, mepc in a0
.macro TRAP_T cause, insn:vararg
  EXPECT_TRAP 778f
776:
  \insn
  MUST_NOT_REACH
778:
  CHK_CSR mcause, \cause
  la   a0, 776b
  csrr a1, mepc
  CHK_RR a1, a0
  csrr a1, mtval
.endm

// mtval after a breakpoint: 0 or the address of the instruction (a0)
.macro CHK_BKPT_TVAL
  NEXT
  beqz a1, 779f
  bne  a1, a0, dir_fail
779:
.endm

DIR_INIT
  .option norvc

  // ------------------------------------------------------------ mtvec as written by DIR_INIT
  la   t0, dir_mtvec + 1
  csrr a1, mtvec
  CHK_RR a1, t0

  // ------------------------------------------------------------ M: ebreak, c.ebreak, ecall
  TRAP_T 3, ebreak
  CHK_BKPT_TVAL
  .option rvc
  TRAP_T 3, c.ebreak
  .option norvc
  .balign 4
  CHK_BKPT_TVAL
  TRAP_T 11, ecall
  CHK_EQ a1, 0

  // ------------------------------------------------------------ resume after the breakpoint
  // the handler returns to mepc + length; the stores after the instruction must execute
  la   s0, dat
  li   s1, 0x11111111
  EXPECT_TRAP skip4
  ebreak
  sw   x0, 0(s0)
  sw   s1, 4(s0)
  lw   a1, 0(s0)
  CHK_EQ a1, 0
  lw   a1, 4(s0)
  CHK_EQ a1, 0x11111111
  li   s1, 0x22222222
  EXPECT_TRAP skip2
  .option rvc
  c.ebreak
  .option norvc
  sw   s1, 0(s0)
  lw   a1, 0(s0)
  CHK_EQ a1, 0x22222222

  // ------------------------------------------------------------ U: ebreak, c.ebreak, ecall
  EXPECT_TRAP 1f
  ENTER_U 2f
2:
  ebreak
  MUST_NOT_REACH
1:
  CHK_CSR mcause, 3
  EXPECT_TRAP 1f
  ENTER_U 2f
2:
  .option rvc
  c.ebreak
  .option norvc
  MUST_NOT_REACH
1:
  CHK_CSR mcause, 3
  EXPECT_TRAP 1f
  ENTER_U 2f
2:
  ecall
  MUST_NOT_REACH
1:
  CHK_CSR mcause, 8

  DIR_PASS

dir_fail_far:
  j     dir_fail

  // breakpoint handlers that resume after the instruction (M-mode, mstatus.MPP = M)
skip4:
  csrr t0, mepc
  addi t0, t0, 4
  j    1f
skip2:
  csrr t0, mepc
  addi t0, t0, 2
1:
  csrw mepc, t0
  li   t0, MSTATUS_MPP
  csrs mstatus, t0
  mret

  .data
  .balign 16
dat: .word 0xdeadbeef, 0xdeadbeef, 0, 0

DIR_DATA
