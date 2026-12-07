// arch_zba_zbb (spec F19): the default build (Ibex RV32B = RV32BNone) — every Zba / Zbb
// instruction is an illegal instruction (mcause 2) and misa shows no B. The enabled build
// (RV32BBalanced) is a separate compile, not part of this testbench.
#include "osr2.h"
#define ILLEGAL(insn) do { osr_ncause = 0; \
    asm volatile(".option push\n.option arch, +zba, +zbb\n.option norvc\n" insn "\n.option pop" ::: "a0", "memory"); \
    CHECK(osr_ncause == 1 && osr_cause == 2); } while (0)
int main(void) {
    uint32_t misa; asm volatile("csrr %0, misa" : "=r"(misa));
    CHECK(!(misa & (1u << 1)) && !(misa & (1u << 23)));     // no B, no X
    ILLEGAL("sh1add a0, a1, a2"); ILLEGAL("sh2add a0, a1, a2"); ILLEGAL("sh3add a0, a1, a2");
    ILLEGAL("andn a0, a1, a2");   ILLEGAL("orn a0, a1, a2");    ILLEGAL("xnor a0, a1, a2");
    ILLEGAL("clz a0, a1");        ILLEGAL("ctz a0, a1");        ILLEGAL("cpop a0, a1");
    ILLEGAL("max a0, a1, a2");    ILLEGAL("maxu a0, a1, a2");   ILLEGAL("min a0, a1, a2");
    ILLEGAL("minu a0, a1, a2");   ILLEGAL("sext.b a0, a1");     ILLEGAL("sext.h a0, a1");
    ILLEGAL("zext.h a0, a1");     ILLEGAL("rol a0, a1, a2");    ILLEGAL("ror a0, a1, a2");
    ILLEGAL("rori a0, a1, 3");    ILLEGAL("rev8 a0, a1");       ILLEGAL("orc.b a0, a1");
    osr_result(1);
}
