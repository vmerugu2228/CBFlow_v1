// dir_pmp — physical memory protection (8 entries, G = 0): OFF / NA4 / NAPOT / TOR matching,
// R / W / X for U-mode fetch, load and store, no access for U without a matching entry,
// lowest-numbered entry wins, a fetch that only partly lies in an executable entry, M-mode
// not affected by unlocked entries, MPRV with MPP = U, mtval = faulting address, the lock bit
// (applies to M-mode, makes pmpcfg / pmpaddr and the TOR predecessor address read-only).
// Uses only the RAM: validated on Spike.
//
// Region `reg` (4 KB aligned) is filled with `ecall` words, so any word of it can be a fetch
// target: a permitted fetch ends in "ecall from U" (cause 8) with mepc = the target.
#include "dir_common.h"

#define ECALL_INSN 0x00000073

// run U-mode snippet `code` with the address operand in a1 and the store value in a2;
// afterwards a0 = mcause (8: the access was allowed), a3 = mtval, a4 = mepc
.macro U_DO code
  la   s10, \code
  jal  s11, u_go
.endm
.macro U_OK code                 // access must be allowed
  U_DO \code
  CHK_EQ a0, 8
.endm
.macro U_FAULT code, cause       // access must fault, mtval = a1
  U_DO \code
  CHK_EQ a0, \cause
  CHK_RR a3, a1
.endm
// entry 0..3 configuration bytes
.macro PMPCFG0 c0=0, c1=0, c2=0, c3=0
  li   t6, (\c0) | ((\c1) << 8) | ((\c2) << 16) | ((\c3) << 24)
  csrw pmpcfg0, t6
.endm
// pmpaddr<n> = (s0 + off) >> 2 | low
.macro PMPADDR n, off, low=0
  li   t6, \off
  add  t6, t6, s0
  srli t6, t6, 2
  ori  t6, t6, \low
  csrw pmpaddr\n, t6
.endm
.macro A1 off                    // a1 = s0 + off
  li   a1, \off
  add  a1, a1, s0
.endm

