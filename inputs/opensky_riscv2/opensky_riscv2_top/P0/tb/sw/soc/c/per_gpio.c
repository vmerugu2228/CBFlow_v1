// per_gpio (spec F15, sysctrl S1): 16 pins of the OpenTitan gpio (gpio.hjson) + the pulls and
// the PWM pin-mux of sysctrl. The testbench feeds an input from its own output when enabled,
// pin 3 from OUT[0] otherwise, else 0 with the pull-down and 1 with the pull-up / floating.
// Checks: DIRECT / MASKED out and OE, DATA_IN through the pads, pulls, level high / low and
// rising / falling edge interrupts (sticky, W1C), the GPIO 0-7 interrupts through the PLIC
// (sources 4-11, priority order), PWM from timer 0 / 1 channel 0 on pins 14 / 15 (PINMUX).
// Pins 8-13 carry the testbench result marker: only masked writes that leave them alone.
#include "osr2.h"
static void settle(void) { osr_spin(8); }                   // 2-flop input synchroniser + bus
static void out_lo(uint32_t mask, uint32_t v) { R32(GPIO_MOUT_LO) = mask << 16 | (v & mask); }
static void oe_lo(uint32_t mask, uint32_t v) { R32(GPIO_MOE_LO) = mask << 16 | (v & mask); }
static uint32_t pins(void) { settle(); return R32(GPIO_DATA_IN) & 0xffff; }

static volatile uint32_t irq_n, irq_src[4];
void osr_irq(uint32_t cause) {
    if (cause == 11) {
        uint32_t id = PLIC_CLAIM;
        if (irq_n < 4) irq_src[irq_n] = id;
        irq_n++;
        R32(GPIO_INTR_ENABLE) = 0;
        R32(GPIO_INTR_STATE) = 0xffffffffu;
        PLIC_CLAIM = id;
    }
}

