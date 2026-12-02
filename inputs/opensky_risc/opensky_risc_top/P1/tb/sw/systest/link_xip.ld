/* SR-E1 XIP test: code in QSPI flash, one function copied to ITCM, data / stack in DTCM */
MEMORY {
    FLASH (rx) : ORIGIN = 0x80000000, LENGTH = 16M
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
    .bss (NOLOAD) : { _bss_start = .; *(.bss*) *(.sbss*) *(COMMON) _bss_end = .; } > DTCM
    _stack_top = ORIGIN(DTCM) + LENGTH(DTCM);
}
