// dir_memmap (spec F8, uarch.md section 3): the SoC memory map from the core — every region's
// reach, size and access rules, and the access faults (mcause / mtval) outside them. The
// testbench puts 0xC0DE0000 + i at flash offset 0x1000 + 4 i before the program runs.
// opensky_riscv2: OBI crossbar with an error default slave; misaligned accesses are split by the
// Ibex LSU (no misaligned trap); slot 6 (0x4000_6000) is reserved and reads 0 (D11); 0x4000_7000
// is sysctrl. Not checked (the spec does not say): accesses to the debug-module window outside
// debug mode, fetches from the DTCM or the peripherals.
#include "osr2.h"

static volatile uint32_t dbuf[4];

// jump to `target`, expecting an instruction access fault; continues after it
static void fetch_at(uint32_t target) {
    asm volatile("la t0, 1f\n\tsw t0, 0(%1)\n\tjr %0\n1:" :: "r"(target), "r"((uint32_t)&osr_resume)
                 : "t0", "ra", "memory");
}
static int fault(uint32_t cause, uint32_t tval) {
    int ok = osr_ncause == 1 && osr_cause == cause && osr_tval == tval;
    osr_ncause = 0;
    return ok;
}
static int no_fault(void) { int ok = osr_ncause == 0; osr_ncause = 0; return ok; }

int main(void) {
    // ---- 1-3: ITCM (code and data, all sizes), the last word
    uint32_t it = ITCM + 0x1F00;
    R32(it) = 0x01234567u; R8(it + 1) = 0xAB; R16(it + 2) = 0xCDEF;
    CHECK(R32(it) == 0xCDEFAB67u);
    CHECK(R8(it + 3) == 0xCD && R16(it) == 0xAB67);
    CHECK(osr_lw(ITCM + 0x1FFC) == R32(ITCM + 0x1FFC) && no_fault());
    // ---- 4-5: DTCM, the last word
    dbuf[0] = 0xdeadbeefu; R8((uint32_t)dbuf + 2) = 0x5A;
    CHECK(dbuf[0] == 0xde5abeefu);
    (void)osr_lw(DTCM + 0x1FFC);
    CHECK(no_fault());
    // ---- 6-8: behind the TCMs: access faults with mtval = address
    (void)osr_lw(ITCM + 0x2000);  CHECK(fault(5, ITCM + 0x2000));
    (void)osr_lw(DTCM + 0x2000);  CHECK(fault(5, DTCM + 0x2000));
    osr_sw(DTCM + 0x2000, 1);     CHECK(fault(7, DTCM + 0x2000));
    // ---- 9-10: boot ROM: readable (boot_sel strap word = 1 for this ITCM program), stores fault
    CHECK(R32(BOOTROM + 0xFFC) == 1u && no_fault());
    osr_sw(BOOTROM + 0x100, 0);   CHECK(fault(7, BOOTROM + 0x100));
    // ---- 11: behind the 4 KB boot ROM
    (void)osr_lw(BOOTROM + 0x1000); CHECK(fault(5, BOOTROM + 0x1000));
    // ---- 12-13: XIP window: reads come from the flash (all sizes), stores fault
    for (int i = 0; i < 4; i++) dbuf[i] = R32(XIP + 0x1000 + 4 * i);
    CHECK(dbuf[0] == 0xC0DE0000u && dbuf[1] == 0xC0DE0001u && dbuf[2] == 0xC0DE0002u && dbuf[3] == 0xC0DE0003u);
    CHECK(R8(XIP + 0x1006) == 0xDE && R16(XIP + 0x100C) == 0x0003);
    osr_sw(XIP + 0x1000, 0);      CHECK(fault(7, XIP + 0x1000));
    // ---- 15-18: peripherals: a register of each slot, reserved slot 6 reads 0, behind slot 7 faults
    CHECK((R32(UART_LSR) & 0x60) == 0x60);                 // THR empty, transmitter idle
    CHECK(R32(SPI_CONTROL) == 0x7f && R32(I2C_STATUS) & 4 && R32(TIMER + 0x104) == 0);
    CHECK(R32(WDT_REGWEN) == 1 && (R32(SC_CLKCTRL) & 0x08) && no_fault());
    CHECK(R32(RSVD6) == 0 && R32(RSVD6 + 0x10) == 0 && no_fault());
    (void)osr_lw(0x40008000u);    CHECK(fault(5, 0x40008000u));
    // ---- 20-21: CLINT mtime runs; PLIC claim reads 0 with nothing pending
    { uint32_t t = R32(CLINT_MTIME); int n = 0; while (R32(CLINT_MTIME) == t && n++ < 20000) ; CHECK(R32(CLINT_MTIME) != t); }
    CHECK(PLIC_CLAIM == 0);
    // ---- 22-24: unmapped: the Wishbone loader window (from the core), 0xA000_0000, a store
    (void)osr_lw(0x30000000u);    CHECK(fault(5, 0x30000000u));
    (void)osr_lw(0xA0000000u);    CHECK(fault(5, 0xA0000000u));
    osr_sw(0xA0000004u, 1);       CHECK(fault(7, 0xA0000004u));
    // ---- 25-27: misaligned word accesses are split by the LSU (spec F5): no trap, right data
    R32(DTCM + 0x100) = 0x44332211u; R32(DTCM + 0x104) = 0x88776655u;
    CHECK(osr_lw(DTCM + 0x102) == 0x66554433u && no_fault());
    osr_sw(DTCM + 0x103, 0xA1B2C3D4u);
    CHECK(R32(DTCM + 0x100) == 0xD4332211u && R32(DTCM + 0x104) == 0x88A1B2C3u && no_fault());
    // a misaligned word straddling the end of the ITCM: the second half faults
    (void)osr_lw(ITCM + 0x1FFE);
    CHECK(osr_ncause == 1 && osr_cause == 5 && (osr_tval == ITCM + 0x1FFE || osr_tval == ITCM + 0x2000));
    osr_ncause = 0;
    // ---- 29-30: fetch from unmapped addresses faults (mepc / mtval = target)
    fetch_at(0x30000000u);        CHECK(fault(1, 0x30000000u));
    fetch_at(0xA0000100u);        CHECK(fault(1, 0xA0000100u));
    osr_result(1);
}
