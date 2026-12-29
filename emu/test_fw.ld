SECTIONS {
  . = 0x60000000; .text : { KEEP(*(.vec)) *(.text*) *(.rodata*) }
  . = 0x20001000; .bss : { *(.data*) *(.bss*) *(COMMON) }
  _stack = 0x20008000;
}
