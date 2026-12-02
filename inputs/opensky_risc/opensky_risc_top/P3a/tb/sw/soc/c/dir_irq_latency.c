// dir_irq_latency (vPlan F9): vectored mtvec — exceptions at the base, interrupts at
// base + 4 x cause (MSI 3, MTI 7, MEI 11) — and the interrupt latency: cycles from the
// pending bit being visible to the core (mip read by a polling loop, interrupts off) to
// the first handler instruction (mcycle read in the vector slot, interrupts on); target
// <= 8 cycles (block spec F9, P3). The values go to the UART.
#include "osr.h"

extern void vtable(void);
volatile uint32_t lat_t;                          // mcycle in the MSI vector slot
static volatile uint32_t n_mti, n_mei;

asm(".section .text\n"
    ".balign 256\n"
    ".globl vtable\n"
    "vtable:\n"
    ".option push\n.option norvc\n"
    "  j trap_entry\n"                            // 0: exceptions (crt0, full save)
    "  j trap_entry\n"                            // 1
    "  j trap_entry\n"                            // 2
    "  csrr t6, mcycle\n"                         // 3: MSI — first handler instruction
    "  j msi_tail\n"                              // 4 (the MSI slot continues here)
    "  j trap_entry\n"                            // 5
    "  j trap_entry\n"                            // 6
    "  j trap_entry\n"                            // 7: MTI
    "  j trap_entry\n"                            // 8
    "  j trap_entry\n"                            // 9
    "  j trap_entry\n"                            // 10
    "  j trap_entry\n"                            // 11: MEI
    "msi_tail:\n"
    "  csrw mscratch, t5\n"
    "  la t5, lat_t\n"
    "  sw t6, 0(t5)\n"
    "  li t5, 0x02000000\n"                       // msip = 0
    "  sw zero, 0(t5)\n"
    "  csrr t5, mscratch\n"
    "  mret\n"
    ".option pop\n");

void osr_irq(uint32_t cause) {
    if (cause == 7) { n_mti++; R32(CLINT + 0x4004) = 0xffffffffu; R32(CLINT + 0x4000) = 0xffffffffu; }
    if (cause == 11) {
        uint32_t id = R32(PLIC + 0x200004);
        n_mei++;
        R32(GPIO + 0x14) = 0;
        R32(PLIC + 0x200004) = id;
    }
}

static void put_dec(uint32_t v) { char b[11]; int i = 10; b[i] = 0; do { b[--i] = '0' + v % 10; v /= 10; } while (v); osr_uart_puts(&b[i]); }

int main(void) {
    uint32_t t0, tv, best = ~0u;
    asm volatile("csrw mtvec, %0" :: "r"((uint32_t)&vtable | 1));
    { uint32_t v; asm volatile("csrr %0, mtvec" : "=r"(v)); CHECK(v == ((uint32_t)&vtable | 1)); }
    R32(CLINT + 0x4004) = 0xffffffffu; R32(CLINT + 0x4000) = 0xffffffffu;   // no timer interrupt yet
    asm volatile("csrs mie, %0" :: "r"((1u << 3) | (1u << 7) | (1u << 11)));
    // ---- 2: an exception in vectored mode goes to the base
    osr_ncause = 0;
    asm volatile("ebreak");                        // crt0 returns past it (2- or 4-byte)
    CHECK(osr_ncause == 1 && osr_cause == 3);
    // ---- 3-4: MSI latency, 8 tries (the best is the latency; the rest include bus noise)
    for (int k = 0; k < 8; k++) {
        // pending visible: interrupts off, poll mip
        asm volatile("csrr %0, mcycle\n\t"
                     "sw %2, 0(%3)\n\t"
                     "1: csrr t0, mip\n\t"
                     "andi t0, t0, 8\n\t"
                     "beqz t0, 1b\n\t"
                     "csrr %1, mcycle"
                     : "=&r"(t0), "=&r"(tv) : "r"(1), "r"(CLINT) : "t0", "memory");
        uint32_t vis = tv - t0;
        R32(CLINT) = 0;
        while (({ uint32_t m; asm volatile("csrr %0, mip" : "=r"(m)); m; }) & 8) ;
        // handler: interrupts on, wait in a loop the handler leaves alone (t6 is the stamp)
        lat_t = 0;
        asm volatile("csrr %0, mcycle\n\t"
                     "csrs mstatus, 8\n\t"
                     "sw %1, 0(%2)\n\t"
                     "1: lw t0, 0(%3)\n\t"
                     "beqz t0, 1b\n\t"
                     "csrc mstatus, 8"
                     : "=&r"(t0) : "r"(1), "r"(CLINT), "r"((uint32_t)&lat_t) : "t0", "t6", "memory");
        uint32_t hd = lat_t - t0;
        uint32_t lat = hd > vis ? hd - vis : 0;
        if (lat < best) best = lat;
        if (k == 0) { osr_uart_puts("irq latency: visible "); put_dec(vis); osr_uart_puts(" handler "); put_dec(hd); osr_uart_puts("\n"); }
    }
    osr_uart_puts("irq latency (cycles): "); put_dec(best); osr_uart_puts("\n");
    CHECK(best > 0);
    if (best > 8) { osr_check = 0x40 | (best & 0x3f); osr_result(0); }   // fail code 0x40 + latency
    osr_check++;
    // ---- 5: MTI in its vector slot
    asm volatile("csrs mstatus, 8");
    R32(CLINT + 0xC000) = 1;
    R32(CLINT + 0x4004) = 0; R32(CLINT + 0x4000) = R32(CLINT + 0xBFF8) + 50;
    for (volatile int i = 0; i < 200 && !n_mti; i++) ;
    CHECK(n_mti == 1 && osr_irq_cause == 7);
    // ---- 6: MEI (GPIO pin 0 level through the PLIC, source 4) in its slot
    R32(PLIC + 4 * 4) = 1; R32(PLIC + 0x2000) = 1u << 4; R32(PLIC + 0x200000) = 0;
    R32(GPIO + 0x08) = 1; R32(GPIO + 0x18) = 0; R32(GPIO + 0x1C) = 1; R32(GPIO + 0x14) = 1;
    R32(GPIO + 0x04) = 1;
    for (volatile int i = 0; i < 50 && !n_mei; i++) ;
    CHECK(n_mei == 1 && osr_irq_cause == 11);
    R32(GPIO + 0x04) = 0; R32(GPIO + 0x08) = 0;
    asm volatile("csrc mstatus, 8");
    osr_result(1);
}
