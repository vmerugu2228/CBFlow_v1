// SR-E1 system test: every block through the real bus. Result on GPIO OUT[13:8]:
// 0x2A = pass, 0x15 = fail (failing check number on OUT[7:0] and over the UART).
#include <stdint.h>
#define R32(a)   (*(volatile uint32_t *)(a))
#define CLINT    0x02000000u
#define PLIC     0x0C000000u
#define UART     0x40000000u
#define SPI      0x40001000u
#define I2C      0x40002000u
#define GPIO     0x40003000u
#define TIMER    0x40004000u
#define WDT      0x40005000u
#define BOOTROM  0x00010000u

static volatile uint32_t last_cause, last_tval, n_mti, n_msi, n_mei, n_exc;
static volatile uint32_t last_claim;
static int check_no;

static void uart_putc(char c) {
    while (!(R32(UART + 0x14) & (1u << 5))) ;
    R32(UART + 0x00) = (uint8_t)c;
}
static void uart_puts(const char *s) { while (*s) uart_putc(*s++); }
static void uart_hex(uint32_t v) {
    for (int i = 28; i >= 0; i -= 4) uart_putc("0123456789abcdef"[(v >> i) & 15]);
}
static void result(int pass) {
    uart_puts(pass ? "\nRESULT PASS\n" : "\nRESULT FAIL ");
    if (!pass) { uart_hex(check_no); uart_putc('\n'); }
    while (!(R32(UART + 0x14) & (1u << 6))) ;            // transmitter idle
    R32(GPIO + 0x04) = (pass ? 0x2Au : 0x15u) << 8 | (pass ? 0 : (check_no & 0xff));
    for (;;) ;
}
#define CHECK(c) do { check_no++; if (!(c)) result(0); } while (0)

static inline uint32_t csr_mip(void) { uint32_t v; asm volatile("csrr %0, mip" : "=r"(v)); return v; }

uint32_t trap_handler(uint32_t cause, uint32_t epc, uint32_t tval) {
    last_cause = cause;
    last_tval = tval;
    if (cause & 0x80000000u) {
        switch (cause & 0x1f) {
        case 7:  n_mti++; R32(CLINT + 0x4004) = 0xffffffffu; R32(CLINT + 0x4000) = 0xffffffffu; break;
        case 3:  n_msi++; R32(CLINT + 0x0000) = 0; break;
        case 11: {
            uint32_t id = R32(PLIC + 0x200004);
            last_claim = id;
            n_mei++;
            if (id == 7)  R32(GPIO + 0x20) = 1u << 3;              // GPIO pin 3 edge: W1C
            if (id == 12) { R32(TIMER + 0x00) = 0; R32(TIMER + 0x14) = 3; }
            R32(PLIC + 0x200004) = id;                              // complete
            break;
        }
        }
        return epc;
    }
    n_exc++;
    if (cause == 8 || cause == 11) {                                 // ecall: back to M after it
        uint32_t ms; asm volatile("csrr %0, mstatus" : "=r"(ms));
        ms |= 3u << 11;                                               // MPP = M
        asm volatile("csrw mstatus, %0" :: "r"(ms));
        extern void after_user(void);
        return (uint32_t)&after_user;
    }
    return epc + 4;                                                   // faulting 32-bit instruction
}

static volatile uint32_t dtcm_buf[4];
static const uint32_t itcm_const[2] = {0x12345678u, 0x9abcdef0u};

