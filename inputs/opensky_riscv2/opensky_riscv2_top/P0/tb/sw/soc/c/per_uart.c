// per_uart (spec F12): the 16550 UART (pulp apb_uart = obi_uart, registers at a 4-byte stride)
// at divisor 2 (16 x 2 = 32 clk per bit; the testbench loops uart_rx back from uart_tx and
// receives the lines): divisor latch, FIFO off (1-byte holding register) / on (16 deep),
// overrun, word lengths, parity / stop bits, line status, the interrupt causes (THRE id 2,
// received data id 4 at the trigger level, character timeout id 0xC, line status id 6),
// also through the PLIC (source 1), and errors injected by the testbench on request:
//   GPIO OUT[13:8] = 0x01: send 0x55 with a 0 stop bit (framing error)
//                    0x04: send 0xA5, 8E1 with the parity bit wrong (parity error)
// IP notes (pulp obi_uart): DLL resets to 1 and the baud generator needs a divisor >= 2;
// the scratch register is not implemented (not tested).
#include "osr2.h"
#define U(o)  R32(UART + (o))

static void set_lcr_div(uint32_t lcr, uint32_t div) {
    U(0x0C) = 0x80 | lcr; U(0x00) = div & 0xff; U(0x04) = div >> 8; U(0x0C) = lcr;
}
// LSR.oe / pe / fe clear on every LSR read: every read accumulates them, err() takes them
static uint32_t lsr_acc;
static uint32_t lsr(void) { uint32_t v = U(0x14); lsr_acc |= v & (LSR_OE | LSR_PE | LSR_FE); return v; }
static uint32_t err(void) { uint32_t e = lsr_acc | (lsr() & (LSR_OE | LSR_PE | LSR_FE)); lsr_acc = 0; return e; }
static void wait_temt(void) { while (!(lsr() & LSR_TEMT)) ; }
static int wait_dr(int n) { while (n-- > 0) if (lsr() & LSR_DR) return 1; return 0; }

static volatile uint32_t irq_iir, irq_n;
void osr_irq(uint32_t cause) {
    if (cause == 11) {
        uint32_t id = PLIC_CLAIM;
        irq_iir = U(0x08) & 0xf;
        irq_n++;
        U(0x04) = 0;                                       // IER off: the level would stay
        PLIC_CLAIM = id;
    }
}

