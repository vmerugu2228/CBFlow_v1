// sys_basic (spec F8 / sys_boot): SR-E2 system test from the ITCM (loaded through the Wishbone
// loader, boot_sel = 1): every block once through the real bus. Result on GPIO OUT[13:8]
// (0x2A pass / 0x15 fail, failing check on [7:0]) and "RESULT ..." on the UART (divisor 2).
#include "osr2.h"

static volatile uint32_t last_cause, last_tval, n_mti, n_msi, n_mei, n_exc, last_claim;
void after_user(void);

void osr_irq(uint32_t cause) {
    if (cause == 7) { n_mti++; R32(CLINT_MTIMECMPH) = 0xffffffffu; R32(CLINT_MTIMECMP) = 0xffffffffu; }
    if (cause == 3) { n_msi++; R32(CLINT_MSIP) = 0; }
    if (cause == 11) {
        uint32_t id = PLIC_CLAIM;
        last_claim = id;
        n_mei++;
        if (id == SRC_GPIO0 + 3) R32(GPIO_INTR_STATE) = 1u << 3;
        if (id == SRC_TIMER0) { TMR(0, TMR_CMD) = CMD_STOP; TMR_EVENT_CFG = 0; }
        PLIC_CLAIM = id;
    }
}

static volatile uint32_t dtcm_buf[4];
static const uint32_t itcm_const[2] = {0x12345678u, 0x9abcdef0u};

