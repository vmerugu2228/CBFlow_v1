// dir_common.h — shared macros of the directed tests (riscv-tests style), opensky_riscv2_top
// SoC version (P0 UVM testbench), ported from opensky_risc P3 (tb/sw/soc/env/dir_common.h).
// The whole test sits in the ITCM (code, data; the stack and tohost in the DTCM); the exit
// also writes the GPIO result marker (OpenTitan gpio DIRECT_OUT 0x4000_3014: 0x2A pass /
// 0x15 fail on [13:8], the low 8 bits of the code on [7:0]) for the testbench.
// opensky_riscv2 differences: Ibex has a vectored-only mtvec (MODE = 01, base 256-byte
// aligned, spec F5): the trap vector is a 32-entry jump table at a 256-byte boundary and
// mtvec is written with MODE = 1 (Spike runs the same table in vectored mode).
//
// Result: a store to `tohost`: 1 = pass, (code << 1) | 1 = fail.
//   code = number of the failing check (the `li gp, <n>` in front of it in the .dis file)
//   code = 0x400 + n : unexpected trap while check n was the last one started
// Register conventions: gp (x3) = current check number, tp (x4) = address the next trap
// continues at (0 = no trap expected), t5 / t6 (x30 / x31) = macro scratch.
// A trap is never returned from by the default vector: execution continues in M-mode at the
// address in tp, with mepc / mcause / mtval / mstatus as the trap left them.
//
// Runner tags (in the first lines of a test):
//   @device    needs the testbench test device          -> not run on Spike
//   @nospike   checks sr_core design-spec behaviour that the RISC-V spec leaves open
//   @keep_tcm  needs single-cycle (TCM) data memory: slow mode runs with +slow_keep_tcm
#ifndef DIR_COMMON_H
#define DIR_COMMON_H

#define RAM_BASE        0x10000000      /* ITCM */
#define RAM_END         0x10002000      /* first address after the 8 KB ITCM */
#define BUS_ERR_ADDR    0xA0000000      /* nothing mapped: bus error on Spike and in the SoC */
#define GPIO_OUT        0x40003014      /* ot_gpio DIRECT_OUT: SoC testbench result (Spike: a RAM page) */

#define CLINT_MSIP      0x02000000
#define CLINT_MTIMECMP  0x02004000
#define CLINT_MTIME     0x0200BFF8

#define DEV_BASE        0x90000000      /* testbench test device (not in Spike) */
#define DEV_IRQ_LEVEL   0x00            /* [0] MSI [1] MTI [2] MEI */
#define DEV_IRQ_ARM     0x04
#define DEV_IRQ_DELAY   0x08
#define DEV_IRQ_CLRDLY  0x0C
#define DEV_MTIME_LO    0x10
#define DEV_MTIME_HI    0x14
#define DEV_MTIMECMP_LO 0x18
#define DEV_MTIMECMP_HI 0x1C
#define DEV_PUTCHAR     0x20
#define DEV_CYCLE_LO    0x28
#define DEV_CYCLE_HI    0x2C
#define DEV_SCRATCH0    0x30
#define DEV_ID          0x40

#define MSTATUS_MIE     0x00000008
#define MSTATUS_MPIE    0x00000080
#define MSTATUS_MPP     0x00001800
#define MSTATUS_MPRV    0x00020000
#define MSTATUS_TW      0x00200000
#define MIP_MSIP        0x008
#define MIP_MTIP        0x080
#define MIP_MEIP        0x800

#define PMP_R 0x01
#define PMP_W 0x02
#define PMP_X 0x04
#define PMP_TOR   0x08
#define PMP_NA4   0x10
#define PMP_NAPOT 0x18
#define PMP_L 0x80

.set dir_n, 0

// start the next numbered check
.macro NEXT
  .set dir_n, dir_n + 1
  li   gp, dir_n
.endm

.macro CHK_EQ r, v            // register == constant
  NEXT
  li   t6, \v
  bne  \r, t6, dir_fail
.endm

.macro CHK_NE r, v
  NEXT
  li   t6, \v
  beq  \r, t6, dir_fail
