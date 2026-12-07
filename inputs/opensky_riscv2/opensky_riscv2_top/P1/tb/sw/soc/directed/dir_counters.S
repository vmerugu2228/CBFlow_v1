// dir_counters — Zicntr / Zihpm as the privileged spec defines them: mcycle / minstret count
// and are writable (64-bit, carry into the high half), minstret is exact, mcountinhibit,
// cycle / time / instret / hpmcounter3 from U-mode gated by mcounteren, mhpmcounter3..31 and
// mhpmevent3..31 all exist (unimplemented ones read zero). Validated on Spike.
// The Ibex event assignment of mhpmcounter3..6 is in dir_hpm.S.
// opensky_riscv2 port: the trap path of dir_common.h is 5 instructions (jump table + 4), and
// the Zicntr user view (cycle / time / instret / hpmcounter*, gated by mcounteren — spec F7
// and the spec's ISA string) is checked LAST, so a core without the user counters fails
// with a check number that points there (see the README, open question on Zicntr).
#include "dir_common.h"

// U-mode read of `csr`: must trap as illegal instruction
.macro U_DENIED csr
  EXPECT_TRAP 778f
  ENTER_U 776f
776:
  csrr a2, \csr
  ecall
778:
  CHK_CSR mcause, 2
  la   a0, 776b
  csrr a1, mepc
  CHK_RR a1, a0
.endm
// U-mode read of `csr`: must work (value left in a2)
.macro U_ALLOWED csr
  EXPECT_TRAP 778f
  ENTER_U 776f
776:
  csrr a2, \csr
  ecall
778:
  CHK_CSR mcause, 8
.endm

DIR_INIT
  .option norvc

  // ------------------------------------------------------------ minstret is exact
  // (no check macros between two reads: every instruction in between is counted)
  csrr s1, minstret
  nop
  nop
  nop
  nop
  nop
  csrr s2, minstret                     // +6: the first csrr and 5 nops
  csrr s3, minstret                     // +1
  li   t0, 100
  li   t1, 7
  csrr s4, minstret
  j    1f                               // taken jump, taken branch, divide, multiply, load-use
  nop
1:
  beq  x0, x0, 2f
  nop
2:
  div  t2, t0, t1
  mul  t2, t0, t1
  lw   t2, 0(sp)
  addi t2, t2, 1
  csrr s5, minstret                     // +7
  .option rvc
  csrr s6, minstret
  c.nop
  c.nop
  c.nop
  csrr s7, minstret                     // +4: compressed instructions count one each
  .option norvc
  sub  a2, s2, s1
  CHK_EQ a2, 6
  sub  a2, s3, s2
  CHK_EQ a2, 1
  sub  a2, s5, s4
  CHK_EQ a2, 7
  sub  a2, s7, s6
  CHK_EQ a2, 4
  // an instruction that traps does not retire
  EXPECT_TRAP 1f
  csrr s1, minstret
  ecall
1:
  csrr s2, minstret
  sub  a2, s2, s1
  CHK_EQ a2, 6                          // csrr + the 5 instructions of the trap path, not the ecall
  EXPECT_TRAP 1f
  csrr s1, minstret
  .4byte 0x40001033                     // illegal
1:
  csrr s2, minstret
  sub  a2, s2, s1
  CHK_EQ a2, 6
  // a write sets the counter: the writing instruction is not counted on top of the new value
  li   t0, 1000
  csrw minstret, t0
  csrr s1, minstret
  csrr s2, minstret
  CHK_EQ s1, 1000
  CHK_EQ s2, 1001
  // 64 bits: carry from minstret into minstreth
  csrw minstreth, x0
  li   t0, -1
  csrw minstret, t0
  csrr s1, minstreth                    // count = 0x0_ffffffff
  csrr s2, minstreth                    // count = 0x1_00000000
  csrr s3, minstret                     // 1
  CHK_EQ s1, 0
  CHK_EQ s2, 1
  CHK_EQ s3, 1
  li   t0, 0x12345678
  csrw minstreth, t0
  csrr s1, minstreth
  CHK_EQ s1, 0x12345678
  csrw minstreth, x0

  // ------------------------------------------------------------ mcycle
  csrr s1, mcycle
  csrr s3, minstret
  li   t5, 50
1:
  addi t5, t5, -1
  bnez t5, 1b
  csrr s2, mcycle
  csrr s4, minstret
  sub  a2, s2, s1                       // cycles
  sub  a3, s4, s3                       // instructions (103)
  NEXT
  bltu a2, a3, dir_fail_far             // at least one cycle per instruction
  li   t6, 100000
  bgeu a2, t6, dir_fail_far
  li   t0, 0x40000000
  csrw mcycle, t0
  csrr s1, mcycle
  sub  a2, s1, t0
  NEXT
  li   t6, 256
  bgeu a2, t6, dir_fail_far             // written value, plus a few cycles
  csrw mcycleh, x0
  li   t0, -16
  csrw mcycle, t0
  li   t5, 30
