// dir_smepmp (vPlan F19): the default build (opensky_risc_top SMEPMP = 0) — mseccfg /
// mseccfgh do not exist (illegal instruction) and PMP keeps the base rules for M-mode:
// an unlocked entry does not restrict M, a locked one does. The enabled build
// (SMEPMP = 1) is a separate compile, not part of this testbench.
#include "osr.h"
static volatile uint32_t probe[16] __attribute__((aligned(64)));
int main(void) {
    osr_ncause = 0; asm volatile("csrr a0, 0x747" ::: "a0"); CHECK(osr_ncause == 1 && osr_cause == 2);
    osr_ncause = 0; asm volatile("csrw 0x757, zero");       CHECK(osr_ncause == 1 && osr_cause == 2);
    // entry 0: NAPOT over probe (64 bytes), no permissions, not locked: M still reads
    uint32_t a = (uint32_t)probe;
    asm volatile("csrw pmpaddr0, %0" :: "r"((a >> 2) | 0x7));
    asm volatile("csrw pmpcfg0, %0" :: "r"(0x18));
    probe[0] = 0x1234; osr_ncause = 0;
    CHECK(probe[0] == 0x1234 && osr_ncause == 0);
    // locked: M loads fault (cause 5), stores fault (cause 7)
    asm volatile("csrw pmpcfg0, %0" :: "r"(0x98));
    (void)osr_lw(a); CHECK(osr_ncause == 1 && osr_cause == 5);
    osr_ncause = 0; osr_sw(a, 1); CHECK(osr_ncause == 1 && osr_cause == 7);
    osr_result(1);
}
