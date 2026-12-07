// dir_traps — synchronous exceptions and the trap CSRs: illegal instruction, ebreak, ecall
// from M and U, misaligned load / store, instruction / load / store access faults on bus-error
// addresses (incl. an instruction straddling the end of the RAM), mepc / mcause / mtval,
// mstatus MIE / MPIE / MPP stacking, mret to U and M, CSR privilege / read-only / unimplemented
// CSR traps, vectored mtvec (exceptions and CLINT interrupts), WFI wake-up, MPRV.
// Uses only the RAM and the CLINT (present in Spike): validated on Spike.
// opensky_riscv2 port (Ibex, spec F5): no A extension (LR / SC / AMO are illegal), misaligned
// loads / stores are split by the LSU (no misaligned trap; a split access whose second half
// hits a bus error is an access fault), mseccfg exists (Ibex PMP, see c/dir_smepmp.c), and
// the vector tables sit on 256-byte boundaries (Ibex mtvec BASE[31:8]).
#include "dir_common.h"

// `insn` must raise exception `cause` with mepc = its address; leaves mtval in a1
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

// run `insn` in U-mode; it must raise `cause` (the trap brings the test back to M-mode)
.macro U_TRAP_T cause, insn:vararg
  EXPECT_TRAP 778f
  ENTER_U 776f
776:
  \insn
  ecall                     // not reached when the instruction traps (cause would be 8)
778:
  CHK_CSR mcause, \cause
  la   a0, 776b
  csrr a1, mepc
  CHK_RR a1, a0
  csrr a1, mstatus
  srli a1, a1, 11
  andi a1, a1, 3
  CHK_EQ a1, 0              // MPP = U
  csrr a1, mtval
.endm

DIR_INIT
  .option norvc
  la   s0, dat

  // ------------------------------------------------------------ illegal instruction
  TRAP_T 2, .4byte 0x40001033
  CHK_EQ2 a1, 0, 0x40001033
  TRAP_T 2, .4byte 0x0000007f           // unused major opcode ... 
  TRAP_T 2, .4byte 0xffffffff
  TRAP_T 2, .4byte 0x02000053           // OP-FP (no F)
  TRAP_T 2, .4byte 0x00003003           // ld: RV64 only
  TRAP_T 2, .4byte 0x00007003           // LOAD funct3 = 7
  TRAP_T 2, .4byte 0x00003023           // sd
  TRAP_T 2, .4byte 0x0000201b           // OP-IMM-32
  TRAP_T 2, .4byte 0x02001013           // slli shamt[5] = 1 (RV32)
  TRAP_T 2, .4byte 0x0000302f           // AMO funct3 = 3 (64-bit)
  TRAP_T 2, .4byte 0x1005a52f           // lr.w a0, (a1): no A extension (spec: RV32IMC)
  TRAP_T 2, .4byte 0x00c5a52f           // amoadd.w a0, a2, (a1)
  TRAP_T 2, .4byte 0x10200073           // sret: no S-mode
  TRAP_T 2, .4byte 0x00200073           // uret
  TRAP_T 2, .4byte 0x00000067 | (1 << 12)  // jalr funct3 != 0
  TRAP_T 2, .4byte 0x00002063           // BRANCH funct3 = 2
  // rd of a trapping instruction is not written; the instruction behind it has no effect
  li   a2, 0x1234
  li   a3, 0x5678
  EXPECT_TRAP 1f
  .4byte 0x40001633                     // would be "?? a2, x0, x0"
  li   a3, 0
1:
  CHK_EQ a2, 0x1234
  CHK_EQ a3, 0x5678

  // ------------------------------------------------------------ ebreak / ecall (M)
  TRAP_T 3, ebreak
  NEXT
  beqz a1, 1f                           // mtval: 0 or the address of the ebreak
  bne  a1, a0, dir_fail_far
1:
  TRAP_T 11, ecall
  CHK_EQ a1, 0

  // ------------------------------------------------------------ mstatus stacking on a trap
  li   t0, MSTATUS_MIE                  // MIE = 1 (mie = 0: nothing can interrupt)
  csrw mstatus, t0
  EXPECT_TRAP 1f
  ecall
