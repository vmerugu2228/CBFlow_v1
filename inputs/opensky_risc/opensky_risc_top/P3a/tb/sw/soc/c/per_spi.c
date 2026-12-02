// per_spi (vPlan F13): SPI master with spi_miso looped back from spi_mosi by the testbench:
// modes 0-3, 8 / 16 / 32-bit frames, LSB first, the 4 chip selects, chip-select hold,
// divider, enable, TX / RX FIFOs (8 deep: full, drop, overflow), status and the
// interrupt flags (also through the PLIC, source 2). The testbench counts chip-select
// assertions per line (per_spi test) and checks them against the totals below.
#include "osr.h"
#define S(o)  R32(SPI + (o))
#define ST_BUSY 0x01
#define ST_TXFULL 0x02
#define ST_TXEMPTY 0x04
#define ST_RXFULL 0x08
#define ST_RXEMPTY 0x10

static void idle(void) { while (S(0x10) & ST_BUSY) ; }
static uint32_t xfer(uint32_t ctrl, uint32_t v) {
    S(0x00) = ctrl; S(0x08) = v; idle(); return S(0x0C);
}
static volatile uint32_t irq_n, irq_ip;
void osr_irq(uint32_t cause) {
    if (cause == 11) {
        uint32_t id = R32(PLIC + 0x200004);
        irq_ip = S(0x18); irq_n++;
        S(0x14) = 0; S(0x18) = 7;
        R32(PLIC + 0x200004) = id;
    }
}

int main(void) {
    // ---- 1: reset: STATUS = tx_empty | rx_empty
    CHECK(S(0x10) == 0x14);
    S(0x04) = 1;                                            // SCK = clk / 4
    // ---- 2-5: modes 0-3, 8-bit, cs 0
    for (uint32_t m = 0; m < 4; m++) CHECK(xfer(1 | m << 1, 0xA5 ^ m) == (0xA5 ^ m));
    // ---- 6-8: 16 / 32-bit frames, LSB first
    CHECK(xfer(1 | 1 << 4, 0xBEEF) == 0xBEEF);
    CHECK(xfer(1 | 2 << 4, 0x12345678u) == 0x12345678u);
    CHECK(xfer(1 | 2 << 4 | 1 << 3 | 1 << 2, 0x8000F00Du) == 0x8000F00Du);
    // ---- 9: the other chip selects (the testbench counts them)
    for (uint32_t c = 1; c < 4; c++) (void)xfer(1 | c << 8, c);
    CHECK(S(0x10) == 0x14);
    // ---- 10: chip-select hold: 3 frames, one assertion of cs 2, released by clearing cs_hold
    S(0x00) = 1 | 2 << 8 | 1 << 10;
    S(0x08) = 1; S(0x08) = 2; S(0x08) = 3;
    while (!(S(0x10) & ST_TXEMPTY)) ;
    idle();
    S(0x00) = 1 | 2 << 8;
    CHECK(S(0x0C) == 1 && S(0x0C) == 2 && S(0x0C) == 3);
    // ---- 11-13: FIFOs: enable = 0 holds 8 words (the 9th is dropped), full flags
    S(0x00) = 0;
    for (uint32_t i = 0; i < 9; i++) S(0x08) = 0x10 + i;
    CHECK(S(0x10) & ST_TXFULL);
    S(0x00) = 1;
    idle();
    CHECK(S(0x10) & ST_RXFULL);
    { int ok = 1; for (uint32_t i = 0; i < 8; i++) ok &= S(0x0C) == 0x10 + i; CHECK(ok && (S(0x10) & ST_RXEMPTY)); }
    // ---- 14: RX overflow: 9 frames without reading -> IP.rx_ovf, the first 8 kept
    S(0x18) = 7;
    for (uint32_t i = 0; i < 9; i++) { while (S(0x10) & ST_TXFULL) ; S(0x08) = 0x20 + i; }
    while (!(S(0x10) & ST_TXEMPTY)) ;
    idle();
    CHECK((S(0x18) & 4) && S(0x0C) == 0x20);
    for (int i = 0; i < 7; i++) (void)S(0x0C);
    CHECK(S(0x0C) == 0);                                    // empty FIFO reads 0
    // ---- 15: a slower divider
    S(0x04) = 7;
    CHECK(xfer(1, 0x3C) == 0x3C);
    S(0x04) = 1;
    // ---- 16-17: interrupt flags; rx_avail through the PLIC (source 2)
    S(0x18) = 7;
    CHECK((S(0x18) & 1) == 1);                              // tx_empty re-sets while enabled + empty
    R32(PLIC + 4 * 2) = 3; R32(PLIC + 0x2000) = 1u << 2; R32(PLIC + 0x200000) = 0;
    asm volatile("csrs mie, %0" :: "r"(1u << 11));
    asm volatile("csrs mstatus, 8");
    S(0x14) = 2;
    S(0x08) = 0x77; idle();
    for (volatile int i = 0; i < 20; i++) ;
    CHECK(irq_n == 1 && (irq_ip & 2));
    (void)S(0x0C);
    S(0x00) = 0;
    osr_result(1);
}
