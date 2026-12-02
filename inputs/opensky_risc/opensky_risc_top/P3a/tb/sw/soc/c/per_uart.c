// per_uart (vPlan F12): the 16550-style UART at divisor 2 (32 clk per bit; uart_rx looped
// back from uart_tx by the testbench): divisor latch, FIFO off / on, trigger levels,
// overrun, word lengths, parity / stop bits, line status, the four interrupt causes
// (also through the PLIC, source 1), and errors injected by the testbench on request:
//   GPIO OUT[13:8] = 0x01: send 0x55 with a 0 stop bit (framing error)
//                    0x04: send 0xA5, 8E1 with the parity bit wrong (parity error)
#include "osr.h"
#define U(o)  R32(UART + (o))
#define LSR_DR   0x01
#define LSR_OE   0x02
#define LSR_PE   0x04
#define LSR_FE   0x08
#define LSR_THRE 0x20
#define LSR_TEMT 0x40

static void set_lcr_div(uint32_t lcr, uint32_t div) {
    U(0x0C) = 0x80 | lcr; U(0x00) = div & 0xff; U(0x04) = div >> 8; U(0x0C) = lcr;
}
// LSR.oe / pe / fe clear on every LSR read: every read accumulates them, err() takes them
static uint32_t lsr_acc;
static uint32_t lsr(void) { uint32_t v = U(0x14); lsr_acc |= v & (LSR_OE | LSR_PE | LSR_FE); return v; }
static uint32_t err(void) { uint32_t e = lsr_acc | (lsr() & (LSR_OE | LSR_PE | LSR_FE)); lsr_acc = 0; return e; }
static void wait_temt(void) { while (!(lsr() & LSR_TEMT)) ; }
static int wait_dr(int n) { while (n-- > 0) if (lsr() & LSR_DR) return 1; return 0; }
static void spin(int n) { for (volatile int i = 0; i < n; i++) ; }
static void request(uint32_t code) {                      // ask the testbench, wait for it
    R32(GPIO + 0x04) = code << 8;
    spin(4000);
    R32(GPIO + 0x04) = 0;
}

static volatile uint32_t irq_iir, irq_n;
void osr_irq(uint32_t cause) {
    if (cause == 11) {
        uint32_t id = R32(PLIC + 0x200004);
        irq_iir = U(0x08) & 0xf;
        irq_n++;
        U(0x04) = 0;                                       // IER off: the level would stay
        R32(PLIC + 0x200004) = id;
    }
}