DIR_INIT 0
  .option norvc
  la   s0, reg
  li   a2, ECALL_INSN

  // ------------------------------------------------------------ nothing configured
  CHK_CSR pmpcfg0, 0
  CHK_CSR pmpcfg1, 0
  A1   0
  lw   a5, 0(a1)                 // M-mode: full access without any entry
  CHK_EQ a5, ECALL_INSN
  sw   a2, 0(a1)
  U_DO u_lw                      // U-mode: no matching entry -> even the fetch is denied
  CHK_EQ a0, 1
  la   t0, u_lw
  CHK_RR a4, t0                  // mepc = first U instruction
  CHK_RR a3, t0                  // mtval = its address

  // ------------------------------------------------------------ background entry 7: everything RWX
  PMP_OPEN_ALL
  CHK_CSR pmpcfg1, 0x1f000000
  U_OK u_lw
  U_OK u_sw
  U_OK u_lb
  U_OK u_sb
  U_OK u_x
  CHK_RR a4, a1                  // the ecall at the target executed

  // ------------------------------------------------------------ NA4 at reg + 8
  PMPADDR 0, 8
  csrr a5, pmpaddr0
  la   t0, reg + 8
  srli t0, t0, 2
  CHK_RR a5, t0                  // G = 0: reads back as written
  PMPCFG0 PMP_NA4 | PMP_R
  CHK_CSR pmpcfg0, PMP_NA4 | PMP_R
  A1   8
  U_OK    u_lw
  U_FAULT u_sw, 7
  U_FAULT u_x, 1
  CHK_RR a4, a1                  // mepc = the target as well
  U_OK    u_lb
  U_FAULT u_sb, 7
  A1   11                        // last byte of the word
  U_OK    u_lb
  U_FAULT u_sb, 7
  A1   12                        // first byte behind: background entry
  U_OK    u_sb
  U_OK    u_sw
  U_OK    u_x
  A1   7                         // last byte in front
  U_OK    u_sb
  A1   4
  U_OK    u_sw
  U_OK    u_x
  sw   a2, 4(s0)                 // restore the ecall words the byte stores touched
  sw   a2, 12(s0)
  A1   8
  PMPCFG0 PMP_NA4 | PMP_R | PMP_W
  U_OK    u_lw
  U_OK    u_sw
  U_FAULT u_x, 1
  PMPCFG0 PMP_NA4 | PMP_X
  U_FAULT u_lw, 5
  U_FAULT u_sw, 7
  U_OK    u_x
  PMPCFG0 PMP_NA4 | PMP_R | PMP_X
  U_OK    u_lw
  U_FAULT u_sw, 7
  U_OK    u_x
  PMPCFG0 PMP_NA4 | PMP_R | PMP_W | PMP_X
  U_OK    u_lw
  U_OK    u_sw
  U_OK    u_x
  PMPCFG0 PMP_NA4                // matching entry without permissions
  U_FAULT u_lw, 5
  U_FAULT u_lb, 5
  U_FAULT u_sw, 7
  U_FAULT u_sb, 7
  U_FAULT u_x, 1
  // M-mode is not bound by an unlocked entry
  lw   a5, 8(s0)
  CHK_EQ a5, ECALL_INSN
  sw   a2, 8(s0)
  PMPCFG0 PMP_R                  // A = OFF: the entry is disabled whatever its permissions
  U_OK    u_sw
  U_OK    u_x
  PMPCFG0 0

  // ------------------------------------------------------------ NAPOT
  PMPADDR 0, 0x40, 3             // 32 bytes at reg + 0x40
  PMPCFG0 PMP_NAPOT | PMP_R
  A1   0x40
  U_OK    u_lw
  U_FAULT u_sw, 7
  A1   0x5c
  U_OK    u_lw
  U_FAULT u_sw, 7
  A1   0x5f
  U_FAULT u_sb, 7
  A1   0x60
  U_OK    u_sb
  U_OK    u_sw
  A1   0x3c
  U_OK    u_sw
  A1   0x3f
  U_OK    u_sb
  sw   a2, 0x3c(s0)
  sw   a2, 0x60(s0)
  PMPADDR 0, 0x40, 0             // 8 bytes at reg + 0x40
  A1   0x40
  U_FAULT u_sw, 7
  A1   0x44
  U_FAULT u_sw, 7
  A1   0x48
  U_OK    u_sw
  PMPADDR 0, 0x40, 1             // 16 bytes
  A1   0x4c
  U_FAULT u_sw, 7
  A1   0x50
  U_OK    u_sw
  PMPCFG0 0

  // ------------------------------------------------------------ TOR: entry 1 = [pmpaddr0, pmpaddr1)
  PMPADDR 0, 0x80
  PMPADDR 1, 0x90
  PMPCFG0 0, PMP_TOR | PMP_R
  A1   0x7c
  U_OK    u_sw
  A1   0x80
  U_OK    u_lw
  U_FAULT u_sw, 7
  U_FAULT u_x, 1
  A1   0x8c
  U_OK    u_lw
  U_FAULT u_sw, 7
  A1   0x8f
  U_FAULT u_sb, 7
  A1   0x90
  U_OK    u_sw
  U_OK    u_sb
  sw   a2, 0x90(s0)
  // the bottom address counts even when entry 0 itself is OFF with other permission bits
  PMPCFG0 PMP_W | PMP_X, PMP_TOR | PMP_R
  A1   0x80
  U_FAULT u_sw, 7
  A1   0x7c
  U_OK    u_sw
  // empty range (bottom >= top) matches nothing
  PMPADDR 0, 0x90
  PMPADDR 1, 0x80
  PMPCFG0 0, PMP_TOR
  A1   0x80
  U_OK    u_sw
  A1   0x8c
  U_OK    u_sw
  PMPADDR 0, 0x80
  PMPADDR 1, 0x80
  A1   0x80
  U_OK    u_sw
  PMPCFG0 0

  // ------------------------------------------------------------ priority: lowest-numbered matching entry
  PMPADDR 0, 0x108               // entry 0: NA4, no permission
  PMPADDR 1, 0x100, 3            // entry 1: 32 bytes, RW
  PMPCFG0 PMP_NA4, PMP_NAPOT | PMP_R | PMP_W
  A1   0x100
  U_OK    u_sw
  A1   0x104
  U_OK    u_lw
  A1   0x108
  U_FAULT u_sw, 7
  U_FAULT u_lw, 5
  A1   0x10c
  U_OK    u_sw
  A1   0x100
  U_FAULT u_x, 1                 // entry 1 has no X (background entry 7 is not consulted)
  PMPCFG0 PMP_NA4 | PMP_R | PMP_W | PMP_X, PMP_NAPOT
  A1   0x108
  U_OK    u_sw
  U_OK    u_x
  A1   0x100
  U_FAULT u_sw, 7
  A1   0x11c
  U_FAULT u_lw, 5
  A1   0x120
  U_OK    u_sw
  PMPCFG0 0

  // ------------------------------------------------------------ fetch partly inside an executable entry
  // reg + 0x200: c.nop ; ecall (32-bit, second half in the next word) ; c.nop
  li   t0, 0x00730001
  sw   t0, 0x200(s0)
  li   t0, 0x00010000
  sw   t0, 0x204(s0)
  fence.i
  PMPADDR 0, 0x200
  PMPADDR 1, 0x204
  PMPCFG0 PMP_NA4 | PMP_X, PMP_NA4 | PMP_R      // second word not executable
  A1   0x200
  U_DO u_x
  CHK_EQ a0, 1
  la   t0, reg + 0x202
  CHK_RR a4, t0                  // mepc = start of the straddling instruction
  la   t0, reg + 0x204
  CHK_RR a3, t0                  // mtval = the part that is not executable
  PMPCFG0 PMP_NA4 | PMP_X, PMP_NA4 | PMP_X
  U_DO u_x
  CHK_EQ a0, 8
  la   t0, reg + 0x202
  CHK_RR a4, t0
  PMPCFG0 0

  // ------------------------------------------------------------ MPRV = 1, MPP = U: M-mode data access as U
  PMPADDR 0, 8
  PMPCFG0 PMP_NA4
  li   t0, MSTATUS_MPRV          // MPP = 0 (U)
  csrw mstatus, t0
  EXPECT_TRAP 1f
