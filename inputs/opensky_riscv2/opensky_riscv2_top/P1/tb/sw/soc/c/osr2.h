// osr2.h — helpers of the opensky_riscv2_top P0 UVM testbench C programs (ported from the
// opensky_risc P3 osr.h). crt0*.S calls trap_handler(mcause, mepc, mtval) from every slot of
// the vectored trap table (Ibex: mtvec MODE = 01, base 256-byte aligned) and continues at the
// address it returns.
// Result on the GPIO pins (OpenTitan gpio DIRECT_OUT, bits [13:8]): 0x2A pass, 0x15 fail with
// the failing check number on [7:0] (also "RESULT ..." on the UART when osr_uart_report is set).
// Requests to the testbench: GPIO OUT[13:8] = 0x01..0x0F (osr_request: masked write of [13:8]
// only, the other pins keep their value).
//
// Register maps: the IPs' own documentation (memory map: spec uarch.md section 3):
//   UART   16550 (pulp apb_uart / obi_uart), registers at a 4-byte stride
//   SPI    OpenTitan spi_host (spi_host.hjson / spi_host_reg_pkg.sv)
//   I2C    OpenTitan i2c (i2c.hjson / i2c_reg_pkg.sv)
//   GPIO   OpenTitan gpio (gpio.hjson / gpio_reg_pkg.sv), pins 15:0 used
//   TIMER  PULP apb_adv_timer (adv_timer_apb_if.sv), 4 timers at 0x40 stride
//   WDT    OpenTitan aon_timer (aon_timer.hjson / aon_timer_reg_pkg.sv)
//   SYSCTRL spec/periph/sysctrl/sysctrl_regs.rdl
//   CLINT  pulp clint (msip 0x0, mtimecmp 0x4000, mtime 0xBFF8)
//   PLIC   spec/periph/sr_plic/sr_plic_regs.rdl (sources: uarch.md section 6)
#ifndef OSR2_H
#define OSR2_H
#include <stdint.h>

#define R32(a)   (*(volatile uint32_t *)(a))
#define R16(a)   (*(volatile uint16_t *)(a))
#define R8(a)    (*(volatile uint8_t *)(a))

// ---- memory map (uarch.md section 3)
#define DMEM     0x00000000u            // debug module (dm_top slave)
#define BOOTROM  0x00010000u
#define CLINT    0x02000000u
#define PLIC     0x0C000000u
#define ITCM     0x10000000u
#define DTCM     0x20000000u
#define UART     0x40000000u
#define SPI      0x40001000u
#define I2C      0x40002000u
#define GPIO     0x40003000u
#define TIMER    0x40004000u
#define WDT      0x40005000u
#define RSVD6    0x40006000u            // reserved slot (no QSPI registers): reads 0
#define SYSCTRL  0x40007000u
#define XIP      0x80000000u

// ---- CLINT (pulp clint)
#define CLINT_MSIP       (CLINT + 0x0000)
#define CLINT_MTIMECMP   (CLINT + 0x4000)
#define CLINT_MTIMECMPH  (CLINT + 0x4004)
#define CLINT_MTIME      (CLINT + 0xBFF8)
#define CLINT_MTIMEH     (CLINT + 0xBFFC)

// ---- PLIC (sr_plic): sources 1 UART, 2 SPI, 3 I2C, 4-11 GPIO[0..7], 12 / 13 timer 0 / 1,
//      14 watchdog bark, 15 reserved, 16 ext_irq pin
#define PLIC_PRIO(s)     R32(PLIC + 4 * (s))
#define PLIC_PEND        R32(PLIC + 0x1000)
#define PLIC_EN          R32(PLIC + 0x2000)
#define PLIC_THR         R32(PLIC + 0x200000)
#define PLIC_CLAIM       R32(PLIC + 0x200004)
#define SRC_UART   1
#define SRC_SPI    2
#define SRC_I2C    3
#define SRC_GPIO0  4
#define SRC_TIMER0 12
#define SRC_TIMER1 13
#define SRC_WDT    14
#define SRC_EXT    16

