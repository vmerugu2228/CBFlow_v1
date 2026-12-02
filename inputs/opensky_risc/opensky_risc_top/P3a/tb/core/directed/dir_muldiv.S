// dir_muldiv — M extension corner operands: 0, +-1, INT_MIN, INT_MIN / -1, divide by zero,
// small operands (divider early-out), random operands; every result is consumed by the very
// next instruction. Expected values come from gen/gen_muldiv.py (dir_muldiv_table.inc).
// Pure RV32IM (validated on Spike).
#include "dir_common.h"

DIR_INIT
  .option norvc

  la   s0, md_table
  la   s1, md_rows
  lw   s1, 0(s1)
  li   s2, 0                // row index
  li   gp, 1                // checks 1..: one number for the whole table; s2 = failing row, s3 = op
md_loop:
  lw   a0, 0(s0)
  lw   a1, 4(s0)
  li   s3, 0
  lw   a3, 8(s0)
  mul  a2, a0, a1
  bne  a2, a3, md_fail      // result used by the next instruction
  li   s3, 1
  lw   a3, 12(s0)
  mulh a2, a0, a1
  bne  a2, a3, md_fail
  li   s3, 2
  lw   a3, 16(s0)
  mulhsu a2, a0, a1
  bne  a2, a3, md_fail
  li   s3, 3
  lw   a3, 20(s0)
  mulhu a2, a0, a1
  bne  a2, a3, md_fail
  li   s3, 4
  lw   a3, 24(s0)
  div  a2, a0, a1
  bne  a2, a3, md_fail
  li   s3, 5
  lw   a3, 28(s0)
  divu a2, a0, a1
  bne  a2, a3, md_fail
  li   s3, 6
  lw   a3, 32(s0)
  rem  a2, a0, a1
  bne  a2, a3, md_fail
  li   s3, 7
  lw   a3, 36(s0)
  remu a2, a0, a1
  bne  a2, a3, md_fail
  // operands straight from loads (load-use into the multiplier / divider), result into a store
  li   s3, 8
  lw   a4, 0(s0)
  lw   a5, 4(s0)
  mul  a2, a4, a5
  sw   a2, 0(sp)
  lw   a6, 0(sp)
  lw   a3, 8(s0)
  bne  a6, a3, md_fail
  li   s3, 9
  lw   a4, 0(s0)
  lw   a5, 4(s0)
  div  a2, a4, a5
  sw   a2, 0(sp)
  lw   a6, 0(sp)
  lw   a3, 24(s0)
  bne  a6, a3, md_fail
  // back to back: divide, remainder, multiply: a == (a / b) * b + (a % b) (also for b = 0, overflow)
  li   s3, 10
  divu a2, a0, a1
  remu a3, a0, a1
  mul  a2, a2, a1
  add  a2, a2, a3
  bne  a2, a0, md_fail
  li   s3, 11
  div  a2, a0, a1
  rem  a3, a0, a1
  mul  a2, a2, a1
  add  a2, a2, a3
  bne  a2, a0, md_fail
  // rd == rs1, rd == rs2
  li   s3, 12
  mv   a2, a0
  mulhu a2, a2, a1
  lw   a3, 20(s0)
  bne  a2, a3, md_fail
  li   s3, 13
  mv   a2, a1
  rem  a2, a0, a2
  lw   a3, 32(s0)
  bne  a2, a3, md_fail
  // rd = x0: no effect
  li   s3, 14
  div  x0, a0, a1
  mul  x0, a0, a1
  bne  x0, x0, md_fail
  addi s0, s0, 40
  addi s2, s2, 1
  bne  s2, s1, md_loop

  // ------------------------------------------------------------ explicit corners
  .set dir_n, 1
  li   a0, 0x80000000
  li   a1, -1
  div  a2, a0, a1           // overflow: INT_MIN
  CHK_EQ a2, 0x80000000
  rem  a2, a0, a1           // overflow: 0
  CHK_EQ a2, 0
  divu a2, a0, a1
  CHK_EQ a2, 0
  remu a2, a0, a1
  CHK_EQ a2, 0x80000000
  li   a0, 12345
  div  a2, a0, x0           // divide by zero: -1
  CHK_EQ a2, -1
  divu a2, a0, x0
  CHK_EQ a2, -1
  rem  a2, a0, x0           // dividend
  CHK_EQ a2, 12345
  remu a2, a0, x0
  CHK_EQ a2, 12345
  div  a2, x0, x0
  CHK_EQ a2, -1
  rem  a2, x0, x0
  CHK_EQ a2, 0
  li   a0, -7
  li   a1, 2
  div  a2, a0, a1           // rounds towards zero
  CHK_EQ a2, -3
  rem  a2, a0, a1           // sign of the dividend
  CHK_EQ a2, -1
  li   a1, -2
  div  a2, a0, a1
  CHK_EQ a2, 3
  rem  a2, a0, a1
  CHK_EQ a2, -1
  li   a0, 7
  div  a2, a0, a1
  CHK_EQ a2, -3
  rem  a2, a0, a1
  CHK_EQ a2, 1
  // a divide chain: every result feeds the next divide
  li   a0, 1000000000
  li   a1, 10
  divu a0, a0, a1
  divu a0, a0, a1
  divu a0, a0, a1
  divu a0, a0, a1
  divu a0, a0, a1
  CHK_EQ a0, 10000
  // multiply chain (factorial 12)
  li   a0, 1
  li   a1, 12
1:
  mul  a0, a0, a1
  addi a1, a1, -1
  bnez a1, 1b
  CHK_EQ a0, 479001600
  // a divide on the wrong path of a taken branch must not disturb the next one
  li   a0, 100
  li   a1, 7
  beq  x0, x0, 1f
  div  a2, a0, x0
  mul  a2, a0, a0
1:
  div  a2, a0, a1
  CHK_EQ a2, 14
  mulh a3, a0, a1
  CHK_EQ a3, 0
  DIR_PASS

md_fail:                    // fail code = 1 (table); s2 = row, s3 = operation index
  j    dir_fail

  .data
  .balign 4
md_table:
#include "dir_muldiv_table.inc"
md_rows: .word MD_ROWS

DIR_DATA
