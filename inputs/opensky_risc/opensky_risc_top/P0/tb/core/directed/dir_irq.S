// dir_irq — interrupts driven by the testbench test device (IRQ_LEVEL / IRQ_ARM / IRQ_DELAY at
// 0x9000_0000): MSI / MTI / MEI masking by mie and mstatus.MIE, mip, priority MEI > MSI > MTI,
// vectored dispatch, a level that goes away before it is enabled, WFI wake-up with exact mepc,
// and cycle-accurate delay sweeps over the "every instruction exactly once" sequence (load-use,
// store / load, MUL, long DIV, branches, compressed and straddling instructions) in M-mode, in
// U-mode with MIE = 0, and across slow (non-TCM) device accesses. Also the device's mtime /
// mtimecmp / cycle registers and the time CSR.
// @device
#define IRQ_USE_DEV
#include "dir_common.h"
#include "dir_irq_common.h"

.macro DEV_W off, v
  li   t5, DEV_BASE
  li   t6, \v
  sw   t6, \off(t5)
.endm
.macro DEV_R r, off
  li   \r, DEV_BASE
  lw   \r, \off(\r)
.endm
// one line: masked by mie, masked by MIE, taken with the right cause, removed by the handler
.macro LINE_T bit, mipbit, cause
  csrw mstatus, x0
  IRQ_RESET
  li   t0, 0x888 & ~\mipbit
  csrw mie, t0
  csrsi mstatus, MSTATUS_MIE
  DEV_W DEV_IRQ_LEVEL, \bit
  IRQ_IDLE 0                            // not enabled in mie
  csrr a1, mip
  CHK_EQ a1, \mipbit                    // exactly this line is pending
  csrci mstatus, MSTATUS_MIE
  li   t0, \mipbit
  csrw mie, t0
  IRQ_IDLE 0                            // mstatus.MIE = 0
  csrsi mstatus, MSTATUS_MIE
  IRQ_WAIT 1
  IRQ_IDLE 1
  IRQ_GET a1, irq_causes, 0
  CHK_EQ a1, \cause
  CHK_CSR mcause, 0x80000000 | \cause
  IRQ_GET a1, irq_mstatus
  CHK_EQ a1, 0x1880
  IRQ_GET a1, irq_mip
  CHK_EQ a1, \mipbit
  CHK_CSR mip, 0
  DEV_R a1, DEV_IRQ_LEVEL
  CHK_EQ a1, 0
.endm
// lines `level` raised together with MIE = 0, then enabled: handled in the order c1, c2, c3
.macro PRIO_T level, n, c1, c2, c3=0
  csrw mstatus, x0
  IRQ_RESET
  li   t0, 0x888
  csrw mie, t0
  DEV_W DEV_IRQ_LEVEL, \level
  li   t5, 50
1:
  addi t5, t5, -1
  bnez t5, 1b
  csrsi mstatus, MSTATUS_MIE
  IRQ_WAIT \n
  IRQ_IDLE \n
  IRQ_GET a1, irq_causes, 0
  CHK_EQ a1, \c1
  IRQ_GET a1, irq_causes, 1
  CHK_EQ a1, \c2
  .if \n > 2
  IRQ_GET a1, irq_causes, 2
  CHK_EQ a1, \c3
  .endif
.endm

DIR_INIT
  .option norvc
  IRQ_INSTALL 0
  IRQ_RESET

  // ------------------------------------------------------------ the device itself (slow data port)
  DEV_R a1, DEV_ID
  CHK_EQ a1, 0x53524531
  li   s0, DEV_BASE
  li   a0, 0x11223344
  sw   a0, DEV_SCRATCH0(s0)
  lw   a1, DEV_SCRATCH0(s0)             // device load right behind a device store
  CHK_RR a1, a0
  li   a0, 0xaa
  sb   a0, DEV_SCRATCH0 + 1(s0)
  lw   a1, DEV_SCRATCH0(s0)
  CHK_EQ a1, 0x1122aa44
  lbu  a1, DEV_SCRATCH0 + 3(s0)
  addi a1, a1, 1                        // load-use on a slow load
  CHK_EQ a1, 0x12
  lh   a1, DEV_SCRATCH0(s0)
  CHK_EQ a1, 0xffffaa44
  li   a0, 0xbeef
  sh   a0, DEV_SCRATCH0 + 6(s0)
  lw   a1, DEV_SCRATCH0 + 4(s0)
  CHK_EQ a1, 0xbeef0000
  lw   a1, DEV_SCRATCH0(s0)             // device load, RAM store, RAM load, device store mixed
  la   t0, seq_got
  sw   a1, 0(t0)
  lw   a2, 0(t0)
  sw   a2, DEV_SCRATCH0 + 8(s0)
  lw   a3, DEV_SCRATCH0 + 8(s0)
  CHK_EQ a3, 0x1122aa44
  // cycle counter runs
  lw   a1, DEV_CYCLE_LO(s0)
  nop
  lw   a2, DEV_CYCLE_LO(s0)
  NEXT
  bgeu a1, a2, dir_fail_far
  // console
  la   t0, hello
