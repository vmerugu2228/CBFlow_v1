// per_spi (spec F13): OpenTitan spi_host (NumCS = 4; spi_host.hjson). The testbench loops
// spi_miso back from spi_mosi and records every chip-select frame (cs, SCK pulses); the UVM
// test compares the frame list with the one this program produces:
//   cs0 x4 32 | cs1 32 | cs2 32 | cs3 32 | cs2 32 (3 segments, CS held) | cs1 16 (dual)
//   | cs3 8 (quad) | cs0 32 (mode 3) | cs0 32 (event interrupt)
// Checks: CONTROL / STATUS, CONFIGOPTS (CLKDIV, CS timing, CPOL / CPHA), CSID, COMMAND segments
// (bidirectional / TX-only / RX-only / dummy, standard / dual / quad, CSAAT), TX / RX FIFOs
// (loopback data), the spi_event interrupt (IDLE) through the PLIC (source 2), and the error
// interrupt on an invalid command (CMDINVAL).
// Note: the pool reg top has one CONFIGOPTS register (offset 0x18) for every CS (see README).
#include "osr2.h"
#define S(o)  R32(SPI + (o))
#define ST_READY  (1u << 31)
#define ST_ACTIVE (1u << 30)
#define DIR_DUMMY 0
#define DIR_RX    1
#define DIR_TX    2
#define DIR_BIDI  3

static void wait_ready(void) { int n = 0; while (!(R32(SPI_STATUS) & ST_READY) && n++ < 100000) ; }
static void wait_idle(void) {
    int n = 0;
    while (((R32(SPI_STATUS) & ST_ACTIVE) || ((R32(SPI_STATUS) >> 16) & 0xf)) && n++ < 100000) ;
}
static void cmd(uint32_t csid, uint32_t dir, uint32_t speed, uint32_t csaat, uint32_t len) {
    wait_ready();
    R32(SPI_CSID) = csid;
    R32(SPI_COMMAND) = dir << 12 | speed << 10 | csaat << 9 | (len - 1);
}
static uint32_t rxqd(void) { return (R32(SPI_STATUS) >> 8) & 0xff; }
// one 4-byte bidirectional frame on `cs`: returns 1 when the word comes back
static int xfer(uint32_t cs, uint32_t w) {
    R32(SPI_TXDATA) = w;
    cmd(cs, DIR_BIDI, 0, 0, 4);
    wait_idle();
    if (rxqd() != 1) return 0;
    return R32(SPI_RXDATA) == w;
}

static volatile uint32_t irq_n, irq_state;
void osr_irq(uint32_t cause) {
    if (cause == 11) {
        uint32_t id = PLIC_CLAIM;
        if (id == SRC_SPI) {
            irq_n++;
            irq_state = R32(SPI_INTR_STATE);
            R32(SPI_EVENT_ENABLE) = 0;                       // the IDLE event is a status level
            R32(SPI_INTR_ENABLE) = 0;
            R32(SPI_INTR_STATE) = 3;
        }
        PLIC_CLAIM = id;
    }
}

int main(void) {
    // ---- 1-2: reset: disabled, FIFOs empty; enable with outputs
    CHECK(R32(SPI_CONTROL) == 0x7f && R32(SPI_CONFIGOPTS) == 0 && R32(SPI_CSID) == 0);
    CHECK((R32(SPI_STATUS) & ((1u << 28) | (1u << 24) | 0x000fffff)) == ((1u << 28) | (1u << 24)));  // TX / RX empty, no queue
    R32(SPI_CONTROL) = (1u << 31) | (1u << 29) | 0x7f;      // SPIEN, OUTPUT_EN
    // mode 0, SCK = clk / 4, CS lead / trail / idle 1 half-cycle each
    R32(SPI_CONFIGOPTS) = 1u << 24 | 1u << 20 | 1u << 16 | 1;
    CHECK(R32(SPI_CONFIGOPTS) == (1u << 24 | 1u << 20 | 1u << 16 | 1));
    wait_ready();
    CHECK(R32(SPI_STATUS) & ST_READY);
    // ---- 4-7: four frames on cs 0, data loops back
    CHECK(xfer(0, 0xA5C3F00Fu));
    CHECK(xfer(0, 0x01234567u));
    CHECK(xfer(0, 0x89ABCDEFu));
    CHECK(xfer(0, 0xFFFFFFFFu));
    // ---- 8-10: one frame on each other chip select
    CHECK(xfer(1, 0x11111111u));
    CHECK(xfer(2, 0x22222222u));
    CHECK(xfer(3, 0x33333333u));
    // ---- 11-12: cs 2: TX 1 byte (CSAAT), 8 dummy cycles (CSAAT), RX 2 bytes: one CS frame
    R32(SPI_TXDATA) = 0x9F;
    cmd(2, DIR_TX, 0, 1, 1);
    cmd(2, DIR_DUMMY, 0, 1, 8);
    cmd(2, DIR_RX, 0, 0, 2);
    wait_idle();
    CHECK(rxqd() == 1);
    (void)R32(SPI_RXDATA);
    CHECK(rxqd() == 0);
    // ---- 13: cs 1: dual TX-only (2 bits per SCK: 16 pulses for 4 bytes)
    R32(SPI_TXDATA) = 0x5A5A5A5Au;
    cmd(1, DIR_TX, 1, 0, 4);
    wait_idle();
    CHECK(rxqd() == 0);
    // ---- 14: cs 3: quad TX-only (4 bits per SCK: 8 pulses)
    R32(SPI_TXDATA) = 0xC3C3C3C3u;
    cmd(3, DIR_TX, 2, 0, 4);
    wait_idle();
    CHECK(rxqd() == 0);
    // ---- 15: mode 3 (CPOL = CPHA = 1) on cs 0: loopback still holds
    R32(SPI_CONFIGOPTS) = 1u << 31 | 1u << 30 | 1u << 24 | 1u << 20 | 1u << 16 | 1;
    CHECK(xfer(0, 0x0F1E2D3Cu));
    R32(SPI_CONFIGOPTS) = 1u << 24 | 1u << 20 | 1u << 16 | 1;
    // ---- 16-17: spi_event (IDLE) through the PLIC, source 2
    osr_plic_enable(SRC_SPI, 3);
    osr_irq_on(MIE_MEI);
    R32(SPI_TXDATA) = 0x600DF00Du;
    cmd(0, DIR_BIDI, 0, 0, 4);
    wait_idle();
    R32(SPI_EVENT_ENABLE) = 1u << 5;                         // IDLE
    R32(SPI_INTR_ENABLE) = 2;                                // spi_event
    osr_spin(50);
    CHECK(irq_n == 1 && (irq_state & 2));
    CHECK(R32(SPI_RXDATA) == 0x600DF00Du);
    osr_irq_off();
    // ---- 18-20: invalid command (SPEED = 3): ERROR_STATUS.CMDINVAL, error interrupt state; W1C
    cmd(0, DIR_TX, 3, 0, 1);
    osr_spin(20);
    CHECK(R32(SPI_ERROR_STATUS) & (1u << 3));
    CHECK(R32(SPI_INTR_STATE) & 1);
    R32(SPI_ERROR_STATUS) = 0x3f; R32(SPI_INTR_STATE) = 3;
    CHECK((R32(SPI_ERROR_STATUS) & (1u << 3)) == 0);
    R32(SPI_CONTROL) = 0x7f;
    osr_result(1);
}
