"""Contrôleur DMA du SoC (0x4000_1000 et 0x4003_0000), même organisation que
le DMAC des puces Fujitsu MB86R : voie n en base + 0x10 × (n + 1).

  +0 A : bit 31 marche, 30 pause, 29 lancement par programme, 28..24 source de
         la demande, 23..20 type de rafale, 19..16 bloc - 1, 15..0 nombre - 1
  +4 B : 29..28 mode, 27..26 largeur (0 octet, 1 demi-mot, 2 mot), 25 source
         fixe, 24 destination fixe, 20 / 19 interruption erreur / fin,
         18..16 état (5 = fini normalement)
  +8 source, +0xC destination (avancent pendant le transfert)
Vérifié dans l'officiel : copie de démarrage 0x6000_01BA (rafales de 16 mots,
état 0x5_0000) et lecture de la flash 0x0102_484A (rafales de 4 et 8 mots,
bits 19 / 20 retirés quand l'état est lu en boucle).
"""
BEATS = {0xA: 4, 0xB: 4, 0xC: 8, 0xD: 8, 0xE: 16, 0xF: 16}


class Dmac:
    DELAY = 2000                      # cycles, périphérique non modélisé

    def __init__(s, vm, base, irq0=None):
        s.vm, s.base, s.irq0 = vm, base, irq0
        s.armed = set(); s.log = {}
        vm.wr[base] = lambda v: None
        for ch in range(8):
            b = base + 0x10 * (ch + 1)
            vm.wr[b] = lambda v, ch=ch: s.ctl(ch, v)
            for o in (4, 8, 12): vm.wr[b + o] = lambda v: None
    def ctl(s, ch, a):
        if not a & 1 << 31: s.armed.discard(ch); return
        if a & 1 << 29: s.go(ch); return
        s.armed.add(ch); s.poll(ch)
    def poll(s, ch=None):
        """Sert les voies en attente dont le périphérique est prêt."""
        for c in ([ch] if ch is not None else sorted(s.armed)):
            if c not in s.armed: continue
            b = s.base + 0x10 * (c + 1); r = s.vm.regs
            src, dst = r.get(b + 8, 0), r.get(b + 12, 0)
            dev = s.vm.dma_dev.get(src) or s.vm.dma_dev.get(dst)
            if dev is None:
                s.armed.discard(c); s.log[(c, src if src >> 28 == 4 else dst)] = r.get(b, 0)
                s.vm.after(s.DELAY, lambda vm, c=c: s.go(c))
            elif dev.dma_ready(): s.go(c)
    def go(s, ch):
        s.armed.discard(ch)
        vm = s.vm; b = s.base + 0x10 * (ch + 1); r = vm.regs
        a, c = r.get(b, 0), r.get(b + 4, 0)
        src, dst = r.get(b + 8, 0), r.get(b + 12, 0)
        w = 1 << (c >> 26 & 3)
        n = ((a & 0xFFFF) + 1) * BEATS.get(a >> 20 & 0xF, (a >> 16 & 0xF) + 1) * w
        if src in vm.dma_dev: d = vm.dma_dev[src].dma_read(n)
        elif c & 1 << 25: d = vm.bus_read(src & ~3, 4)[src & 3:][:w] * (n // w)
        else: d = vm.bus_read(src, n)
        if dst in vm.dma_dev: vm.dma_dev[dst].dma_write(d)
        elif c & 1 << 24: vm.bus_write(dst, d[-w:])
        else: vm.bus_write(dst, d)
        if not c & 1 << 25: r[b + 8] = src + n
        if not c & 1 << 24: r[b + 12] = dst + n
        r[b] = a & ~(1 << 31 | 1 << 29); r[b + 4] = c & ~(7 << 16) | 5 << 16
        if c & 1 << 19 and s.irq0 is not None: vm.irq(s.irq0 + ch)
