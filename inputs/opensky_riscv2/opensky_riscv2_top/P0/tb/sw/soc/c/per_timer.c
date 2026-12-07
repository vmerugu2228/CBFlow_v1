// per_timer (spec F16): PULP apb_adv_timer — 4 x 16-bit timers (registers at 0x40 * n), clock
// enables (CH_EN), start / stop / update / reset commands, counter range (TH start / end), the
// prescaler, and the 4 compare channels of every timer: each channel output (toggle mode) is
// routed through EVENT_CFG to the event outputs 0 / 1, which reach the PLIC as sources 12 / 13
// (uarch.md section 6; events_o[0] -> 12, events_o[1] -> 13 assumed). The interrupt of
// timer 0 is also taken through the handler.
#include "osr2.h"

static uint32_t claim_src(uint32_t src) {                   // poll: pending -> claim -> complete
    for (int n = 0; n < 2000; n++) {
        if (PLIC_PEND & (1u << src)) {
            uint32_t id = PLIC_CLAIM;
            PLIC_CLAIM = id;
            return id;
        }
    }
    return 0;
}
static void drain(void) {
    for (int k = 0; k < 8; k++) { uint32_t id = PLIC_CLAIM; if (!id) break; PLIC_CLAIM = id; }
}

static volatile uint32_t irq_n, irq_id;
void osr_irq(uint32_t cause) {
    if (cause == 11) {
        uint32_t id = PLIC_CLAIM;
        irq_n++; irq_id = id;
        TMR(0, TMR_CMD) = CMD_STOP;
        PLIC_CLAIM = id;
    }
}

int main(void) {
    // ---- 1: reset values
    CHECK(TMR(0, TMR_TH) == 0 && TMR(3, TMR_TH) == 0 && TMR_CH_EN == 0 && TMR(0, TMR_COUNTER) == 0);
    // ---- 2-3: timer 0 counts every clock (prescaler 0), 16-bit range 0..0xFFFF
    TMR_CH_EN = 0xF;
    CHECK((TMR_CH_EN & 0xF) == 0xF);
    TMR(0, TMR_CFG) = 1u << 12;                             // sawtooth, mode 0 (every clock)
    TMR(0, TMR_TH) = 0xFFFFu << 16;
    TMR(0, TMR_CMD) = CMD_UPDATE;
    TMR(0, TMR_CMD) = CMD_START;
    {
        uint32_t m0 = osr_mcycle(), c0 = TMR(0, TMR_COUNTER);
        osr_spin(30);
        uint32_t c1 = TMR(0, TMR_COUNTER), m1 = osr_mcycle();
        uint32_t dc = (c1 - c0) & 0xffff, dm = m1 - m0;
        CHECK(c1 <= 0xffff && dc > 0);
        CHECK(dc <= dm + 8 && dc + 64 >= dm / 2);
    }
    // ---- 4: stop freezes the counter
    TMR(0, TMR_CMD) = CMD_STOP;
    { uint32_t c0 = TMR(0, TMR_COUNTER); osr_spin(20); CHECK(TMR(0, TMR_COUNTER) == c0); }
    // ---- 5: reset command: back to the start value
    TMR(0, TMR_CMD) = CMD_RESET;
    osr_spin(2);
    CHECK(TMR(0, TMR_COUNTER) == 0);
    // ---- 6: prescaler 3: one count per 4 clocks
    TMR(0, TMR_CFG) = 1u << 12 | 3u << 16;
    TMR(0, TMR_CMD) = CMD_UPDATE;
    TMR(0, TMR_CMD) = CMD_START;
    {
        uint32_t m0 = osr_mcycle(), c0 = TMR(0, TMR_COUNTER);
        osr_spin(100);
        uint32_t c1 = TMR(0, TMR_COUNTER), m1 = osr_mcycle();
        uint32_t dc = (c1 - c0) & 0xffff, dm = m1 - m0;
        CHECK(dc * 8 >= dm && dc * 2 <= dm);                // about dm / 4
    }
    TMR(0, TMR_CMD) = CMD_STOP;
    // ---- 7: TH start / end: the count stays inside [100, 140]
    TMR(0, TMR_CFG) = 1u << 12;
    TMR(0, TMR_TH) = 140u << 16 | 100;
    TMR(0, TMR_CMD) = CMD_UPDATE;
    TMR(0, TMR_CMD) = CMD_RESET;
    TMR(0, TMR_CMD) = CMD_START;
    { int ok = 1; for (int i = 0; i < 32; i++) { uint32_t c = TMR(0, TMR_COUNTER); ok &= c >= 100 && c <= 140; } CHECK(ok); }
    TMR(0, TMR_CMD) = CMD_STOP;
    // ---- 8..23: every channel of every timer: toggle at its threshold -> event 0 -> PLIC 12;
    //             event 1 (timer n channel 0) -> PLIC 13
    PLIC_PRIO(SRC_TIMER0) = 1; PLIC_PRIO(SRC_TIMER1) = 1;
    PLIC_EN = (1u << SRC_TIMER0) | (1u << SRC_TIMER1); PLIC_THR = 7;   // polled: no MEI
    for (uint32_t t = 0; t < 4; t++) {
        TMR(t, TMR_CFG) = 1u << 12;
        TMR(t, TMR_TH) = 40u << 16;
        for (uint32_t c = 0; c < 4; c++) TMR(t, TMR_CH_TH(c)) = OP_TOG << 16 | (5 + 8 * c);
        TMR(t, TMR_CMD) = CMD_UPDATE;
        TMR(t, TMR_CMD) = CMD_RESET;
        TMR(t, TMR_CMD) = CMD_START;
        for (uint32_t c = 0; c < 4; c++) {
            TMR_EVENT_CFG = (4 * t + c) | (4 * t) << 4 | 3u << 16;
            osr_spin(5);
            drain();
            CHECK(claim_src(SRC_TIMER0) == SRC_TIMER0);
        }
        drain();
        CHECK(claim_src(SRC_TIMER1) == SRC_TIMER1);
        TMR(t, TMR_CMD) = CMD_STOP;
    }
    // ---- 24-25: event enable off: nothing pends
    TMR_EVENT_CFG = 0;
    TMR(0, TMR_CMD) = CMD_START;
    osr_spin(40);
    drain();
    osr_spin(40);
    CHECK((PLIC_PEND & ((1u << SRC_TIMER0) | (1u << SRC_TIMER1))) == 0);
    // ---- 26: timer 0 interrupt taken by the handler (MEI, threshold 0)
    TMR_EVENT_CFG = 0 | 1u << 16;
    PLIC_EN = 1u << SRC_TIMER0; PLIC_THR = 0;
    osr_irq_on(MIE_MEI);
    osr_spin(100);
    CHECK(irq_n >= 1 && irq_id == SRC_TIMER0);
    osr_irq_off();
    TMR_EVENT_CFG = 0;
    for (uint32_t t = 0; t < 4; t++) TMR(t, TMR_CMD) = CMD_STOP;
    TMR_CH_EN = 0;
    osr_result(1);
}
