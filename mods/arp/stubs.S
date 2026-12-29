/* Assembly relays. */
    .syntax unified
    .thumb
    .text

/* 0x0102_B2F0: "bl 0x0102_BCEC" in the track's tick loop
 * (0x0102_B21C). r0 = note player (P + 0x6C, byte 0 = channel),
 * r1 = tick within the step, r4 = track object P (callee-saved, intact;
 * [P + 0x34] = tick counter since the start, 0x0102_B24C..B250).
 * arp_pre marks the (tone) track before this tick's note-ons, then the
 * real function is called, then our arpeggio clock. */
    .global arp_tick_stub
    .thumb_func
arp_tick_stub:
    push {r4, r5, r6, lr}
    mov  r5, r0
    mov  r6, r1
    bl   arp_pre
    mov  r0, r5
    mov  r1, r6
    ldr  r3, =0x0102BCED
    blx  r3
    mov  r0, r5
    mov  r1, r4
    bl   arp_tick
    pop  {r4, r5, r6, pc}
    .ltorg

/* 0x0102_6F60: "bl 0x0102_61B0" (r0 = 5) in the sequencer task,
 * loop 0x0102_6F5E..6F6E: one pass per 96th of a quarter note (flag 0x400),
 * 0x0102_61B0 relays to 0x6001_AA5C, which advances by r0 = 5 (in 480ths of a
 * quarter note) the scheduler 0x6031_10D8 (time at +4, read by the Roland
 * arpeggiator 0x6009_2AE2). The real function is called, then our clock.
 * The caller's r4, r5, r9 are preserved (AAPCS convention). */
    .global arp_clk_stub
    .thumb_func
arp_clk_stub:
    push {r4, lr}
    ldr  r3, =0x010261B1
    blx  r3
    bl   arp_clk
    pop  {r4, pc}
    .ltorg
