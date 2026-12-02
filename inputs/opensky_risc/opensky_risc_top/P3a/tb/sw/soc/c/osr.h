// osr.h — helpers of the opensky_risc_top P3 UVM testbench C programs (crt0*.S calls
// trap_handler(mcause, mepc, mtval) and continues at the address it returns).
// Result on GPIO OUT[13:8]: 0x2A pass, 0x15 fail with the failing check number on [7:0]
// (also "RESULT ..." on the UART when osr_uart_report is set).
#ifndef OSR_H
#define OSR_H
#include <stdint.h>

#define R32(a)   (*(volatile uint32_t *)(a))
#define R16(a)   (*(volatile uint16_t *)(a))
#define R8(a)    (*(volatile uint8_t *)(a))

#define ITCM     0x10000000u
#define DTCM     0x20000000u
#define BOOTROM  0x00010000u
#define CLINT    0x02000000u
#define PLIC     0x0C000000u
#define UART     0x40000000u
#define SPI      0x40001000u
#define I2C      0x40002000u
#define GPIO     0x40003000u
#define TIMER    0x40004000u
#define WDT      0x40005000u
#define QSPI     0x40006000u
#define XIP      0x80000000u

// trap bookkeeping: an expected exception continues at osr_resume (else at mepc + insn size)
static volatile uint32_t osr_ncause, osr_cause, osr_tval, osr_epc, osr_resume;
static volatile uint32_t osr_nirq, osr_irq_cause;
static int osr_check;
static int osr_uart_report;

static inline void osr_uart_putc(char c) {
    while (!(R32(UART + 0x14) & (1u << 5))) ;
    R32(UART + 0x00) = (uint8_t)c;
}
static inline void osr_uart_puts(const char *s) { while (*s) osr_uart_putc(*s++); }

static void osr_result(int pass) __attribute__((noreturn));
static void osr_result(int pass) {
    if (osr_uart_report) {
        osr_uart_puts(pass ? "RESULT PASS\n" : "RESULT FAIL\n");
        while (!(R32(UART + 0x14) & (1u << 6))) ;
    }
    R32(GPIO + 0x04) = (pass ? 0x2Au : 0x15u) << 8 | (pass ? 0 : (osr_check & 0xff));
    for (;;) ;
}
#define CHECK(c) do { osr_check++; if (!(c)) osr_result(0); } while (0)

static inline uint32_t osr_mcycle(void) { uint32_t v; asm volatile("csrr %0, mcycle" : "=r"(v)); return v; }
static inline uint32_t csr_read_mstatus(void) { uint32_t v; asm volatile("csrr %0, mstatus" : "=r"(v)); return v; }

// the user's interrupt hook (programs that take interrupts define it)
void osr_irq(uint32_t cause) __attribute__((weak));

uint32_t trap_handler(uint32_t cause, uint32_t epc, uint32_t tval) {
    if (cause & 0x80000000u) {
        osr_nirq++;
        osr_irq_cause = cause & 0x1f;
        if (osr_irq) osr_irq(cause & 0x1f);
        return epc;
    }
    osr_ncause++;
    osr_cause = cause;
    osr_tval = tval;
    osr_epc = epc;
    if (osr_resume) { uint32_t r = osr_resume; osr_resume = 0; return r; }
    if (cause == 1 || cause == 12) { osr_check |= 0x80; osr_result(0); }   // fetch fault: nowhere to go
    return epc + (((*(volatile uint16_t *)epc) & 3) == 3 ? 4 : 2);
}

// load / store through an address, expecting (or not) an exception: returns the count
static inline uint32_t osr_lw(uint32_t a) {
    uint32_t v;
    asm volatile(".option push\n.option norvc\nlw %0, 0(%1)\n.option pop" : "=r"(v) : "r"(a) : "memory");
    return v;
}
static inline void osr_sw(uint32_t a, uint32_t v) {
    asm volatile(".option push\n.option norvc\nsw %1, 0(%0)\n.option pop" :: "r"(a), "r"(v) : "memory");
}
#endif
