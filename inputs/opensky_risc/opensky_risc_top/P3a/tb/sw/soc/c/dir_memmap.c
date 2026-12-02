// dir_memmap (vPlan F8): the SoC memory map from the core — every region's reach, size and
// access rules, and the access faults (mcause / mtval) outside them. The testbench puts
// 0xC0DE0000 + i at flash offset 0x1000 + 4 i before the program runs.
#include "osr.h"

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

int main(void) {
    // ---- 1-3: ITCM (code and data, all sizes)
    uint32_t it = ITCM + 0x1F00;
    R32(it) = 0x01234567u; R8(it + 1) = 0xAB; R16(it + 2) = 0xCDEF;
    CHECK(R32(it) == 0xCDEFAB67u);
    CHECK(R8(it + 3) == 0xCD && R16(it) == 0xAB67);
    CHECK(osr_lw(ITCM + 0x1FFC) == R32(ITCM + 0x1FFC));        // last word, no fault
    // ---- 4-5: DTCM
    dbuf[0] = 0xdeadbeefu; R8((uint32_t)dbuf + 2) = 0x5A;
    CHECK(dbuf[0] == 0xde5abeefu);
    osr_ncause = 0;
    (void)osr_lw(DTCM + 0x1FFC);
    CHECK(osr_ncause == 0);
    // ---- 6-8: behind the TCMs: access faults with mtval = address
    (void)osr_lw(ITCM + 0x2000);  CHECK(fault(5, ITCM + 0x2000));
    (void)osr_lw(DTCM + 0x2000);  CHECK(fault(5, DTCM + 0x2000));
    osr_sw(DTCM + 0x2000, 1);     CHECK(fault(7, DTCM + 0x2000));
    // ---- 9-10: boot ROM: strap word readable (boot_sel = 1 for this ITCM program), stores fault
    CHECK(R32(BOOTROM + 0xFFC) == 1u);
    osr_sw(BOOTROM + 0x100, 0);   CHECK(fault(7, BOOTROM + 0x100));
    // ---- 11: debug module region outside debug mode
    (void)osr_lw(0x00000100u);    CHECK(fault(5, 0x00000100u));
    // ---- 12-13: XIP window: reads come from the flash, stores fault
    for (int i = 0; i < 4; i++) dbuf[i] = R32(XIP + 0x1000 + 4 * i);
    CHECK(dbuf[0] == 0xC0DE0000u && dbuf[1] == 0xC0DE0001u && dbuf[2] == 0xC0DE0002u && dbuf[3] == 0xC0DE0003u);
    osr_sw(XIP + 0x1000, 0);      CHECK(fault(7, XIP + 0x1000));
    // ---- 14-16: peripherals: a register of each, unused offsets read 0, slot 7 is unmapped
    CHECK((R32(UART + 0x14) & 0x60) == 0x60);                  // LSR: THR empty, transmitter idle
    CHECK(R32(UART + 0x100) == 0 && R32(GPIO + 0xFFC) == 0 && osr_ncause == 0);
    (void)osr_lw(0x40007000u);    CHECK(fault(5, 0x40007000u));
    // ---- 17-18: CLINT time runs; PLIC claim reads 0 with nothing pending
    { uint32_t t = R32(CLINT + 0xBFF8); for (volatile int i = 0; i < 10; i++) ; CHECK(R32(CLINT + 0xBFF8) != t); }
    CHECK(R32(PLIC + 0x200004) == 0);
    // ---- 19-21: unmapped: the Wishbone loader window (from the core), 0xA000_0000, a store
    (void)osr_lw(0x30000000u);    CHECK(fault(5, 0x30000000u));
    (void)osr_lw(0xA0000000u);    CHECK(fault(5, 0xA0000000u));
    osr_sw(0xA0000004u, 1);       CHECK(fault(7, 0xA0000004u));
    // ---- 22-23: misaligned word access: address-misaligned traps (no bus access)
    (void)osr_lw(DTCM + 0x102);   CHECK(fault(4, DTCM + 0x102));
    osr_sw(DTCM + 0x106, 1);      CHECK(fault(6, DTCM + 0x106));
    // ---- 24-26: fetch only from ITCM / boot ROM / XIP: DTCM, peripherals, unmapped fault
    fetch_at(DTCM + 0x200);       CHECK(fault(1, DTCM + 0x200));
    fetch_at(UART);               CHECK(fault(1, UART));
    fetch_at(0x30000000u);        CHECK(fault(1, 0x30000000u));
    osr_result(1);
}
