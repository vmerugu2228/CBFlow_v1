# opensky_riscv2_top P0 UVM testbench C programs: startup for the ITCM layout (boot_sel = 1).
# Clears the previous program's result marker (GPIO DIRECT_OUT), installs the vectored trap
# table, copies .data to the DTCM, clears .bss (.noinit is left alone: it survives a reset)
    .section .text.start
    .globl _start
_start:
    li      t0, 0x40003014         # ot_gpio DIRECT_OUT = 0
    sw      zero, 0(t0)
    la      sp, _stack_top
    la      t0, osr_vtable + 1     # vectored
    csrw    mtvec, t0
    la      t0, _data_lma          # copy .data from ITCM to DTCM
    la      t1, _data_start
    la      t2, _data_end
1:  bgeu    t1, t2, 2f
    lw      t3, 0(t0)
    sw      t3, 0(t1)
    addi    t0, t0, 4
    addi    t1, t1, 4
    j       1b
2:  la      t1, _bss_start
    la      t2, _bss_end
3:  bgeu    t1, t2, 4f
    sw      zero, 0(t1)
    addi    t1, t1, 4
    j       3b
4:  call    main
5:  j       5b

#include "trap_common.inc"
