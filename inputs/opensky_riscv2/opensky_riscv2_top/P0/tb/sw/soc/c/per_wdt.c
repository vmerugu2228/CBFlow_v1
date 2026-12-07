// per_wdt (spec F17, F20 reset cause): OpenTitan aon_timer (aon_timer.hjson) on the 16 MHz RC
// oscillator clock: the wake-up timer (64-bit threshold, INTR_STATE / WKUP_CAUSE), the watchdog
// count, the bark (interrupt state, PLIC source 14 and the core NMI: Ibex mcause 0x8000001F,
// vector mtvec + 0x7C), petting (WDOG_COUNT = 0), the bite = subsystem reset with
// sysctrl RESET_CAUSE.wdt, and the REGWEN lock. The program runs twice (the bite resets the
// core); a .noinit word in the DTCM keeps the phase.
#include "osr2.h"
#define MAGIC 0x57D0C0DEu
static volatile uint32_t phase_magic __attribute__((section(".noinit")));
static volatile uint32_t phase __attribute__((section(".noinit")));

static volatile uint32_t nmi_n, pet_in_nmi = 1;
void osr_irq(uint32_t cause) {
    if (cause == 31) {                                       // watchdog bark NMI
        nmi_n++;
        if (pet_in_nmi) {
            R32(WDT_COUNT) = 0;
            R32(WDT_INTR_STATE) = 2;
            for (int n = 0; n < 200 && (R32(WDT_INTR_STATE) & 2); n++) R32(WDT_INTR_STATE) = 2;
        }
    }
}
static int wait_bit(uint32_t addr, uint32_t bit, int n) {
    while (n-- > 0) if (R32(addr) & bit) return 1;
    return 0;
}

int main(void) {
    if (phase_magic != MAGIC) phase = 0;
    osr_check = (int)phase * 30;
    if (phase == 0) {
        // ---- 1: reset values
        CHECK(R32(WDT_CTRL) == 0 && (R32(WDT_REGWEN) & 1) && R32(WDT_INTR_STATE) == 0 &&
              R32(WDT_WKUP_CTRL) == 0 && R32(WDT_WKUP_CAUSE) == 0);
        R32(SC_RESET_CAUSE) = 0xF;                           // start clean
        // ---- 2-4: wake-up timer: threshold 50 aon ticks -> INTR_STATE.wkup + WKUP_CAUSE
        R32(WDT_WKUP_THOLD_HI) = 0; R32(WDT_WKUP_THOLD_LO) = 50;
        R32(WDT_WKUP_COUNT_HI) = 0; R32(WDT_WKUP_COUNT_LO) = 0;
        R32(WDT_WKUP_CTRL) = 1;
        CHECK(wait_bit(WDT_INTR_STATE, 1, 20000));
        CHECK(R32(WDT_WKUP_CAUSE) & 1);
        R32(WDT_WKUP_CTRL) = 0; R32(WDT_WKUP_COUNT_LO) = 0;
        osr_spin(50);
        R32(WDT_WKUP_CAUSE) = 0; R32(WDT_INTR_STATE) = 1;
        osr_spin(50);
        CHECK((R32(WDT_INTR_STATE) & 1) == 0 && (R32(WDT_WKUP_CAUSE) & 1) == 0);
        // ---- 5: the watchdog count runs on the aon clock
        R32(WDT_BARK_THOLD) = 0xFFFFFFF0u; R32(WDT_BITE_THOLD) = 0xFFFFFFFFu;
        R32(WDT_COUNT) = 0; R32(WDT_CTRL) = 1;
        { uint32_t c0 = R32(WDT_COUNT); osr_spin(100); CHECK(R32(WDT_COUNT) > c0); }
        // ---- 6-8: bark at 200 ticks: NMI (the handler pets), PLIC source 14 pends
        PLIC_PRIO(SRC_WDT) = 1; PLIC_EN = 1u << SRC_WDT; PLIC_THR = 7;   // polled
        R32(WDT_COUNT) = 0;
        R32(WDT_BARK_THOLD) = 200; R32(WDT_BITE_THOLD) = 100000;
        { int n = 0; while (!nmi_n && n++ < 50000) ; }
        CHECK(nmi_n >= 1);
        CHECK(PLIC_CLAIM == SRC_WDT);
        PLIC_CLAIM = SRC_WDT;
        CHECK(R32(WDT_COUNT) < 200);                         // petted
        // ---- 9: kept alive by petting: no reset over > 3 bite periods of 400 ticks
        R32(WDT_CTRL) = 0; R32(WDT_COUNT) = 0;
        R32(WDT_BARK_THOLD) = 300; R32(WDT_BITE_THOLD) = 400;
        R32(WDT_CTRL) = 1;
        for (int k = 0; k < 40; k++) { osr_spin(30); R32(WDT_COUNT) = 0; }
        CHECK((R32(SC_RESET_CAUSE) & RC_WDT) == 0);
        // ---- 10: nobody pets: bark, then bite resets the subsystem; we come back in phase 1
        phase = 1; phase_magic = MAGIC;
        pet_in_nmi = 0;
        R32(WDT_COUNT) = 0;
        osr_spin(20000);
        CHECK(0);                                            // not reached
    }
    if (phase == 1) {
        // ---- 31-33: after the bite: watchdog stopped by software first, reset cause wdt, W1C
        R32(WDT_CTRL) = 0; R32(WDT_COUNT) = 0; R32(WDT_INTR_STATE) = 3;
        CHECK(R32(SC_RESET_CAUSE) & RC_WDT);
        R32(SC_RESET_CAUSE) = RC_WDT;
        CHECK((R32(SC_RESET_CAUSE) & RC_WDT) == 0);
        // ---- 34-35: REGWEN lock: watchdog configuration read-only until the next aon reset
        R32(WDT_BITE_THOLD) = 1234;
        R32(WDT_REGWEN) = 0;
        CHECK((R32(WDT_REGWEN) & 1) == 0);
        R32(WDT_BITE_THOLD) = 99; R32(WDT_CTRL) = 1;
        osr_spin(20);
        CHECK(R32(WDT_BITE_THOLD) == 1234 && R32(WDT_CTRL) == 0);
        phase = 0; phase_magic = 0;
        osr_result(1);
    }
    osr_check = 99;
    osr_result(0);
}
