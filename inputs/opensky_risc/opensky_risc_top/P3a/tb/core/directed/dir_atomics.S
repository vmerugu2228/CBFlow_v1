// dir_atomics — A extension, the behaviour the RISC-V spec mandates (validated on Spike):
// LR / SC success, SC without a reservation, SC after an SC, SC to another address, every
// AMO incl. signed / unsigned min / max, rd / rs aliasing, misaligned and bus-error addresses.
// Where the spec allows an SC to fail or succeed, only consistency is checked here; the
// sr_core design rules for those cases are in dir_atomics_impl.S.
// @keep_tcm
#include "dir_common.h"

// one AMO: mem = init, rd = amo(mem, src); check rd == init and mem == expect
.macro AMO_T op, init, src, expect
  li   a0, \init
  sw   a0, 0(s0)
  li   a1, \src
  \op  a2, a1, (s0)
  lw   a3, 0(s0)            // load right behind the AMO
  CHK_EQ a2, \init
  CHK_EQ a3, \expect
  CHK_EQ a1, \src           // source register untouched
.endm

DIR_INIT
  .option norvc
  la   s0, word0            // 64-byte aligned
  la   s1, word1            // 64 bytes further: another reservation granule

  // ------------------------------------------------------------ LR / SC success
  li   a0, 0x1111
  sw   a0, 0(s0)
  lr.w a1, (s0)
  CHK_EQ a1, 0x1111
  li   a2, 0x2222
  sc.w a3, a2, (s0)
  CHK_EQ a3, 0              // success
  lw   a4, 0(s0)
  CHK_EQ a4, 0x2222
  // ------------------------------------------------------------ SC after an SC: no reservation
  li   a2, 0x3333
  sc.w a3, a2, (s0)
  CHK_NE a3, 0
  lw   a4, 0(s0)
  CHK_EQ a4, 0x2222         // memory unchanged
  // twice more: still failing, never writes
  sc.w a3, a2, (s0)
  CHK_NE a3, 0
  sc.w a3, a2, (s1)
  CHK_NE a3, 0
  lw   a4, 0(s1)
  CHK_EQ a4, 0
  // ------------------------------------------------------------ SC to another address must fail
  lr.w a1, (s0)
  li   a2, 0x4444
  sc.w a3, a2, (s1)
  CHK_NE a3, 0
  lw   a4, 0(s1)
  CHK_EQ a4, 0
  lw   a4, 0(s0)
  CHK_EQ a4, 0x2222
  // ... and it consumed the reservation: the SC to the LR address now fails as well
  sc.w a3, a2, (s0)
  CHK_NE a3, 0
  lw   a4, 0(s0)
  CHK_EQ a4, 0x2222
  // ------------------------------------------------------------ a new LR moves the reservation
  lr.w a1, (s0)
  lr.w a1, (s1)
  li   a2, 0x5555
  sc.w a3, a2, (s1)
  CHK_EQ a3, 0
  lw   a4, 0(s1)
  CHK_EQ a4, 0x5555
  // ------------------------------------------------------------ LR / SC increment loop (the canonical use)
  sw   x0, 0(s0)
  li   s2, 10
1:
  lr.w a1, (s0)
  addi a1, a1, 1
  sc.w a3, a1, (s0)
  bnez a3, 1b
  addi s2, s2, -1
  bnez s2, 1b
  lw   a4, 0(s0)
  CHK_EQ a4, 10
  // sc.w rd == rs2, rd == rs1 copies
  lr.w a1, (s0)
  li   a2, 0x77
  sc.w a2, a2, (s0)         // rd == rs2: the old rs2 is stored
  CHK_EQ a2, 0
  lw   a4, 0(s0)
  CHK_EQ a4, 0x77
  // result of LR used by the next instruction; SC result used by a branch
  lr.w a1, (s0)
  addi a1, a1, 1
  sc.w a3, a1, (s0)
  bnez a3, dir_fail_far
  lw   a4, 0(s0)
  CHK_EQ a4, 0x78
  // ------------------------------------------------------------ consistency where the spec leaves the result open:
  // a store by this hart between LR and SC (sr_core: SC fails; Spike: SC succeeds)
  li   a0, 0x100
  sw   a0, 0(s0)
  lr.w a1, (s0)
  li   a0, 0x200
  sw   a0, 0(s0)
  li   a2, 0x300
  sc.w a3, a2, (s0)
  lw   a4, 0(s0)
  NEXT
  beqz a3, 1f
  li   t6, 0x200            // failed: the plain store is what memory holds
  bne  a4, t6, dir_fail_far
  j    2f
1:
  li   t6, 0x300            // succeeded: the SC value
  bne  a4, t6, dir_fail_far
