// per_wdt (vPlan F17): the watchdog — lock / unlock key, kick key, COUNT, the half-way
// interrupt (PLIC source 14), and the subsystem reset on expiry and on a window violation
// with the reset-cause bit (STATUS[0], cleared only by power-on or W1C). The program
// runs three times (the watchdog resets the core); a word behind the program in the
// ITCM (not reloaded, not cleared by the startup) keeps the phase.
#include "osr.h"
#define W(o)  R32(WDT + (o))
#define UNLOCK() (W(0x10) = 0x5AFEC0DEu)
#define KICK()   (W(0x10) = 0xFEEDD060u)
#define PHASE    R32(ITCM + 0x1FF0)

static volatile uint32_t irq_n;
void osr_irq(uint32_t cause) {
    if (cause == 11) {
        uint32_t id = R32(PLIC + 0x200004);
        if (id == 14) { irq_n++; KICK(); }
        R32(PLIC + 0x200004) = id;
    }
}
static void spin(int n) { for (volatile int i = 0; i < n; i++) ; }

int main(void) {
    uint32_t st = W(0x14) & 1;
    osr_check = st ? (int)PHASE * 20 : 0;                  // fail codes per phase
    if (!st) {
        // ---- phase 0: registers, keys, interrupt; then let it expire
        CHECK(W(0x00) == 0 && W(0x04) == 0 && W(0x10) == 0);
        W(0x04) = 1000; CHECK(W(0x04) == 0);               // locked: ignored
        UNLOCK(); W(0x04) = 1000; W(0x04) = 5;              // one write, then locked again
        CHECK(W(0x04) == 1000);
        spin(2); CHECK(W(0x0C) == 1000);                   // COUNT follows LOAD while disabled
        UNLOCK(); W(0x00) = 1;
        spin(20); { uint32_t c = W(0x0C); CHECK(c < 1000 && c > 100); }
        KICK(); { uint32_t c = W(0x0C); CHECK(c > 980); }
        spin(20); W(0x10) = 0x12345678u; R8(WDT + 0x10) = 0x60;   // wrong key / partial write
        CHECK(W(0x0C) < 990);
        KICK();
        // interrupt at COUNT < LOAD / 2; the handler kicks
        R32(PLIC + 4 * 14) = 1; R32(PLIC + 0x2000) = 1u << 14; R32(PLIC + 0x200000) = 0;
        asm volatile("csrs mie, %0" :: "r"(1u << 11));
        asm volatile("csrs mstatus, 8");
        UNLOCK(); W(0x00) = 1 | 4;
        spin(300);
        asm volatile("csrc mstatus, 8");
        CHECK(irq_n >= 1 && (W(0x14) & 1) == 0);           // kicked in time: no reset
        UNLOCK(); W(0x00) = 0;
        // expiry: nobody kicks
        PHASE = 1;
        UNLOCK(); W(0x04) = 200;
        UNLOCK(); W(0x00) = 1;
        spin(2000);
        CHECK(0);                                           // not reached: the reset restarts us
    }
    if (PHASE == 1) {
        // ---- phase 1: after the expiry reset: cause bit, W1C; then a window violation
        CHECK(W(0x00) == 0);                                // CTRL reset by the subsystem reset
        W(0x14) = 1; CHECK((W(0x14) & 1) == 0);
        PHASE = 2;
        UNLOCK(); W(0x04) = 2000;
        UNLOCK(); W(0x08) = 500;
        UNLOCK(); W(0x00) = 1 | 2;
        spin(5);
        KICK();                                             // COUNT > WINDOW: violation
        spin(2000);
        CHECK(0);
    }
    if (PHASE == 2) {
        // ---- phase 2: after the violation reset; a legal kick inside the window
        W(0x14) = 1;
        UNLOCK(); W(0x04) = 2000;
        UNLOCK(); W(0x08) = 1500;
        UNLOCK(); W(0x00) = 1 | 2;
        while (W(0x0C) > 1400) ;
        KICK();
        CHECK((W(0x14) & 1) == 0 && W(0x0C) > 1900);           // reloaded, no violation
        UNLOCK(); W(0x00) = 0;
        PHASE = 0;
        osr_result(1);
    }
    osr_check = 99;
    osr_result(0);
}
