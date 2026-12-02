// wb_wfi (vPlan F18): sleeps in WFI with nothing enabled (STATUS.wfi of the loader)
#include "osr.h"
int main(void) { for (;;) asm volatile("wfi"); }
