// dir_plic (spec F9): the PLIC (sr_plic: 16 sources x 7 priorities, sr_plic_regs.rdl) —
// threshold, claim / complete, sticky pending (level gateway), priority 0, tie by lowest id,
// nested claims, the external interrupt pin (source 16, raised by the testbench on request:
// GPIO OUT[13:8] = 0x02 raise, 0x03 lower). Sources 4-11 are the OpenTitan gpio interrupts of
// pins 0-7 in level-high mode, driven from the outputs through the testbench loopback (the gpio
// interrupt state is sticky: lowering a source = pin low + INTR_STATE W1C). mip.MEIP is polled
// with interrupts globally off.
#include "osr2.h"
static int meip(void) { osr_spin(6); return (osr_mip() >> 11) & 1; }
// pins 0-7 = v; sources of the pins that are low go away
static void lv(uint32_t v) {
    R32(GPIO_MOUT_LO) = 0x00FFu << 16 | (v & 0xFF);
    osr_spin(8);
    R32(GPIO_INTR_STATE) = ~v & 0xFF;
    osr_spin(8);
}

int main(void) {
    asm volatile("csrs mie, %0" :: "r"(MIE_MEI));          // MEIE; mstatus.MIE stays 0
    R32(GPIO_MOE_LO) = 0x00FFu << 16 | 0xFF;
    R32(GPIO_EN_LVLHIGH) = 0xFF;
    R32(GPIO_INTR_ENABLE) = 0xFF;
    lv(0);
    // ---- 1-2: reset: nothing pending / enabled, claim 0 has no effect
    CHECK(PLIC_PEND == 0 && PLIC_EN == 0 && PLIC_THR == 0 && PLIC_PRIO(1) == 0);
    CHECK(PLIC_CLAIM == 0);
    // ---- 3-4: the gateway pends a disabled, priority-0 source; pending is sticky after the level drops
    lv(1u << 2); lv(0);                                      // source 6 pulse
    CHECK(PLIC_PEND == 1u << 6);
    CHECK(!meip());
    // ---- 5: enabled with priority 0: still never claimed or signalled
    PLIC_EN = 1u << 6;
    CHECK(!meip() && PLIC_CLAIM == 0);
    // ---- 6-7: priority 3: signalled, claimed even after the level dropped, pending cleared
    PLIC_PRIO(6) = 3;
    CHECK(meip());
    CHECK(PLIC_CLAIM == 6 && PLIC_PEND == 0 && !meip());
    PLIC_CLAIM = 6;                                          // complete
    // ---- 8: priority registers hold 3 bits
    PLIC_PRIO(16) = 0xFF; CHECK(PLIC_PRIO(16) == 7); PLIC_PRIO(16) = 0;
    // ---- 9-10: highest priority first, tie -> lowest id
    for (int s = 4; s <= 11; s++) PLIC_PRIO(s) = 2;
    PLIC_PRIO(9) = 6; PLIC_PRIO(5) = 4;
    PLIC_EN = 0xFF0;
    lv(0xFF);                                                // sources 4-11
    CHECK(PLIC_CLAIM == 9);
    CHECK(PLIC_CLAIM == 5);
    // ---- 11: nested claims while 9 / 5 are in service; ties: 4 then 6
    CHECK(PLIC_CLAIM == 4 && PLIC_CLAIM == 6);
    // ---- 12-13: threshold: MEIP only for priority > threshold; claim ignores it
    PLIC_THR = 2; CHECK(!meip());                            // 7, 8, 10, 11 are at 2
    PLIC_THR = 1; CHECK(meip());
    PLIC_THR = 7; CHECK(PLIC_CLAIM == 7);
    PLIC_THR = 0;
    // ---- 14: in service: a still-high source does not re-pend until completed
    CHECK((PLIC_PEND & (1u << 9)) == 0);
    PLIC_CLAIM = 9;                                          // complete: re-pends (level still high)
    osr_spin(4);
    CHECK(PLIC_PEND & (1u << 9));
    // ---- 15: complete of a source not in service / out of range: ignored
    PLIC_CLAIM = 3; PLIC_CLAIM = 17;
    CHECK(PLIC_CLAIM == 9);                                  // 9 again (priority 6)
    // ---- 16: drain everything: levels low, complete all, claims until 0
    lv(0);
    for (int s = 4; s <= 11; s++) PLIC_CLAIM = s;
    for (int k = 0; k < 16 && PLIC_CLAIM != 0; k++) ;
    for (int s = 4; s <= 11; s++) PLIC_CLAIM = s;
    CHECK(PLIC_CLAIM == 0 && !meip());
    // ---- 17-18: the external interrupt pin (source 16), via the testbench
    PLIC_PRIO(16) = 7; PLIC_EN = 1u << 16;
    osr_request(0x02, 200);
    CHECK(meip() && PLIC_CLAIM == 16);
    osr_request(0x03, 200);
    PLIC_CLAIM = 16;
    osr_spin(10);
    CHECK(!meip() && PLIC_PEND == 0);
    // ---- 19: a disabled source pends but does not signal; enabling it signals
    PLIC_EN = 0; PLIC_PRIO(4) = 1;
    lv(1);
    CHECK((PLIC_PEND & (1u << 4)) && !meip());
    PLIC_EN = 1u << 4;
    CHECK(meip());
    lv(0);
    CHECK(PLIC_CLAIM == 4); PLIC_CLAIM = 4;
    PLIC_EN = 0;
    R32(GPIO_INTR_ENABLE) = 0; R32(GPIO_MOE_LO) = 0x00FFu << 16;
    osr_result(1);
}
