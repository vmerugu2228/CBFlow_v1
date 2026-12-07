// dir_irq_common.h — interrupt handler, log and the "every instruction exactly once" sequence
// of dir_irq_clint.S (CLINT, also runs on Spike). opensky_riscv2 port of the opensky_risc P3 file:
// vectored-only mtvec (Ibex), 256-byte aligned table.
//
// The handler (direct entry irq_vec, vectored table irq_vtable) logs every interrupt:
//   irq_cnt, irq_causes[cnt & 7], irq_mepc, irq_mstatus, irq_mip, irq_vecno (vectored entry used)
// removes the source (CLINT: msip = 0 / mtimecmp = max; device: IRQ_LEVEL bit) and returns with
// mret. All registers are preserved (save area through mscratch). Exceptions are passed on to
// the dir_common.h vector (continue at tp).
#ifndef DIR_IRQ_COMMON_H
#define DIR_IRQ_COMMON_H

#define IRQ_WAIT_LOOPS 60000
#define IRQ_IDLE_LOOPS 3000        /* > Spike's 5000-instruction interrupt polling interval */

// install the handler. opensky_riscv2 (Ibex): mtvec is vectored only (MODE = 01), so both
// variants install the vectored table; `vectored` only documents the intent of the caller
.macro IRQ_INSTALL vectored=0
  la   t6, irq_save
  csrw mscratch, t6
  la   t6, irq_vtable + 1
  csrw mtvec, t6
.endm

// forget the log
.macro IRQ_RESET
  la   t6, irq_cnt
  sw   x0, 0(t6)
  la   t6, irq_vecno
  sw   x0, 0(t6)
.endm

// wait until n interrupts are logged (fail on timeout)
.macro IRQ_WAIT n
  NEXT
  li   t5, IRQ_WAIT_LOOPS
771:
  la   t6, irq_cnt
  lw   t6, 0(t6)
  addi t6, t6, -\n
  bgez t6, 772f
  addi t5, t5, -1
  bnez t5, 771b
  j    dir_fail
772:
.endm

// spin for a while, then require exactly n logged interrupts
.macro IRQ_IDLE n
  li   t5, IRQ_IDLE_LOOPS
773:
  addi t5, t5, -1
  bnez t5, 773b
  la   t5, irq_cnt
  lw   t5, 0(t5)
  CHK_EQ t5, \n
.endm

// logged word -> register
.macro IRQ_GET r, sym, idx=0
  la   \r, \sym
  lw   \r, 4*\idx(\r)
.endm

// ------------------------------------------------------------------ code
.macro IRQ_CODE
  .option push
  .option norvc
  .balign 256                      // Ibex: mtvec base [31:8]
irq_vtable:
  j    irq_v0
  j    irq_vbad
  j    irq_vbad
  j    irq_v3
  j    irq_vbad
  j    irq_vbad
  j    irq_vbad
  j    irq_v7
  j    irq_vbad
  j    irq_vbad
  j    irq_vbad
  j    irq_v11
  .rept 20                         // 12..31 (fast interrupts, NMI at 31): never expected
  j    irq_vbad
  .endr
irq_vbad:
  j    dir_unexpected
irq_v0:                            // exceptions in vectored mode
  csrrw sp, mscratch, sp
  sw   t0, 12(sp)
  li   t0, 100
  j    irq_vcommon
irq_v3:
  csrrw sp, mscratch, sp
  sw   t0, 12(sp)
  li   t0, 103
  j    irq_vcommon
irq_v7:
  csrrw sp, mscratch, sp
  sw   t0, 12(sp)
  li   t0, 107
  j    irq_vcommon
irq_v11:
  csrrw sp, mscratch, sp
  sw   t0, 12(sp)
  li   t0, 111
irq_vcommon:
  sw   t0, 16(sp)                  // irq_vecno
  lw   t0, 12(sp)
  csrrw sp, mscratch, sp
  .balign 4
irq_vec:
  csrrw sp, mscratch, sp
  sw   t0, 0(sp)
  sw   t1, 4(sp)
  sw   t2, 8(sp)
  csrr t0, mcause
  bgez t0, irq_exc
  andi t0, t0, 0xff
  lw   t2, 20(sp)                  // irq_cnt
  andi t1, t2, 7
  slli t1, t1, 2
  add  t1, t1, sp
  sw   t0, 40(t1)                  // irq_causes[cnt & 7]
  addi t2, t2, 1
  sw   t2, 20(sp)
  csrr t1, mepc
  sw   t1, 24(sp)
  csrr t1, mstatus
  sw   t1, 28(sp)
  csrr t1, mip
  sw   t1, 32(sp)