int main(void) {
    osr_uart_report = 1;
    // ---- 1: UART hello, 8N1 divisor 2, FIFOs on
    osr_uart_init(2);
    osr_uart_puts("SR-E2 system test\n");
    CHECK(1);
    // ---- 2-4: memories, boot strap
    dtcm_buf[0] = 0xdeadbeefu;
    ((volatile uint8_t *)dtcm_buf)[1] = 0x11;
    ((volatile uint16_t *)dtcm_buf)[1] = 0x2233;
    CHECK(dtcm_buf[0] == 0x223311efu);
    CHECK(itcm_const[0] + itcm_const[1] == 0x12345678u + 0x9abcdef0u);
    CHECK(R32(BOOTROM + 0xffc) == 1u);                       // boot_sel strap = 1
    // ---- 5: mul / div
    { volatile int32_t a = -7, b = 3; CHECK(a * b == -21 && a / b == -2 && a % b == -1); }
    // ---- 6-7: unmapped load -> load access fault; store to the boot ROM -> store access fault
    osr_ncause = 0; (void)osr_lw(0x30000000u);
    CHECK(osr_ncause == 1 && osr_cause == 5 && osr_tval == 0x30000000u);
    osr_ncause = 0; osr_sw(BOOTROM, 0);
    CHECK(osr_ncause == 1 && osr_cause == 7);
    // ---- 8-9: CLINT mtime runs; timer interrupt through WFI
    { uint32_t t0 = R32(CLINT_MTIME); int n = 0; while (R32(CLINT_MTIME) == t0 && n++ < 20000) ; CHECK(R32(CLINT_MTIME) != t0); }
    R32(CLINT_MTIMECMPH) = 0;
    R32(CLINT_MTIMECMP) = R32(CLINT_MTIME) + 5;
    asm volatile("csrs mie, %0" :: "r"(MIE_MTI));          // MIE = 0: wfi wakes on the pending timer
    asm volatile("wfi");
    asm volatile("csrs mstatus, 8");                         // then it is taken
    osr_spin(10);
    CHECK(n_mti == 1);
    // ---- 10: software interrupt
    asm volatile("csrs mie, %0" :: "r"(MIE_MSI));
    R32(CLINT_MSIP) = 1;
    osr_spin(10);
    CHECK(n_msi == 1);
    // ---- 11-12: GPIO pin 3 rising edge (looped back from OUT[0] by the testbench) via the PLIC (source 7)
    osr_plic_enable(SRC_GPIO0 + 3, 3);
    R32(GPIO_EN_RISING) = 1u << 3;
    R32(GPIO_INTR_STATE) = 0xff;
    R32(GPIO_INTR_ENABLE) = 1u << 3;
    asm volatile("csrs mie, %0" :: "r"(MIE_MEI));
    R32(GPIO_MOUT_LO) = 1u << 16 | 1;
    osr_spin(30);
    CHECK(n_mei == 1 && last_claim == SRC_GPIO0 + 3);
    CHECK(PLIC_CLAIM == 0);
    // ---- 13: timer 0 channel 0 event via the PLIC (source 12)
    osr_plic_enable(SRC_TIMER0, 1);
    TMR_CH_EN = 1;
    TMR(0, TMR_CFG) = 1u << 12; TMR(0, TMR_TH) = 200u << 16; TMR(0, TMR_CH_TH(0)) = OP_TOG << 16 | 50;
    TMR_EVENT_CFG = 0 | 1u << 16;
    TMR(0, TMR_CMD) = CMD_UPDATE; TMR(0, TMR_CMD) = CMD_START;
    for (volatile int i = 0; i < 2000 && n_mei < 2; i++) ;
    CHECK(n_mei == 2 && last_claim == SRC_TIMER0);
    osr_irq_off();
    // ---- 14: UART receive (rx looped back from tx by the testbench)
    while (!(R32(UART_LSR) & LSR_TEMT)) ;
    osr_spin(200);
    R32(UART_IIR) = 0x07;
    // obi_uart: the FCR RX reset empties the FIFO but not the holding register (an RBR read does)
    while (R32(UART_LSR) & LSR_DR) (void)R32(UART_RBR);
    osr_uart_putc('Z');
    { int n = 0; while (!(R32(UART_LSR) & LSR_DR) && n++ < 5000) ; }
    CHECK((R32(UART_LSR) & LSR_DR) && R32(UART_RBR) == 'Z');
    osr_uart_putc('\n');                                     // the probe on a line of its own
    while (!(R32(UART_LSR) & LSR_TEMT)) ;
    while (R32(UART_LSR) & LSR_DR) (void)R32(UART_RBR);      // drop its loop-back
    // ---- 15: SPI loopback (miso = mosi in the testbench), mode 0, cs 0, 4 bytes
    R32(SPI_CONTROL) = (1u << 31) | (1u << 29);
    R32(SPI_CONFIGOPTS) = 1u << 24 | 1u << 20 | 1u << 16 | 1;
    R32(SPI_TXDATA) = 0xA5C35A3Cu;
    R32(SPI_CSID) = 0;
    R32(SPI_COMMAND) = 3u << 12 | 3;
    { int n = 0; while (((R32(SPI_STATUS) >> 8) & 0xff) == 0 && n++ < 20000) ; }
    CHECK(R32(SPI_RXDATA) == 0xA5C35A3Cu);
    // ---- 16: I2C: the target at 0x50 acknowledges its address, 0x23 does not (NAKOK: no halt)
    R32(I2C_TIMING0) = 52u << 16 | 24; R32(I2C_TIMING1) = 4u << 16 | 4; R32(I2C_TIMING2) = 24u << 16 | 24;
    R32(I2C_TIMING3) = 1u << 16 | 4; R32(I2C_TIMING4) = 52u << 16 | 24;
    R32(I2C_CTRL) = 1;
    R32(I2C_FDATA) = FD_START | FD_STOP | FD_NAKOK | 0x23u << 1;
    R32(I2C_FDATA) = FD_START | FD_STOP | 0x50u << 1;
    { int n = 0; while (!((R32(I2C_STATUS) & 0xC) == 0xC) && n++ < 50000) ; }
    CHECK((R32(I2C_INTR_STATE) & (1u << 4)) == 0 && (R32(I2C_STATUS) & 0xC) == 0xC);
    // ---- 17: watchdog: enable, pet, disable; no bark
    R32(WDT_BARK_THOLD) = 4000; R32(WDT_BITE_THOLD) = 8000;
    R32(WDT_COUNT) = 0; R32(WDT_CTRL) = 1;
    for (int k = 0; k < 3; k++) { osr_spin(50); R32(WDT_COUNT) = 0; }
    R32(WDT_CTRL) = 0;
    CHECK((R32(WDT_INTR_STATE) & 2) == 0);
    // ---- 18: U-mode with a PMP region, ecall back to M
    asm volatile("csrw pmpaddr0, %0" :: "r"(0x3fffffffu));
    asm volatile("csrw pmpcfg0, %0" :: "r"(0x1f));          // NAPOT, RWX: everything
    osr_resume = (uint32_t)&after_user;
    extern void user_entry(void);
    { uint32_t ms; asm volatile("csrr %0, mstatus" : "=r"(ms)); ms &= ~(3u << 11);
      asm volatile("csrw mstatus, %0" :: "r"(ms)); }
    asm volatile("csrw mepc, %0\nmret" :: "r"(&user_entry));
    for (;;) ;
}

void after_user(void) {
    // the trap handler resumed here after the U-mode ecall (still U: MPP = U; PMP lets it reach
    // the GPIO / UART for the result)
    osr_check = 18;
    CHECK(osr_cause == 8);
    osr_result(1);
}
