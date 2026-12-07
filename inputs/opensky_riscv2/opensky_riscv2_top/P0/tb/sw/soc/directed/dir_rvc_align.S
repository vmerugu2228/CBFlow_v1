// dir_rvc_align — C extension and the fetch aligner: 32-bit instructions straddling a word
// boundary, branch / jump targets with pc[1] = 1, compressed jumps and their link values,
// JALR bit-0 clearing, illegal compressed encodings (all-zero and reserved ones) with
// mepc / mcause / mtval. Validated on Spike.
#include "dir_common.h"

// 32-bit instruction(s), never compressed
.macro W32 insn:vararg
  .option push
  .option norvc
  \insn
  .option pop
.endm

// execute the 16-bit word `enc` at an address with pc[1] = \half; it must raise an illegal
// instruction exception with mepc = its address and mtval = 0 or the encoding
.macro ILL16 enc, half
  .balign 4
  .if \half
  c.nop
  .endif
  EXPECT_TRAP 778f
776:
  .2byte \enc
  c.nop
  c.nop
  MUST_NOT_REACH
  .balign 4
778:
  CHK_CSR mcause, 2
  la   a0, 776b
  csrr a1, mepc
  CHK_RR a1, a0
  csrr a1, mtval
  CHK_EQ2 a1, 0, \enc
.endm

DIR_INIT
  .option rvc

  // ------------------------------------------------------------ straddling 32-bit instructions
  .balign 4
  c.li  a0, 1               // pc % 4 == 0
  W32   addi a0, a0, 0x100  // pc % 4 == 2: straddles
  W32   addi a0, a0, 0x200  // straddles
  W32   slli a0, a0, 4      // straddles
  c.addi a0, 2              // back to pc % 4 == 0 afterwards
  W32   xori a0, a0, 0x555  // aligned
  CHK_EQ a0, 0x3012 ^ 0x555
  // straddling load / store / multiply / branch (not taken) / CSR access
  la    s0, dat
  .balign 4
  c.li  a1, 7
  W32   lw   a0, 0(s0)      // straddling load
  W32   add  a0, a0, a1     // straddling load-use
  W32   sw   a0, 4(s0)
  W32   mul  a2, a0, a1
  W32   beq  a0, x0, dir_fail_far
  W32   csrw mscratch, a2
  W32   csrr a3, mscratch
  c.nop
  lw    a4, 4(s0)
  CHK_EQ a4, 0x1007
  CHK_EQ a3, 0x7031
  // long alternation: 16, 32, 16, 16, 32, 32, 16 ...
  .balign 4
  c.li  a0, 0
  c.addi a0, 1
  W32   addi a0, a0, 1
  c.addi a0, 1
  c.addi a0, 1
  W32   addi a0, a0, 1
  W32   addi a0, a0, 1
  c.addi a0, 1
  W32   addi a0, a0, 1
  c.addi a0, 1
  W32   addi a0, a0, 1
  W32   addi a0, a0, 1
  W32   addi a0, a0, 1
  c.addi a0, 1
  c.addi a0, 1
  c.addi a0, 1
  W32   addi a0, a0, 1
  CHK_EQ a0, 16

  // ------------------------------------------------------------ targets with pc[1] = 1
  li    a0, 0
  W32   j t_c16             // jal to a 16-bit instruction at pc % 4 == 2
  .balign 4
  c.addi a0, 16             // skipped
t_c16:
  c.addi a0, 1
  c.addi a0, 1
  CHK_EQ a0, 2
  li    a0, 0
  W32   j t_w32             // jal to a straddling 32-bit instruction
  .balign 4
  c.addi a0, 16
t_w32:
  W32   addi a0, a0, 3
  c.addi a0, 1
  CHK_EQ a0, 4
  li    a0, 0
  W32   beq x0, x0, t_b16   // taken branch to pc % 4 == 2
  .balign 4
  c.addi a0, 16
t_b16:
  W32   addi a0, a0, 5
  CHK_EQ a0, 5
  li    a0, 0
  la    t0, t_r16
  W32   jalr ra, 0(t0)      // jalr to pc % 4 == 2
  .balign 4
  c.addi a0, 16
