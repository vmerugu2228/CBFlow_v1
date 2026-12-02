# SR-E1 boot ROM (0x0001_0000, 4 KB). Minimal: park traps in the ROM, then jump
# to the image selected by the boot_sel strap (status word at 0x0001_0FFC):
#   boot_sel = 0 -> QSPI flash XIP 0x8000_0000, boot_sel = 1 -> ITCM 0x1000_0000.
    .section .text
    .globl _start
    .option norvc
_start:
    la      t0, trap_loop
    csrw    mtvec, t0
    lui     t1, 0x10            # 0x0001_0000
    addi    t1, t1, 0x7fc
    addi    t1, t1, 0x7fc       # 0x0001_0ff8
    lw      t2, 4(t1)           # boot_sel word at 0x0001_0ffc
    lui     t3, 0x80000         # XIP
    beqz    t2, 1f
    lui     t3, 0x10000         # ITCM
1:  jr      t3
    .balign 4
trap_loop:
    j       trap_loop
