/* Veneers en ITCM libre (0x0104_3200, SDK MC-107 c0-itcm.ld : zone libre
 * 0x0104_30A0..0x0104_FFFF, non touchée par la table de copie 0x602C_9924 ;
 * 0x0104_3100..31FF est pris par ACCORD.PAT). Le code ITCM (0x0101_xxxx,
 * 0x0102_xxxx) ne peut pas atteindre la SDRAM 0x60Fx_xxxx en un bl/b.w.
 * Chaque veneer = ldr.w pc, [pc, #0] ; .word cible (lr de l'appelant conservé). */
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