t_r16:
  c.addi a0, 7
  CHK_EQ a0, 7
  // backward branch to a pc % 4 == 2 target (loop body starts unaligned)
  li    a0, 0
  li    a1, 6
  .balign 4
  c.nop
t_loop:
  W32   addi a0, a0, 2
  c.addi a1, -1
  W32   bne a1, x0, t_loop
  CHK_EQ a0, 12
  // jump from pc % 4 == 2 (straddling jal) to an aligned and to an unaligned target
  li    a0, 0
  .balign 4
  c.nop
  W32   jal ra, t_al
  c.addi a0, 16
  .balign 4
t_al:
  c.addi a0, 1
  W32   jal ra, t_un        // at pc % 4 == 2
t_ret1:
  c.addi a0, 16
  .balign 4
  c.nop
t_un:
  c.addi a0, 1
  la    a1, t_ret1
  CHK_RR ra, a1             // link of a straddling jal = its address + 4
  CHK_EQ a0, 2

  // ------------------------------------------------------------ compressed jumps and links
  li    a0, 0
  .balign 4
  c.j   1f
  c.addi a0, 16
1:
  c.addi a0, 1
  .balign 4
  c.nop
  c.j   1f                  // c.j at pc % 4 == 2
  c.addi a0, 16
  c.addi a0, 16
1:
  c.addi a0, 1
  CHK_EQ a0, 2
  .balign 4
cjal_a:
  c.jal 1f                  // RV32C: link = pc + 2
cjal_r:
  c.addi a0, 16
1:
  la    a1, cjal_r
  CHK_RR ra, a1
  .balign 4
  c.nop
  c.jal 1f                  // at pc % 4 == 2
cjal_r2:
  c.addi a0, 16
1:
  la    a1, cjal_r2
  CHK_RR ra, a1
  la    t0, 1f
  li    ra, 0
  .balign 4
  c.jr  t0                  // no link
  c.addi a0, 16
  .balign 4
  c.nop
1:
  CHK_EQ ra, 0
  la    t0, 1f
  .balign 4
  c.nop
  c.jalr t0                 // link = pc + 2
cjalr_r:
  c.addi a0, 16
  .balign 4
1:
  la    a1, cjalr_r
  CHK_RR ra, a1
  // c.jalr with rs1 = ra: jumps to the old ra
  la    ra, 1f
  .balign 4
  c.jalr ra
cjalr_r2:
  c.addi a0, 16
  .balign 4
  c.nop
1:
  la    a1, cjalr_r2
  CHK_RR ra, a1
  CHK_EQ a0, 2
  // c.beqz / c.bnez taken and not taken, both alignments
  li    a0, 0
  li    s1, 0
  li    a5, 1
  .balign 4
  c.beqz s1, 1f             // taken
  c.addi a0, 16
1:
  c.bnez s1, dir_fail_near  // not taken, at pc % 4 == 2 or 0
  c.bnez a5, 1f             // taken
  c.addi a0, 16
  c.addi a0, 16
1:
  c.beqz a5, dir_fail_near  // not taken
  c.addi a0, 1
  // backward compressed loop
  li    a5, 5
1:
  c.addi a0, 1
  c.addi a5, -1
  c.bnez a5, 1b
  CHK_EQ a0, 6
  c.j   2f
dir_fail_near:
  j     dir_fail
2:
  // compressed load / store straight behind each other across alignments
  la    s0, dat
  li    a5, 0x4321
  .balign 4
  c.nop
  c.sw  a5, 8(s0)
  c.lw  a4, 8(s0)
  c.addi a4, 1
  c.sw  a4, 12(s0)
  c.lw  a3, 12(s0)
  CHK_EQ a3, 0x4322
  mv    s2, sp
  la    sp, dat
  c.swsp a3, 16(sp)
  c.lwsp a2, 16(sp)
  mv    sp, s2
  CHK_EQ a2, 0x4322

  // ------------------------------------------------------------ JALR target bit 0 is cleared (no misaligned trap with C)
  li    a0, 0
  la    t0, t_odd + 1
  W32   jalr ra, 0(t0)
  MUST_NOT_REACH
  .balign 4
  c.nop
t_odd:                      // pc % 4 == 2
  c.addi a0, 1
  la    t0, t_odd2 + 1
  c.jr  t0
  MUST_NOT_REACH
  .balign 4