// ---- UART 16550 (4-byte stride)
#define UART_RBR   (UART + 0x00)        // THR on write; DLL with LCR.DLAB
#define UART_IER   (UART + 0x04)        // DLM with LCR.DLAB
#define UART_IIR   (UART + 0x08)        // FCR on write
#define UART_LCR   (UART + 0x0C)
#define UART_MCR   (UART + 0x10)
#define UART_LSR   (UART + 0x14)
#define UART_MSR   (UART + 0x18)
#define UART_SCR   (UART + 0x1C)
#define LSR_DR     0x01
#define LSR_OE     0x02
#define LSR_PE     0x04
#define LSR_FE     0x08
#define LSR_BI     0x10
#define LSR_THRE   0x20
#define LSR_TEMT   0x40

// ---- OpenTitan GPIO
#define GPIO_INTR_STATE   (GPIO + 0x00)
#define GPIO_INTR_ENABLE  (GPIO + 0x04)
#define GPIO_INTR_TEST    (GPIO + 0x08)
#define GPIO_DATA_IN      (GPIO + 0x10)
#define GPIO_DIRECT_OUT   (GPIO + 0x14)
#define GPIO_MOUT_LO      (GPIO + 0x18)  // MASKED_OUT_LOWER: [31:16] mask, [15:0] data (pins 15:0)
#define GPIO_MOUT_HI      (GPIO + 0x1C)
#define GPIO_DIRECT_OE    (GPIO + 0x20)
#define GPIO_MOE_LO       (GPIO + 0x24)
#define GPIO_MOE_HI       (GPIO + 0x28)
#define GPIO_EN_RISING    (GPIO + 0x2C)
#define GPIO_EN_FALLING   (GPIO + 0x30)
#define GPIO_EN_LVLHIGH   (GPIO + 0x34)
#define GPIO_EN_LVLLOW    (GPIO + 0x38)
#define GPIO_FILTER       (GPIO + 0x3C)

// ---- OpenTitan SPI host
#define SPI_INTR_STATE    (SPI + 0x00)   // [0] error [1] spi_event
#define SPI_INTR_ENABLE   (SPI + 0x04)
#define SPI_INTR_TEST     (SPI + 0x08)
#define SPI_CONTROL       (SPI + 0x10)   // [31] SPIEN [30] SW_RST [29] OUTPUT_EN [15:8] TX_WM [7:0] RX_WM
#define SPI_STATUS        (SPI + 0x14)   // [31] READY [30] ACTIVE [29] TXFULL [28] TXEMPTY [25] RXFULL [24] RXEMPTY [22] BYTEORDER [19:16] CMDQD [15:8] RXQD [7:0] TXQD
#define SPI_CONFIGOPTS    (SPI + 0x18)   // [31] CPOL [30] CPHA [29] FULLCYC [27:24] CSNLEAD [23:20] CSNTRAIL [19:16] CSNIDLE [15:0] CLKDIV
#define SPI_CSID          (SPI + 0x1C)
#define SPI_COMMAND       (SPI + 0x20)   // [13:12] DIRECTION [11:10] SPEED [9] CSAAT [8:0] LEN
#define SPI_RXDATA        (SPI + 0x24)
#define SPI_TXDATA        (SPI + 0x28)
#define SPI_ERROR_ENABLE  (SPI + 0x2C)
#define SPI_ERROR_STATUS  (SPI + 0x30)   // [5] ACCESSINVAL [4] CSIDINVAL [3] CMDINVAL [2] UNDERFLOW [1] OVERFLOW [0] CMDBUSY
#define SPI_EVENT_ENABLE  (SPI + 0x34)   // [5] IDLE [4] READY [3] TXWM [2] RXWM [1] TXEMPTY [0] RXFULL

