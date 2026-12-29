/* TONEEDIT.PAT (base): free SDRAM 0x60FF_0000..0x60FF_7FFF, above
 * ARP.PAT (0x60FE_xxxx), CHORD.PAT (0x60FD_xxxx, area of the earlier
 * ACCORD.PAT) and MC-107 (0x60F8_0000..0x60FC_5F50). The .shared section is
 * placed first, at the fixed address 0x60FF_0000: ARP.PAT and CHORD.PAT read
 * the per-track settings there (see te_shared.h). One veneer in ITCM 0x0104_3300
 * for the dest 2 hook (0x0101_2E5C). */
MEMORY {
  RAM (rwx) : ORIGIN = 0x60FF0000, LENGTH = 0x7000
  ITCM (rwx) : ORIGIN = 0x01043300, LENGTH = 0x100
}
SECTIONS {
  .veneers : { KEEP(*(.text.veneers)) } > ITCM
  .shared (NOLOAD) : { KEEP(*(.shared)) . = ALIGN(16); } > RAM
  .text : { *(.text*) *(.rodata*) . = ALIGN(4); } > RAM
  .data : { *(.data*) . = ALIGN(4); } > RAM
  .bss (NOLOAD) : { *(.bss*) *(COMMON) . = ALIGN(4); } > RAM
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment) *(.note*) }
}
