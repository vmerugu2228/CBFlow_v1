// wb_wdt (spec F18): lets the watchdog bite (loader STATUS.wdt = sysctrl RESET_CAUSE.wdt);
// after the reset it stops the watchdog and parks in a loop
#include "osr2.h"
int main(void) {
    if (R32(SC_RESET_CAUSE) & RC_WDT) { R32(WDT_CTRL) = 0; for (;;) ; }
    R32(WDT_BARK_THOLD) = 0xFFFFFFF0u; R32(WDT_BITE_THOLD) = 100;
    R32(WDT_COUNT) = 0; R32(WDT_CTRL) = 1;
    for (;;) ;
}