2:
  sc.w a3, a2, (s0)         // either way there is no reservation now
  CHK_NE a3, 0

  // ------------------------------------------------------------ AMOs
  AMO_T amoswap.w, 0x11112222, 0x33334444, 0x33334444
  AMO_T amoadd.w,  0x7fffffff, 0x00000001, 0x80000000
  AMO_T amoadd.w,  0xffffffff, 0xffffffff, 0xfffffffe
  AMO_T amoxor.w,  0xff00ff00, 0x0ff00ff0, 0xf0f0f0f0
  AMO_T amoand.w,  0xff00ff00, 0x0ff00ff0, 0x0f000f00
  AMO_T amoor.w,   0xff00ff00, 0x0ff00ff0, 0xfff0fff0
  AMO_T amomin.w,  0x00000005, 0xffffffff, 0xffffffff     // 5, -1 -> -1
  AMO_T amomin.w,  0x80000000, 0x7fffffff, 0x80000000
  AMO_T amomin.w,  0x00000003, 0x00000007, 0x00000003
  AMO_T amomax.w,  0x00000005, 0xffffffff, 0x00000005
  AMO_T amomax.w,  0x80000000, 0x7fffffff, 0x7fffffff
  AMO_T amomax.w,  0xfffffffe, 0xffffffff, 0xffffffff     // -2, -1 -> -1
  AMO_T amominu.w, 0x00000005, 0xffffffff, 0x00000005
  AMO_T amominu.w, 0x80000000, 0x7fffffff, 0x7fffffff
  AMO_T amomaxu.w, 0x00000005, 0xffffffff, 0xffffffff
  AMO_T amomaxu.w, 0x80000000, 0x7fffffff, 0x80000000
  AMO_T amomaxu.w, 0x00000009, 0x00000009, 0x00000009
  // rd == rs2: the operation uses the old rs2
  li   a0, 100
  sw   a0, 0(s0)
  li   a1, 23
  amoadd.w a1, a1, (s0)
  CHK_EQ a1, 100
  lw   a3, 0(s0)
  CHK_EQ a3, 123
  // rd == rs1: the address is the old rs1
  mv   a5, s0
  li   a1, 1
  amoadd.w a5, a1, (a5)
  CHK_EQ a5, 123
  lw   a3, 0(s0)
  CHK_EQ a3, 124
  // rd = x0
  li   a1, 6
  amoadd.w x0, a1, (s0)
  lw   a3, 0(s0)
  CHK_EQ a3, 130
  // rs2 = x0
  amoswap.w a2, x0, (s0)
  CHK_EQ a2, 130
  lw   a3, 0(s0)
  CHK_EQ a3, 0
  // AMO chain on one word; each result consumed at once; address and data forwarded
  li   a0, 1
  sw   a0, 0(s0)
  addi a6, s0, 0
  li   a1, 1
  amoadd.w a2, a1, (a6)     // mem 2, a2 1
  amoadd.w a3, a2, (a6)     // mem 3, a3 2
  amoadd.w a4, a3, (a6)     // mem 5, a4 3
  amoadd.w a5, a4, (a6)     // mem 8, a5 5
  add  a2, a2, a5
  CHK_EQ a2, 6
  lw   a3, 0(s0)
  CHK_EQ a3, 8
  // store, AMO, load back to back
  li   a0, 0x10
  li   a1, 0x01
  sw   a0, 0(s0)
  amoor.w a2, a1, (s0)
  lw   a3, 0(s0)
  CHK_EQ a2, 0x10
  CHK_EQ a3, 0x11
  // neighbours are not touched
  li   a0, 0xaaaaaaaa
  sw   a0, -4(s0)
  sw   a0, 4(s0)
  li   a1, -1
  amoswap.w a2, a1, (s0)
  lw   a3, -4(s0)
  CHK_EQ a3, 0xaaaaaaaa
  lw   a3, 4(s0)
  CHK_EQ a3, 0xaaaaaaaa
  // an AMO ends a reservation or not (open in the spec): consistency only
  lr.w a1, (s0)
  li   a1, 5
  amoswap.w a2, a1, (s0)
  li   a2, 9
  sc.w a3, a2, (s0)
  lw   a4, 0(s0)
  NEXT
  beqz a3, 1f
  li   t6, 5
  bne  a4, t6, dir_fail_far
  j    2f
1:
  li   t6, 9
  bne  a4, t6, dir_fail_far
2:

  // ------------------------------------------------------------ misaligned address: address-misaligned
  // or access-fault exception (the A extension allows either), mtval = the address, no write
  li   a0, 0x600d
  sw   a0, 0(s0)
  addi s3, s0, 2
  EXPECT_TRAP 1f
  li   a1, 1
  amoadd.w a2, a1, (s3)
  MUST_NOT_REACH
1:
  csrr a0, mcause
  CHK_EQ2 a0, 6, 7
  csrr a0, mtval
  CHK_RR a0, s3
  lw   a3, 0(s0)
  CHK_EQ a3, 0x600d
  addi s3, s0, 1
  EXPECT_TRAP 1f
  lr.w a2, (s3)
  MUST_NOT_REACH
1:
  csrr a0, mcause
  CHK_EQ2 a0, 4, 5
  csrr a0, mtval
  CHK_RR a0, s3
  addi s3, s0, 3
  EXPECT_TRAP 1f
  sc.w a2, a1, (s3)
  MUST_NOT_REACH
1:
  csrr a0, mcause
  CHK_EQ2 a0, 6, 7
  csrr a0, mtval
  CHK_RR a0, s3
  lw   a3, 0(s0)
  CHK_EQ a3, 0x600d

  // ------------------------------------------------------------ bus-error address: access fault
  li   s3, BUS_ERR_ADDR
  EXPECT_TRAP 1f
  li   a2, 0x55
  amoswap.w a2, a1, (s3)
  MUST_NOT_REACH
1:
  CHK_CSR mcause, 7
  csrr a0, mtval
  CHK_RR a0, s3
  CHK_EQ a2, 0x55           // rd not written
  EXPECT_TRAP 1f
  lr.w a2, (s3)
  MUST_NOT_REACH
1:
  CHK_CSR mcause, 5
  csrr a0, mtval
  CHK_RR a0, s3
  CHK_EQ a2, 0x55
  DIR_PASS

dir_fail_far:
  j    dir_fail

  .data
  .balign 64
  .word 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
word0: .word 0
  .balign 64
word1: .word 0
  .balign 64
  .word 0

DIR_DATA