int main(void) {
    // ---- 1-2: reset values: LSR idle, no interrupt, divisor 1
    CHECK((U(0x14) & 0xff) == 0x60);
    CHECK((U(0x08) & 0x0f) == 0x01);
    // ---- 3: divisor latch read back, then the line format 8N1 at divisor 2
    set_lcr_div(0x03, 2);
    U(0x0C) = 0x83; CHECK((U(0x00) & 0xff) == 2 && (U(0x04) & 0xff) == 0 && (U(0x0C) & 0xff) == 0x83);
    U(0x0C) = 0x03;
    osr_uart_puts("per_uart: divisor 2\n");
    wait_temt(); spin(400);
    while (lsr() & LSR_DR) (void)U(0x00);                 // our own line came back: drain it
    (void)lsr();
    // ---- 4: FIFO off (one-byte holding register): loopback
    wait_temt();
    U(0x00) = 0x5A;
    CHECK(wait_dr(5000) && (U(0x00) & 0xff) == 0x5A);
    (void)err();
    // ---- 5: FIFO off: characters arriving while the first is unread -> overrun
    U(0x00) = 0x11; wait_temt(); spin(400);
    U(0x00) = 0x22; wait_temt(); spin(400);
    CHECK(err() & LSR_OE);                                  // 0x22 arrived while 0x11 was unread
    CHECK(!(err() & LSR_OE));                               // read clears it
    (void)U(0x00);
    // ---- 6-7: FIFOs on: 8 back-to-back characters arrive in order; THRE / TEMT
    U(0x08) = 0x07;
    for (int i = 0; i < 8; i++) U(0x00) = 0x40 + i;
    CHECK(!(lsr() & LSR_THRE) || !(lsr() & LSR_TEMT));
    wait_temt(); spin(400);
    { int ok = 1; for (int i = 0; i < 8; i++) ok &= wait_dr(10) && (U(0x00) & 0xff) == 0x40u + i; CHECK(ok); }
    CHECK(!(lsr() & LSR_DR));
    // ---- 8: FIFO on: 9 characters -> the 9th overruns, the 8 stay
    for (int i = 0; i < 9; i++) { while (!(lsr() & LSR_THRE)) ; U(0x00) = 0x60 + i; }
    wait_temt(); spin(400);
    if (!(err() & LSR_OE)) {                                // diagnose: fail code 0x80 + characters held
        int n = 0; while ((lsr() & LSR_DR) && n < 60) { (void)U(0x00); n++; }
        osr_check = 0x80 | n; osr_result(0);
    }
    osr_check++;
    for (int i = 0; i < 8; i++) (void)U(0x00);
    CHECK(!(lsr() & LSR_DR));
    // ---- 9-11: word lengths 5 / 6 / 7: upper bits not sent, received right aligned
    for (uint32_t wls = 0; wls < 3; wls++) {
        U(0x0C) = wls;
        U(0x00) = 0xFF;
        wait_temt(); spin(400);
        CHECK(wait_dr(10) && (U(0x00) & 0xff) == (1u << (5 + wls)) - 1);
    }
    // ---- 12-13: parity even / odd, 2 stop bits: no line errors
    U(0x0C) = 0x1B;                                         // 8E1
    U(0x00) = 0x3C; wait_temt(); spin(400);
    CHECK(wait_dr(10) && (U(0x00) & 0xff) == 0x3C && !(err() & (LSR_PE | LSR_FE)));
    U(0x0C) = 0x0F;                                         // 8O2
    U(0x00) = 0xC3; wait_temt(); spin(400);
    CHECK(wait_dr(10) && (U(0x00) & 0xff) == 0xC3 && !(err() & (LSR_PE | LSR_FE)));
    // ---- 14: framing error injected by the testbench (8N1)
    U(0x0C) = 0x03; U(0x08) = 0x07;
    request(0x01);
    CHECK((err() & LSR_FE) && wait_dr(10) && (U(0x00) & 0xff) == 0x55);
    // ---- 15: parity error injected (8E1)
    U(0x0C) = 0x1B;
    request(0x04);
    CHECK((err() & LSR_PE) && wait_dr(10) && (U(0x00) & 0xff) == 0xA5);
    U(0x0C) = 0x03;
    // ---- 16-19: interrupts: THR empty (id 1), received data (id 2) at trigger 4, character
    //             timeout (id 6) below the trigger, line status (id 3) on overrun
    U(0x08) = 0x87;                                         // FIFOs on + clear, trigger 4
    U(0x04) = 0x02; CHECK((U(0x08) & 0x0f) == 0x02);
    U(0x04) = 0x01;
    for (int i = 0; i < 4; i++) U(0x00) = 0x70 + i;
    wait_temt(); spin(200);
    CHECK((U(0x08) & 0x0f) == 0x04);
    for (int i = 0; i < 4; i++) (void)U(0x00);
    U(0x00) = 0x7A; wait_temt();
    spin(3000);                                             // > 4 character times
    CHECK((U(0x08) & 0x0f) == 0x0C);
    (void)U(0x00);
    U(0x04) = 0x04;
    for (int i = 0; i < 9; i++) { U(0x00) = i; spin(150); }     // no LSR reads: they clear the overrun
    spin(800);
    CHECK((U(0x08) & 0x0f) == 0x06);
    (void)lsr();
    for (int i = 0; i < 8; i++) (void)U(0x00);
    U(0x04) = 0;
    // ---- 20: through the PLIC (source 1): a received-data interrupt reaches the handler
    R32(PLIC + 4 * 1) = 2; R32(PLIC + 0x2000) = 1u << 1; R32(PLIC + 0x200000) = 0;
    asm volatile("csrs mie, %0" :: "r"(1u << 11));
    asm volatile("csrs mstatus, 8");
    U(0x08) = 0x07;
    U(0x04) = 0x01;
    U(0x00) = 0x99; wait_temt(); spin(400);
    CHECK(irq_n == 1 && irq_iir == 0x04);
    (void)U(0x00);
    // ---- 21: divisor 0 stops the baud generator: nothing leaves
    set_lcr_div(0x03, 0);
    U(0x00) = 0x12; spin(500);
    CHECK(!(lsr() & LSR_TEMT));
    set_lcr_div(0x03, 2); wait_temt(); spin(400);
    (void)U(0x00);
    osr_uart_puts("per_uart: done\n");
    wait_temt();
    osr_result(1);
}
