// dir_hazards — pipeline hazards: forwarding EX/MEM and MEM/WB to both operands, load-use,
// mul-use, div-use, store / load ordering on the same and neighbouring bytes (all sizes),
// branch after load, back-to-back branches / jumps, JALR with a forwarded target, x0.
// Self-checking; pure RV32IM, no platform dependence (validated on Spike).
#include "dir_common.h"

DIR_INIT
  .option norvc

  // ------------------------------------------------------------ forwarding, distance 1 (EX/MEM)
  li   a0, 5
  addi a1, a0, 1            // rs1 <- EX/MEM
  CHK_EQ a1, 6
  li   a0, 7
  sub  a1, x0, a0           // rs2 <- EX/MEM
  CHK_EQ a1, -7
  li   a0, 9
  add  a1, a0, a0           // both <- EX/MEM
  CHK_EQ a1, 18

  // ------------------------------------------------------------ distance 2 (MEM/WB)
  li   a0, 11
  nop
  addi a1, a0, 1            // rs1 <- MEM/WB
  CHK_EQ a1, 12
  li   a0, 13
  nop
  sub  a1, x0, a0           // rs2 <- MEM/WB
  CHK_EQ a1, -13
  li   a0, 3
  li   a1, 40
  sub  a2, a1, a0           // rs1 <- EX/MEM, rs2 <- MEM/WB
  CHK_EQ a2, 37
  li   a0, 3
  li   a1, 40
  sub  a2, a0, a1           // rs1 <- MEM/WB, rs2 <- EX/MEM
  CHK_EQ a2, -37

  // ------------------------------------------------------------ distance 3 and 4 (register file)
  li   a0, 21
  nop
  nop
  addi a1, a0, 1            // write-first register file
  CHK_EQ a1, 22
  li   a0, 23
  nop
  nop
  nop
  add  a1, a0, a0
  CHK_EQ a1, 46

  // ------------------------------------------------------------ youngest producer wins
  li   a0, 1
  li   a0, 2
  add  a1, a0, a0           // EX/MEM (2) beats MEM/WB (1)
  CHK_EQ a1, 4
  li   a0, 1
  li   a0, 2
  li   a0, 3
  add  a1, a0, a0
  CHK_EQ a1, 6
  li   a0, 100
  addi a0, a0, 1
  addi a0, a0, 1
  addi a0, a0, 1
  addi a0, a0, 1            // chain through EX/MEM
  CHK_EQ a0, 104
  li   a0, 1
  li   a1, 1
  add  a0, a0, a1           // fibonacci chain: alternate both forwarding paths
  add  a1, a0, a1
  add  a0, a0, a1
  add  a1, a0, a1
  add  a0, a0, a1
  add  a1, a0, a1
  CHK_EQ a0, 13
  CHK_EQ a1, 21

  // ------------------------------------------------------------ x0
  li   a1, 7
  add  x0, a1, a1           // result must not be forwarded
  add  a2, x0, a1
  CHK_EQ a2, 7
  addi x0, x0, 5
  nop
  add  a2, x0, x0           // nor through MEM/WB
  CHK_EQ a2, 0
  addi x0, x0, 5
  nop
  nop
  nop
  nop
  add  a2, x0, x0           // nor written to the register file
  CHK_EQ a2, 0
  la   s0, dat
  lw   x0, 0(s0)            // load to x0
  add  a2, x0, x0
  CHK_EQ a2, 0
  li   a0, 3
  mul  x0, a0, a0
  add  a2, x0, a0
  CHK_EQ a2, 3
  div  x0, a0, a0
  add  a2, x0, a0
  CHK_EQ a2, 3
  csrr x0, mscratch
  add  a2, x0, a0
  CHK_EQ a2, 3
  jal  x0, 1f               // jal x0: no link
