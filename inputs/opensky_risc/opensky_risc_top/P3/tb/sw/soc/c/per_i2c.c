// per_i2c (vPlan F14): I2C master against the testbench's EEPROM-like slave at 0x50
// (word address, then data; reads continue from the address) which stretches SCL at
// every ACK (per_i2c test): byte commands with START / STOP / repeated START, write and
// read with ACK / NACK, a not-acknowledged address, bus busy, both SCL rates, and the
// done interrupt (PLIC source 3).
#include "osr.h"
#define I(o)  R32(I2C + (o))
#define C_START 1
#define C_STOP  2
#define C_READ  4
#define C_WRITE 8
#define C_NACK  16
#define ST_BUSY 1
#define ST_TIP  2
#define ST_NACK 4
#define ST_DONE 16

static int cmd(uint32_t c, uint32_t tx) {
    I(0x0C) = tx;
    I(0x08) = c;
    for (int i = 0; i < 200000; i++) if (I(0x14) & ST_DONE) { I(0x14) = ST_DONE; return 1; }
    return 0;
}
static volatile uint32_t irq_n;
void osr_irq(uint32_t cause) {
    if (cause == 11) {
        uint32_t id = R32(PLIC + 0x200004);
        if (id == 3) { irq_n++; I(0x14) = ST_DONE; }
        R32(PLIC + 0x200004) = id;
    }
}

int main(void) {
    // ---- 1: reset, enable, 400 kHz-class divider (SCL = clk / (4 (DIV + 1)))
    CHECK(I(0x00) == 0 && (I(0x14) & (ST_BUSY | ST_TIP)) == 0);
    I(0x04) = 30; I(0x00) = 1;
    // ---- 2-4: write 3 bytes at word address 0x10
    CHECK(cmd(C_START | C_WRITE, 0xA0) && !(I(0x14) & ST_NACK));
    CHECK(I(0x14) & ST_BUSY);                               // START seen, no STOP yet
    CHECK(cmd(C_WRITE, 0x10) && !(I(0x14) & ST_NACK));
    { int ok = 1; ok &= cmd(C_WRITE, 0x11); ok &= cmd(C_WRITE, 0x22); ok &= cmd(C_WRITE | C_STOP, 0x33);
      CHECK(ok && !(I(0x14) & ST_NACK)); }
    for (volatile int i = 0; i < 50; i++) ;
    CHECK(!(I(0x14) & ST_BUSY));                            // STOP seen
    // ---- 5-6: read them back: address, word address, repeated START, 3 reads (last NACK + STOP)
    CHECK(cmd(C_START | C_WRITE, 0xA0) && cmd(C_WRITE, 0x10));
    CHECK(cmd(C_START | C_WRITE, 0xA1) && !(I(0x14) & ST_NACK));
    {
        uint32_t b0, b1, b2;
        cmd(C_READ, 0); b0 = I(0x10);
        cmd(C_READ, 0); b1 = I(0x10);
        cmd(C_READ | C_NACK | C_STOP, 0); b2 = I(0x10);
        CHECK(b0 == 0x11 && b1 == 0x22 && b2 == 0x33);
    }
    // ---- 7: an address nobody answers: NACK
    CHECK(cmd(C_START | C_WRITE, 0xA4) && (I(0x14) & ST_NACK));
    CHECK(cmd(C_STOP, 0));
    // ---- 8: a command while one runs is dropped; a read without START is dropped
    I(0x0C) = 0xA0; I(0x08) = C_START | C_WRITE; I(0x08) = C_STOP;
    for (int i = 0; i < 200000 && !(I(0x14) & ST_DONE); i++) ;
    I(0x14) = ST_DONE;
    CHECK(cmd(C_WRITE | C_STOP, 0x10));                     // finish that transaction
    I(0x08) = C_READ;
    for (volatile int i = 0; i < 2000; i++) ;
    CHECK(!(I(0x14) & ST_DONE));
    // ---- 9: 100 kHz-class divider, one more byte
    I(0x04) = 124;
    CHECK(cmd(C_START | C_WRITE, 0xA0) && cmd(C_WRITE, 0x20) && cmd(C_WRITE | C_STOP, 0x5A));
    I(0x04) = 30;
    // ---- 10: the done interrupt through the PLIC (source 3)
    R32(PLIC + 4 * 3) = 2; R32(PLIC + 0x2000) = 1u << 3; R32(PLIC + 0x200000) = 0;
    asm volatile("csrs mie, %0" :: "r"(1u << 11));
    asm volatile("csrs mstatus, 8");
    I(0x00) = 1 | 2;
    I(0x0C) = 0xA0; I(0x08) = C_START | C_WRITE | C_STOP;
    for (int i = 0; i < 200000 && !irq_n; i++) ;
    CHECK(irq_n == 1);
    // ---- 11: disable releases the bus
    I(0x00) = 0;
    CHECK(!(I(0x14) & (ST_BUSY | ST_TIP)));
    osr_result(1);
}
