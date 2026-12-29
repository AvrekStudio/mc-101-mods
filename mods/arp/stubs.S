/* Relais assembleur. */
    .syntax unified
    .thumb
    .text

/* 0x0102_B2F0 : « bl 0x0102_BCEC » dans la boucle des ticks de la piste
 * (0x0102_B21C). r0 = lecteur de notes (P + 0x6C, octet 0 = canal),
 * r1 = tick dans le pas, r4 = objet piste P (callee-saved, intact ;
 * [P + 0x34] = compteur de ticks depuis le départ, 0x0102_B24C..B250).
 * arp_pre marque la piste (tone) avant les note-on de ce tick, puis on
 * appelle la vraie fonction, puis notre horloge d'arpège. */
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

/* 0x0102_6F60 : « bl 0x0102_61B0 » (r0 = 5) dans la tâche du séquenceur,
 * boucle 0x0102_6F5E..6F6E : un passage par 96e de noire (drapeau 0x400),
 * 0x0102_61B0 relaie vers 0x6001_AA5C, qui avance de r0 = 5 (en 480e de
 * noire) l'ordonnanceur 0x6031_10D8 (heure en +4, lue par l'arpégiateur
 * Roland 0x6009_2AE2). On appelle la vraie fonction puis notre horloge.
 * r4, r5, r9 de l'appelant sont préservés (convention AAPCS). */
    .global arp_clk_stub
    .thumb_func
arp_clk_stub:
    push {r4, lr}
    ldr  r3, =0x010261B1
    blx  r3
    bl   arp_clk
    pop  {r4, pc}
    .ltorg
