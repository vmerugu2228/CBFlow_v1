# opensky_risc_top P3 UVM testbench: ITCM stub run before every XIP program. Rewrites the
# QSPI CTRL register (any CTRL write invalidates the XIP prefetch buffer, which would
# otherwise still hold lines of the previous flash image), then GPIO OUT[13:8] = 0x3F
# ("flushed") for the testbench. The words are in osr_soc_env.svh (osr_flush_stub).
    .section .text
    .globl _start
    .option norvc
_start:
    lui     t0, 0x40006         # QSPI CTRL
    lw      t1, 0(t0)
    sw      t1, 0(t0)
    lui     t0, 0x40003         # GPIO OUT
    li      t1, 0x3F00
    sw      t1, 4(t0)
1:  j       1b