1:
  lbu  t1, 0(t0)
  beqz t1, 2f
  sw   t1, DEV_PUTCHAR(s0)
  addi t0, t0, 1
  j    1b
2:
  // mtime / mtimecmp: the device registers and the CLINT ones are the same
  li   t0, CLINT_MTIMECMP
  li   a0, 0x12345678
  sw   a0, DEV_MTIMECMP_LO(s0)
  lw   a1, 0(t0)
  CHK_RR a1, a0
  li   a0, -1
  sw   a0, 0(t0)
  lw   a1, DEV_MTIMECMP_LO(s0)
  CHK_RR a1, a0
  // time / timeh CSRs follow the mtime input, across the 32-bit carry
  li   a0, -200
  sw   x0, DEV_MTIME_HI(s0)
  sw   a0, DEV_MTIME_LO(s0)
  csrr a1, time
  NEXT
  bltu a1, a0, dir_fail_far             // >= -200 (no wrap yet: far less than 200 cycles)
  CHK_CSR timeh, 0
  li   t5, 200
1:
  addi t5, t5, -1
  bnez t5, 1b
  CHK_CSR timeh, 1
  csrr a1, time
  li   t0, 100000
  NEXT
  bgeu a1, t0, dir_fail_far
  lw   a1, DEV_MTIME_LO(s0)
  csrr a2, time
  lw   a3, DEV_MTIME_LO(s0)
  NEXT
  bltu a2, a1, dir_fail_far
  bltu a3, a2, dir_fail_far
  li   t0, CLINT_MTIME
  lw   a1, 4(t0)
  CHK_EQ a1, 1

  // ------------------------------------------------------------ each line: masking, cause, mip
  LINE_T 1, MIP_MSIP, 3
  LINE_T 2, MIP_MTIP, 7
  LINE_T 4, MIP_MEIP, 11

  // ------------------------------------------------------------ priority MEI > MSI > MTI
  PRIO_T 7, 3, 11, 3, 7
  PRIO_T 3, 2, 3, 7
  PRIO_T 6, 2, 11, 7
  PRIO_T 5, 2, 11, 3

  // ------------------------------------------------------------ vectored dispatch
  csrw mstatus, x0
  IRQ_INSTALL 1
  IRQ_RESET
  li   t0, 0x888
  csrw mie, t0
  csrsi mstatus, MSTATUS_MIE
  DEV_W DEV_IRQ_LEVEL, 4
  IRQ_WAIT 1
  IRQ_GET a1, irq_vecno
  CHK_EQ a1, 111
  DEV_W DEV_IRQ_LEVEL, 1
  IRQ_WAIT 2
  IRQ_GET a1, irq_vecno
  CHK_EQ a1, 103
  DEV_W DEV_IRQ_LEVEL, 2
  IRQ_WAIT 3
  IRQ_GET a1, irq_vecno
  CHK_EQ a1, 107
  csrw mstatus, x0
  IRQ_INSTALL 0

  // ------------------------------------------------------------ a level that goes away is not remembered
  IRQ_RESET
  li   t0, 0x888
  csrw mie, t0
  DEV_W DEV_IRQ_ARM, 4
  DEV_W DEV_IRQ_LEVEL, 4
  DEV_W DEV_IRQ_CLRDLY, 400
  CHK_CSR mip, MIP_MEIP
  li   t5, 600
1:
  addi t5, t5, -1
  bnez t5, 1b
  CHK_CSR mip, 0
  csrsi mstatus, MSTATUS_MIE
  IRQ_IDLE 0

  // ------------------------------------------------------------ WFI
  // (a) MIE = 1: woken by the interrupt, handler runs, mepc = the instruction behind the wfi
  IRQ_RESET
  DEV_W DEV_IRQ_ARM, 4
  DEV_W DEV_IRQ_DELAY, 300
  wfi
wfi_a_next:
  nop
  IRQ_GET a1, irq_cnt
  CHK_EQ a1, 1
  IRQ_GET a1, irq_mepc
  la   t0, wfi_a_next
  CHK_RR a1, t0
  // (b) MIE = 0, enabled in mie: wfi resumes without a trap
  csrci mstatus, MSTATUS_MIE
  IRQ_RESET
  DEV_W DEV_IRQ_ARM, 1
  DEV_W DEV_IRQ_DELAY, 300
  wfi
  csrr a1, mip
  CHK_EQ a1, MIP_MSIP
  IRQ_GET a1, irq_cnt
  CHK_EQ a1, 0
  DEV_W DEV_IRQ_LEVEL, 0
  // (c) U-mode wfi with TW = 0 is not tested (optional in the privileged spec)

  // ------------------------------------------------------------ delay sweep, M-mode, MIE = 1
  csrw mstatus, x0
  jal  ra, seq_init
  jal  ra, seq_run                      // reference run
  la   a0, seq_ref
  jal  ra, seq_save
  li   t0, 0x888
  csrw mie, t0
  li   s10, 1                           // delay in clock cycles