// ---- OpenTitan I2C (host mode)
#define I2C_INTR_STATE    (I2C + 0x00)   // [4] controller_halt [9] cmd_complete ...
#define I2C_INTR_ENABLE   (I2C + 0x04)
#define I2C_CTRL          (I2C + 0x10)   // [0] ENABLEHOST
#define I2C_STATUS        (I2C + 0x14)   // [0] FMTFULL [1] RXFULL [2] FMTEMPTY [3] HOSTIDLE [5] RXEMPTY
#define I2C_RDATA         (I2C + 0x18)
#define I2C_FDATA         (I2C + 0x1C)   // [7:0] FBYTE [8] START [9] STOP [10] READB [11] RCONT [12] NAKOK
#define I2C_FIFO_CTRL     (I2C + 0x20)   // [0] RXRST [1] FMTRST
#define I2C_HOST_FIFO_STATUS (I2C + 0x2C) // [11:0] FMTLVL [27:16] RXLVL
#define I2C_TIMING0       (I2C + 0x3C)   // [12:0] THIGH [28:16] TLOW
#define I2C_TIMING1       (I2C + 0x40)   // [9:0] T_R [24:16] T_F
#define I2C_TIMING2       (I2C + 0x44)   // [12:0] TSU_STA [28:16] THD_STA
#define I2C_TIMING3       (I2C + 0x48)   // [8:0] TSU_DAT [28:16] THD_DAT
#define I2C_TIMING4       (I2C + 0x4C)   // [12:0] TSU_STO [28:16] T_BUF
#define I2C_CONTROLLER_EVENTS (I2C + 0x78) // [0] NACK (rw1c)
#define FD_START  (1u << 8)
#define FD_STOP   (1u << 9)
#define FD_READB  (1u << 10)
#define FD_RCONT  (1u << 11)
#define FD_NAKOK  (1u << 12)

// ---- PULP apb_adv_timer: timer n at 0x40 * n
#define TMR(n, o)         R32(TIMER + 0x40 * (n) + (o))
#define TMR_CMD     0x00                 // [0] start [1] stop [2] update [3] reset [4] arm
#define TMR_CFG     0x04                 // [7:0] in_sel [10:8] in_mode [11] in_clk [12] saw [23:16] presc
#define TMR_TH      0x08                 // [15:0] start (TH_LO) [31:16] end (TH_HI)
#define TMR_CH_TH(c) (0x0C + 4 * (c))    // [15:0] threshold [18:16] mode
#define TMR_COUNTER 0x2C
#define TMR_EVENT_CFG  R32(TIMER + 0x100) // [3:0]..[15:12] event_sel_0..3 [19:16] event_en
#define TMR_CH_EN      R32(TIMER + 0x104) // [3:0] clock enable per timer
#define CMD_START  0x01
#define CMD_STOP   0x02
#define CMD_UPDATE 0x04
#define CMD_RESET  0x08
#define OP_SET    0
#define OP_TOGRST 1
#define OP_SETRST 2
#define OP_TOG    3
#define OP_RST    4

// ---- OpenTitan aon_timer (watchdog + wake-up timer; AON part on the 16 MHz RC oscillator)
#define WDT_WKUP_CTRL     (WDT + 0x04)   // [0] enable [12:1] prescaler
#define WDT_WKUP_THOLD_HI (WDT + 0x08)
#define WDT_WKUP_THOLD_LO (WDT + 0x0C)
#define WDT_WKUP_COUNT_HI (WDT + 0x10)
#define WDT_WKUP_COUNT_LO (WDT + 0x14)
#define WDT_REGWEN        (WDT + 0x18)   // [0] rw0c
#define WDT_CTRL          (WDT + 0x1C)   // [0] enable [1] pause_in_sleep
#define WDT_BARK_THOLD    (WDT + 0x20)
#define WDT_BITE_THOLD    (WDT + 0x24)
#define WDT_COUNT         (WDT + 0x28)
#define WDT_INTR_STATE    (WDT + 0x2C)   // [0] wkup_timer_expired [1] wdog_timer_bark (rw1c)
#define WDT_INTR_TEST     (WDT + 0x30)
#define WDT_WKUP_CAUSE    (WDT + 0x34)

// ---- sysctrl (spec/periph/sysctrl/sysctrl_regs.rdl)
#define SC_PINMUX       (SYSCTRL + 0x00) // [0] pwm0 -> gpio14 [1] pwm1 -> gpio15
#define SC_GPIO_PU      (SYSCTRL + 0x04)
#define SC_GPIO_PD      (SYSCTRL + 0x08)
#define SC_CLKCTRL      (SYSCTRL + 0x0C) // [0] clk_sel [1] dll_en [2] dll_dco [3] rcosc_en [7:4] core_div [8] clk_ok
#define SC_DLL_DIV      (SYSCTRL + 0x10)
#define SC_DLL_TRIM     (SYSCTRL + 0x14)
#define SC_RESET_CAUSE  (SYSCTRL + 0x18) // [0] por [1] ext [2] wdt [3] ndm (W1C)
#define RC_POR 1u
#define RC_EXT 2u
#define RC_WDT 4u
#define RC_NDM 8u

