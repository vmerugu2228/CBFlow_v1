// dir_irq_clint — machine software and timer interrupts through the CLINT-compatible
// registers (msip, mtimecmp, mtime at 0x0200_0000), which exist in Spike and in the testbench:
// masking by mie and mstatus.MIE, mip, mcause / mepc / mstatus in the handler, priority
// MSI > MTI, vectored dispatch, interrupts in U-mode with MIE = 0, and the "each interrupted
// instruction executes exactly once" sequence under a timer sweep. Validated on Spike (where
// the arrival point is coarse; in the RTL run the sweep lands inside the sequence).
// opensky_riscv2 port: pulp clint (msip 0x0, mtimecmp 0x4000, mtime 0xBFF8; mtime counts the
// clint's rtc input, whose rate the spec does not give: timer distances are kept small so a slow
// rtc only lengthens the run); vectored-only mtvec (dir_irq_common.h); the time CSR (Zicntr) is
// checked in dir_counters.S, not here.
#include "dir_common.h"
#include "dir_irq_common.h"

.macro MSIP_SET v
  li   t5, CLINT_MSIP
  li   t6, \v
  sw   t6, 0(t5)
.endm
// mtimecmp = mtime + delta (a0 clobbered)
.macro TIMER_IN delta
  li   t5, CLINT_MTIME
  lw   a0, 0(t5)
  addi a0, a0, \delta
  li   t5, CLINT_MTIMECMP
  sw   x0, 4(t5)
  sw   a0, 0(t5)
.endm
.macro TIMER_NOW
  li   t5, CLINT_MTIMECMP
  sw   x0, 4(t5)
  sw   x0, 0(t5)
.endm
.macro TIMER_OFF
  li   t5, CLINT_MTIMECMP
  li   t6, -1
  sw   t6, 4(t5)
  sw   t6, 0(t5)
.endm

DIR_INIT
  .option norvc
  IRQ_INSTALL 0
  IRQ_RESET

  // ------------------------------------------------------------ MSI masked by mie.MSIE
  li   t0, MIP_MTIP | MIP_MEIP          // everything but MSIE
  csrw mie, t0
  csrsi mstatus, MSTATUS_MIE
  MSIP_SET 1
  IRQ_IDLE 0
  csrr a1, mip
  andi a1, a1, MIP_MSIP
  CHK_EQ a1, MIP_MSIP                   // pending is visible
  // ------------------------------------------------------------ MSI masked by mstatus.MIE
  csrci mstatus, MSTATUS_MIE
  li   t0, MIP_MSIP
  csrw mie, t0
  IRQ_IDLE 0
  // ------------------------------------------------------------ taken when both are set
irq1_lo:
  csrsi mstatus, MSTATUS_MIE
  IRQ_WAIT 1
irq1_hi:
  IRQ_IDLE 1                            // exactly once: the handler removed the source
  IRQ_GET a1, irq_causes, 0
  CHK_EQ a1, 3
  CHK_CSR mcause, 0x80000003
  IRQ_GET a1, irq_mstatus
  CHK_EQ a1, 0x1880                     // in the handler: MIE 0, MPIE 1, MPP M
  CHK_CSR mstatus, 0x0088               // after mret: MIE 1, MPIE 1, MPP U
  IRQ_GET a1, irq_mip
  andi a1, a1, MIP_MSIP
  CHK_EQ a1, MIP_MSIP
  csrr a1, mip
  andi a1, a1, MIP_MSIP
  CHK_EQ a1, 0
  IRQ_GET a1, irq_mepc
  la   t0, irq1_lo
  la   t1, irq1_hi
  NEXT
  bltu a1, t0, dir_fail_far             // mepc inside the code that was running
  bgeu a1, t1, dir_fail_far
  CHK_CSR mtval, 0

  // ------------------------------------------------------------ timer: mip.MTIP follows mtime >= mtimecmp
  csrw mstatus, x0
  li   t0, MIP_MTIP
  csrw mie, t0
  IRQ_RESET
  csrr a1, mip
  andi a1, a1, MIP_MTIP
  CHK_EQ a1, 0
  TIMER_NOW
  li   t5, 200
1:
  addi t5, t5, -1
  bnez t5, 1b
  csrr a1, mip
  andi a1, a1, MIP_MTIP
  CHK_EQ a1, MIP_MTIP
  IRQ_IDLE 0                            // MIE = 0: not taken
  csrsi mstatus, MSTATUS_MIE
  IRQ_WAIT 1
  IRQ_GET a1, irq_causes, 0
  CHK_EQ a1, 7
  CHK_CSR mcause, 0x80000007
  csrr a1, mip
  andi a1, a1, MIP_MTIP
  CHK_EQ a1, 0                          // handler moved mtimecmp away
  // a timer in the future
  IRQ_RESET
  TIMER_IN 50
  IRQ_WAIT 1
  IRQ_IDLE 1

  // ------------------------------------------------------------ priority: MSI before MTI
  csrci mstatus, MSTATUS_MIE
  li   t0, MIP_MSIP | MIP_MTIP
  csrw mie, t0
  IRQ_RESET
  TIMER_NOW
  MSIP_SET 1
  li   t5, 200