mprv_sw:
  sw   a2, 8(s0)
  csrw mstatus, x0
  MUST_NOT_REACH
1:
  csrr a5, mstatus
  csrw mstatus, x0
  li   t0, 0x00021800
  CHK_RR a5, t0                  // trap from M: MPP = M, MPRV untouched
  CHK_CSR mcause, 7
  la   t0, reg + 8
  csrr a5, mtval
  CHK_RR a5, t0
  la   t0, mprv_sw
  csrr a5, mepc
  CHK_RR a5, t0
  li   t0, MSTATUS_MPRV
  csrw mstatus, t0
  EXPECT_TRAP 1f
  lw   a5, 8(s0)
  csrw mstatus, x0
  MUST_NOT_REACH
1:
  csrw mstatus, x0
  CHK_CSR mcause, 5
  // other words: allowed through the background entry (as U), fetch is never affected
  li   t0, MSTATUS_MPRV
  csrw mstatus, t0
  lw   a5, 12(s0)
  sw   a2, 12(s0)
  csrw mstatus, x0
  CHK_EQ a5, ECALL_INSN
  // MPRV = 1 with MPP = M: plain M-mode access
  li   t0, MSTATUS_MPRV | MSTATUS_MPP
  csrw mstatus, t0
  sw   a2, 8(s0)
  lw   a5, 8(s0)
  csrw mstatus, x0
  CHK_EQ a5, ECALL_INSN
  PMPCFG0 0

  // ------------------------------------------------------------ entries 8..15 do not exist: read-only zero, no trap
  li   t0, -1
  csrw pmpcfg2, t0
  csrw pmpcfg3, t0
  csrw pmpaddr8, t0
  csrw pmpaddr15, t0
  CHK_CSR pmpcfg2, 0
  CHK_CSR pmpcfg3, 0
  CHK_CSR pmpaddr8, 0
  CHK_CSR pmpaddr15, 0

  // ------------------------------------------------------------ lock (sticky until reset: last part of the test)
  // entry 2: NA4 at reg + 0x300, read-only, locked
  PMPADDR 2, 0x300
  PMPCFG0 0, 0, PMP_L | PMP_NA4 | PMP_R
  CHK_CSR pmpcfg0, (PMP_L | PMP_NA4 | PMP_R) << 16
  lw   a5, 0x300(s0)             // M-mode: read allowed
  CHK_EQ a5, ECALL_INSN
  la   s1, reg + 0x300
  EXPECT_TRAP 1f
  sw   x0, 0(s1)                 // M-mode: write denied by the locked entry
  MUST_NOT_REACH
