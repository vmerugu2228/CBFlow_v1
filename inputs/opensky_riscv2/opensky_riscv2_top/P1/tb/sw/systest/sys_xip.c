// sys_xip (spec F8 / F11, sys_boot) — @xip: SR-E2 XIP boot test, runs from the QSPI flash
// (boot_sel = 0: boot ROM -> 0x8000_0000). Copies a function to the ITCM (crt0_xip), runs code
// and read-only data from the flash and from the ITCM, compares the results and prints the loop
// cycles of both (the flash ones include the line refills). Result on GPIO OUT[13:8] + UART.
#include "osr2.h"

static const uint32_t table[8] = {1, 1, 2, 3, 5, 8, 13, 21};

__attribute__((section(".itcm"), noinline)) uint32_t itcm_sum(const uint32_t *t, int n) {
    uint32_t s = 0;
    for (int i = 0; i < n; i++) s += t[i] * (uint32_t)(i + 1);
    return s;
}
__attribute__((noinline)) uint32_t flash_sum(const uint32_t *t, int n) {
    uint32_t s = 0;
    for (int i = 0; i < n; i++) s += t[i] * (uint32_t)(i + 1);
    return s;
}
static uint32_t loop_sum(void) { uint32_t s = 0; for (int i = 0; i < 64; i++) s += table[i & 7]; return s; }

int main(void) {
    osr_uart_report = 1;
    osr_uart_init(2);
    osr_uart_puts("XIP boot\n");
    CHECK(1);
    // ---- 2: where we run: the flash window; the boot strap word says XIP
    { uint32_t pc; asm volatile("auipc %0, 0" : "=r"(pc)); CHECK(pc >= XIP && pc < XIP + 0x100000); }
    CHECK(R32(BOOTROM + 0xffc) == 0u);
    // ---- 4-5: the ITCM copy and the flash original compute the same
    uint32_t ref = 1*1 + 1*2 + 2*3 + 3*4 + 5*5 + 8*6 + 13*7 + 21*8;
    uint32_t c0 = osr_mcycle(); uint32_t a = flash_sum(table, 8); uint32_t cf = osr_mcycle() - c0;
    c0 = osr_mcycle(); uint32_t b = itcm_sum(table, 8); uint32_t ci = osr_mcycle() - c0;
    CHECK(a == ref);
    CHECK(b == ref);
    // ---- 6: a loop from the flash, data from the flash
    CHECK(loop_sum() == 8 * 54 && table[5] == 8 && table[7] == 21);
    osr_uart_puts("cycles flash "); osr_put_dec(cf); osr_uart_puts(" itcm "); osr_put_dec(ci); osr_uart_putc('\n');
    // ---- 7: an exception taken while running from the flash comes back to the flash
    osr_ncause = 0; (void)osr_lw(0xA0000000u);
    CHECK(osr_ncause == 1 && osr_cause == 5 && osr_epc >= XIP);
    osr_result(1);
    return 0;
}