1:
  addi t5, t5, -1
  bnez t5, 1b
  csrr a1, mip
  andi a1, a1, MIP_MSIP | MIP_MTIP
  CHK_EQ a1, MIP_MSIP | MIP_MTIP
  csrsi mstatus, MSTATUS_MIE
  IRQ_WAIT 2
  IRQ_IDLE 2
  IRQ_GET a1, irq_causes, 0
  CHK_EQ a1, 3
  IRQ_GET a1, irq_causes, 1
  CHK_EQ a1, 7
  // only the enabled one is taken; the other stays pending
  csrci mstatus, MSTATUS_MIE
  li   t0, MIP_MTIP
  csrw mie, t0
  IRQ_RESET
  TIMER_NOW
  MSIP_SET 1
  csrsi mstatus, MSTATUS_MIE
  IRQ_WAIT 1
  IRQ_IDLE 1
  IRQ_GET a1, irq_causes, 0
  CHK_EQ a1, 7
  csrr a1, mip
  andi a1, a1, MIP_MSIP
  CHK_EQ a1, MIP_MSIP
  li   t0, MIP_MSIP                     // enabling it in mie is enough now
  csrs mie, t0
  IRQ_WAIT 2
  IRQ_GET a1, irq_causes, 1
  CHK_EQ a1, 3

  // ------------------------------------------------------------ vectored mtvec
  csrci mstatus, MSTATUS_MIE
  IRQ_INSTALL 1
  IRQ_RESET
  li   t0, MIP_MSIP | MIP_MTIP
  csrw mie, t0
  MSIP_SET 1
  csrsi mstatus, MSTATUS_MIE
  IRQ_WAIT 1
  IRQ_GET a1, irq_vecno
  CHK_EQ a1, 103
  IRQ_RESET
  TIMER_NOW
  IRQ_WAIT 1
  IRQ_GET a1, irq_vecno
  CHK_EQ a1, 107
  // an exception in vectored mode goes to the base
  IRQ_RESET
  EXPECT_TRAP 1f
  ecall
  MUST_NOT_REACH
1:
  IRQ_GET a1, irq_vecno
  CHK_EQ a1, 100
  CHK_CSR mcause, 11
  csrw mstatus, x0
  IRQ_INSTALL 0

  // ------------------------------------------------------------ U-mode: M interrupts are enabled whatever MIE is
  IRQ_RESET
  li   t0, MIP_MSIP
  csrw mie, t0
  csrw mstatus, x0                      // MIE = 0, MPIE = 0: MIE stays 0 in U
  MSIP_SET 1
  IRQ_IDLE 0                            // M-mode with MIE = 0: not taken
  EXPECT_TRAP u_done
  ENTER_U u_code
u_code:
  li   a2, 20000
1:
  addi a2, a2, -1
  bnez a2, 1b
u_code_end:
  ecall
u_done:
  CHK_CSR mcause, 8                     // back through the ecall
  IRQ_GET a1, irq_cnt
  CHK_EQ a1, 1
  IRQ_GET a1, irq_causes, 0
  CHK_EQ a1, 3
  IRQ_GET a1, irq_mstatus
  CHK_EQ a1, 0x0000                     // taken from U: MPP = U, MPIE = 0 (MIE was 0), MIE = 0
  IRQ_GET a1, irq_mepc
  la   t0, u_code
  la   t1, u_code_end
  NEXT
  bltu a1, t0, dir_fail_far
  bltu t1, a1, dir_fail_far
  // U-mode with the interrupt disabled in mie: not taken
  IRQ_RESET
  csrw mie, x0
  csrw mstatus, x0
  MSIP_SET 1
  EXPECT_TRAP 1f
  ENTER_U u_code2
u_code2:
  li   a2, IRQ_IDLE_LOOPS
2:
  addi a2, a2, -1
  bnez a2, 2b
  ecall
1:
  CHK_CSR mcause, 8
  IRQ_GET a1, irq_cnt
  CHK_EQ a1, 0
  MSIP_SET 0

  // ------------------------------------------------------------ every instruction exactly once (timer sweep)
  csrw mstatus, x0
  jal  ra, seq_init
  jal  ra, seq_run                      // reference run without interrupts
  la   a0, seq_ref
  jal  ra, seq_save
  li   t0, MIP_MTIP
  csrw mie, t0
  li   s10, 4                           // timer distance, swept
sweep:
  IRQ_RESET
  jal  ra, seq_init
  csrsi mstatus, MSTATUS_MIE
  li   t5, CLINT_MTIME
  lw   a0, 0(t5)
  add  a0, a0, s10
  li   t5, CLINT_MTIMECMP
  sw   x0, 4(t5)
  sw   a0, 0(t5)
sweep_lo:
  jal  ra, seq_run
  IRQ_WAIT 1
sweep_hi:
  csrci mstatus, MSTATUS_MIE
  la   a0, seq_got
  jal  ra, seq_save
  jal  ra, seq_cmp
  li   gp, 900                          // fail code 900: sequence result differs; s10 = distance
  bnez a0, dir_fail_far
  IRQ_GET a1, irq_cnt
  li   gp, 901                          // more than one interrupt
  li   t0, 1
  bne  a1, t0, dir_fail_far
  IRQ_GET a1, irq_mepc
  li   gp, 902                          // mepc outside the running code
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
  li   t0, 150
  bne  s10, t0, sweep
  csrw mie, x0
  DIR_PASS

dir_fail_far:
  j    dir_fail

IRQ_CODE
IRQ_DATA
DIR_DATA