#ifdef IRQ_USE_DEV
  li   t1, DEV_BASE
  lw   t2, DEV_IRQ_LEVEL(t1)
  addi t0, t0, -3
  bnez t0, 1f
  andi t2, t2, ~1                  // MSI
1:
  addi t0, t0, -4
  bnez t0, 1f
  andi t2, t2, ~2                  // MTI
1:
  addi t0, t0, -4
  bnez t0, 1f
  andi t2, t2, ~4                  // MEI
1:
  sw   t2, DEV_IRQ_LEVEL(t1)
#else
  addi t0, t0, -3
  bnez t0, 1f
  li   t1, CLINT_MSIP
  sw   x0, 0(t1)
1:
  addi t0, t0, -4
  bnez t0, 1f
  li   t1, CLINT_MTIMECMP
  li   t2, -1
  sw   t2, 4(t1)
  sw   t2, 0(t1)
1:
#endif
  lw   t0, 0(sp)
  lw   t1, 4(sp)
  lw   t2, 8(sp)
  csrrw sp, mscratch, sp
  mret
irq_exc:
  lw   t0, 0(sp)
  lw   t1, 4(sp)
  lw   t2, 8(sp)
  csrrw sp, mscratch, sp
  j    dir_mtvec

  // ---- the sequence: every instruction changes state in a way that shows when it runs twice
  //      or not at all. State: s2..s7 and seq_mem. Call with jal ra, seq_run.
seq_init:
  li   s2, 0
  li   s3, 0
  li   s4, 1
  li   s5, 0x7fffffff
  li   s6, 0
  li   s7, 0
  li   s9, 3
  la   s8, seq_mem
  sw   x0, 0(s8)
  ret
seq_run:
  li   a7, 3
seq_loop:
  addi s2, s2, 1
  lw   t3, 0(s8)
  addi t3, t3, 1                   // load-use
  sw   t3, 0(s8)
  lw   t4, 0(s8)                   // load behind the store
  add  s3, s3, t4
  mul  s4, s4, s9
  add  s4, s4, s2                  // multiply-use
  div  s5, s5, s9                  // long divide
  add  s6, s6, s5
  beq  s2, s2, 1f                  // forward taken
  addi s6, s6, 100
1:
  bne  s2, s2, 2f                  // not taken
  addi s6, s6, 1
2:
  jal  a6, 3f
  addi s6, s6, 200
3:
  xor  s7, s7, a6
  .option rvc
  c.addi s7, 1
  c.addi s7, 1
  .option norvc
  addi s7, s7, 1                   // 32-bit behind an odd number of 16-bit parcels pairs
  .option rvc
  c.addi s7, 1
  .option norvc
  slli s7, s7, 1                   // straddles a word boundary
  .option rvc
  c.addi s2, 1
  .option norvc
  divu s3, s3, s9
  remu t3, s5, s9
  add  s3, s3, t3
  lw   t4, 0(s8)
  lw   t3, 0(s8)
  add  s6, s6, t4
  sub  s6, s6, t3
  addi a7, a7, -1
  bnez a7, seq_loop                // backward taken
  ret
// save s2..s7 + seq_mem to the 7 words at a0
seq_save:
  sw   s2, 0(a0)
  sw   s3, 4(a0)
  sw   s4, 8(a0)
  sw   s5, 12(a0)
  sw   s6, 16(a0)
  sw   s7, 20(a0)
  lw   t3, 0(s8)
  sw   t3, 24(a0)
  ret
// a0 = 0 when the two 7-word records at seq_ref / seq_got are equal
seq_cmp:
  la   t3, seq_ref
  la   t4, seq_got
  li   a0, 7
1:
  lw   t5, 0(t3)
  lw   t6, 0(t4)
  bne  t5, t6, 2f
  addi t3, t3, 4
  addi t4, t4, 4
  addi a0, a0, -1
  bnez a0, 1b
2:
  ret
  .option pop
.endm

// ------------------------------------------------------------------ data
.macro IRQ_DATA
  .data
  .balign 16
irq_save:    .word 0, 0, 0, 0      //  0: t0 t1 t2, 12: vectored-entry temp
irq_vecno:   .word 0               // 16
irq_cnt:     .word 0               // 20
irq_mepc:    .word 0               // 24
irq_mstatus: .word 0               // 28
irq_mip:     .word 0               // 32
             .word 0               // 36
irq_causes:  .word 0, 0, 0, 0, 0, 0, 0, 0     // 40
seq_mem:     .word 0
seq_ref:     .word 0, 0, 0, 0, 0, 0, 0
seq_got:     .word 0, 0, 0, 0, 0, 0, 0
.endm

#endif