t_odd2:
  c.addi a0, 1
  CHK_EQ a0, 2
  // mepc with bit 1 set: mret to pc % 4 == 2
  la    t0, t_mret
  csrw  mepc, t0
  li    t0, MSTATUS_MPP
  csrs  mstatus, t0
  mret
  MUST_NOT_REACH
  .balign 4
  c.nop
t_mret:
  W32   addi a0, a0, 1
  CHK_EQ a0, 3

  // ------------------------------------------------------------ illegal compressed encodings
  ILL16 0x0000, 0           // defined illegal instruction
  ILL16 0x0000, 1           // ... at pc % 4 == 2
  ILL16 0x8002, 0           // c.jr x0: reserved
  ILL16 0x4002, 1           // c.lwsp x0: reserved
  ILL16 0x6101, 0           // c.addi16sp, nzimm = 0: reserved
  ILL16 0x6081, 1           // c.lui x1, nzimm = 0: reserved
  ILL16 0x2000, 0           // c.fld: no D
  ILL16 0x6000, 1           // c.flw: no F
  ILL16 0xa000, 0           // c.fsd
  ILL16 0xe000, 1           // c.fsw
  ILL16 0x2002, 0           // c.fldsp
  ILL16 0x6002, 1           // c.flwsp
  ILL16 0x9c81, 0           // c.subw-space (100 111 ... 00 01): reserved on RV32
  ILL16 0x8000, 1           // funct3 = 100, op = 00: reserved (no Zcb)
  // two zero parcels behind each other: the first one traps
  .balign 4
  c.nop
  EXPECT_TRAP 1f
ill_pair:
  .2byte 0
  .2byte 0
  MUST_NOT_REACH
  .balign 4
1:
  CHK_CSR mcause, 2
  la    a0, ill_pair
  csrr  a1, mepc
  CHK_RR a1, a0
  CHK_CSR mtval, 0

  // illegal 32-bit instruction straddling a word boundary
  .balign 4
  c.nop
  EXPECT_TRAP 1f
ill_w32:
  .4byte 0x40001033         // OP, funct3 = 1, funct7 = 0x20: not an instruction
  c.nop
  MUST_NOT_REACH
  .balign 4
1:
  CHK_CSR mcause, 2
  la    a0, ill_w32
  csrr  a1, mepc
  CHK_RR a1, a0
  csrr  a1, mtval
  CHK_EQ2 a1, 0, 0x40001033

  // c.ebreak at pc % 4 == 2: breakpoint, mepc = its address, mtval = 0 or that address
  .balign 4
  c.nop
  EXPECT_TRAP 1f
cbrk:
  c.ebreak
  MUST_NOT_REACH
  .balign 4
1:
  CHK_CSR mcause, 3
  la    a0, cbrk
  csrr  a1, mepc
  CHK_RR a1, a0
  csrr  a1, mtval
  NEXT
  beqz  a1, 1f
  bne   a1, a0, dir_fail_far
1:
  // ecall at pc % 4 == 2 (straddling SYSTEM instruction)
  .balign 4
  c.nop
  EXPECT_TRAP 1f
strad_ecall:
  W32   ecall
  MUST_NOT_REACH
  .balign 4
1:
  CHK_CSR mcause, 11
  la    a0, strad_ecall
  csrr  a1, mepc
  CHK_RR a1, a0

  // ------------------------------------------------------------ FENCE.I: rewritten code is fetched
  // patch target: "c.li a0, 1 ; c.nop" -> "c.li a0, 2 ; c.nop", at pc % 4 == 2
  la    t0, patch
  jalr  ra, 0(t0)
  CHK_EQ a0, 1
  la    t0, patch
  li    t1, 0x4509          // c.li a0, 2
  sh    t1, 0(t0)
  fence.i
  jalr  ra, 0(t0)
  CHK_EQ a0, 2
  DIR_PASS

dir_fail_far:
  j     dir_fail

  .balign 4
  c.nop
patch:
  c.li  a0, 1
  c.nop
  ret

  .data
  .balign 16
dat: .word 0x1000, 0, 0, 0, 0, 0, 0, 0

DIR_DATA
