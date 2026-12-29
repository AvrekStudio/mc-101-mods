/* CHORD.PAT: free SDRAM 0x60FD_0000,
 * below ARP.PAT (0x60FE_xxxx) and the base (0x60FF_xxxx), above MC-107
 * (0x60F8_0000..0x60FC_5F50). Header .hdr first, at the fixed address read by
 * the base (te_shared.h). No ITCM code, no hook. */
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
