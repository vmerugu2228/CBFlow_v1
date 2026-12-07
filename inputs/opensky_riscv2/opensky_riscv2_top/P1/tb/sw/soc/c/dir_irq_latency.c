// dir_irq_latency (spec F5 / F9): Ibex's vectored mtvec — MODE reads 1 whatever is written,
// BASE[31:8] — exceptions at the base, interrupts at base + 4 x cause (MSI 3, MTI 7, MEI 11) —
// and the interrupt latency: cycles from the pending bit being visible to the core (mip read by
// a polling loop, interrupts off) to the first handler instruction (mcycle read in the vector
// slot, interrupts on). The spec gives no bound yet ("latency per Ibex", to be set after
// measurement): the value goes to the UART (divisor 2) and only a sanity bound of 32 cycles is
// checked (fail code 0x40 + latency).
#include "osr2.h"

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
    ".rept 20\n"
    "  j trap_entry\n"                            // 12..31 (31: NMI)
    ".endr\n"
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
    if (cause == 7) { n_mti++; R32(CLINT_MTIMECMPH) = 0xffffffffu; R32(CLINT_MTIMECMP) = 0xffffffffu; }
    if (cause == 11) {
        uint32_t id = PLIC_CLAIM;
        n_mei++;
        R32(GPIO_INTR_ENABLE) = 0; R32(GPIO_INTR_STATE) = 0xff;
        PLIC_CLAIM = id;
    }
}

int main(void) {
    uint32_t t0, tv, best = ~0u;
    osr_uart_init(2);
    // ---- 1-2: MODE is fixed to vectored, BASE keeps bits [31:8]
    asm volatile("csrw mtvec, %0" :: "r"((uint32_t)&vtable | 0x84));          // MODE 0, junk in [7:2]
    { uint32_t v; asm volatile("csrr %0, mtvec" : "=r"(v)); CHECK(v == ((uint32_t)&vtable | 1)); }
    asm volatile("csrw mtvec, %0" :: "r"((uint32_t)&vtable | 1));
    { uint32_t v; asm volatile("csrr %0, mtvec" : "=r"(v)); CHECK(v == ((uint32_t)&vtable | 1)); }
    R32(CLINT_MTIMECMPH) = 0xffffffffu; R32(CLINT_MTIMECMP) = 0xffffffffu;   // no timer interrupt yet
    asm volatile("csrs mie, %0" :: "r"(MIE_MSI | MIE_MTI | MIE_MEI));
    // ---- 3: an exception in vectored mode goes to the base
    osr_ncause = 0;
    asm volatile("ebreak");
    CHECK(osr_ncause == 1 && osr_cause == 3);
    // ---- 4-5: MSI latency, 8 tries (the best is the latency; the rest include bus noise)
    for (int k = 0; k < 8; k++) {
        asm volatile("csrr %0, mcycle\n\t"
                     "sw %2, 0(%3)\n\t"
                     "1: csrr t0, mip\n\t"
                     "andi t0, t0, 8\n\t"
                     "beqz t0, 1b\n\t"
                     "csrr %1, mcycle"
                     : "=&r"(t0), "=&r"(tv) : "r"(1), "r"(CLINT) : "t0", "memory");
        uint32_t vis = tv - t0;
        R32(CLINT_MSIP) = 0;
        while (osr_mip() & 8) ;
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
        if (k == 0) { osr_uart_puts("irq latency: visible "); osr_put_dec(vis); osr_uart_puts(" handler "); osr_put_dec(hd); osr_uart_puts("\n"); }
    }
    osr_uart_puts("irq latency (cycles): "); osr_put_dec(best); osr_uart_puts("\n");
    CHECK(best > 0);
    if (best > 32) { osr_check = 0x40 | (best & 0x3f); osr_result(0); }
    osr_check++;
    // ---- 7: MTI in its vector slot (mtimecmp a few rtc ticks ahead)
    asm volatile("csrs mstatus, 8");
    R32(CLINT_MTIMECMPH) = 0; R32(CLINT_MTIMECMP) = R32(CLINT_MTIME) + 3;
    for (volatile int i = 0; i < 100000 && !n_mti; i++) ;
    CHECK(n_mti == 1 && osr_irq_cause == 7);
    // ---- 8: MEI (GPIO pin 0 level through the PLIC, source 4) in its slot
    osr_plic_enable(SRC_GPIO0, 1);
    R32(GPIO_MOE_LO) = 1u << 16 | 1; R32(GPIO_EN_LVLHIGH) = 1; R32(GPIO_INTR_ENABLE) = 1;
    R32(GPIO_MOUT_LO) = 1u << 16 | 1;
    for (volatile int i = 0; i < 200 && !n_mei; i++) ;
    CHECK(n_mei == 1 && osr_irq_cause == 11);
    R32(GPIO_MOUT_LO) = 1u << 16; R32(GPIO_MOE_LO) = 1u << 16;
    asm volatile("csrc mstatus, 8");
    while (!(R32(UART_LSR) & LSR_TEMT)) ;
    osr_result(1);
}
