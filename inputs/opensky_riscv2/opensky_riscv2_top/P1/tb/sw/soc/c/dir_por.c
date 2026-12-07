// dir_por (spec F20, sysctrl S3): power-on reset (simple_por porb_l, ORed with the reset pin,
// synchronised) and the sticky reset cause in sysctrl RESET_CAUSE (por / ext / wdt / ndm, W1C).
// Run by the UVM test dir_por as the FIRST program after power-up (the testbench starts every
// program with a reset-pin pulse), so run 1 sees por = ext = 1. It clears them, leaves marks in
// sysctrl registers, and asks the testbench (GPIO OUT[13:8] = 0x08) for one more reset-pin
// pulse; run 2 sees ext only, and the system reset has put the sysctrl registers back to their
// reset values. A .noinit word in the DTCM (not cleared by the startup) keeps the run number.
#include "osr2.h"
#define MAGIC 0x9D0C0DEu
static volatile uint32_t run_magic __attribute__((section(".noinit")));

int main(void) {
    uint32_t rc = R32(SC_RESET_CAUSE) & 0xF;
    if (run_magic != MAGIC) {
        // ---- 1-2: run 1: power-on and pin reset seen, no watchdog / debug reset
        CHECK((rc & (RC_POR | RC_EXT)) == (RC_POR | RC_EXT));
        CHECK((rc & (RC_WDT | RC_NDM)) == 0);
        // ---- 3-4: W1C, bit by bit
        R32(SC_RESET_CAUSE) = RC_POR;
        CHECK((R32(SC_RESET_CAUSE) & 0xF) == RC_EXT);
        R32(SC_RESET_CAUSE) = RC_EXT;
        CHECK((R32(SC_RESET_CAUSE) & 0xF) == 0);
        // ---- 5: writing 0 does not set, the register is not writable to 1
        R32(SC_RESET_CAUSE) = 0;
        CHECK((R32(SC_RESET_CAUSE) & 0xF) == 0);
        // ---- 6: sysctrl marks the next reset must remove (reset values: rdl)
        CHECK(R32(SC_PINMUX) == 0 && R32(SC_GPIO_PU) == 0 && R32(SC_GPIO_PD) == 0 &&
              (R32(SC_CLKCTRL) & 0xFF) == 0x48 && R32(SC_DLL_DIV) == 16 && R32(SC_DLL_TRIM) == 0);
        R32(SC_GPIO_PU) = 0x1234; R32(SC_GPIO_PD) = 0x0400; R32(SC_DLL_DIV) = 5;
        CHECK(R32(SC_GPIO_PU) == 0x1234 && R32(SC_DLL_DIV) == 5);
        run_magic = MAGIC;
        osr_request(0x08, 20000);                            // reset pin pulse: we start again
        osr_check = 0x40;
        osr_result(0);                                       // not reached
    }
    run_magic = 0;
    osr_check = 20;
    // ---- 21: run 2: only the pin reset
    CHECK(rc == RC_EXT);
    // ---- 22: the system reset restored the sysctrl registers (the cause bits are por-only)
    CHECK(R32(SC_GPIO_PU) == 0 && R32(SC_GPIO_PD) == 0 && R32(SC_DLL_DIV) == 16);
    // ---- 23: the core restarted from the boot ROM: the ITCM program runs from its first word
    { uint32_t pc; asm volatile("auipc %0, 0" : "=r"(pc)); CHECK(pc >= ITCM && pc < ITCM + 0x2000); }
    R32(SC_RESET_CAUSE) = 0xF;
    osr_result(1);
}