1:
  add  a2, x0, a0
  CHK_EQ a2, 3
  sltu a2, x0, x0
  CHK_EQ a2, 0

  // ------------------------------------------------------------ load-use
  la   s0, dat              // dat: 0x11223344 0x55667788 0x99aabbcc 0xddeeff00
  lw   a0, 0(s0)
  addi a1, a0, 1            // rs1
  CHK_EQ a1, 0x11223345
  lw   a0, 4(s0)
  sub  a1, x0, a0           // rs2
  CHK_EQ a1, -0x55667788
  lw   a0, 0(s0)
  add  a1, a0, a0           // both
  CHK_EQ a1, 0x22446688
  lw   a0, 0(s0)
  nop
  addi a1, a0, 2            // load result through MEM/WB
  CHK_EQ a1, 0x11223346
  lw   a0, 0(s0)
  lw   a1, 4(s0)
  add  a2, a0, a1           // two loads, second one load-use
  CHK_EQ a2, 0x6688aacc
  lb   a0, 11(s0)
  addi a1, a0, 0            // sign-extended byte forwarded
  CHK_EQ a1, 0xffffff99
  lhu  a0, 8(s0)
  addi a1, a0, 0
  CHK_EQ a1, 0x0000bbcc
  // load -> load address (pointer chase)
  la   s1, ptrs
  lw   a0, 0(s1)            // -> ptrs+4
  lw   a0, 0(a0)            // -> ptrs+8
  lw   a0, 0(a0)            // -> dat
  lw   a1, 0(a0)
  CHK_EQ a1, 0x11223344
  // load -> store data, load -> store address
  la   s2, buf
  lw   a0, 4(s0)
  sw   a0, 0(s2)            // store data from the load in front
  lw   a1, 0(s2)
  CHK_EQ a1, 0x55667788
  lw   a0, 8(s1)            // = &dat
  lw   a2, 12(s1)           // = &buf
  sw   a0, 4(a2)            // store address from the load in front
  lw   a1, 4(s2)
  CHK_RR a1, s0
  // load -> branch
  lw   a0, 0(s0)
  lw   a1, 0(s0)
  bne  a0, a1, dir_fail_far
  lw   a1, 4(s0)
  beq  a0, a1, dir_fail_far
  li   a2, 0
  lw   a1, 4(s0)
  bne  a0, a1, 1f           // taken, operand from the load in front
  li   a2, 1
1:
  CHK_EQ a2, 0
  // load -> jalr
  lw   a0, 16(s1)           // = &jt1
  jalr ra, 0(a0)
  MUST_NOT_REACH
jt1:
  la   t0, jt1 - 8
  NEXT
  // ra = address after the jalr (jt1 minus the MUST_NOT_REACH: li gp + j = 8 bytes)
  bne  ra, t0, dir_fail_far

  // ------------------------------------------------------------ mul-use, div-use
  li   a0, 6
  li   a1, 7
  mul  a2, a0, a1
  addi a3, a2, 1            // rs1 right behind the multiply
  CHK_EQ a3, 43
  mul  a2, a0, a1
  sub  a3, x0, a2           // rs2
  CHK_EQ a3, -42
  mul  a2, a0, a1
  mul  a3, a2, a2           // multiply feeding a multiply
  CHK_EQ a3, 1764
  mul  a2, a0, a1
  nop
  add  a3, a2, a2
  CHK_EQ a3, 84
  mul  a2, a0, a1
  sw   a2, 8(s2)            // multiply feeding store data
  lw   a3, 8(s2)
  CHK_EQ a3, 42
  li   a3, 0
  mul  a2, a0, a1
  beq  a2, x0, 1f           // multiply feeding a branch (not taken)
  li   a3, 5
