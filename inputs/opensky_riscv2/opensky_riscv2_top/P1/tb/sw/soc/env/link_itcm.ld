/* opensky_riscv2_top SoC (map of opensky_risc), directed tests: code, data and tohost in the ITCM (loaded
   through the Wishbone loader; the boot ROM jumps to 0x1000_0000, boot_sel = 1), the
   stack (.bss) and tohost (only written: Spike's halt; the testbench reads the
   result from GPIO) in the DTCM. A read-only table too large for the ITCM (.rodata.flash)
   goes to the QSPI flash. */
OUTPUT_ARCH( "riscv" )
ENTRY(rvtest_entry_point)

MEMORY {
  flash (rx)  : ORIGIN = 0x80000000, LENGTH = 1M
  itcm  (rwx) : ORIGIN = 0x10000000, LENGTH = 8K
  dtcm  (rw)  : ORIGIN = 0x20000000, LENGTH = 8K
}

SECTIONS
{
  .flash : { *(.rodata.flash) } > flash
  .text.init : { *(.text.init) } > itcm
  .text : { *(.text) *(.text.*) } > itcm
  .data : { *(.data) *(.data.*) *(.rodata) *(.rodata.*) *(.sdata) *(.sdata.*) } > itcm
  .tohost : { *(.tohost) } > dtcm
  .bss : { *(.bss) *(.bss.*) *(.sbss) *(.sbss.*) } > dtcm
  _end = .;
}
