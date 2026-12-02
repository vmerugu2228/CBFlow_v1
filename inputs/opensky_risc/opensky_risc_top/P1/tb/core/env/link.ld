/* sr_core testbench: 4 MB RAM at 0x8000_0000 (arch tests and directed tests) */
OUTPUT_ARCH( "riscv" )
ENTRY(rvtest_entry_point)

MEMORY { ram (rwx) : ORIGIN = 0x80000000, LENGTH = 4M }

SECTIONS
{
  . = 0x80000000;
  .text.init : { *(.text.init) } > ram
  . = ALIGN(0x1000);
  .tohost : { *(.tohost) } > ram
  . = ALIGN(0x1000);
  .text : { *(.text) *(.text.*) } > ram
  . = ALIGN(0x1000);
  .data : { *(.data) *(.data.*) *(.rodata) *(.rodata.*) *(.sdata) *(.sdata.*) } > ram
  .data.string : { *(.data.string)} > ram
  .bss : { *(.bss) *(.bss.*) *(.sbss) *(.sbss.*) } > ram
  _end = .;
}