1:
  CHK_EQ a3, 5
  li   a4, 1000
  div  a2, a4, a1           // 142
  addi a3, a2, 1
  CHK_EQ a3, 143
  div  a2, a4, a1
  rem  a3, a4, a2           // 1000 % 142 = 6, operand from the divide in front
  CHK_EQ a3, 6
  div  a2, a4, a1
  mul  a3, a2, a1           // 994
  sub  a3, a4, a3
  CHK_EQ a3, 6
  li   a5, 12
  mul  a5, a5, a5           // rd == rs1 == rs2
  CHK_EQ a5, 144
  div  a5, a5, a5
  CHK_EQ a5, 1

  // ------------------------------------------------------------ store -> load, same word
  li   a0, 0xcafe1234
  sw   a0, 0(s2)
  lw   a1, 0(s2)            // load right behind the store
  CHK_RR a1, a0
  li   a0, 0x0badf00d
  sw   a0, 0(s2)
  nop
  lw   a1, 0(s2)
  CHK_RR a1, a0
  li   a0, 0x01020304
  li   a2, 0x0a0b0c0d
  sw   a0, 0(s2)
  sw   a2, 4(s2)            // store, store, load the first
  lw   a1, 0(s2)
  lw   a3, 4(s2)
  CHK_RR a1, a0
  CHK_RR a3, a2
  // store / load / store / load alternating on one word
  li   a0, 1
  sw   a0, 0(s2)
  lw   a1, 0(s2)
  addi a1, a1, 1
  sw   a1, 0(s2)
  lw   a1, 0(s2)
  addi a1, a1, 1
  sw   a1, 0(s2)
  lw   a1, 0(s2)
  addi a1, a1, 1
  sw   a1, 0(s2)
  lw   a1, 0(s2)
  CHK_EQ a1, 4
  // load after store: the load in front must see the OLD value
  li   a0, 0x11111111
  sw   a0, 0(s2)
  li   a0, 0x22222222
  lw   a1, 0(s2)
  sw   a0, 0(s2)
  CHK_EQ a1, 0x11111111
  lw   a1, 0(s2)
  CHK_EQ a1, 0x22222222

  // ------------------------------------------------------------ bytes / halves inside a word
  li   a0, 0x88776655
  sw   a0, 0(s2)
  li   a0, 0xa1
  sb   a0, 0(s2)
  lw   a1, 0(s2)
  CHK_EQ a1, 0x887766a1
  li   a0, 0xb2
  sb   a0, 1(s2)
  lw   a1, 0(s2)
  CHK_EQ a1, 0x8877b2a1
  li   a0, 0xc3
  sb   a0, 2(s2)
  lbu  a1, 2(s2)            // byte store, byte load right behind
  CHK_EQ a1, 0xc3
  li   a0, 0xd4
  sb   a0, 3(s2)
  lb   a1, 3(s2)
  CHK_EQ a1, 0xffffffd4
  lw   a1, 0(s2)
  CHK_EQ a1, 0xd4c3b2a1
  lbu  a1, 0(s2)
  CHK_EQ a1, 0xa1
  lb   a1, 1(s2)
  CHK_EQ a1, 0xffffffb2
  lhu  a1, 0(s2)
  CHK_EQ a1, 0xb2a1
  lh   a1, 2(s2)
  CHK_EQ a1, 0xffffd4c3
  li   a0, 0x1e2f
  sh   a0, 2(s2)
  lw   a1, 0(s2)
  CHK_EQ a1, 0x1e2fb2a1
  li   a0, 0x7a8b
  sh   a0, 0(s2)
  lh   a1, 0(s2)
  CHK_EQ a1, 0x7a8b
  lhu  a1, 2(s2)
  CHK_EQ a1, 0x1e2f
  lw   a1, 0(s2)
  CHK_EQ a1, 0x1e2f7a8b
  // store data wider than the access: only the low bits are written
  li   a0, 0xffffff5a
  sw   x0, 0(s2)
  sb   a0, 1(s2)
  lw   a1, 0(s2)
  CHK_EQ a1, 0x00005a00
  li   a0, 0xffff1234
  sh   a0, 2(s2)
  lw   a1, 0(s2)
  CHK_EQ a1, 0x12345a00

  // ------------------------------------------------------------ neighbouring words / bytes
  li   a0, 0x10101010
  li   a1, 0x20202020
  li   a2, 0x30303030
  sw   a0, 16(s2)
  sw   a1, 20(s2)
  sw   a2, 24(s2)
  li   a3, 0x44444444
  sw   a3, 20(s2)
  lw   a4, 16(s2)           // neighbour below, right behind the store
  lw   a5, 24(s2)           // neighbour above
  lw   a6, 20(s2)
  CHK_RR a4, a0
  CHK_RR a5, a2
  CHK_RR a6, a3
  li   a3, 0xee
  sb   a3, 19(s2)           // last byte of the word below
  lbu  a4, 20(s2)           // first byte of the next word, right behind
  CHK_EQ a4, 0x44
  lw   a4, 16(s2)
  CHK_EQ a4, 0xee101010
  lw   a4, 20(s2)
  CHK_EQ a4, 0x44444444
  li   a3, 0x55
  sb   a3, 24(s2)
  lb   a4, 23(s2)
  CHK_EQ a4, 0x44
  lw   a4, 24(s2)
  CHK_EQ a4, 0x30303055
  li   a3, 0xbeef
  sh   a3, 22(s2)
  lhu  a4, 20(s2)
  CHK_EQ a4, 0x4444
  lhu  a4, 24(s2)
  CHK_EQ a4, 0x3055
  lw   a4, 20(s2)
  CHK_EQ a4, 0xbeef4444
  // store with a forwarded address and forwarded data
  addi a0, s2, 32
  li   a1, 0x600d600d
  sw   a1, 0(a0)
  lw   a2, 32(s2)
  CHK_RR a2, a1
  // memory copy loop (load-use into store, backward branch)
  la   a0, dat
  addi a1, s2, 64
  li   a2, 4