.endm

.macro CHK_RR r1, r2          // register == register
  NEXT
  bne  \r1, \r2, dir_fail
.endm

.macro CHK_CSR csr, v
  csrr t5, \csr
  CHK_EQ t5, \v
.endm

// value in r is one of two constants
.macro CHK_EQ2 r, v1, v2
  NEXT
  li   t6, \v1
  beq  \r, t6, 777f
  li   t6, \v2
  bne  \r, t6, dir_fail
777:
.endm

// the next trap continues at `label` (M-mode)
.macro EXPECT_TRAP label
  la   tp, \label
.endm

// reaching this point is a failure (e.g. after an instruction that must trap)
.macro MUST_NOT_REACH
  NEXT
  j    dir_fail
.endm

// drop to U-mode at `target`
.macro ENTER_U target
  la   t6, \target
  csrw mepc, t6
  li   t6, MSTATUS_MPP
  csrc mstatus, t6
  mret
.endm

// PMP entry 7 = everything, RWX, not locked: U-mode can run; M-mode is not affected
.macro PMP_OPEN_ALL
  li   t6, -1
  csrw pmpaddr7, t6
  li   t6, (PMP_NAPOT | PMP_R | PMP_W | PMP_X) << 24
  csrw pmpcfg1, t6
.endm

// test entry: trap vector, quiet interrupts (CLINT mtimecmp = max, msip = 0), mstatus / mie = 0
// (pulp clint: msip 0x0, mtimecmp 0x4000, mtime 0xBFF8 — the opensky_risc offsets)
.macro DIR_INIT open_pmp=1
  .section .text.init
  .globl rvtest_entry_point
  .globl _start
  .option push
  .option norvc
rvtest_entry_point:
_start:
  j    dir_reset
  .balign 256
dir_mtvec:                      // vectored trap table: exceptions at +0, interrupt n at +4n, NMI at +0x7C
  .rept 32
  j    dir_trap
  .endr
dir_trap:
  beqz tp, dir_unexpected
  mv   t6, tp
  li   tp, 0
  jr   t6
dir_unexpected:
  li   t6, 0x400
  or   gp, gp, t6
dir_fail:
  slli t6, gp, 1
  ori  t6, t6, 1
  j    dir_exit
dir_pass:
  li   t6, 1
dir_exit:
  li   t5, GPIO_OUT             // OUT[13:8] = 0x2A pass / 0x15 fail, [7:0] = code
  li   s11, 0x2A00
  li   s10, 1
  beq  t6, s10, 2f
  srli s10, t6, 1
  andi s10, s10, 0xff
  li   s11, 0x1500
  or   s11, s11, s10
2:
  sw   s11, 0(t5)
  la   t5, tohost
  sw   t6, 0(t5)
1:
  j    1b
dir_reset:
  li   t5, GPIO_OUT             // SoC: clear the previous program's result marker
  sw   x0, 0(t5)
  li   gp, 0
  li   tp, 0
  la   t6, dir_mtvec + 1          // vectored (Ibex: MODE is fixed to 01)
  csrw mtvec, t6
  csrw mstatus, x0
  csrw mie, x0
  csrw pmpcfg0, x0              // Spike resets entry 0 to "everything RWX"; the spec resets to OFF
  csrw pmpaddr0, x0
  li   t5, CLINT_MTIMECMP
  li   t6, -1
  sw   t6, 4(t5)
  sw   t6, 0(t5)
  li   t5, CLINT_MSIP
  sw   x0, 0(t5)
  .if \open_pmp
  PMP_OPEN_ALL
  .endif
  la   sp, dir_stack_top
  .option pop
.endm

.macro DIR_PASS
  j    dir_pass
.endm

// tohost + a small stack; call once at the end of the file
.macro DIR_DATA
  .section .tohost,"aw",@progbits
  .balign 64
  .globl tohost
tohost:   .dword 0
  .globl fromhost
fromhost: .dword 0
  .section .bss
  .balign 16
dir_stack: .space 1024
dir_stack_top:
.endm

#endif
