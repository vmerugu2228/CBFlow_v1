// dir_plic (vPlan F9): PLIC — 16 sources x 7 priorities, threshold, claim / complete,
// sticky pending (gateway), priority 0, tie by lowest id, nested claims, the external
// interrupt pin (source 16, raised by the testbench on request: GPIO OUT[13:8] = 0x02
// raise, 0x03 lower). Sources 4-11 are GPIO pins 0-7 in level mode, driven from OUT
// through the testbench loopback. mip.MEIP is polled with interrupts globally off.
#include "osr.h"
#define P_PRIO(s)  R32(PLIC + 4 * (s))
#define P_PEND     R32(PLIC + 0x1000)
#define P_EN       R32(PLIC + 0x2000)
#define P_THR      R32(PLIC + 0x200000)
#define P_CLAIM    R32(PLIC + 0x200004)
static uint32_t mip(void) { uint32_t v; asm volatile("csrr %0, mip" : "=r"(v)); return v; }
static int meip(void) { for (volatile int i = 0; i < 4; i++) ; return (mip() >> 11) & 1; }
static void pins(uint32_t v) { R32(GPIO + 0x04) = v; for (volatile int i = 0; i < 4; i++) ; }
static void request(uint32_t code) {
    R32(GPIO + 0x04) = code << 8;
    for (volatile int i = 0; i < 200; i++) ;
}

int main(void) {
    asm volatile("csrs mie, %0" :: "r"(1u << 11));         // MEIE; mstatus.MIE stays 0
    R32(GPIO + 0x08) = 0xFF; R32(GPIO + 0x18) = 0; R32(GPIO + 0x1C) = 0xFF; R32(GPIO + 0x14) = 0xFF;
    pins(0);
    // ---- 1-2: reset: nothing pending / enabled, claim 0 has no effect
    CHECK(P_PEND == 0 && P_EN == 0 && P_THR == 0);
    CHECK(P_CLAIM == 0);
    // ---- 3-4: the gateway pends a disabled, priority-0 source; pending is sticky after the level drops
    pins(1u << 2); pins(0);                                  // source 6 pulse
    CHECK(P_PEND == 1u << 6);
    CHECK(!meip());                                         // disabled, priority 0
    // ---- 5: enabled with priority 0: still never claimed or signalled
    P_EN = 1u << 6;
    CHECK(!meip() && P_CLAIM == 0);
    // ---- 6-7: priority 3: signalled, claimed even after the level dropped, pending cleared
    P_PRIO(6) = 3;
    CHECK(meip());
    CHECK(P_CLAIM == 6 && P_PEND == 0 && !meip());
    P_CLAIM = 6;                                             // complete
    // ---- 8-9: highest priority first, tie -> lowest id
    for (int s = 4; s <= 11; s++) P_PRIO(s) = 2;
    P_PRIO(9) = 6; P_PRIO(5) = 4;
    P_EN = 0xFF0;
    pins(0xFF);                                              // sources 4-11
    CHECK(P_CLAIM == 9);
    CHECK(P_CLAIM == 5);
    // ---- 10: nested claims while 9 / 5 are in service; ties: 4 then 6
    CHECK(P_CLAIM == 4 && P_CLAIM == 6);
    // ---- 11-12: threshold: MEIP only for priority > threshold; claim ignores it
    P_THR = 2; CHECK(!meip());                               // 7, 8, 10, 11 are at 2
    P_THR = 1; CHECK(meip());
    P_THR = 7; CHECK(P_CLAIM == 7);
    P_THR = 0;
    // ---- 13: in service: a still-high source does not re-pend until completed
    CHECK((P_PEND & (1u << 9)) == 0);
    P_CLAIM = 9;                                             // complete: re-pends (level still high)
    for (volatile int i = 0; i < 4; i++) ;
    CHECK(P_PEND & (1u << 9));
    // ---- 14: complete of a source not in service / out of range: ignored
    P_CLAIM = 3; P_CLAIM = 17;
    CHECK(P_CLAIM == 9);                                     // 9 again (priority 6)
    // ---- 15: drain everything: complete all, levels low, claims until 0
    pins(0);
    for (int s = 4; s <= 11; s++) P_CLAIM = s;
    for (int k = 0; k < 16 && P_CLAIM != 0; k++) ;
    for (int s = 4; s <= 11; s++) P_CLAIM = s;
    CHECK(P_CLAIM == 0 && !meip());
    // ---- 16-17: the external interrupt pin (source 16), via the testbench
    P_PRIO(16) = 7; P_EN = 1u << 16;
    request(0x02);
    CHECK(meip() && P_CLAIM == 16);
    request(0x03);
    P_CLAIM = 16;
    for (volatile int i = 0; i < 10; i++) ;
    CHECK(!meip() && P_PEND == 0);
    R32(GPIO + 0x04) = 0;
    osr_result(1);
}
