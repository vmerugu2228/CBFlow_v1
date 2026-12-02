// SR-E1 XIP boot test: runs from QSPI flash (boot_sel = 0). Copies a function to the
// ITCM, switches the controller from single 0x03 reads to quad I/O 0xEB from there,
// returns to flash and keeps running. Result on GPIO OUT[13:8]: 0x2A pass, 0x15 fail.
#include <stdint.h>
#define R32(a)   (*(volatile uint32_t *)(a))
#define UART     0x40000000u
#define GPIO     0x40003000u
#define QSPI     0x40006000u
#define CLINT    0x02000000u

static int check_no;
static void uart_putc(char c) { while (!(R32(UART + 0x14) & (1u << 5))) ; R32(UART) = (uint8_t)c; }
static void uart_puts(const char *s) { while (*s) uart_putc(*s++); }
static void uart_dec(uint32_t v) { char b[11]; int i = 10; b[i] = 0; do { b[--i] = '0' + v % 10; v /= 10; } while (v); uart_puts(&b[i]); }
static void result(int pass) {
    uart_puts(pass ? "RESULT PASS\n" : "RESULT FAIL\n");
    while (!(R32(UART + 0x14) & (1u << 6))) ;
    R32(GPIO + 0x04) = (pass ? 0x2Au : 0x15u) << 8 | (pass ? 0 : (check_no & 0xff));
    for (;;) ;
}
#define CHECK(c) do { check_no++; if (!(c)) result(0); } while (0)
uint32_t trap_handler(uint32_t cause, uint32_t epc, uint32_t tval) { (void)epc; (void)tval; check_no = 0x80 | (cause & 0x1f); result(0); return 0; }

static const uint32_t table[8] = {1, 1, 2, 3, 5, 8, 13, 21};

__attribute__((section(".itcm"), noinline)) uint32_t itcm_sum(const uint32_t *t, int n) {
    uint32_t s = 0;
    for (int i = 0; i < n; i++) s += t[i] * (uint32_t)(i + 1);
    return s;
}
// runs from the ITCM while the flash interface changes mode
__attribute__((section(".itcm"), noinline)) void qspi_quad(void) {
    R32(QSPI + 0x00) = 1u | (2u << 1) | (6u << 4) | (0xEBu << 8) | (1u << 16);
}

static uint32_t mcycle(void) { uint32_t v; asm volatile("csrr %0, mcycle" : "=r"(v)); return v; }
static uint32_t loop_sum(void) { uint32_t s = 0; for (int i = 0; i < 64; i++) s += table[i & 7]; return s; }

int main(void) {
    R32(UART + 0x0C) = 0x03;
    R32(UART + 0x08) = 0x07;
    uart_puts("XIP boot\n");
    CHECK(1);
    // .itcm was copied by crt0 (see crt0_xip.S); run it
    CHECK(itcm_sum(table, 8) == 1*1 + 1*2 + 2*3 + 3*4 + 5*5 + 8*6 + 13*7 + 21*8);
    CHECK(R32(QSPI + 0x00) == (1u | (0x03u << 8)));                     // reset: XIP, single, 0x03, 0 dummy
    uint32_t c0 = mcycle(); uint32_t s1 = loop_sum(); uint32_t single = mcycle() - c0;
    qspi_quad();
    CHECK(R32(QSPI + 0x00) == (1u | (2u << 1) | (6u << 4) | (0xEBu << 8) | (1u << 16)));
    c0 = mcycle(); uint32_t s2 = loop_sum(); uint32_t quad = mcycle() - c0;  // same code, quad fetches
    CHECK(s1 == s2 && s1 == 8 * 54);
    CHECK(table[5] == 8 && table[7] == 21);                             // data reads through XIP in quad mode
    uart_puts("loop cycles single "); uart_dec(single); uart_puts(" quad "); uart_dec(quad); uart_putc('\n');
    CHECK(quad < single);
    result(1);
    return 0;
}