1:
  CHK_CSR mstatus, 0x1880               // MIE 0, MPIE 1, MPP M
  csrw mstatus, x0
  EXPECT_TRAP 1f
  ecall
1:
  CHK_CSR mstatus, 0x1800               // MPIE 0, MPP M
  // mret: MIE <- MPIE, MPIE <- 1, MPP <- U, privilege <- MPP
  li   t0, 0x1880
  csrw mstatus, t0
  la   t0, 1f
  csrw mepc, t0
  mret
  MUST_NOT_REACH
1:
  CHK_CSR mstatus, 0x0088               // still M (CSR readable), MIE 1, MPIE 1, MPP U
  li   t0, 0x1800
  csrw mstatus, t0
  la   t0, 1f
  csrw mepc, t0
  mret
  MUST_NOT_REACH
1:
  CHK_CSR mstatus, 0x0080               // MIE 0, MPIE 1, MPP U
  // the instruction behind mret is not executed
  li   a2, 0
  li   t0, 0x1800
  csrw mstatus, t0
  la   t0, 1f
  csrw mepc, t0
  mret
  li   a2, 1
1:
  CHK_EQ a2, 0

  // ------------------------------------------------------------ U-mode: ecall, privilege
  csrw mstatus, x0
  U_TRAP_T 8, ecall
  CHK_EQ a1, 0
  // from U with MPIE = 1: MIE = 1 in U; the trap stacks it
  li   t0, MSTATUS_MPIE
  csrw mstatus, t0
  U_TRAP_T 8, ecall
  CHK_CSR mstatus, 0x0080               // MPP U, MPIE 1 (MIE was 1 in U), MIE 0
  csrw mstatus, x0
  U_TRAP_T 8, ecall
  CHK_CSR mstatus, 0x0000
  U_TRAP_T 3, ebreak
  U_TRAP_T 2, csrr a2, mstatus          // M-mode CSR from U
  U_TRAP_T 2, csrw mscratch, x0
  U_TRAP_T 2, csrr a2, misa
  U_TRAP_T 2, csrr a2, mhartid
  U_TRAP_T 2, csrrs a2, mepc, x0
  U_TRAP_T 2, csrr a2, pmpcfg0
  U_TRAP_T 2, mret                      // mret needs M
  U_TRAP_T 2, .4byte 0x40001033
  li   t0, MSTATUS_TW
  csrs mstatus, t0
  U_TRAP_T 2, wfi                       // TW = 1: wfi traps in U (no interrupt is enabled)
  csrc mstatus, t0
  // mret with MPP = U clears MPRV (privileged spec 1.12)
  li   t0, MSTATUS_MPRV
  csrs mstatus, t0
  U_TRAP_T 8, ecall
  csrr a1, mstatus
  li   t0, MSTATUS_MPRV
  and  a1, a1, t0
  CHK_EQ a1, 0
  // mret with MPP = M keeps MPRV
  li   t0, MSTATUS_MPRV | MSTATUS_MPP
  csrw mstatus, t0
  la   t0, 1f
  csrw mepc, t0
  mret
