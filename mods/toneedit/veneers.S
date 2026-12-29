/* Veneer en ITCM libre 0x0104_3300 (zone libre du SDK MC-107 0x0104_30A0..
 * 0x0104_FFFF, hors table de copie 0x602C_9924 ; 0x0104_3100 = CHORD/ACCORD,
 * 0x0104_3200 = ARP.PAT). Le code ITCM (0x0101_2E5C) ne peut pas atteindre
 * la SDRAM 0x60Fx_xxxx en un b.w : ldr.w pc, [pc, #0] ; .word cible. */
    .syntax unified
    .thumb
    .section .text.veneers, "ax"
    .global v_dest2
    .thumb_func
    .balign 4
v_dest2:
    ldr.w pc, [pc, #0]
    .word te_dest2
/* « bl » en 0x0102_6FF0 : r0, r1 et lr gardés. */
    .global v_tick10
    .thumb_func
    .balign 4
v_tick10:
    ldr.w pc, [pc, #0]
    .word te_tick10
/* Hauteur dans les pas : lecture des pas 0x0102_B8FC, 0x0102_B932, 0x0102_BAFE ;
 * REC 0x0102_EF58, 0x0102_71CA, 0x0102_EBBC, 0x0102_EB22, 0x0102_EC00. */
    .global v_read_cur
    .thumb_func
    .balign 4
v_read_cur:
    ldr.w pc, [pc, #0]
    .word te_read_cur
    .global v_read_next
    .thumb_func
    .balign 4
v_read_next:
    ldr.w pc, [pc, #0]
    .word te_read_next
    .global v_ins_live
    .thumb_func
    .balign 4
v_ins_live:
    ldr.w pc, [pc, #0]
    .word te_ins_live
    .global v_rec_on
    .thumb_func
    .balign 4
v_rec_on:
    ldr.w pc, [pc, #0]
    .word te_rec_on
    .global v_rec_step
    .thumb_func
    .balign 4
v_rec_step:
    ldr.w pc, [pc, #0]
    .word te_rec_step
    .global v_clip_init
    .thumb_func
    .balign 4
v_clip_init:
    ldr.w pc, [pc, #0]
    .word te_clip_init
    .global v_read_prob2
    .thumb_func
    .balign 4
v_read_prob2:
    ldr.w pc, [pc, #0]
    .word te_read_prob2
    .global v_read_prob
    .thumb_func
    .balign 4
v_read_prob:
    ldr.w pc, [pc, #0]
    .word te_read_prob
/* Piste MASTER : 0x0102_F3DA et 0x0102_B62C. */
    .global v_seq_trk
    .thumb_func
    .balign 4
v_seq_trk:
    ldr.w pc, [pc, #0]
    .word te_seq_trk
    .global v_step_prm
    .thumb_func
    .balign 4
v_step_prm:
    ldr.w pc, [pc, #0]
    .word te_step_prm