1:
  addi t5, t5, -1
  bnez t5, 1b
  CHK_CSR mcycleh, 1                    // carry
  csrr s1, mcycle
  NEXT
  li   t6, 100000
  bgeu s1, t6, dir_fail_far
  csrw mcycleh, x0

  // ------------------------------------------------------------ mcountinhibit
  li   t0, 4                            // IR
  csrw mcountinhibit, t0
  csrr s1, minstret
  nop
  nop
  nop
  csrr s2, minstret
  csrr s3, mcycle
  nop
  csrr s4, mcycle
  CHK_RR s1, s2                         // frozen
  NEXT
  bgeu s3, s4, dir_fail_far             // mcycle still runs
  li   t0, 77
  csrw minstret, t0                     // writable while inhibited
  csrr s1, minstret
  csrr s2, minstret
  CHK_EQ s1, 77
  CHK_EQ s2, 77
  li   t0, 1                            // CY
  csrw mcountinhibit, t0
  csrr s1, mcycle
  nop
  nop
  nop
  csrr s2, mcycle
  csrr s3, minstret
  nop
  csrr s4, minstret
  CHK_RR s1, s2
  sub  a2, s4, s3
  CHK_EQ a2, 2                          // minstret runs again
  li   t0, 5
  csrw mcountinhibit, t0
  csrr s1, mcycle
  csrr s3, minstret
  nop
  csrr s2, mcycle
  csrr s4, minstret
  CHK_RR s1, s2
  CHK_RR s3, s4
  csrw mcountinhibit, x0
  csrr s1, mcycle
  csrr s3, minstret
  nop
  csrr s2, mcycle
  csrr s4, minstret
  NEXT
  bgeu s1, s2, dir_fail_far
  bgeu s3, s4, dir_fail_far

  // ------------------------------------------------------------ HPM CSRs: 3..31 all exist
  csrr a2, mhpmcounter3
  csrr a2, mhpmcounter6
  csrr a2, mhpmcounter3h
  csrr a2, mhpmcounter6h
  csrr a2, mhpmevent3
  csrr a2, mhpmevent6
  li   t0, -1
  csrw mhpmcounter7, t0                 // not implemented: read-only zero, no trap
  csrw mhpmcounter31, t0
  csrw mhpmcounter7h, t0
  csrw mhpmcounter31h, t0
  csrw mhpmevent7, t0
  csrw mhpmevent31, t0
  CHK_CSR mhpmcounter7, 0
  CHK_CSR mhpmcounter31, 0
  CHK_CSR mhpmcounter7h, 0
  CHK_CSR mhpmcounter31h, 0
  CHK_CSR mhpmevent7, 0
  CHK_CSR mhpmevent31, 0

  // ------------------------------------------------------------ Zicntr / Zihpm user view (spec F7)
  // the user CSRs read the machine counters: instreth / cycleh after a write of the high half
  li   t0, 0x12345678
  csrw minstreth, t0
  csrr s1, instreth
  CHK_EQ s1, 0x12345678
  csrw minstreth, x0
  li   t0, 1
  csrw mcycleh, t0
  csrr s1, cycle
  csrr s2, mcycle
  NEXT
  bltu s2, s1, dir_fail_far
  CHK_CSR cycleh, 1
  csrw mcycleh, x0
  CHK_CSR hpmcounter7, 0
  CHK_CSR hpmcounter31, 0
  // ------------------------------------------------------------ user counters gated by mcounteren
  csrw mcounteren, x0
  csrr a2, cycle                        // M-mode is never gated
  csrr a2, time
  csrr a2, instret
  csrr a2, hpmcounter3
  csrr a2, cycleh
  csrr a2, timeh
  csrr a2, instreth
  csrr a2, hpmcounter3h
  U_DENIED cycle
  U_DENIED time
  U_DENIED instret
  U_DENIED hpmcounter3
  U_DENIED cycleh
  U_DENIED timeh
  U_DENIED instreth
  U_DENIED hpmcounter3h
  li   t0, 1                            // CY
  csrw mcounteren, t0
  csrr s1, mcycle
  U_ALLOWED cycle
  csrr s2, mcycle
  NEXT
  bltu a2, s1, dir_fail_far             // the value U read lies between two M reads
  bltu s2, a2, dir_fail_far
  U_ALLOWED cycleh
  U_DENIED time
  U_DENIED instret
  U_DENIED hpmcounter3
  U_DENIED instreth
  li   t0, 2                            // TM
  csrw mcounteren, t0
  U_ALLOWED time
  U_ALLOWED timeh
  U_DENIED cycle
  U_DENIED instret
  li   t0, 4                            // IR
  csrw mcounteren, t0
  csrr s1, minstret
  U_ALLOWED instret
  csrr s2, minstret
  NEXT
  bltu a2, s1, dir_fail_far
  bltu s2, a2, dir_fail_far
  U_ALLOWED instreth
  U_DENIED cycle
  U_DENIED time
  U_DENIED hpmcounter3
  li   t0, 8                            // HPM3
  csrw mcounteren, t0
  U_ALLOWED hpmcounter3
  U_ALLOWED hpmcounter3h
  U_DENIED hpmcounter4
  U_DENIED cycle
  li   t0, 7
  csrw mcounteren, t0
  U_ALLOWED cycle
  U_ALLOWED time
  U_ALLOWED instret
  // user counters are read-only for U as well
  EXPECT_TRAP 1f
  ENTER_U 2f
2:
  csrw cycle, x0
  ecall
1:
  CHK_CSR mcause, 2
  // the machine counters stay M-only
  U_DENIED mcycle
  U_DENIED minstret
  U_DENIED mcounteren
  U_DENIED mcountinhibit
  csrw mcounteren, x0

  DIR_PASS

dir_fail_far:
  j    dir_fail

DIR_DATA