void after_user(void);
int main(void) {
    // ---- 1: UART hello (divisor 1 after reset: 3.125 Mbaud), FIFOs on
    R32(UART + 0x0C) = 0x03;                                          // 8N1
    R32(UART + 0x08) = 0x07;
    uart_puts("SR-E1 system test\n");
    CHECK(1);

    // ---- 2-4: memories
    dtcm_buf[0] = 0xdeadbeefu;
    ((volatile uint8_t *)dtcm_buf)[1] = 0x11;
    ((volatile uint16_t *)dtcm_buf)[1] = 0x2233;
    CHECK(dtcm_buf[0] == 0x223311efu);
    CHECK(itcm_const[0] + itcm_const[1] == 0x12345678u + 0x9abcdef0u);
    CHECK(R32(BOOTROM + 0xffc) == 1u);                               // boot_sel strap = 1

    // ---- 5: mul / div
    volatile int32_t a = -7, b = 3;
    CHECK(a * b == -21 && a / b == -2 && a % b == -1);

    // ---- 6: unmapped load -> load access fault (cause 5, tval = address)
    n_exc = 0;
    uint32_t v;
    asm volatile(".option push\n.option norvc\nlw %0, 0(%1)\n.option pop" : "=r"(v) : "r"(0x30000000u));
    CHECK(n_exc == 1 && last_cause == 5 && last_tval == 0x30000000u);

    // ---- 7: store to the boot ROM -> store access fault (cause 7)
    n_exc = 0;
    asm volatile(".option push\n.option norvc\nsw zero, 0(%0)\n.option pop" :: "r"(BOOTROM));
    CHECK(n_exc == 1 && last_cause == 7);

    // ---- 8: CLINT timer interrupt through WFI
    R32(CLINT + 0xC000) = 1;                                          // tick every cycle
    uint32_t t0 = R32(CLINT + 0xBFF8);
    CHECK(R32(CLINT + 0xBFF8) != t0);
    R32(CLINT + 0x4004) = 0;
    R32(CLINT + 0x4000) = R32(CLINT + 0xBFF8) + 300;
    asm volatile("csrs mie, %0" :: "r"(1u << 7));
    asm volatile("csrs mstatus, 8");
    asm volatile("wfi");
    CHECK(n_mti == 1);

    // ---- 9: software interrupt
    asm volatile("csrs mie, %0" :: "r"(1u << 3));
    R32(CLINT + 0x0000) = 1;
    for (volatile int i = 0; i < 10; i++) ;
    CHECK(n_msi == 1);

    // ---- 10: GPIO edge interrupt (pin 3 looped back from OUT[0] by the testbench) via the PLIC
    R32(PLIC + 4 * 7) = 3;
    R32(PLIC + 0x2000) = 1u << 7;
    R32(PLIC + 0x200000) = 0;
    R32(GPIO + 0x18) = 1u << 3;                                       // edge type
    R32(GPIO + 0x1C) = 1u << 3;                                       // rising
    R32(GPIO + 0x20) = 0xff;
    R32(GPIO + 0x14) = 1u << 3;
    asm volatile("csrs mie, %0" :: "r"(1u << 11));
    R32(GPIO + 0x04) = 1;
    for (volatile int i = 0; i < 20; i++) ;
    CHECK(n_mei == 1 && last_claim == 7);
    CHECK(R32(PLIC + 0x200004) == 0);                                 // nothing pending any more

    // ---- 11: timer 0 compare interrupt via the PLIC (source 12)
    R32(PLIC + 4 * 12) = 1;
    R32(PLIC + 0x2000) = (1u << 7) | (1u << 12);
    R32(TIMER + 0x04) = 0;
    R32(TIMER + 0x0C) = 200;
    R32(TIMER + 0x10) = 50;
    R32(TIMER + 0x00) = 1 | 8;
    for (volatile int i = 0; i < 200 && n_mei < 2; i++) ;
    CHECK(n_mei == 2 && last_claim == 12);

    // ---- 12: UART receive (rx looped back from tx by the testbench)
    while (!(R32(UART + 0x14) & (1u << 6))) ;
    R32(UART + 0x08) = 0x07;                                          // clear both FIFOs
    uart_putc('Z');
    for (volatile int i = 0; i < 200 && !(R32(UART + 0x14) & 1); i++) ;
    CHECK((R32(UART + 0x14) & 1) && R32(UART + 0x00) == 'Z');

    // ---- 13: SPI loopback (miso = mosi in the testbench), mode 0, 8 bit, cs 0
    R32(SPI + 0x04) = 1;
    R32(SPI + 0x00) = 1;
    R32(SPI + 0x08) = 0xA5;
    for (volatile int i = 0; i < 200 && (R32(SPI + 0x10) & (1u << 4)); i++) ;
    CHECK(R32(SPI + 0x0C) == 0xA5);

    // ---- 14: I2C address byte with no slave on the bus -> not acknowledged
    R32(I2C + 0x00) = 1;
    R32(I2C + 0x04) = 4;
    R32(I2C + 0x0C) = 0xA4;
    R32(I2C + 0x08) = 1 | 8;                                          // start + write
    for (volatile int i = 0; i < 2000 && !(R32(I2C + 0x14) & (1u << 4)); i++) ;
    { uint32_t st = R32(I2C + 0x14); uart_puts("i2c status "); uart_hex(st); uart_putc('\n'); }
    CHECK((R32(I2C + 0x14) & (1u << 4)) && (R32(I2C + 0x14) & (1u << 2)));
    R32(I2C + 0x14) = 1u << 4;
    R32(I2C + 0x08) = 2;                                              // stop
    for (volatile int i = 0; i < 2000 && !(R32(I2C + 0x14) & (1u << 4)); i++) ;
    CHECK(!(R32(I2C + 0x14) & 1));                                    // bus free

    // ---- 15: watchdog: enable, kick, disable; no reset
    R32(WDT + 0x10) = 0x5AFEC0DEu; R32(WDT + 0x04) = 20000;
    R32(WDT + 0x10) = 0x5AFEC0DEu; R32(WDT + 0x00) = 1;
    for (int k = 0; k < 3; k++) { for (volatile int i = 0; i < 50; i++) ; R32(WDT + 0x10) = 0xFEEDD060u; }
    R32(WDT + 0x10) = 0x5AFEC0DEu; R32(WDT + 0x00) = 0;
    CHECK((R32(WDT + 0x14) & 1) == 0 && R32(WDT + 0x0C) > 15000);

    // ---- 16: U-mode with a PMP region, ecall back to M
    asm volatile("csrw pmpaddr0, %0" :: "r"(0xffffffffu >> 2 | 0x3fffffff));
    asm volatile("csrw pmpcfg0, %0" :: "r"(0x1f));                    // NAPOT, RWX: everything
    extern void user_entry(void);
    uint32_t ms; asm volatile("csrr %0, mstatus" : "=r"(ms));
    ms &= ~(3u << 11);                                                // MPP = U
    asm volatile("csrw mstatus, %0" :: "r"(ms));
    asm volatile("csrw mepc, %0\nmret" :: "r"(&user_entry));
    for (;;) ;
}

void after_user(void) {
    uint32_t prev = last_cause;
    check_no = 16;
    CHECK(prev == 8);                                                 // ecall from U
    result(1);
}
