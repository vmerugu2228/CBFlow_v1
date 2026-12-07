/* opensky_riscv2_top SoC (map of opensky_risc), arch tests: code in the QSPI flash (XIP), data / signature /
   tohost in the ITCM (the P0 UVM testbench loads it and reads the signature back
   through the Wishbone loader). The boot ROM jumps to 0x8000_0000 (boot_sel = 0). */
OUTPUT_ARCH( "riscv" )
ENTRY(rvtest_entry_point)

MEMORY {
  flash (rx)  : ORIGIN = 0x80000000, LENGTH = 1M
  itcm  (rwx) : ORIGIN = 0x10000000, LENGTH = 8K
  dtcm  (rw)  : ORIGIN = 0x20000000, LENGTH = 8K
}

SECTIONS
{
  .text.init : { *(.text.init) } > flash
  .text : { *(.text) *(.text.*) *(.rodata) *(.rodata.*) } > flash
  /* .data first: the framework aligns it to 4 KB (the ITCM base) */
  .data : { *(.data) *(.data.*) *(.sdata) *(.sdata.*) } > itcm
  .data.string : { *(.data.string) } > itcm
  .tohost : { *(.tohost) } > itcm
  .bss : { *(.bss) *(.bss.*) *(.sbss) *(.sbss.*) } > dtcm
  _end = .;
}
