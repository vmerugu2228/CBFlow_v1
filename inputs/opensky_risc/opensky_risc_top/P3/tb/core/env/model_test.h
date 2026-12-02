// model_test.h — riscv-arch-test (framework 3.x) target header for the sr_core
// testbench (sr_core_tb.sv) AND for the Spike reference run: the very same ELF
// runs on both, so signature addresses are identical.
//
// Platform: RAM 4 MB at 0x8000_0000, HTIF-style tohost halt, CLINT-compatible
// msip / mtimecmp / mtime at 0x0200_0000 (present in Spike and in the TB).
#ifndef _COMPLIANCE_MODEL_H
#define _COMPLIANCE_MODEL_H

#define ALIGNMENT 2

// sr_core: 8 PMP entries, G = 0 (4-byte granularity)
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

// tohost = 1 : pass / end of test (signature is dumped by the host)
#define RVMODEL_HALT    ;\
li x1, 1                ;\
1:                      ;\
    sw x1, tohost, t2   ;\
    j 1b                ;\

// Spike leaves reset with pmpaddr0 = all ones, pmpcfg0 = NAPOT | RWX (everything open to U);
// the privileged spec (and sr_core) resets the A and L fields to 0. Bring both to the same
// state so the reference signature does not depend on Spike's reset choice.
#define RVMODEL_BOOT    \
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
