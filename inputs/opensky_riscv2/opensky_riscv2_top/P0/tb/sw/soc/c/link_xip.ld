/* opensky_riscv2_top P0 C programs, XIP layout: code in the QSPI flash, functions tagged
   .itcm copied to the ITCM, data / bss / noinit / stack in the DTCM */
MEMORY {
    FLASH (rx) : ORIGIN = 0x80000000, LENGTH = 1M
    ITCM (rwx) : ORIGIN = 0x10000000, LENGTH = 8K
    DTCM (rw)  : ORIGIN = 0x20000000, LENGTH = 8K
}
ENTRY(_start)
SECTIONS {
    .text   : { *(.text.start) *(.text*) *(.rodata*) *(.srodata*) } > FLASH
    .itcm   : { *(.itcm*) } > ITCM AT > FLASH
    _itcm_lma = LOADADDR(.itcm);
    _itcm_start = ADDR(.itcm);
    _itcm_end = ADDR(.itcm) + SIZEOF(.itcm);
    .data   : { *(.data*) *(.sdata*) } > DTCM AT > FLASH
    _data_lma = LOADADDR(.data);
    _data_start = ADDR(.data);
    _data_end = ADDR(.data) + SIZEOF(.data);
    .bss (NOLOAD) : { _bss_start = .; *(.bss*) *(.sbss*) *(COMMON) . = ALIGN(4); _bss_end = .; } > DTCM
    .noinit (NOLOAD) : { *(.noinit*) } > DTCM
    _stack_top = ORIGIN(DTCM) + LENGTH(DTCM);
}