1:
  CHK_CSR mstatus, 0x00020080
  csrw mstatus, x0
  // MPRV = 1 with MPP = U: loads / stores run as U (PMP entry 7 lets U access everything)
  li   t0, MSTATUS_MPRV
  csrw mstatus, t0
  li   a2, 0x7e57
  sw   a2, 0(s0)
  lw   a3, 0(s0)
  csrw mstatus, x0
  CHK_EQ a3, 0x7e57

  // ------------------------------------------------------------ CSR access exceptions (M-mode)
  TRAP_T 2, csrw mvendorid, x0          // read-only CSR, write
  TRAP_T 2, csrw marchid, x0
  TRAP_T 2, csrw mimpid, x0
  TRAP_T 2, csrw mhartid, x0
  TRAP_T 2, csrrwi a2, mhartid, 0
  TRAP_T 2, csrrsi a2, mvendorid, 1     // set with a non-zero mask is a write
  TRAP_T 2, csrrci a2, mvendorid, 1
  li   t0, 1
  TRAP_T 2, csrrs a2, mhartid, t0       // rs1 != x0 is a write even when the value is 0 ...
  li   t0, 0
  TRAP_T 2, csrrs a2, mhartid, t0       // ... (decided by the register number, not its value)
  TRAP_T 2, csrw cycle, x0              // user counters are read-only
  TRAP_T 2, csrw 0xf15, x0              // mconfigptr
  TRAP_T 2, csrr a2, satp               // no S-mode
  TRAP_T 2, csrr a2, stvec
  TRAP_T 2, csrr a2, sstatus
  TRAP_T 2, csrr a2, scounteren
  TRAP_T 2, csrr a2, medeleg            // no S-mode: medeleg / mideleg do not exist
  TRAP_T 2, csrr a2, mideleg
  TRAP_T 2, csrr a2, fcsr               // no F
  TRAP_T 2, csrr a2, 0x7b0              // dcsr: debug mode only
  TRAP_T 2, csrr a2, 0x7b1              // dpc
  TRAP_T 2, csrr a2, 0x7b2              // dscratch0
  TRAP_T 2, csrw 0x7b0, x0
  TRAP_T 2, csrr a2, 0x5c0              // unallocated
  TRAP_T 2, csrr a2, 0xfc0              // unallocated custom read-only
  TRAP_T 2, csrr a2, 0x600              // hstatus
  // a trapping CSR instruction writes neither rd nor the CSR
  li   a2, 0x4444
  TRAP_T 2, csrrw a2, mhartid, a2
  CHK_EQ a2, 0x4444

  // ------------------------------------------------------------ misaligned loads / stores: split by the LSU (spec F5)
  li   a3, 0x44332211
  sw   a3, 0(s0)
  li   a3, 0x88776655
  sw   a3, 4(s0)
  addi s1, s0, 1
  lw   a2, 0(s1)
  CHK_EQ a2, 0x55443322
  addi s1, s0, 2
  lw   a2, 0(s1)
  CHK_EQ a2, 0x66554433
  addi s1, s0, 3
  lw   a2, 0(s1)
  CHK_EQ a2, 0x77665544
  addi s1, s0, 1
  lh   a2, 0(s1)
  CHK_EQ a2, 0x3322
  addi s1, s0, 3
  lhu  a2, 0(s1)
  CHK_EQ a2, 0x5544
  li   a3, 0x0000ff80
  sw   a3, 8(s0)
  addi s1, s0, 7
  lh   a2, 0(s1)                        // bytes 0x88, 0x80: sign-extended
  CHK_EQ a2, 0xffff8088
  li   a2, 0xa1b2c3d4
  addi s1, s0, 1
  sw   a2, 0(s1)
  lw   a4, 0(s0)
  CHK_EQ a4, 0xb2c3d411
  lw   a4, 4(s0)
  CHK_EQ a4, 0x887766a1
  li   a2, 0xeeff
  addi s1, s0, 3
  sh   a2, 0(s1)
  lw   a4, 0(s0)
  CHK_EQ a4, 0xffc3d411
  lw   a4, 4(s0)
  CHK_EQ a4, 0x887766ee
  // a misaligned load feeding the next instruction
  li   a3, 0x00000123
  sw   a3, 8(s0)
  sw   x0, 12(s0)
  addi s1, s0, 9
  lw   a2, 0(s1)
  addi a3, a2, 1
  CHK_EQ a3, 2
  // a misaligned word whose second half lies behind the RAM: load / store access fault,
  // mtval = the access address or the address of the faulting half; rd unchanged
  li   s1, RAM_END - 2
  li   a2, 0x4444
  TRAP_T 5, lw a2, 0(s1)
  li   t0, RAM_END
  NEXT
  beq  a1, s1, 1f
  bne  a1, t0, dir_fail_far
1:
  CHK_EQ a2, 0x4444
  TRAP_T 7, sw a2, 0(s1)
  li   t0, RAM_END
  NEXT
  beq  a1, s1, 1f
  bne  a1, t0, dir_fail_far
