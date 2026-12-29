/* Veneer in free ITCM 0x0104_3300 (free area of the MC-107 SDK 0x0104_30A0..
 * 0x0104_FFFF, outside the copy table 0x602C_9924; 0x0104_3100 = CHORD/ACCORD,
 * 0x0104_3200 = ARP.PAT). ITCM code (0x0101_2E5C) cannot reach
 * SDRAM 0x60Fx_xxxx with one b.w: ldr.w pc, [pc, #0] ; .word target. */
    .syntax unified
    .thumb
    .section .text.veneers, "ax"
    .global v_dest2
    .thumb_func
    .balign 4
v_dest2:
    ldr.w pc, [pc, #0]
    .word te_dest2
/* "bl" at 0x0102_6FF0: r0, r1 and lr preserved. */
    .global v_tick10
    .thumb_func
    .balign 4
v_tick10:
    ldr.w pc, [pc, #0]
    .word te_tick10
/* Pitch in the steps: step reads 0x0102_B8FC, 0x0102_B932, 0x0102_BAFE;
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
/* MASTER track: 0x0102_F3DA and 0x0102_B62C. */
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
