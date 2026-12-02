// dbg_target (vPlan F10, F18): the program the JTAG debug and Wishbone loader tests run.
// It publishes its addresses at DTCM + 0x1000 (dbg_func, counter, store_tgt, then a
// ready word 0x600DCAFE), then loops forever: counter++, store_tgt = counter, dbg_func()
// every 256 iterations (execute trigger), ebreak while DTCM + 0x1010 holds 0xEB.
// No result marker: the testbench decides.
#include "osr.h"
volatile uint32_t counter, store_tgt;
__attribute__((noinline)) void dbg_func(void) { counter += 2; asm volatile("" ::: "memory"); }
int main(void) {
    R32(DTCM + 0x1010) = 0;
    R32(DTCM + 0x1000) = (uint32_t)&dbg_func;
    R32(DTCM + 0x1004) = (uint32_t)&counter;
    R32(DTCM + 0x1008) = (uint32_t)&store_tgt;
    R32(DTCM + 0x100C) = 0x600DCAFEu;
    for (;;) {
        counter++;
        store_tgt = counter;
        if ((counter & 0xff) == 0) dbg_func();
        if (R32(DTCM + 0x1010) == 0xEB) asm volatile(".option push\n.option norvc\nebreak\n.option pop");
    }
}