1:
  CHK_CSR mcause, 7
  csrr a5, mtval
  CHK_RR a5, s1
  lw   a5, 0(s1)
  CHK_EQ a5, ECALL_INSN          // nothing written
  EXPECT_TRAP 1f
  jalr ra, 0(s1)                 // M-mode: execute denied
  MUST_NOT_REACH
1:
  CHK_CSR mcause, 1
  csrr a5, mepc
  CHK_RR a5, s1
  csrr a5, mtval
  CHK_RR a5, s1
  sw   a2, 0x2fc(s0)             // neighbours are free for M
  sw   a2, 0x304(s0)
  A1   0x300
  U_OK    u_lw                   // and it still acts on U
  U_FAULT u_sw, 7
  // the locked configuration byte and address ignore writes; the other bytes stay writable
  PMPCFG0 PMP_NA4 | PMP_R, 0, PMP_NA4 | PMP_R | PMP_W | PMP_X, 0
  CHK_CSR pmpcfg0, ((PMP_L | PMP_NA4 | PMP_R) << 16) | PMP_NA4 | PMP_R
  csrr s2, pmpaddr2
  csrw pmpaddr2, x0
  csrr a5, pmpaddr2
  CHK_RR a5, s2
  li   t0, 0xff << 16
  csrc pmpcfg0, t0
  csrr a5, pmpcfg0
  srli a5, a5, 16
  andi a5, a5, 0xff
  CHK_EQ a5, PMP_L | PMP_NA4 | PMP_R
  PMPCFG0 0
  EXPECT_TRAP 1f
  sw   x0, 0(s1)                 // still enforced
  MUST_NOT_REACH
1:
  CHK_CSR mcause, 7
  // locked TOR entry 4 = [pmpaddr3, pmpaddr4): pmpaddr3 becomes read-only too
  PMPADDR 3, 0x400
  PMPADDR 4, 0x410
  li   t0, 0x1f000000 | PMP_L | PMP_TOR | PMP_R
  csrw pmpcfg1, t0
  CHK_CSR pmpcfg1, 0x1f000000 | PMP_L | PMP_TOR | PMP_R
  csrr s2, pmpaddr3
  csrr s3, pmpaddr4
  csrw pmpaddr3, x0
  csrw pmpaddr4, x0
  csrr a5, pmpaddr3
  CHK_RR a5, s2
  csrr a5, pmpaddr4
  CHK_RR a5, s3
  la   s1, reg + 0x400
  EXPECT_TRAP 1f
  sw   x0, 0(s1)
  MUST_NOT_REACH
1:
  CHK_CSR mcause, 7
  csrr a5, mtval
  CHK_RR a5, s1
  la   s1, reg + 0x40c
  EXPECT_TRAP 1f
  sw   x0, 0(s1)
  MUST_NOT_REACH
1:
  CHK_CSR mcause, 7
  lw   a5, 0x40c(s0)
  CHK_EQ a5, ECALL_INSN
  sw   a2, 0x410(s0)             // first word behind the range
  sw   a2, 0x3fc(s0)             // last word in front
  // entry 3's own configuration is not locked (only its address is)
  PMPCFG0 0, 0, 0, PMP_NA4 | PMP_R
  csrr a5, pmpcfg0
  srli a5, a5, 24
  CHK_EQ a5, PMP_NA4 | PMP_R
  PMPCFG0 0
  // the unlocked background entry 7 is still writable
  li   t0, 0x1b000000 | PMP_L | PMP_TOR | PMP_R
  csrw pmpcfg1, t0
  CHK_CSR pmpcfg1, 0x1b000000 | PMP_L | PMP_TOR | PMP_R
  DIR_PASS

  // ------------------------------------------------------------ U-mode access snippets
u_go:
  la   tp, u_back
  csrw mepc, s10
  li   t6, MSTATUS_MPP
  csrc mstatus, t6
  mret
u_back:
  csrr a0, mcause
  csrr a3, mtval
  csrr a4, mepc
  jr   s11
u_lw:
  lw   a5, 0(a1)
  ecall
u_sw:
  sw   a2, 0(a1)
  ecall
u_lb:
  lbu  a5, 0(a1)
  ecall
u_sb:
  sb   a2, 0(a1)
  ecall
u_x:
  jr   a1

  .data
  .balign 4096
reg:
  .fill 512, 4, ECALL_INSN

DIR_DATA
