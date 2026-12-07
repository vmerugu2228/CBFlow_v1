// wb_wfi (spec F18): sleeps in WFI with nothing enabled (loader STATUS.wfi)
#include "osr2.h"
int main(void) { for (;;) asm volatile("wfi"); }