1:
  lw   a3, 0(a0)
  sw   a3, 0(a1)
  addi a0, a0, 4
  addi a1, a1, 4
  addi a2, a2, -1
  bnez a2, 1b
  lw   a3, 64(s2)
  CHK_EQ a3, 0x11223344
  lw   a3, 76(s2)
  CHK_EQ a3, 0xddeeff00
  // in-place increment loop on one memory word (store then load every iteration)
  sw   x0, 0(s2)
  li   a2, 20
1:
  lw   a3, 0(s2)
  addi a3, a3, 3
  sw   a3, 0(s2)
  addi a2, a2, -1
  bnez a2, 1b
  lw   a3, 0(s2)
  CHK_EQ a3, 60

  // ------------------------------------------------------------ branches / jumps
  // wrong-path instructions must have no effect (register, memory, CSR)
  li   a0, 1
  li   a1, 0
  sw   x0, 0(s2)
  csrw mscratch, x0
  li   t0, 0x5a
  beq  a0, a0, 1f           // forward taken (predicted not taken)
  li   a1, 1
  sw   a0, 0(s2)
  csrw mscratch, t0
  div  a1, a0, a0
1:
  CHK_EQ a1, 0
  lw   a2, 0(s2)
  CHK_EQ a2, 0
  CHK_CSR mscratch, 0
  j    2f                   // jal: skipped instructions have no effect
  li   a1, 2
  sw   a0, 0(s2)
2:
  CHK_EQ a1, 0
  lw   a2, 0(s2)
  CHK_EQ a2, 0
  la   t0, 3f
  jr   t0                   // jalr with the target from the instruction in front
  li   a1, 3
  sw   a0, 0(s2)
3:
  CHK_EQ a1, 0
  lw   a2, 0(s2)
  CHK_EQ a2, 0
  // back-to-back branches: taken / not taken in every order
  li   a0, 1
  li   a1, 2
  li   a2, 0
  beq  a0, a1, dir_fail_far // NT
  bne  a0, a0, dir_fail_far // NT
  blt  a1, a0, dir_fail_far // NT
  bne  a0, a1, 1f           // T
  j    dir_fail_far