sweep:
  IRQ_RESET
  jal  ra, seq_init
  csrsi mstatus, MSTATUS_MIE
  li   t5, DEV_BASE
  li   t0, 3
  remu t0, s10, t0                      // rotate the line: MSI, MTI, MEI
  li   t6, 1
  sll  t6, t6, t0
  sw   t6, DEV_IRQ_ARM(t5)
  sw   s10, DEV_IRQ_DELAY(t5)
sweep_lo:
  jal  ra, seq_run
  IRQ_WAIT 1
sweep_hi:
  csrci mstatus, MSTATUS_MIE
  la   a0, seq_got
  jal  ra, seq_save
  jal  ra, seq_cmp
  li   gp, 900                          // 900: sequence result differs (s10 = delay)
  bnez a0, dir_fail_far
  IRQ_GET a1, irq_cnt
  li   gp, 901                          // 901: not exactly one interrupt
  li   t0, 1
  bne  a1, t0, dir_fail_far
  IRQ_GET a1, irq_mepc
  li   gp, 902                          // 902: mepc outside the running code
  la   t0, sweep_lo
  la   t1, sweep_hi
  la   t2, seq_run
  la   t3, seq_save
  bltu a1, t0, 1f
  bltu a1, t1, 2f
1:
  bltu a1, t2, dir_fail_far
  bgeu a1, t3, dir_fail_far
2:
  addi s10, s10, 1
  li   t0, 260
  bne  s10, t0, sweep

  // ------------------------------------------------------------ delay sweep, U-mode with MIE = 0
  li   s10, 1
usweep:
  IRQ_RESET
  jal  ra, seq_init
  csrw mstatus, x0                      // MPIE = 0: MIE = 0 in U
  li   t5, DEV_BASE
  li   t6, 4
  sw   t6, DEV_IRQ_ARM(t5)
  sw   s10, DEV_IRQ_DELAY(t5)
  EXPECT_TRAP u_back
  ENTER_U u_seq
u_seq:
  jal  ra, seq_run
  li   a2, IRQ_WAIT_LOOPS
1:
  la   a3, irq_cnt
  lw   a3, 0(a3)
  bnez a3, 2f
  addi a2, a2, -1
  bnez a2, 1b
2:
u_seq_end:
  ecall
u_back:
  li   gp, 910                          // 910: did not come back through the ecall
  csrr a1, mcause
  li   t0, 8
  bne  a1, t0, dir_fail_far
  la   a0, seq_got
  jal  ra, seq_save
  jal  ra, seq_cmp
  li   gp, 911                          // 911: sequence result differs in U (s10 = delay)
  bnez a0, dir_fail_far
  IRQ_GET a1, irq_cnt
  li   gp, 912
  li   t0, 1
  bne  a1, t0, dir_fail_far
  IRQ_GET a1, irq_mstatus
  li   gp, 913                          // 913: interrupt not taken from U (or MIE was not 0)
  bnez a1, dir_fail_far
  IRQ_GET a1, irq_mepc
  li   gp, 914
  la   t0, u_seq
  la   t1, u_seq_end
  la   t2, seq_run
  la   t3, seq_save
  bltu a1, t0, 1f
  bgeu t1, a1, 2f
1:
  bltu a1, t2, dir_fail_far
  bgeu a1, t3, dir_fail_far
2:
  addi s10, s10, 1
  li   t0, 120
  bne  s10, t0, usweep

  // ------------------------------------------------------------ delay sweep across slow device accesses
  csrw mstatus, x0
  li   s10, 1
dsweep:
  IRQ_RESET
  li   s0, DEV_BASE
  sw   x0, DEV_SCRATCH0(s0)
  li   t6, 2
  sw   t6, DEV_IRQ_ARM(s0)
  csrsi mstatus, MSTATUS_MIE
  sw   s10, DEV_IRQ_DELAY(s0)
  li   a7, 6
1:
  lw   t3, DEV_SCRATCH0(s0)             // slow load
  addi t3, t3, 1                        // load-use
  sw   t3, DEV_SCRATCH0(s0)             // slow store
  lw   t4, DEV_SCRATCH0(s0)
  sw   t4, DEV_SCRATCH0 + 4(s0)
  addi a7, a7, -1
  bnez a7, 1b
  IRQ_WAIT 1
  csrci mstatus, MSTATUS_MIE
  lw   a1, DEV_SCRATCH0(s0)
  li   gp, 920                          // 920: a device access ran twice or not at all (s10 = delay)
  li   t0, 6
  bne  a1, t0, dir_fail_far
  lw   a1, DEV_SCRATCH0 + 4(s0)
  bne  a1, t0, dir_fail_far
  IRQ_GET a1, irq_cnt
  li   gp, 921
  li   t0, 1
  bne  a1, t0, dir_fail_far
  addi s10, s10, 1
  li   t0, 90
  bne  s10, t0, dsweep
  csrw mie, x0
  DIR_PASS

dir_fail_far:
  j    dir_fail

IRQ_CODE
IRQ_DATA
hello: .asciz "dir_irq: test device console\n"
DIR_DATA
