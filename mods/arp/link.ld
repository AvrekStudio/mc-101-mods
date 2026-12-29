/* ARP.PAT : SDRAM libre 0x60FE_0000 (au-dessus d'ACCORD.PAT 0x60FD_xxxx et de
 * MC-107 0x60F8_0000..0x60FC_5F50) ; veneers en ITCM libre 0x0104_3200
 * (ACCORD.PAT utilise 0x0104_3100..0x0104_31FF). */
MEMORY {
  RAM  (rwx) : ORIGIN = 0x60FE0000, LENGTH = 0x10000
  ITCM (rwx) : ORIGIN = 0x01043200, LENGTH = 0x100
}
SECTIONS {
  .veneers : { KEEP(*(.text.veneers)) } > ITCM
  .hdr : { KEEP(*(.hdr)) } > RAM
  .text : { *(.text*) *(.rodata*) . = ALIGN(4); } > RAM
  .data : { *(.data*) . = ALIGN(4); } > RAM
  .bss (NOLOAD) : { *(.bss*) *(COMMON) . = ALIGN(4); } > RAM
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment) *(.note*) }
}