int main(void) {
    // ---- 1-2: reset values: LSR idle (THRE | TEMT), no interrupt pending
    CHECK((U(0x14) & 0xff) == 0x60);
    CHECK((U(0x08) & 0x0f) == 0x01);
    // ---- 3: divisor latch read back, then the line format 8N1 at divisor 2
    set_lcr_div(0x03, 2);
    U(0x0C) = 0x83; CHECK((U(0x00) & 0xff) == 2 && (U(0x04) & 0xff) == 0 && (U(0x0C) & 0xff) == 0x83);
    U(0x0C) = 0x03;
    U(0x08) = 0x07;
    osr_uart_puts("per_uart: divisor 2\n");
    wait_temt(); osr_spin(400);
    while (lsr() & LSR_DR) (void)U(0x00);                 // our own line came back: drain it
    (void)err();
    // ---- 4: FIFO off (one-byte holding register): loopback
    U(0x08) = 0x00;
    U(0x00) = 0x5A;
    CHECK(wait_dr(5000) && (U(0x00) & 0xff) == 0x5A);
    (void)err();
    // ---- 5-6: FIFO off: a character arriving while the first is unread -> overrun; read clears it
    U(0x00) = 0x11; wait_temt(); osr_spin(400);
    U(0x00) = 0x22; wait_temt(); osr_spin(400);
    CHECK(err() & LSR_OE);
    CHECK(!(err() & LSR_OE));
    (void)U(0x00);
    // ---- 7-8: FIFOs on: 8 back-to-back characters arrive in order; THRE / TEMT
    U(0x08) = 0x07;
    for (int i = 0; i < 8; i++) U(0x00) = 0x40 + i;
    CHECK(!(lsr() & LSR_TEMT));
    wait_temt(); osr_spin(400);
    { int ok = 1; for (int i = 0; i < 8; i++) ok &= wait_dr(10) && (U(0x00) & 0xff) == 0x40u + i; CHECK(ok); }
    CHECK(!(lsr() & LSR_DR));
    // ---- 9-10: FIFO on: 17 characters into the 16-deep receive FIFO -> overrun, 16 kept
    for (int i = 0; i < 17; i++) { while (!(lsr() & LSR_THRE)) ; U(0x00) = 0x60 + i; }
    wait_temt(); osr_spin(400);
    if (!(err() & LSR_OE)) {                                // diagnose: fail code 0x80 + characters held
        int n = 0; while ((lsr() & LSR_DR) && n < 60) { (void)U(0x00); n++; }
        osr_check = 0x80 | n; osr_result(0);
    }
    osr_check++;
    { int n = 0; while ((lsr() & LSR_DR) && n < 60) { (void)U(0x00); n++; } CHECK(n == 16); }
    // ---- 11-13: word lengths 5 / 6 / 7: upper bits not sent, received right aligned
    for (uint32_t wls = 0; wls < 3; wls++) {
        U(0x0C) = wls;
        U(0x00) = 0xFF;
        wait_temt(); osr_spin(400);
        CHECK(wait_dr(10) && (U(0x00) & 0xff) == (1u << (5 + wls)) - 1);
    }
    // ---- 14-15: parity even 1 stop / odd 2 stop: no line errors
    U(0x0C) = 0x1B;                                         // 8E1
    U(0x00) = 0x3C; wait_temt(); osr_spin(400);
    CHECK(wait_dr(10) && (U(0x00) & 0xff) == 0x3C && !(err() & (LSR_PE | LSR_FE)));
    U(0x0C) = 0x0F;                                         // 8O2
    U(0x00) = 0xC3; wait_temt(); osr_spin(400);
    CHECK(wait_dr(10) && (U(0x00) & 0xff) == 0xC3 && !(err() & (LSR_PE | LSR_FE)));
    // ---- 16: framing error injected by the testbench (8N1)
    U(0x0C) = 0x03; U(0x08) = 0x07;
    osr_request(0x01, 4000);
    CHECK((err() & LSR_FE) && wait_dr(10) && (U(0x00) & 0xff) == 0x55);
    // ---- 17: parity error injected (8E1)
    U(0x0C) = 0x1B;
    osr_request(0x04, 4000);
    CHECK((err() & LSR_PE) && wait_dr(10) && (U(0x00) & 0xff) == 0xA5);
    U(0x0C) = 0x03;
    // ---- 18-21: interrupts: THR empty (id 2), received data (id 4) at trigger 4, character
    //             timeout (id 0xC) below the trigger, line status (id 6) on overrun
    U(0x08) = 0x47;                                         // FIFOs on + clear, trigger 4
    U(0x04) = 0x02; CHECK((U(0x08) & 0x0f) == 0x02);
    U(0x04) = 0x01;
    for (int i = 0; i < 4; i++) U(0x00) = 0x70 + i;
    wait_temt(); osr_spin(200);
    CHECK((U(0x08) & 0x0f) == 0x04);
    for (int i = 0; i < 4; i++) (void)U(0x00);
    U(0x00) = 0x7A; wait_temt();
    osr_spin(3000);                                         // > 4 character times
    CHECK((U(0x08) & 0x0f) == 0x0C);
    (void)U(0x00);
    U(0x04) = 0x04;
    for (int i = 0; i < 17; i++) { U(0x00) = i; osr_spin(150); }   // no LSR reads: they clear the overrun
    osr_spin(800);
    CHECK((U(0x08) & 0x0f) == 0x06);
    (void)lsr();
    while (lsr() & LSR_DR) (void)U(0x00);
    U(0x04) = 0;
    // ---- 22: through the PLIC (source 1): a received-data interrupt reaches the handler
    osr_plic_enable(SRC_UART, 2);
    osr_irq_on(MIE_MEI);
    U(0x08) = 0x07;
    U(0x04) = 0x01;
    U(0x00) = 0x99; wait_temt(); osr_spin(400);
    CHECK(irq_n == 1 && irq_iir == 0x04);
    osr_irq_off();
    (void)U(0x00);
    osr_uart_puts("per_uart: done\n");
    wait_temt();
    osr_result(1);
}
