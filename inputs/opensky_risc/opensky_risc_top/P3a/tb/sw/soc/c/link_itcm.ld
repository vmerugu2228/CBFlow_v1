/* SR-E1 system test: code + rodata in ITCM, data / bss / stack in DTCM */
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
    .bss (NOLOAD) : { _bss_start = .; *(.bss*) *(.sbss*) *(COMMON) _bss_end = .; } > DTCM
    _stack_top = ORIGIN(DTCM) + LENGTH(DTCM);
}
