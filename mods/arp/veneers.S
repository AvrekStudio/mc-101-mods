/* Veneers in free ITCM (0x0104_3200, MC-107 SDK c0-itcm.ld: free area
 * 0x0104_30A0..0x0104_FFFF, not touched by the copy table 0x602C_9924;
 * 0x0104_3100..31FF was used by the earlier ACCORD.PAT). ITCM code (0x0101_xxxx,
 * 0x0102_xxxx) cannot reach SDRAM 0x60Fx_xxxx with one bl/b.w.
 * Each veneer = ldr.w pc, [pc, #0] ; .word target (caller's lr preserved). */
    .syntax unified
    .thumb
    .section .text.veneers, "ax"
    .macro VENEER name, target
    .global \name
    .thumb_func
    .balign 4
\name:
    ldr.w pc, [pc, #0]
    .word \target
    .endm
    VENEER v_tick,  arp_tick_stub
    VENEER v_clk,   arp_clk_stub
