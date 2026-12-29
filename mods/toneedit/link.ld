/* TONEEDIT.PAT (socle) : SDRAM libre 0x60FF_0000..0x60FF_7FFF, au-dessus
 * d'ARP.PAT (0x60FE_xxxx), de CHORD.PAT (0x60FD_xxxx, zone de l'ancien
 * ACCORD.PAT) et de MC-107 (0x60F8_0000..0x60FC_5F50). La section .shared est
 * placée en tête, à l'adresse fixe 0x60FF_0000 : ARP.PAT et CHORD.PAT y lisent
 * les réglages par piste (voir te_shared.h). Un veneer en ITCM 0x0104_3300
 * pour le crochet de dest 2 (0x0101_2E5C). */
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
