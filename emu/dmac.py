"""SoC DMA controller (0x4000_1000 and 0x4003_0000), same layout as the
DMAC of the Fujitsu MB86R chips: channel n at base + 0x10 × (n + 1).

  +0 A: bit 31 run, 30 pause, 29 software start, 28..24 request
         source, 23..20 burst type, 19..16 block - 1, 15..0 count - 1
  +4 B: 29..28 mode, 27..26 width (0 byte, 1 halfword, 2 word), 25 fixed
         source, 24 fixed destination, 20 / 19 error / end interrupt,
         18..16 state (5 = finished normally)
  +8 source, +0xC destination (they advance during the transfer)
Verified in the official firmware: startup copy 0x6000_01BA (16-word bursts,
state 0x5_0000) and flash read 0x0102_484A (4- and 8-word bursts,
bits 19 / 20 cleared when the state is polled).
"""
BEATS = {0xA: 4, 0xB: 4, 0xC: 8, 0xD: 8, 0xE: 16, 0xF: 16}


class Dmac:
    DELAY = 2000                      # cycles, peripheral not modelled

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
        """Serves the waiting channels whose peripheral is ready."""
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