1:
  beq  a0, a0, 2f           // T straight after T
  j    dir_fail_far
2:
  bge  a0, a1, dir_fail_far // NT after T
  bltu a0, a1, 3f           // T
  j    dir_fail_far
3:
  bgeu a1, a0, 4f
  j    dir_fail_far
4:
  // branch target is a branch; jump target is a jump
  beq  x0, x0, 5f
  j    dir_fail_far
6:
  j    7f
  j    dir_fail_far
5:
  beq  x0, x0, 6b           // backward taken to a jump
  j    dir_fail_far
7:
  j    8f
  j    dir_fail_far
8:
  j    9f
  j    dir_fail_far
9:
  NEXT
  // branch operands from the two instructions in front
  li   a0, 5
  addi a1, a0, 0
  bne  a0, a1, dir_fail_far
  addi a1, a1, 1
  beq  a0, a1, dir_fail_far
  // backward loop, exit by fall-through (mispredict at the end), count iterations
  li   a0, 0
  li   a1, 10
1:
  addi a0, a0, 1
  blt  a0, a1, 1b
  CHK_EQ a0, 10
  // nested loops
  li   a0, 0
  li   a1, 5
2:
  li   a2, 7
1:
  addi a0, a0, 1
  addi a2, a2, -1
  bnez a2, 1b
  addi a1, a1, -1
  bnez a1, 2b
  CHK_EQ a0, 35
  // forward branch, alternately taken (data dependent)
  li   a0, 0
  li   a1, 0
  li   a2, 16
1:
  andi a3, a2, 1
  beqz a3, 2f
  addi a0, a0, 1
2:
  addi a1, a1, 1
  addi a2, a2, -1
  bnez a2, 1b
  CHK_EQ a0, 8
  CHK_EQ a1, 16

  // ------------------------------------------------------------ jal / jalr link + targets
  jal  a0, 1f
1:
  la   a1, 1b               // link = address after the jal
  CHK_RR a0, a1
  jal  a0, 1f
1:
  addi a0, a0, 4            // link used by the first instruction at the target
  la   a1, 1b + 4
  CHK_RR a0, a1
  la   a0, 1f
  jalr a0, 0(a0)            // rd == rs1: target from the old value, link written after
  MUST_NOT_REACH
1:
  la   a1, 1b - 8
  CHK_RR a0, a1
  la   a0, 1f - 20
  addi a0, a0, 16           // target forwarded from EX/MEM, with offset
  jalr ra, 4(a0)
  MUST_NOT_REACH
1:
  la   a0, 1f + 1
  jalr ra, 0(a0)            // bit 0 of the target is cleared
  MUST_NOT_REACH
1:
  la   a0, 1f + 3
  jalr ra, -2(a0)           // (a0 - 2) = odd target: bit 0 cleared
  MUST_NOT_REACH
1:
  // call / return pairs back to back
  li   a0, 0
  jal  ra, sub_inc
  jal  ra, sub_inc
  jal  ra, sub_inc
  CHK_EQ a0, 3
  la   t0, sub_inc
  jalr ra, 0(t0)
  jalr ra, 0(t0)
  CHK_EQ a0, 5
  // jump straight after a load-use and a multiply
  lw   a0, 0(s0)
  addi a0, a0, 1
  j    1f
  li   a0, 0
1:
  CHK_EQ a0, 0x11223345
  li   a1, 3
  mul  a0, a1, a1
  j    1f
  li   a0, 0
1:
  CHK_EQ a0, 9

  DIR_PASS

sub_inc:
  addi a0, a0, 1
  ret
dir_fail_far:
  j    dir_fail

  .data
  .balign 16
dat:  .word 0x11223344, 0x55667788, 0x99aabbcc, 0xddeeff00
ptrs: .word ptrs + 4, ptrs + 8, dat, buf, jt1
buf:  .space 128

DIR_DATA
