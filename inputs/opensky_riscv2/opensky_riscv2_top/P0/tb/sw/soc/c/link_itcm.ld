/* opensky_riscv2_top P0 C programs: code + rodata in the ITCM, data / bss / noinit / stack in
   the DTCM. .noinit is neither loaded nor cleared: it keeps its value across a subsystem
   reset (watchdog bite, reset pin, ndmreset), for programs that run more than once. */
MEMORY {
    ITCM (rx)  : ORIGIN = 0x10000000, LENGTH = 8K
    DTCM (rw)  : ORIGIN = 0x20000000, LENGTH = 8K
}
ENTRY(_start)
SECTIONS {
    .text   : { *(.text.start) *(.text*) *(.rodata*) *(.srodata*) } > ITCM
    .data   : { *(.data*) *(.sdata*) } > DTCM AT > ITCM
    _data_lma = LOADADDR(.data);
    _data_start = ADDR(.data);
    _data_end = ADDR(.data) + SIZEOF(.data);
    .bss (NOLOAD) : { _bss_start = .; *(.bss*) *(.sbss*) *(COMMON) . = ALIGN(4); _bss_end = .; } > DTCM
    .noinit (NOLOAD) : { *(.noinit*) } > DTCM
    _stack_top = ORIGIN(DTCM) + LENGTH(DTCM);
}
