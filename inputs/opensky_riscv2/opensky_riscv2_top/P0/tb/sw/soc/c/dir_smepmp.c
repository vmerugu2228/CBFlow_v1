// dir_smepmp (spec F19): the default build, Smepmp "off". Ibex implements mseccfg whenever
// PMP is enabled (no build switch in the IP), so "off" is checked as its observable behaviour:
// mseccfg / mseccfgh read 0 after reset (MML = MMWP = RLB = 0) and PMP keeps the base rules for
// M-mode — an unlocked entry does not restrict M, a locked one does, M may access memory no
// entry matches. (Where mseccfg does not exist at all — illegal instruction — that is accepted
// too.) The enabled-feature checks (MML / MMWP rules) belong to the separate Smepmp build.
#include "osr2.h"
static volatile uint32_t probe[16] __attribute__((aligned(64)));
int main(void) {
    uint32_t v = 0xffffffffu;
    osr_ncause = 0; asm volatile("csrr %0, 0x747" : "=r"(v));
    CHECK((osr_ncause == 0 && v == 0) || (osr_ncause == 1 && osr_cause == 2));
    osr_ncause = 0; v = 0xffffffffu; asm volatile("csrr %0, 0x757" : "=r"(v));
    CHECK((osr_ncause == 0 && v == 0) || (osr_ncause == 1 && osr_cause == 2));
    osr_ncause = 0;
    // entry 0: NAPOT over probe (64 bytes), no permissions, not locked: M still reads / writes
    uint32_t a = (uint32_t)probe;
    asm volatile("csrw pmpaddr0, %0" :: "r"((a >> 2) | 0x7));
    asm volatile("csrw pmpcfg0, %0" :: "r"(0x18));
    probe[0] = 0x1234;
    CHECK(probe[0] == 0x1234 && osr_ncause == 0);
    // M reaches everything no entry matches (MMWP = 0)
    CHECK(R32(DTCM + 0x1F00) == R32(DTCM + 0x1F00) && osr_ncause == 0);
    // locked: M loads fault (cause 5), stores fault (cause 7); the entry becomes read-only
    asm volatile("csrw pmpcfg0, %0" :: "r"(0x98));
    (void)osr_lw(a); CHECK(osr_ncause == 1 && osr_cause == 5 && osr_tval == a);
    osr_ncause = 0; osr_sw(a, 1); CHECK(osr_ncause == 1 && osr_cause == 7);
    asm volatile("csrw pmpcfg0, %0" :: "r"(0x1f));
    { uint32_t c; asm volatile("csrr %0, pmpcfg0" : "=r"(c)); CHECK((c & 0xff) == 0x98); }
    osr_result(1);
}
