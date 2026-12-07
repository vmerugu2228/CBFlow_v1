// dir_qspi_xip (spec F11): the QSPI flash XIP window at 0x8000_0000 (EF_QSPI_XIP_CTRL: quad
// I/O 0xEB reads in continuous mode, direct-mapped line cache, no registers), from an ITCM
// program. The testbench writes 0xF1A50000 + i at flash offset 0x2000 + 4 i (1 KB) and
// 0xBEEF0000 + i at 0x12000 + 4 i, counts the flash transactions (chip-select frames) between
// the program's requests and decodes their commands:
//   0x05 start counting | 0x06 after the first pass over 256 bytes (misses: 256 / line size)
//   | 0x07 after the second pass (all hits: 0) | 0x0A after two conflicting reads (2 misses)
// The UVM test dir_qspi_xip checks those counts and that only 0x66 / 0x99 (reset) and 0xEB
// (continuous after the first) appear on the bus. The program checks every value it reads
// (words, half-words, bytes, a 1 KB sequential stream, data at a line boundary).
#include "osr2.h"
#define BASE  (XIP + 0x2000)
#define PAT(i) (0xF1A50000u + (i))

static int read_ok(int first, int n) {
    for (int i = first; i < first + n; i++) if (R32(BASE + 4 * i) != PAT(i)) return 0;
    return 1;
}

int main(void) {
    // ---- 1-2: first pass over 256 bytes, second pass (hits)
    osr_request(0x05, 300);
    CHECK(read_ok(0, 64));
    osr_request(0x06, 300);
    CHECK(read_ok(0, 64));
    osr_request(0x07, 300);
    // ---- 3-4: 64 KB apart (same cache index for any cache <= 64 KB): both miss
    CHECK(R32(XIP + 0x12000) == 0xBEEF0000u);
    CHECK(R32(BASE) == PAT(0));
    osr_request(0x0A, 300);
    // ---- 5-7: sizes: half-words and bytes of the pattern
    CHECK(R16(BASE + 4 * 5) == (PAT(5) & 0xffff) && R16(BASE + 4 * 5 + 2) == (PAT(5) >> 16));
    CHECK(R8(BASE + 4 * 7) == (PAT(7) & 0xff) && R8(BASE + 4 * 7 + 3) == (PAT(7) >> 24));
    CHECK(R32(XIP + 0x12000 + 4 * 15) == 0xBEEF000Fu);
    // ---- 8: a misaligned word across a 16-byte boundary (split by the LSU)
    CHECK(osr_lw(BASE + 4 * 3 + 2) == ((PAT(3) >> 16) | (PAT(4) << 16)) && osr_ncause == 0);
    // ---- 9: a 1 KB sequential stream, backwards (every line a miss after a reset of order)
    { int ok = 1; for (int i = 255; i >= 0; i--) ok &= R32(BASE + 4 * i) == PAT(i); CHECK(ok); }
    // ---- 10: stores to the flash window fault (read / execute only)
    osr_sw(BASE, 0);
    CHECK(osr_ncause == 1 && osr_cause == 7 && osr_tval == BASE);
    osr_result(1);
}