1:

  // ------------------------------------------------------------ access faults on a bus-error address
  li   s1, BUS_ERR_ADDR
  li   a2, 0x4444
  TRAP_T 5, lw a2, 0(s1)
  CHK_RR a1, s1
  CHK_EQ a2, 0x4444
  addi s2, s1, 3
  TRAP_T 5, lbu a2, 3(s1)
  CHK_RR a1, s2
  addi s2, s1, 2
  TRAP_T 5, lh a2, 2(s1)
  CHK_RR a1, s2
  TRAP_T 7, sw a2, 0(s1)
  CHK_RR a1, s1
  addi s2, s1, 1
  TRAP_T 7, sb a2, 1(s1)
  CHK_RR a1, s2
  li   s1, RAM_END                      // first address behind the RAM
  TRAP_T 5, lw a2, 0(s1)
  CHK_RR a1, s1
  TRAP_T 7, sw a2, 0(s1)
  CHK_RR a1, s1
  lw   a2, -4(s1)                       // the last RAM word is fine
  li   s1, 0x7ffffffc                   // just below the RAM
  TRAP_T 5, lw a2, 0(s1)
  CHK_RR a1, s1
  // instruction access fault: jump to a bus-error address
  li   s1, BUS_ERR_ADDR
  EXPECT_TRAP 1f
  jalr ra, 0(s1)
ret_bus:
  MUST_NOT_REACH
1:
  CHK_CSR mcause, 1
  csrr a1, mepc
  CHK_RR a1, s1                         // mepc = the unfetchable pc
  csrr a1, mtval
  CHK_RR a1, s1
  la   a0, ret_bus
  CHK_RR ra, a0                         // the jump itself completed (link written)
  // target at pc % 4 == 2 in the bus-error region
  li   s1, BUS_ERR_ADDR + 0x102
  EXPECT_TRAP 1f
  jr   s1
  MUST_NOT_REACH
1:
  CHK_CSR mcause, 1
  csrr a1, mepc
  CHK_RR a1, s1
  csrr a1, mtval
  CHK_RR a1, s1
  // a 32-bit instruction whose second half lies behind the end of the RAM:
  // mepc = its address, mtval = the address of the half that faulted
  li   s1, RAM_END - 4
  li   t0, 0x00010001                   // c.nop ; first half of "addi a0, a0, 1" (0x00150513)
  li   t1, 0x05130001
  sw   t1, 0(s1)
  fence.i
  EXPECT_TRAP 1f
  jr   s1
  MUST_NOT_REACH
1:
  CHK_CSR mcause, 1
  li   a0, RAM_END - 2
  csrr a1, mepc
  CHK_RR a1, a0
  csrr a1, mtval
  CHK_EQ a1, RAM_END
  // a 16-bit instruction in the last two bytes of the RAM executes; the fetch behind it faults
  li   t1, 0x05050001                   // c.nop ; c.addi a0, 1
  sw   t1, 0(s1)
  fence.i
  li   a0, 10
  EXPECT_TRAP 1f
  jr   s1
  MUST_NOT_REACH
1:
  CHK_CSR mcause, 1
  CHK_CSR mepc, RAM_END
  CHK_CSR mtval, RAM_END
  CHK_EQ a0, 11

  // ------------------------------------------------------------ vectored mtvec
  la   t0, vtable + 1
  csrw mtvec, t0
  // exceptions use the base
  la   s3, 1f
  ecall
  MUST_NOT_REACH
1:
  CHK_EQ s4, 100                        // came through entry 0
  CHK_CSR mcause, 11
  la   s3, 1f
  .4byte 0x40001033
  MUST_NOT_REACH
1:
  CHK_EQ s4, 100
  CHK_CSR mcause, 2
  // machine software interrupt (CLINT msip) -> base + 4 * 3
  la   s3, 1f
  li   s4, 0
  li   t0, MIP_MSIP
  csrw mie, t0
  li   t1, CLINT_MSIP
  li   t0, 1
  sw   t0, 0(t1)
  csrsi mstatus, MSTATUS_MIE
  li   t2, 20000
2:
  addi t2, t2, -1
  bnez t2, 2b
  MUST_NOT_REACH
