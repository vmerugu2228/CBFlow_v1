// per_timer (vPlan F16): the two 32-bit timers (T[0] @ 0x00, T[1] @ 0x20): prescaler,
// reload / wrap, compare, one-shot, COUNT write while running, sticky W1C flags, the
// interrupt (PLIC sources 12 / 13) and the PWM output (read on GPIO 14 / 15 via PINMUX).
#include "osr.h"
#define T(n, o) R32(TIMER + 0x20 * (n) + (o))
#define CTRL 0x00
#define PRE  0x04
#define CNT  0x08
#define RLD  0x0C
#define CMP  0x10
#define IP   0x14

static volatile uint32_t irq_n, irq_id;
void osr_irq(uint32_t cause) {
    if (cause == 11) {
        uint32_t id = R32(PLIC + 0x200004);
        irq_id = id; irq_n++;
        T(id - 12, IP) = 3;
        R32(PLIC + 0x200004) = id;
    }
}

int main(void) {
    for (int n = 0; n < 2; n++) {
        // ---- reset values, unused offsets
        CHECK(T(n, CTRL) == 0 && T(n, CNT) == 0 && T(n, RLD) == 0 && T(n, IP) == 0);
        CHECK(T(n, 0x18) == 0);
        // ---- COUNT holds while disabled; prescaler 3: one tick per 4 cycles
        T(n, CNT) = 5; for (volatile int i = 0; i < 5; i++) ;
        CHECK(T(n, CNT) == 5);
        T(n, CNT) = 0; T(n, RLD) = 0xFFFFFFFFu; T(n, PRE) = 3;
        uint32_t t0 = osr_mcycle();
        T(n, CTRL) = 1;
        for (volatile int i = 0; i < 50; i++) ;
        T(n, CTRL) = 0;
        uint32_t dt = osr_mcycle() - t0, c = T(n, CNT);
        CHECK(c > 0 && c <= dt / 4 + 1);
        // ---- wrap at RELOAD and compare: both flags, sticky until W1C
        T(n, PRE) = 0; T(n, CNT) = 0; T(n, RLD) = 9; T(n, CMP) = 3;
        T(n, CTRL) = 1;
        for (volatile int i = 0; i < 10; i++) ;
        T(n, CTRL) = 0;
        CHECK(T(n, IP) == 3 && T(n, CNT) <= 9);
        T(n, IP) = 1; CHECK(T(n, IP) == 2);
        T(n, IP) = 2; CHECK(T(n, IP) == 0);
        // ---- one-shot: enable clears itself at the wrap, COUNT stays 0
        T(n, CNT) = 0; T(n, RLD) = 20; T(n, CTRL) = 1 | 2;
        for (volatile int i = 0; i < 20; i++) ;
        CHECK((T(n, CTRL) & 1) == 0 && T(n, CNT) == 0 && (T(n, IP) & 2));
        T(n, IP) = 3;
        // ---- COUNT written above RELOAD runs on without a wrap flag
        T(n, RLD) = 10; T(n, CNT) = 100; T(n, CTRL) = 1;
        for (volatile int i = 0; i < 5; i++) ;
        T(n, CTRL) = 0;
        CHECK(T(n, CNT) > 100 && (T(n, IP) & 2) == 0);
        // ---- interrupt through the PLIC (source 12 + n)
        T(n, IP) = 3; T(n, CNT) = 0; T(n, RLD) = 1000; T(n, CMP) = 50;
        R32(PLIC + 4 * (12 + n)) = 4; R32(PLIC + 0x2000) = 1u << (12 + n); R32(PLIC + 0x200000) = 0;
        irq_n = 0;
        asm volatile("csrs mie, %0" :: "r"(1u << 11));
        asm volatile("csrs mstatus, 8");
        T(n, CTRL) = 1 | 8;
        for (volatile int i = 0; i < 100 && !irq_n; i++) ;
        T(n, CTRL) = 0;
        asm volatile("csrc mstatus, 8");
        CHECK(irq_n == 1 && irq_id == 12u + n);
        // ---- PWM: duty from CMP / RELOAD (0 %, 100 %, between), read on GPIO 14 + n
        R32(GPIO + 0x24) = 1u << n;
        T(n, CNT) = 0; T(n, RLD) = 7; T(n, CMP) = 0; T(n, CTRL) = 1 | 4;
        uint32_t hi = 0, lo = 0;
        for (int i = 0; i < 16; i++) { uint32_t v = R32(GPIO); hi |= v; lo |= ~v; }
        CHECK(!(hi & (1u << (14 + n))));                       // CMP 0: always low
        T(n, CMP) = 8; hi = lo = 0;
        for (volatile int i = 0; i < 4; i++) ;
        for (int i = 0; i < 16; i++) { uint32_t v = R32(GPIO); hi |= v; lo |= ~v; }
        CHECK(!(lo & (1u << (14 + n))));                       // CMP > RELOAD: always high
        T(n, RLD) = 12; T(n, CMP) = 5; hi = lo = 0;              // period 13: no aliasing with the loop
        for (int i = 0; i < 64; i++) {                         // jittered samples: no aliasing
            for (volatile int j = 0; j < (i % 5); j++) ;
            uint32_t v = R32(GPIO); hi |= v; lo |= ~v;
        }
        CHECK((hi & lo) & (1u << (14 + n)));                   // toggles
        T(n, CTRL) = 0; R32(GPIO + 0x24) = 0;
    }
    osr_result(1);
}
