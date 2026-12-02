// wb_wdt (vPlan F18): lets the watchdog expire (STATUS.wdt of the loader); after the
// reset it parks in a loop
#include "osr.h"
int main(void) {
    if (R32(WDT + 0x14) & 1) for (;;) ;
    R32(WDT + 0x10) = 0x5AFEC0DEu; R32(WDT + 0x04) = 100;
    R32(WDT + 0x10) = 0x5AFEC0DEu; R32(WDT + 0x00) = 1;
    for (;;) ;
}
