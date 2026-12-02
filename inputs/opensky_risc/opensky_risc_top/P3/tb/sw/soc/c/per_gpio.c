// per_gpio (vPlan F15): 16 pins — the testbench feeds an input from its own output when
// enabled, pin 3 from OUT[0], else 1 (pull-up / floating) or 0 with the pull-down:
// direction, OUT / IN, pulls, level and edge interrupts on pins 0-7 (sticky W1C edges,
// PLIC sources 4-11), PWM on pins 14 / 15 from the timers through PINMUX.
// Pins 8-13 carry the testbench result marker: only written with safe values.
#include "osr.h"
#define G(o)  R32(GPIO + (o))
#define T(n, o) R32(TIMER + 0x20 * (n) + (o))
static void settle(void) { for (volatile int i = 0; i < 4; i++) ; }

static volatile uint32_t irq_n, irq_src[4];
void osr_irq(uint32_t cause) {
    if (cause == 11) {
        uint32_t id = R32(PLIC + 0x200004);
        if (irq_n < 4) irq_src[irq_n] = id;
        irq_n++;
        G(0x14) = 0;                                        // IE off (levels would stay)
        G(0x20) = 0xff;
        R32(PLIC + 0x200004) = id;
    }
}

int main(void) {
    // ---- 1: reset: outputs off, every pin reads 1 except pin 3 (= OUT[0] = 0)
    CHECK(G(0x04) == 0 && G(0x08) == 0 && G(0x0C) == 0 && G(0x10) == 0);
    settle();
    CHECK(G(0x00) == 0xFFF7);
    // ---- 2: pull-downs on 4-7, pull-ups on 0-2 (pu: still 1)
    G(0x10) = 0x00F0; G(0x0C) = 0x0007; settle();
    CHECK(G(0x00) == 0xFF07 && G(0x0C) == 0x0007);
    G(0x10) = 0; G(0x0C) = 0;
    // ---- 3-4: outputs on 0-7 read back through the pads; byte strobes
    G(0x08) = 0x00FF; G(0x04) = 0x00A5; settle();
    CHECK((G(0x00) & 0xFF) == 0xA5);
    R8(GPIO + 0x04) = 0x5A; settle();
    CHECK(G(0x04) == 0x005A && (G(0x00) & 0xFF) == 0x5A);
    // ---- 5: pins 8-13 as outputs with a safe pattern
    G(0x08) = 0x3FFF; G(0x04) = 0x3000 | 0x5A; settle();
    CHECK((G(0x00) & 0x3F00) == 0x3000);
    G(0x04) = 0x5A; G(0x08) = 0x00FF;
    // ---- 6-7: level type, active high: IP follows the pins; writes to IP do nothing
    G(0x18) = 0; G(0x1C) = 0xFF; settle();
    CHECK((G(0x20) & 0xFF) == 0x5A);
    G(0x20) = 0xFF; CHECK((G(0x20) & 0xFF) == 0x5A);
    // ---- 8: level active low
    G(0x1C) = 0; settle();
    CHECK((G(0x20) & 0xFF) == 0xA5);
    // ---- 9-11: edge type: rising on 0-3, falling on 4-7; sticky until W1C
    G(0x04) = 0x00F0; settle();
    G(0x18) = 0xFF; G(0x1C) = 0x0F; settle();
    CHECK((G(0x20) & 0xFF) == 0);                           // switching to edge: nothing stale
    G(0x04) = 0x000F; settle(); settle();                   // 0-3 rise, 4-7 fall
    CHECK((G(0x20) & 0xFF) == 0xFF);
    G(0x20) = 0x0F; CHECK((G(0x20) & 0xFF) == 0xF0);
    G(0x20) = 0xF0;
    // ---- 12-13: through the PLIC: pin 5 (source 9) above pin 1 (source 5) by priority
    R32(PLIC + 4 * 5) = 1; R32(PLIC + 4 * 9) = 5;
    R32(PLIC + 0x2000) = (1u << 5) | (1u << 9); R32(PLIC + 0x200000) = 0;
    G(0x14) = 0x22;
    G(0x04) = 0x00F0;                                       // 1 falls (no), 5 rises (no) ...
    G(0x04) = 0x00D2; settle();                             // 1 rises, 5 falls -> both pending
    asm volatile("csrs mie, %0" :: "r"(1u << 11));
    asm volatile("csrs mstatus, 8");
    for (volatile int i = 0; i < 20; i++) ;
    CHECK(irq_n >= 1 && irq_src[0] == 9);
    CHECK(R32(PLIC + 0x200004) == 5 || irq_n == 2);         // pin 1 still pending (or taken next)
    asm volatile("csrc mstatus, 8");
    // ---- 14-15: PWM on pins 14 / 15 from timer 0 / 1 (PINMUX forces the outputs on)
    // periods of 13 / 11 ticks: no aliasing with the read loop
    T(0, 0x04) = 0; T(0, 0x0C) = 12; T(0, 0x10) = 6; T(0, 0x00) = 1 | 4;
    T(1, 0x04) = 0; T(1, 0x0C) = 10; T(1, 0x10) = 3; T(1, 0x00) = 1 | 4;
    G(0x24) = 3;
    CHECK(G(0x24) == 3);
    {
        uint32_t hi = 0, lo = 0;
        for (int i = 0; i < 64; i++) { uint32_t v = G(0x00); hi |= v; lo |= ~v; }
        CHECK((hi & 0xC000) == 0xC000 && (lo & 0xC000) == 0xC000);   // each pin toggles
    }
    G(0x24) = 0; T(0, 0x00) = 0; T(1, 0x00) = 0;
    G(0x08) = 0; G(0x04) = 0;
    osr_result(1);
}