// trap bookkeeping: an expected exception continues at osr_resume (else at mepc + insn size)
static volatile uint32_t osr_ncause, osr_cause, osr_tval, osr_epc, osr_resume;
static volatile uint32_t osr_nirq, osr_irq_cause;
static int osr_check;
static int osr_uart_report;

static inline void osr_uart_putc(char c) {
    while (!(R32(UART_LSR) & LSR_THRE)) ;
    R32(UART_RBR) = (uint8_t)c;
}
static inline void osr_uart_puts(const char *s) { while (*s) osr_uart_putc(*s++); }
// 8N1 at `div` (16 x div clk per bit; the obi_uart baud generator needs div >= 2)
static inline void osr_uart_init(uint32_t div) {
    R32(UART_LCR) = 0x83; R32(UART_RBR) = div & 0xff; R32(UART_IER) = div >> 8; R32(UART_LCR) = 0x03;
    R32(UART_IIR) = 0x07;                                   // FIFOs on, both cleared
}
static void osr_put_dec(uint32_t v) {
    char b[11]; int i = 10; b[i] = 0;
    do { b[--i] = '0' + v % 10; v /= 10; } while (v);
    osr_uart_puts(&b[i]);
}

static void osr_result(int pass) __attribute__((noreturn, unused));
static void osr_result(int pass) {
    if (osr_uart_report) {
        osr_uart_puts(pass ? "RESULT PASS\n" : "RESULT FAIL\n");
        while (!(R32(UART_LSR) & LSR_TEMT)) ;
    }
    R32(GPIO_DIRECT_OUT) = (pass ? 0x2Au : 0x15u) << 8 | (pass ? 0 : (osr_check & 0xff));
    for (;;) ;
}
#define CHECK(c) do { osr_check++; if (!(c)) osr_result(0); } while (0)

static void osr_spin(int n) { for (volatile int i = 0; i < n; i++) ; }
// ask the testbench (GPIO OUT[13:8] = code, only those pins), give it time, withdraw
static void osr_request(uint32_t code, int wait) {
    R32(GPIO_MOUT_LO) = (0x3F00u << 16) | (code & 0x3F) << 8;
    osr_spin(wait);
    R32(GPIO_MOUT_LO) = (0x3F00u << 16);
}

static inline uint32_t osr_mcycle(void) { uint32_t v; asm volatile("csrr %0, mcycle" : "=r"(v)); return v; }
static inline uint32_t osr_mip(void) { uint32_t v; asm volatile("csrr %0, mip" : "=r"(v)); return v; }
static inline void osr_irq_on(uint32_t mie) {
    asm volatile("csrs mie, %0" :: "r"(mie));
    asm volatile("csrs mstatus, 8");
}
static inline void osr_irq_off(void) { asm volatile("csrc mstatus, 8"); }
#define MIE_MSI (1u << 3)
#define MIE_MTI (1u << 7)
#define MIE_MEI (1u << 11)

// the user's interrupt hook (programs that take interrupts define it); NMI = cause 31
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

// load / store through an address with a 32-bit instruction (the trap handler steps over it)
static inline uint32_t osr_lw(uint32_t a) {
    uint32_t v;
    asm volatile(".option push\n.option norvc\nlw %0, 0(%1)\n.option pop" : "=r"(v) : "r"(a) : "memory");
    return v;
}
static inline void osr_sw(uint32_t a, uint32_t v) {
    asm volatile(".option push\n.option norvc\nsw %1, 0(%0)\n.option pop" :: "r"(a), "r"(v) : "memory");
}
// PLIC: priority / enable one source, threshold 0
static inline void osr_plic_enable(uint32_t src, uint32_t prio) {
    PLIC_PRIO(src) = prio; PLIC_EN |= 1u << src; PLIC_THR = 0;
}
#endif