int main(void) {
    // ---- 1-2: reset: outputs off, every pin reads 1 except pin 3 (= OUT[0] = 0)
    CHECK(R32(GPIO_DIRECT_OE) == 0 && R32(GPIO_INTR_ENABLE) == 0 && R32(GPIO_INTR_STATE) == 0);
    CHECK(pins() == 0xFFF7);
    // ---- 3-4: sysctrl pulls: pull-downs on 4-7 read 0, pull-ups on 0-2 read 1
    R32(SC_GPIO_PD) = 0x00F0; R32(SC_GPIO_PU) = 0x0007;
    CHECK(R32(SC_GPIO_PD) == 0x00F0 && R32(SC_GPIO_PU) == 0x0007);
    CHECK(pins() == 0xFF07);
    R32(SC_GPIO_PD) = 0; R32(SC_GPIO_PU) = 0;
    // ---- 5-6: outputs on 0-7 (masked OE / OUT), read back through the pads
    oe_lo(0x00FF, 0x00FF); out_lo(0x00FF, 0xA5);
    CHECK(R32(GPIO_DIRECT_OE) == 0x00FF && (R32(GPIO_DIRECT_OUT) & 0xFF) == 0xA5);
    CHECK((pins() & 0xFF) == 0xA5);
    // ---- 7: a masked write changes only the masked pins
    out_lo(0x000F, 0x5A);
    CHECK((pins() & 0xFF) == 0xAA && (R32(GPIO_DIRECT_OUT) & 0x3F00) == 0);
    // ---- 8-9: level high: INTR_STATE follows the pins; W1C does not clear an active level
    R32(GPIO_EN_LVLHIGH) = 0xFF; settle();
    CHECK((R32(GPIO_INTR_STATE) & 0xFF) == 0xAA);
    R32(GPIO_INTR_STATE) = 0xFF; settle();
    CHECK((R32(GPIO_INTR_STATE) & 0xFF) == 0xAA);
    // ---- 10: level low
    R32(GPIO_EN_LVLHIGH) = 0; R32(GPIO_EN_LVLLOW) = 0xFF; settle();
    R32(GPIO_INTR_STATE) = 0xFF; settle();
    CHECK((R32(GPIO_INTR_STATE) & 0xFF) == 0x55);
    R32(GPIO_EN_LVLLOW) = 0;
    // ---- 11-13: edges: rising on 0-3, falling on 4-7; sticky until W1C
    R32(GPIO_EN_RISING) = 0x0F; R32(GPIO_EN_FALLING) = 0xF0;
    out_lo(0x00FF, 0xF0); settle();                         // 0-3 fall, 4-7 rise: not enabled
    R32(GPIO_INTR_STATE) = 0xFF; settle();
    CHECK((R32(GPIO_INTR_STATE) & 0xFF) == 0);
    out_lo(0x00FF, 0x0F); settle();                         // 0-3 rise, 4-7 fall
    CHECK((R32(GPIO_INTR_STATE) & 0xFF) == 0xFF);
    R32(GPIO_INTR_STATE) = 0x0F;
    CHECK((R32(GPIO_INTR_STATE) & 0xFF) == 0xF0);
    R32(GPIO_INTR_STATE) = 0xFF;
    // ---- 14: INTR_TEST sets the state
    R32(GPIO_INTR_TEST) = 1u << 6;
    CHECK(R32(GPIO_INTR_STATE) & (1u << 6));
    R32(GPIO_INTR_STATE) = 0xFFFFFFFFu;
    // ---- 15-16: through the PLIC: pin 5 (source 9, priority 5) before pin 1 (source 5, priority 1)
    PLIC_PRIO(SRC_GPIO0 + 1) = 1; PLIC_PRIO(SRC_GPIO0 + 5) = 5;
    PLIC_EN = (1u << (SRC_GPIO0 + 1)) | (1u << (SRC_GPIO0 + 5)); PLIC_THR = 0;
    out_lo(0x00FF, 0x20); settle();                         // pin 5 rises (falling enabled only)
    R32(GPIO_INTR_STATE) = 0xFF;
    R32(GPIO_INTR_ENABLE) = 0x22;
    out_lo(0x00FF, 0x02); settle();                         // pin 1 rises, pin 5 falls
    osr_irq_on(MIE_MEI);
    osr_spin(50);
    CHECK(irq_n == 2 && irq_src[0] == SRC_GPIO0 + 5);
    CHECK(irq_src[1] == SRC_GPIO0 + 1);
    osr_irq_off();
    PLIC_EN = 0;
    R32(GPIO_EN_RISING) = 0; R32(GPIO_EN_FALLING) = 0;
    // ---- 17-18: PWM on pins 14 / 15 from timer 0 / 1 channel 0 (PINMUX forces the outputs on);
    //             periods of 13 / 11 ticks, toggle mode: no aliasing with the read loop
    TMR_CH_EN = 0x3;
    TMR(0, TMR_CFG) = 1u << 12; TMR(0, TMR_TH) = 12u << 16; TMR(0, TMR_CH_TH(0)) = OP_TOG << 16 | 6;
    TMR(1, TMR_CFG) = 1u << 12; TMR(1, TMR_TH) = 10u << 16; TMR(1, TMR_CH_TH(0)) = OP_TOG << 16 | 3;
    TMR(0, TMR_CMD) = CMD_UPDATE; TMR(1, TMR_CMD) = CMD_UPDATE;
    TMR(0, TMR_CMD) = CMD_START;  TMR(1, TMR_CMD) = CMD_START;
    R32(SC_PINMUX) = 3;
    CHECK(R32(SC_PINMUX) == 3);
    {
        uint32_t hi = 0, lo = 0;
        for (int i = 0; i < 64; i++) { uint32_t v = R32(GPIO_DATA_IN); hi |= v; lo |= ~v; }
        CHECK((hi & 0xC000) == 0xC000 && (lo & 0xC000) == 0xC000);   // each pin toggles
    }
    R32(SC_PINMUX) = 0;
    TMR(0, TMR_CMD) = CMD_STOP; TMR(1, TMR_CMD) = CMD_STOP;
    oe_lo(0x00FF, 0); out_lo(0x00FF, 0);
    osr_result(1);
}
