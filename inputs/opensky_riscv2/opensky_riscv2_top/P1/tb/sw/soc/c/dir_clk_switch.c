// dir_clk_switch (spec F21, sysctrl S2): the core clock source. The program runs a PWM on
// gpio 14 (timer 0 channel 0, toggle every 50 core clocks: period 100 core clocks) and asks the
// testbench to measure its period (GPIO OUT[13:8] = 0x09: measure, the testbench records the
// period in ns) in three clock settings:
//   A  external clk (reset: CLKCTRL.clk_sel = 0)                       -> 100 x 25 ns
//   B  DLL enabled, DLL_DIV = 4 (f_dll = 4 x f_clk), CORE_DIV = 8, clk_sel = 1 -> f_core = f_clk / 2
//   C  back to the external clock                                       -> 100 x 25 ns
// The UVM test dir_clk_switch checks the three periods (A = C = 2.5 us, B = 5 us, +-5 %), and
// this program checks CLKCTRL.clk_ok after each switch, that mcycle keeps counting core clocks,
// and that the RC oscillator enable (watchdog clock) stays on.
#include "osr2.h"

static int wait_ok(void) { for (int n = 0; n < 100000; n++) if (R32(SC_CLKCTRL) & (1u << 8)) return 1; return 0; }

int main(void) {
    // ---- 1: reset: external clock, DLL off, RC oscillator on, CORE_DIV 4, clock ok
    CHECK((R32(SC_CLKCTRL) & 0x1FF) == (0x100 | 0x48));
    // the PWM on gpio 14: timer 0 channel 0 toggles every 50 counts (counter 0..49)
    TMR_CH_EN = 1;
    TMR(0, TMR_CFG) = 1u << 12;
    TMR(0, TMR_TH) = 49u << 16;
    TMR(0, TMR_CH_TH(0)) = OP_TOG << 16 | 10;
    TMR(0, TMR_CMD) = CMD_UPDATE;
    TMR(0, TMR_CMD) = CMD_START;
    R32(SC_PINMUX) = 1;
    // ---- A: external clock
    osr_request(0x09, 3000);
    // ---- 2-4: DLL x4, divide by 8, switch; the switch completes
    R32(SC_DLL_DIV) = 4;
    R32(SC_CLKCTRL) = 0x08 | 8u << 4 | 0x2;                 // rcosc_en, core_div 8, dll_en
    osr_spin(200);                                          // DLL settles (behavioural model: at once)
    R32(SC_CLKCTRL) = 0x08 | 8u << 4 | 0x2 | 0x1;           // clk_sel = DLL / 8
    CHECK(wait_ok());
    CHECK((R32(SC_CLKCTRL) & 0xFF) == (0x08 | 0x80 | 0x2 | 0x1));
    { uint32_t c0 = osr_mcycle(); osr_spin(10); CHECK(osr_mcycle() != c0); }
    // ---- B: DLL clock
    osr_request(0x09, 3000);
    // ---- 5-6: back to the external clock, DLL off
    R32(SC_CLKCTRL) = 0x08 | 8u << 4 | 0x2;
    CHECK(wait_ok());
    R32(SC_CLKCTRL) = 0x08 | 4u << 4;
    CHECK((R32(SC_CLKCTRL) & 0x1FF) == (0x100 | 0x48));
    // ---- C: external clock again
    osr_request(0x09, 3000);
    // ---- 7: the watchdog clock (RC oscillator) ran throughout: the aon count moves
    R32(WDT_BARK_THOLD) = 0xFFFFFFF0u; R32(WDT_BITE_THOLD) = 0xFFFFFFFFu;
    R32(WDT_COUNT) = 0; R32(WDT_CTRL) = 1;
    osr_spin(100);
    CHECK(R32(WDT_COUNT) > 0);
    R32(WDT_CTRL) = 0;
    R32(SC_PINMUX) = 0; TMR(0, TMR_CMD) = CMD_STOP; TMR_CH_EN = 0;
    osr_result(1);
}