1:
  CHK_EQ s4, 103
  CHK_CSR mcause, 0x80000003
  CHK_CSR mstatus, 0x1880               // MPIE = 1 (was enabled), MIE = 0, MPP = M
  li   t1, CLINT_MSIP
  sw   x0, 0(t1)
  // machine timer interrupt (CLINT mtimecmp = 0) -> base + 4 * 7
  la   s3, 1f
  li   s4, 0
  li   t0, MIP_MTIP
  csrw mie, t0
  li   t1, CLINT_MTIMECMP
  sw   x0, 0(t1)
  sw   x0, 4(t1)
  csrsi mstatus, MSTATUS_MIE
  li   t2, 20000
2:
  addi t2, t2, -1
  bnez t2, 2b
  MUST_NOT_REACH
1:
  CHK_EQ s4, 107
  CHK_CSR mcause, 0x80000007
  csrr a1, mip
  andi a1, a1, MIP_MTIP
  CHK_EQ a1, MIP_MTIP
  li   t1, CLINT_MTIMECMP
  li   t0, -1
  sw   t0, 4(t1)
  sw   t0, 0(t1)
  csrw mie, x0
  csrw mstatus, x0
  la   t0, dir_mtvec + 1
  csrw mtvec, t0

  // ------------------------------------------------------------ WFI
  // (a) interrupt pending-and-enabled in mie but mstatus.MIE = 0: wfi resumes, no trap
  li   t0, MIP_MTIP
  csrw mie, t0
  li   t1, CLINT_MTIME
  lw   t2, 0(t1)
  addi t2, t2, 300
  li   t1, CLINT_MTIMECMP
  sw   x0, 4(t1)
  sw   t2, 0(t1)                        // timer fires a little later
  li   a2, 0
  wfi
  addi a2, a2, 1
  CHK_EQ a2, 1
  csrr a1, mip
  andi a1, a1, MIP_MTIP
  CHK_EQ a1, MIP_MTIP                   // it woke up because the timer is pending
  li   t1, CLINT_MTIMECMP
  li   t0, -1
  sw   t0, 4(t1)
  sw   t0, 0(t1)
  // (b) with mstatus.MIE = 1: the interrupt is taken, mepc = the instruction behind the wfi
  li   t1, CLINT_MTIME
  lw   t2, 0(t1)
  addi t2, t2, 300
  li   t1, CLINT_MTIMECMP
  sw   x0, 4(t1)
  sw   t2, 0(t1)
  EXPECT_TRAP 1f
  csrsi mstatus, MSTATUS_MIE
wfi_b:
  wfi
wfi_b_next:
  nop
  nop
  li   t2, 20000
2:
  addi t2, t2, -1
  bnez t2, 2b
  MUST_NOT_REACH
1:
  CHK_CSR mcause, 0x80000007
  la   a0, wfi_b_next
  csrr a1, mepc
  NEXT
  bltu a1, a0, dir_fail_far             // never the wfi itself (it has retired)
  li   t1, CLINT_MTIMECMP
  li   t0, -1
  sw   t0, 4(t1)
  sw   t0, 0(t1)
  csrw mie, x0
  csrw mstatus, x0
  // (c) wfi in M with TW = 1 is legal; here an interrupt is already pending -> falls through
  li   t0, MSTATUS_TW
  csrs mstatus, t0
  li   t0, MIP_MSIP
  csrw mie, t0
  li   t1, CLINT_MSIP
  li   t0, 1
  sw   t0, 0(t1)
  wfi
  sw   x0, 0(t1)
  csrw mie, x0
  csrw mstatus, x0
  DIR_PASS

dir_fail_far:
  j    dir_fail

  // vector table: entry n sets s4 = 100 + n and continues at the address in s3
  .balign 256                           // Ibex mtvec BASE[31:8]
vtable:
  j    v0
  j    dir_unexpected
  j    dir_unexpected
  j    v3
  j    dir_unexpected
  j    dir_unexpected
  j    dir_unexpected
  j    v7
  j    dir_unexpected
  j    dir_unexpected
  j    dir_unexpected
  j    v11
v0:
  li   s4, 100
  jr   s3
v3:
  li   s4, 103
  jr   s3
v7:
  li   s4, 107
  jr   s3
v11:
  li   s4, 111
  jr   s3

  .data
  .balign 16
dat: .word 0, 0, 0, 0

DIR_DATA
