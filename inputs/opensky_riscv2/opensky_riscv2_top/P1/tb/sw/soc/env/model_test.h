// model_test.h — riscv-arch-test (framework 3.x) target header for the opensky_riscv2_top
// SoC (the P0 UVM testbench) AND for the Spike reference run: the very same ELF runs on
// both, so signature addresses are identical. Ported from opensky_risc P3: Ibex (spec F5)
// has a vectored-only mtvec whose base is 256-byte aligned (RVMODEL_MTVEC_ALIGN 8 puts the
// framework's trap trampoline there), the result marker is the OpenTitan gpio DIRECT_OUT.
//
// Platform: code in the QSPI flash (XIP, 0x8000_0000), data / signature / tohost in
// the ITCM (0x1000_0000, 8 KB — the testbench reads it back through the Wishbone
// loader), CLINT msip / mtimecmp / mtime at 0x0200_0000 (the SoC's CLINT; Spike's).
#ifndef _COMPLIANCE_MODEL_H
#define _COMPLIANCE_MODEL_H

#define ALIGNMENT 2

// Ibex mtvec: MODE fixed to vectored, BASE[31:8]: the trampoline on a 256-byte boundary
#define RVMODEL_MTVEC_ALIGN 8

// Ibex PMPNumRegions = 8, PMPGranularity = 0 (4-byte granularity)
#ifndef RVMODEL_PMP_GRAIN
  #define RVMODEL_PMP_GRAIN   0
#endif
#ifndef RVMODEL_NUM_PMPS
  #define RVMODEL_NUM_PMPS    8
#endif

#define SR_CLINT_MSIP        0x02000000
#define SR_CLINT_MTIMECMP    0x02004000

#define RVMODEL_DATA_SECTION \
        .pushsection .tohost,"aw",@progbits;                            \
        .align 8; .global tohost; tohost: .dword 0;                     \
        .align 8; .global fromhost; fromhost: .dword 0;                 \
        .popsection;                                                    \
        .align 8; .global begin_regstate; begin_regstate:               \
        .word 128;                                                      \
        .align 8; .global end_regstate; end_regstate:                   \
        .word 4;

// end of test: GPIO DIRECT_OUT[13:8] = 0x2A (the SoC testbench's pass marker; Spike maps that
// page as RAM), then tohost = 1 (Spike's HTIF halt; the TB reads the signature back)
#define RVMODEL_HALT    ;\
li x1, 0x40003014       ;\
li t2, 0x2A00           ;\
sw t2, 0(x1)            ;\
li x1, 1                ;\
1:                      ;\
    sw x1, tohost, t2   ;\
    j 1b                ;\

// Spike leaves reset with pmpaddr0 = all ones, pmpcfg0 = NAPOT | RWX (everything open to U);
// the privileged spec (and Ibex) resets the A and L fields to 0. Bring both to the same
// state so the reference signature does not depend on Spike's reset choice.
// SoC: GPIO OUT = 0 first (the previous program's result marker survives the core hold),
// and x1-x31 = 0 as on Spike: the register file has no reset (the architecture defines no
// reset value), so without this a program would see the previous program's registers
#define RVMODEL_BOOT    \
    li t0, 0x40003014;  \
    sw x0, 0(t0);       \
    li x1, 0;  li x2, 0;  li x3, 0;  li x4, 0;  li x5, 0;  li x6, 0;  li x7, 0;  li x8, 0;   \
    li x9, 0;  li x10, 0; li x11, 0; li x12, 0; li x13, 0; li x14, 0; li x15, 0; li x16, 0; \
    li x17, 0; li x18, 0; li x19, 0; li x20, 0; li x21, 0; li x22, 0; li x23, 0; li x24, 0; \
    li x25, 0; li x26, 0; li x27, 0; li x28, 0; li x29, 0; li x30, 0; li x31, 0;           \
    csrw pmpcfg0, x0;   \
    csrw pmpaddr0, x0;

#define RVMODEL_DATA_BEGIN                                              \
  RVMODEL_DATA_SECTION                                                  \
  .align ALIGNMENT;                                                     \
  .global begin_signature; begin_signature:

#define RVMODEL_DATA_END                                                \
  .align ALIGNMENT;                                                     \
  .global end_signature; end_signature:

#define RVMODEL_IO_INIT
#define RVMODEL_IO_WRITE_STR(_R, _STR)
#define RVMODEL_IO_CHECK()
#define RVMODEL_IO_ASSERT_GPR_EQ(_S, _R, _I)
#define RVMODEL_IO_ASSERT_SFPR_EQ(_F, _R, _I)
#define RVMODEL_IO_ASSERT_DFPR_EQ(_D, _R, _I)

// Machine software interrupt through the CLINT msip register; timer through
// mtimecmp = all ones. These may only touch T2..T6 (x7..x11).
#define RVMODEL_SET_MSW_INT       \
    li   x7, SR_CLINT_MSIP;       \
    li   x8, 1;                   \
    sw   x8, 0(x7);
#define RVMODEL_CLR_MSW_INT       \
    li   x7, SR_CLINT_MSIP;       \
    sw   x0, 0(x7);
#define RVMODEL_CLR_MTIMER_INT    \
    li   x7, SR_CLINT_MTIMECMP;   \
    li   x8, -1;                  \
    sw   x8, 4(x7);               \
    sw   x8, 0(x7);
#define RVMODEL_CLR_MEXT_INT

#endif // _COMPLIANCE_MODEL_H
