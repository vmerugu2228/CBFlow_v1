// dir_qspi_xip (vPlan F11): the QSPI controller from an ITCM program (so it can change
// the XIP configuration safely): XIP reads in single 0x03, fast 0x0B, dual 0x3B,
// quad 0x6B and quad I/O 0xEB with their dummy cycles, the divider, the 4 x 16-byte
// prefetch buffer (hit / miss, round-robin refill, invalidation), XIP disabled -> access
// fault, manual byte transfers (JEDEC ID 0x9F, status 0x05) and their done interrupt
// (PLIC source 15). The testbench writes 0xF1A50000 + i at flash offset 0x2000 + 4 i.
#include "osr.h"
#define Q(o)  R32(QSPI + (o))
#define BASE  (XIP + 0x2000)
#define PAT(i) (0xF1A50000u + (i))

static int read_ok(int first, int n) {
    for (int i = first; i < first + n; i++) if (R32(BASE + 4 * i) != PAT(i)) return 0;
    return 1;
}
static void ctrl(uint32_t mode, uint32_t dummy, uint32_t cmd, uint32_t addr4) {
    Q(0x00) = 1 | mode << 1 | dummy << 4 | cmd << 8 | addr4 << 16;
}
static uint32_t manual(uint32_t tx, int keep) {
    Q(0x14) = tx | 1u << 8 | (uint32_t)keep << 9;
    while (Q(0x08) & 1) ;
    return Q(0x18) & 0xff;
}
static volatile uint32_t irq_n;
void osr_irq(uint32_t cause) {
    if (cause == 11) {
        uint32_t id = R32(PLIC + 0x200004);
        if (id == 15) { irq_n++; Q(0x10) = 1; }
        R32(PLIC + 0x200004) = id;
    }
}

int main(void) {
    // ---- 1: reset: XIP on, single 0x03, no dummy, divider 0
    CHECK(Q(0x00) == (1u | 0x03u << 8) && Q(0x04) == 0);
    // ---- 2-3: single read; a re-read of the same line hits, a new line misses
    CHECK(read_ok(0, 8));
    (void)R32(BASE); CHECK(Q(0x08) & 2);
    (void)R32(BASE + 0x100); CHECK(!(Q(0x08) & 2));
    // ---- 4-7: fast / dual / quad output / quad I/O (each CTRL write invalidates the buffer)
    ctrl(0, 8, 0x0B, 0); CHECK(read_ok(16, 8));
    ctrl(1, 8, 0x3B, 0); CHECK(read_ok(32, 8));
    ctrl(2, 8, 0x6B, 0); CHECK(read_ok(48, 8));
    ctrl(2, 6, 0xEB, 1); CHECK(read_ok(64, 8));
    // ---- 8: CTRL write invalidates: the same line misses again
    (void)R32(BASE + 4 * 64); CHECK(Q(0x08) & 2);
    ctrl(2, 6, 0xEB, 1);
    (void)R32(BASE + 4 * 64); CHECK(!(Q(0x08) & 2));
    // ---- 10: slower SCK (DIV = 3; a DIV write does not invalidate)
    Q(0x04) = 3; CHECK(read_ok(96, 12)); Q(0x04) = 0;
    // ---- 11-12: 4 lines in the buffer; a 5th line evicts the oldest (round robin)
    ctrl(2, 6, 0xEB, 1);
    for (int l = 0; l < 4; l++) (void)R32(BASE + 0x200 + 16 * l);
    (void)R32(BASE + 0x200); CHECK(Q(0x08) & 2);
    (void)R32(BASE + 0x200 + 16 * 4);
    (void)R32(BASE + 0x200); CHECK(!(Q(0x08) & 2));
    // ---- 13: XIP disabled: an XIP read is an access fault
    Q(0x00) = 0;
    osr_ncause = 0;
    (void)osr_lw(BASE);
    CHECK(osr_ncause == 1 && osr_cause == 5 && osr_tval == BASE);
    // ---- 14: manual: JEDEC ID (0x9F, 3 bytes, chip select kept until the last)
    (void)manual(0x9F, 1);
    { uint32_t a = manual(0, 1), b = manual(0, 1), c = manual(0, 0); CHECK(a == 0xEF && b == 0x40 && c == 0x18); }
    // ---- 15: manual: status register (0x05) = 0; IP.done sticky, W1C
    (void)manual(0x05, 1);
    CHECK(manual(0, 0) == 0x00);
    CHECK(Q(0x10) & 1); Q(0x10) = 1; CHECK(!(Q(0x10) & 1));
    // ---- 16: a manual start while XIP is on is ignored
    ctrl(0, 0, 0x03, 0);
    Q(0x14) = 0x9F | 1u << 8;
    CHECK(!(Q(0x08) & 1) && !(Q(0x10) & 1));
    // ---- 17: the done interrupt through the PLIC (source 15)
    Q(0x00) = 0;
    R32(PLIC + 4 * 15) = 3; R32(PLIC + 0x2000) = 1u << 15; R32(PLIC + 0x200000) = 0;
    asm volatile("csrs mie, %0" :: "r"(1u << 11));
    asm volatile("csrs mstatus, 8");
    Q(0x0C) = 1;
    (void)manual(0x05, 0);
    for (volatile int i = 0; i < 20 && !irq_n; i++) ;
    CHECK(irq_n == 1);
    asm volatile("csrc mstatus, 8");
    Q(0x0C) = 0;
    // ---- 18: back to the reset configuration; XIP reads again
    ctrl(0, 0, 0x03, 0);
    CHECK(read_ok(200, 4));
    osr_result(1);
}
