/* CHORD.PAT : SDRAM libre 0x60FD_0000 (zone de l'ancien ACCORD.PAT, retiré),
 * sous ARP.PAT (0x60FE_xxxx) et le socle (0x60FF_xxxx), au-dessus de MC-107
 * (0x60F8_0000..0x60FC_5F50). En-tête .hdr en tête, à l'adresse fixe lue par
 * le socle (te_shared.h). Pas de code ITCM, aucun crochet. */
MEMORY {
  RAM (rwx) : ORIGIN = 0x60FD0000, LENGTH = 0x10000
}
SECTIONS {
  .hdr : { KEEP(*(.hdr)) } > RAM
  .text : { *(.text*) *(.rodata*) . = ALIGN(4); } > RAM
  .data : { *(.data*) . = ALIGN(4); } > RAM
  .bss (NOLOAD) : { *(.bss*) *(COMMON) . = ALIGN(4); } > RAM
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment) *(.note*) }
}
