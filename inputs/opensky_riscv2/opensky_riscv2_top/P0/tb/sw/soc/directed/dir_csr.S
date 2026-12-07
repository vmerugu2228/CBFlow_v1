// dir_csr — Zicsr instruction semantics and the M-mode CSR fields the privileged spec fixes
// for an RV32 M + U hart without S-mode (the classic riscv-arch-test layout has no Zicsr
// suite). Validated on Spike.
// opensky_riscv2 port (Ibex, spec F5 / F7): misa = RV32 I M C U (no A); mie has the Ibex fast
// interrupt enables in [30:16] (checked on [15:0] only); mtvec is vectored only (both MODE
// values are accepted on read-back here, the strict Ibex check is in c/dir_irq_latency.c);
// mcounteren is WARL (Ibex hardwires it to 0: either 7 or 0 is accepted).
#include "dir_common.h"

DIR_INIT
  .option norvc

  // ------------------------------------------------------------ csrrw / csrrs / csrrc
  li   a0, 0x12345678
  csrw mscratch, a0
  csrr a1, mscratch         // read right behind the write
  CHK_RR a1, a0
  li   a2, 0xa5a5a5a5
  csrrw a3, mscratch, a2    // old value out, new value in
  CHK_EQ a3, 0x12345678
  CHK_CSR mscratch, 0xa5a5a5a5
  li   a2, 0x0f0f0f0f
  csrrs a3, mscratch, a2
  CHK_EQ a3, 0xa5a5a5a5
  CHK_CSR mscratch, 0xafafafaf
  li   a2, 0x000000ff
  csrrc a3, mscratch, a2
  CHK_EQ a3, 0xafafafaf
  CHK_CSR mscratch, 0xafafaf00
  // rd == rs1
  li   a0, 0x11111111
  csrw mscratch, a0
  li   a1, 0x22222222
  csrrw a1, mscratch, a1
  CHK_EQ a1, 0x11111111
  CHK_CSR mscratch, 0x22222222
  li   a1, 0x44444444
  csrrs a1, mscratch, a1
  CHK_EQ a1, 0x22222222
  CHK_CSR mscratch, 0x66666666
  li   a1, 0x06060606
  csrrc a1, mscratch, a1
  CHK_EQ a1, 0x66666666
  CHK_CSR mscratch, 0x60606060
  // swap chain: every value passes through the CSR once
  li   a0, 1
  csrw mscratch, a0
  li   a0, 2
  csrrw a0, mscratch, a0    // a0 = 1, csr = 2
  csrrw a0, mscratch, a0    // a0 = 2, csr = 1
  csrrw a0, mscratch, a0    // a0 = 1, csr = 2
  CHK_EQ a0, 1
  CHK_CSR mscratch, 2
  // CSR read result forwarded to the next instruction
  li   a0, 40
  csrw mscratch, a0
  csrr a1, mscratch
  addi a2, a1, 2
  CHK_EQ a2, 42
  // write value forwarded from the instruction in front
  li   a0, 5
  addi a0, a0, 1
  csrw mscratch, a0
  CHK_CSR mscratch, 6
  // immediates: 5 bits, zero extended
  csrwi mscratch, 31
  CHK_CSR mscratch, 31
  csrw mscratch, x0
  csrrsi a1, mscratch, 21
  CHK_EQ a1, 0
  CHK_CSR mscratch, 21
  csrrci a1, mscratch, 5
  CHK_EQ a1, 21
  CHK_CSR mscratch, 16
  csrrwi a1, mscratch, 9
  CHK_EQ a1, 16
  CHK_CSR mscratch, 9
  // rs1 = x0 / uimm = 0: no write (set / clear), csrrw x0 writes zero
  li   a0, 0x77
  csrw mscratch, a0
  csrrs a1, mscratch, x0
  CHK_EQ a1, 0x77
  csrrc a1, mscratch, x0
  CHK_EQ a1, 0x77
  csrrsi a1, mscratch, 0
  csrrci a1, mscratch, 0
  CHK_CSR mscratch, 0x77
  csrrw a1, mscratch, x0
  CHK_EQ a1, 0x77
  CHK_CSR mscratch, 0
  // rd = x0
  li   a0, 0x55
  csrrw x0, mscratch, a0
  CHK_CSR mscratch, 0x55
  // set / clear with rs1 = x0 on a read-only CSR does not trap
  csrrs a1, mvendorid, x0
  csrrc a1, marchid, x0
  csrrsi a1, mimpid, 0
  csrrci a1, mhartid, 0
  CHK_EQ a1, 0              // mhartid = 0

  // ------------------------------------------------------------ fixed values
  CHK_CSR misa, 0x40101104  // RV32 I M C U (spec: RV32IMC, M + U modes; A dropped)
  // (misa is WARL: Spike lets software clear extensions, Ibex is read-only; not written here)
  CHK_CSR mstatush, 0       // 0x310: little endian, no other field
  csrr a1, 0xf15            // mconfigptr exists
  csrr a1, 0x30a            // menvcfg exists
  csrr a1, 0x31a            // menvcfgh exists

  // ------------------------------------------------------------ mstatus: MIE MPIE MPP MPRV TW only
  li   a0, -1
  csrw mstatus, a0
  csrr a1, mstatus
  csrw mstatus, x0
  CHK_EQ a1, 0x00221888
  CHK_CSR mstatus, 0
  // MPP is WARL over {U, M}: 01 (S) and 10 are not stored
  li   a0, 0x0800
  csrw mstatus, a0
  csrr a1, mstatus
  srli a1, a1, 11
  andi a1, a1, 3
  CHK_EQ2 a1, 0, 3
  li   a0, 0x1000
  csrw mstatus, a0
  csrr a1, mstatus
  srli a1, a1, 11
  andi a1, a1, 3
  CHK_EQ2 a1, 0, 3
  csrw mstatus, x0
  csrsi mstatus, 8          // MIE through csrrsi / csrrci (no interrupt is enabled in mie)
  CHK_CSR mstatus, 8
  csrci mstatus, 8
  CHK_CSR mstatus, 0

  // ------------------------------------------------------------ mie / mip
  li   a0, -1
  csrw mie, a0
  csrr a1, mie
  csrw mie, x0
  slli a1, a1, 16           // [15:0] only: Ibex has fast-interrupt enables in [30:16]
  srli a1, a1, 16
  CHK_EQ a1, 0x888          // MSIE MTIE MEIE (no S-mode bits)
  CHK_CSR mip, 0
  li   a0, -1
  csrw mip, a0              // MSIP / MTIP / MEIP are read-only
  CHK_CSR mip, 0
  csrc mip, a0

  // ------------------------------------------------------------ mtvec / mepc / mcause / mtval
  la   a0, vec_al
  csrw mtvec, a0
  csrr a1, mtvec
  andi a1, a1, -2           // direct written: Spike keeps MODE 0, Ibex forces MODE 1
  CHK_RR a1, a0
  addi a0, a0, 1
  csrw mtvec, a0
  csrr a1, mtvec
  CHK_RR a1, a0             // vectored
  la   a0, dir_mtvec + 1
  csrw mtvec, a0
  li   a0, -1
  csrw mepc, a0
  CHK_CSR mepc, 0xfffffffe  // bit 0 always 0, bit 1 writable with C
  la   a0, vec_al + 2
  csrw mepc, a0
  csrr a1, mepc
  CHK_RR a1, a0
  li   a0, 0x8000000b
  csrw mcause, a0
  CHK_CSR mcause, 0x8000000b
  li   a0, 7
  csrw mcause, a0
  CHK_CSR mcause, 7
  csrw mcause, x0
  CHK_CSR mcause, 0
  la   a0, vec_al + 3
  csrw mtval, a0
  csrr a1, mtval
  CHK_RR a1, a0
  csrw mtval, x0
  CHK_CSR mtval, 0

  // ------------------------------------------------------------ mcountinhibit: bit 1 is read-only 0
  li   a0, 5
  csrw mcountinhibit, a0
  csrr a1, mcountinhibit
  csrw mcountinhibit, x0
  CHK_EQ a1, 5
  li   a0, 2
  csrw mcountinhibit, a0
  csrr a1, mcountinhibit
  csrw mcountinhibit, x0
  CHK_EQ a1, 0
  // mcounteren: CY TM IR writable
  li   a0, 7
  csrw mcounteren, a0
  csrr a1, mcounteren
  csrw mcounteren, x0
  andi a1, a1, 7
  CHK_EQ2 a1, 7, 0          // WARL: Spike stores CY TM IR, Ibex reads 0
  csrr a1, mcounteren
  andi a1, a1, 7
  CHK_EQ a1, 0

  // ------------------------------------------------------------ a CSR write on the wrong path
  li   a0, 0x31
  csrw mscratch, a0
  li   a1, 0x99
  j    1f
  csrw mscratch, a1
1:
  beq  x0, x0, 2f
  csrrw a1, mscratch, a1
2:
  CHK_CSR mscratch, 0x31
  CHK_EQ a1, 0x99
  DIR_PASS

  .balign 256               // an mtvec base Ibex can hold
vec_al:
  j    dir_mtvec

DIR_DATA
