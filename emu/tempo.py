"""Horloge du tempo : temporisateur 0x4002_5080 (96 tops par noire).

Mise en route 0x0102_7D9C, réglage du tempo 0x0102_8054, interruption 163
(0x0102_78B8 : acquitte le bit 14 de +0x90 puis réécrit la période). Le calcul
de l'officiel (fréquence système / 2 000 000 × durée en µs) donne un compteur
à SYS_HZ / 2, soit 439 453 à 128 BPM = 4,88 ms.
"""
BASE, IRQ = 0x40025000, 163


class Tempo:
    def __init__(s, vm):
        s.vm = vm; s.tops = 0; s.on = False
        vm.wr[BASE + 0x80] = lambda v: None
        vm.wr[BASE + 0x88] = s._start
        vm.wr[BASE + 0x90] = lambda v: None
    def _start(s, v):
        if v and not s.on: s.on = True; s._arm()
        elif not v: s.on = False
    def _arm(s): s.vm.after(2 * max(1000, s.vm.regs.get(BASE + 0x80, 0)), s._top)
    def _top(s, vm):
        if s.on: s.tops += 1; vm.irq(IRQ); s._arm()
