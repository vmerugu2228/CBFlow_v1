// per_i2c (spec F14): OpenTitan i2c in host mode (i2c.hjson). The testbench puts an open-drain
// bus with pull-ups and a 24C02-style target at 0x50 (word address, then data; reads continue
// from it) that stretches SCL 40 clk at every ACK. Checks: 400 kHz and 100 kHz timing (TIMING0-4
// at clk = 40 MHz), START / STOP, address + data writes, a repeated-START read with RX FIFO,
// clock stretching, NACK on an absent target with NAKOK (no halt) and without (controller_halt
// interrupt, CONTROLLER_EVENTS.NACK, recovery), the cmd_complete interrupt through the PLIC
// (source 3). The UVM test checks the target memory: 0x10..0x12 = 11 22 33, 0x20 = 5A.
#include "osr2.h"
#define TGT 0x50u

static void timing(int fast) {
    if (fast) {                                             // 400 kHz: 100 clk per bit
        R32(I2C_TIMING0) = 52u << 16 | 24;                  // tlow 1.3 us, thigh 0.6 us
        R32(I2C_TIMING1) = 4u << 16 | 4;
        R32(I2C_TIMING2) = 24u << 16 | 24;                  // thd_sta, tsu_sta
        R32(I2C_TIMING3) = 1u << 16 | 4;                    // thd_dat, tsu_dat
        R32(I2C_TIMING4) = 52u << 16 | 24;                  // t_buf, tsu_sto
    } else {                                                // 100 kHz: 400 clk per bit
        R32(I2C_TIMING0) = 188u << 16 | 160;                // tlow 4.7 us, thigh 4 us
        R32(I2C_TIMING1) = 12u << 16 | 12;
        R32(I2C_TIMING2) = 160u << 16 | 188;
        R32(I2C_TIMING3) = 1u << 16 | 10;
        R32(I2C_TIMING4) = 188u << 16 | 160;
    }
}
static int wait_idle(void) {
    for (int n = 0; n < 200000; n++) {
        uint32_t st = R32(I2C_STATUS);
        if ((st & 4) && (st & 8)) return 1;                 // FMTEMPTY and HOSTIDLE
        if (R32(I2C_INTR_STATE) & (1u << 4)) return 0;      // controller halted
    }
    return 0;
}
static uint32_t rxlvl(void) { return (R32(I2C_HOST_FIFO_STATUS) >> 16) & 0xfff; }

static volatile uint32_t irq_n;
void osr_irq(uint32_t cause) {
    if (cause == 11) {
        uint32_t id = PLIC_CLAIM;
        if (id == SRC_I2C) { irq_n++; R32(I2C_INTR_ENABLE) = 0; R32(I2C_INTR_STATE) = 1u << 9; }
        PLIC_CLAIM = id;
    }
}

int main(void) {
    // ---- 1: reset: host idle, FIFOs empty
    CHECK((R32(I2C_STATUS) & 0x2c) == 0x2c && R32(I2C_CTRL) == 0);
    timing(1);
    R32(I2C_CTRL) = 1;                                      // ENABLEHOST
    // ---- 2: write 3 bytes at word address 0x10 (auto-increment in the target)
    R32(I2C_FDATA) = FD_START | TGT << 1;
    R32(I2C_FDATA) = 0x10;
    R32(I2C_FDATA) = 0x11;
    R32(I2C_FDATA) = 0x22;
    R32(I2C_FDATA) = FD_STOP | 0x33;
    CHECK(wait_idle());
    // ---- 3-4: read them back: word address, repeated START, READB 3 (last byte NACKed), STOP
    R32(I2C_FIFO_CTRL) = 1;                                 // RX FIFO reset
    R32(I2C_FDATA) = FD_START | TGT << 1;
    R32(I2C_FDATA) = 0x10;
    R32(I2C_FDATA) = FD_START | TGT << 1 | 1;
    R32(I2C_FDATA) = FD_READB | FD_STOP | 3;
    CHECK(wait_idle() && rxlvl() == 3);
    { uint32_t a = R32(I2C_RDATA), b = R32(I2C_RDATA), c = R32(I2C_RDATA);
      CHECK(a == 0x11 && b == 0x22 && c == 0x33); }
    // ---- 5-6: 100 kHz: one byte at 0x20, read back with RCONT across two READB commands
    timing(0);
    R32(I2C_FDATA) = FD_START | TGT << 1;
    R32(I2C_FDATA) = 0x20;
    R32(I2C_FDATA) = FD_STOP | 0x5A;
    CHECK(wait_idle());
    R32(I2C_FDATA) = FD_START | TGT << 1;
    R32(I2C_FDATA) = 0x1F;
    R32(I2C_FDATA) = FD_START | TGT << 1 | 1;
    R32(I2C_FDATA) = FD_READB | FD_RCONT | 1;               // 0x1F, ACKed
    R32(I2C_FDATA) = FD_READB | FD_STOP | 1;                // 0x20, NACKed
    CHECK(wait_idle() && rxlvl() == 2);
    { (void)R32(I2C_RDATA); CHECK(R32(I2C_RDATA) == 0x5A); }
    timing(1);
    // ---- 7-8: absent target 0x23 with NAKOK: no halt, bus released
    R32(I2C_FDATA) = FD_START | FD_STOP | FD_NAKOK | 0x23u << 1;
    CHECK(wait_idle());
    CHECK(!(R32(I2C_INTR_STATE) & (1u << 4)) && R32(I2C_CONTROLLER_EVENTS) == 0);
    // ---- 9-11: without NAKOK: controller_halt + CONTROLLER_EVENTS.NACK; recovery
    R32(I2C_FDATA) = FD_START | 0x23u << 1;
    R32(I2C_FDATA) = FD_STOP | 0x00;
    { int n = 0; while (!(R32(I2C_INTR_STATE) & (1u << 4)) && n++ < 100000) ; }
    CHECK(R32(I2C_INTR_STATE) & (1u << 4));
    CHECK(R32(I2C_CONTROLLER_EVENTS) & 1);
    R32(I2C_FIFO_CTRL) = 3;                                 // drop the rest of the transfer
    R32(I2C_CONTROLLER_EVENTS) = 0xf;                       // release the controller
    osr_spin(500);
    CHECK(!(R32(I2C_INTR_STATE) & (1u << 4)));
    // ---- 12-13: the target still answers; cmd_complete through the PLIC (source 3)
    osr_plic_enable(SRC_I2C, 2);
    osr_irq_on(MIE_MEI);
    R32(I2C_INTR_STATE) = 1u << 9;
    R32(I2C_INTR_ENABLE) = 1u << 9;
    R32(I2C_FIFO_CTRL) = 1;
    R32(I2C_FDATA) = FD_START | TGT << 1;
    R32(I2C_FDATA) = 0x12;
    R32(I2C_FDATA) = FD_START | TGT << 1 | 1;
    R32(I2C_FDATA) = FD_READB | FD_STOP | 1;
    CHECK(wait_idle() && rxlvl() == 1 && R32(I2C_RDATA) == 0x33);
    osr_spin(100);
    CHECK(irq_n >= 1);
    osr_irq_off();
    R32(I2C_CTRL) = 0;
    osr_result(1);
}
