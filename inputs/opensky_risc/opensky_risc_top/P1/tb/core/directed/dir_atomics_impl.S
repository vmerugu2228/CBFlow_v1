// dir_atomics_impl — reservation rules of the sr_core design spec (section 3 "Atomics",
// questions.md B17) that the RISC-V spec leaves to the implementation, so Spike does not
// model them: the reservation (one, 32-byte granule) is cleared by any store of this hart to
// the granule, by a trap and by an SC; LR / SC / AMO outside the TCMs raise an access fault.
// @nospike  @device  @keep_tcm
#include "dir_common.h"

// LR on word0 ... (body) ... SC must FAIL and leave word0 as `expect`
.macro RSV_BEGIN
  li   a0, 0x100
  sw   a0, 0(s0)
  lr.w a1, (s0)
.endm
.macro RSV_LOST expect
  li   a2, 0x300
  sc.w a3, a2, (s0)
  CHK_NE a3, 0
  lw   a4, 0(s0)
  CHK_EQ a4, \expect
.endm

DIR_INIT
  .option norvc
  la   s0, word0            // 32-byte aligned granule start + 0
  la   s1, word1            // a different granule
  li   a5, 0x200

  li   s4, 0xaa
  addi s2, s0, 16
  // store to the reserved word
  RSV_BEGIN
  sw   a5, 0(s0)
  RSV_LOST 0x200
  // byte / half stores inside the reserved word
  RSV_BEGIN
  sb   s4, 0(s0)
  RSV_LOST 0x1aa
  RSV_BEGIN
  sh   x0, 2(s0)
  RSV_LOST 0x100
  // stores to other words of the same 32-byte granule (up to its last byte)
  RSV_BEGIN
  sw   a5, 4(s0)
  RSV_LOST 0x100
  RSV_BEGIN
  sb   a5, 31(s0)
  RSV_LOST 0x100
  RSV_BEGIN
  sw   a5, 28(s0)
  RSV_LOST 0x100
  // an AMO on the granule is a store
  RSV_BEGIN
  amoadd.w a6, x0, (s0)
  RSV_LOST 0x100
  RSV_BEGIN
  amoswap.w a6, a5, (s2)
  RSV_LOST 0x100
  // a trap (ecall) between LR and SC
  RSV_BEGIN
  EXPECT_TRAP 1f
  ecall
1:
  RSV_LOST 0x100
  // a faulting (misaligned) store, nothing written: still a trap
  RSV_BEGIN
  EXPECT_TRAP 1f
  sw   a5, 1(s1)
1:
  RSV_LOST 0x100

  // ---- stores outside the granule keep the reservation: SC succeeds
  li   a0, 0x100
  sw   a0, 0(s0)
  lr.w a1, (s0)
  sw   a5, 32(s0)           // first word of the next granule
  sw   a5, -4(s0)           // last word of the previous granule
  sw   a5, 0(s1)
  lw   a6, 0(s0)            // loads never clear it
  li   a2, 0x300
  sc.w a3, a2, (s0)
  CHK_EQ a3, 0
  lw   a4, 0(s0)
  CHK_EQ a4, 0x300

  // ---- SC inside the reserved granule but another word: allowed to succeed or fail; consistent
  li   a0, 0x100
  sw   a0, 8(s0)
  lr.w a1, (s0)
  li   a2, 0x300
  addi a6, s0, 8
  sc.w a3, a2, (a6)
  lw   a4, 8(s0)
  NEXT
  beqz a3, 1f
  li   t6, 0x100
  bne  a4, t6, dir_fail
  j    2f
1:
  li   t6, 0x300
  bne  a4, t6, dir_fail
2:

  // ---- atomics outside single-cycle memory (test device scratch register: mapped, dm_tcm = 0):
  //      store/AMO access fault (LR: load access fault), mtval = address, nothing written
  li   s3, DEV_BASE + DEV_SCRATCH0
  li   a0, 0x5a5a
  sw   a0, 0(s3)
  lw   a1, 0(s3)
  CHK_EQ a1, 0x5a5a         // plain loads / stores work there
  EXPECT_TRAP 1f
  li   a2, 0x77
  amoadd.w a2, a0, (s3)
  MUST_NOT_REACH
1:
  CHK_CSR mcause, 7
  csrr a0, mtval
  CHK_RR a0, s3
  CHK_EQ a2, 0x77
  lw   a1, 0(s3)
  CHK_EQ a1, 0x5a5a
  EXPECT_TRAP 1f
  lr.w a2, (s3)
  MUST_NOT_REACH
1:
  CHK_CSR mcause, 5
  csrr a0, mtval
  CHK_RR a0, s3
  EXPECT_TRAP 1f
  sc.w a2, a0, (s3)
  MUST_NOT_REACH
1:
  CHK_CSR mcause, 7
  csrr a0, mtval
  CHK_RR a0, s3
  lw   a1, 0(s3)
  CHK_EQ a1, 0x5a5a
  DIR_PASS

  .data
  .balign 32
  .word 0, 0, 0, 0, 0, 0, 0, 0
word0: .word 0, 0, 0, 0, 0, 0, 0, 0
  .word 0, 0, 0, 0, 0, 0, 0, 0
  .balign 32
word1: .word 0, 0, 0, 0, 0, 0, 0, 0

DIR_DATA
