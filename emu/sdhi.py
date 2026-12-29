"""SD controller (Renesas SDHI, 0x4000_5000) and its card, in memory.

Registers: SD driver of mc-101-boot, proven on the machine. IRQ 47 (handler 0x0100_36BC
installed by the official driver). Bits at 1 in +0x40 / +0x44 = masked cause.
DMA transfer: data goes through +0x60 when bit 1 of +0x1B0 is set.
"""
import struct
BASE = 0x40005000
RESP_END, ACC_END, CD = 1 << 0, 1 << 2, 1 << 5       # +0x38; bit 7 = protected card (0x0100_361C)
CMD_TO, BRE, BWE = 1 << 6, 1 << 8, 1 << 9
DMA_PORT = 0x40003000                  # 32-bit data port of the official driver (structure 0x6031_10E4)
IRQ = 47                               # handler 0x0100_36BC, installed at 0x0100_3CF8


class Card:
    """SDHC card: a writable disk image."""
    def __init__(s, image): s.data = bytearray(image); s.data += bytes(-len(s.data) % (512 * 1024))
    def csd(s):
        c = len(s.data) // (512 * 1024) - 1       # version 2.0, size in units of 512 KiB
        return int.from_bytes(bytes([0x40, 0x0E, 0, 0x32, 0x5B, 0x59, 0, c >> 16, c >> 8 & 255, c & 255,
                                     0x7F, 0x80, 0x0A, 0x40, 0, 1]), 'big')
    CID = int.from_bytes(b'\x03SDEMU01' + bytes([0x10, 0, 0, 0, 1, 1, 0x4C, 1]), 'big')


class Sdhi:
    def __init__(s, vm, card=None):
        s.vm = vm; s.card = card
        s.i1 = CD if card else 0; s.i2 = 1 << 7
        s.rsp = 0; s.buf = b''; s.left = 0; s.lba = 0; s.rd = s.wr = False; s.w = bytearray(); s.log = []; s.app = False
        r, w = vm.rd, vm.wr
        r[BASE + 0x38] = lambda: s.i1
        r[BASE + 0x3C] = lambda: s.i2
        w[BASE + 0x38] = s._ack1; w[BASE + 0x3C] = s._ack2
        for o in (0x40, 0x44): w[BASE + o] = lambda v: s._refresh()
        for i in range(8): r[BASE + 0x18 + 4 * i] = lambda i=i: s.rsp >> 16 * i & 0xFFFF
        w[BASE] = s._cmd
        r[BASE + 0x60] = lambda: struct.unpack('<H', s.pull(2))[0]
        w[BASE + 0x60] = lambda v: s.push(struct.pack('<H', v & 0xFFFF))
        # Registers with no effect here stay plain memory
        for o in (0x04, 0x08, 0x0C, 0x10, 0x14, 0x48, 0x4C, 0x50, 0x1B0, 0x1C0, 0x1E4, 0x1F0, 0x1F8, 0x200, 0x20C):
            w[BASE + o] = lambda v: None; r[BASE + o] = lambda a=BASE + o: vm.regs.get(a, 0)
        # +0x04: selected slot (bits 0..1) and number of slots, 0x400 expected at 0x0100_3662
        r[BASE + 0x04] = lambda: 0x400 | vm.regs.get(BASE + 0x04, 0) & 3
        vm.regs[BASE + 0x40] = 0x31D; vm.regs[BASE + 0x44] = 0x8B7F      # at power-on: everything masked
        vm.dma_dev[BASE + 0x60] = vm.dma_dev[DMA_PORT] = s
    def _reg(s, o): return s.vm.regs.get(BASE + o, 0)
    def _refresh(s):
        on = s.i1 & ~s._reg(0x40) & 0x1D or s.i2 & ~s._reg(0x44) & 0x37F
        if on: s.vm.irq(IRQ)
        else: s.vm.pending.discard(16 + IRQ)
    # Writing 0 clears a flag, 1 keeps it
    def _ack1(s, v): s.i1 &= v | CD; s._refresh()
    def _ack2(s, v): s.i2 &= v | 1 << 7; s._refresh()

    def _cmd(s, v):
        i = v & 63
        acmd = v >> 6 & 1 or s.app; s.app = i == 55   # after CMD55, the card reads an application command
        arg = s._reg(8) & 0xFFFF | (s._reg(12) & 0xFFFF) << 16
        s.log.append((s.vm.cycles, ('A' if acmd else '') + str(i), arg))
        n = s._reg(0x14) if s._reg(0x10) & 0x100 else 1
        s.vm.after(3000, lambda vm: s._done(i, acmd, arg, n))
    def _done(s, i, acmd, arg, n):
        c = s.card
        if not c or i in (5, 1): s.i2 |= CMD_TO; s._refresh(); return   # no card / SDIO or MMC card: silence
        s.rsp = 0x900; s.i1 |= RESP_END
        if acmd and i == 41: s.rsp = 0xC0FF8000
        elif i == 55: s.rsp = 0x920                # APP_CMD, ready
        elif i == 8: s.rsp = arg & 0xFFF
        elif i == 3: s.rsp = 0x1234 << 16 | 0x500
        elif i in (2, 10): s.rsp = c.CID >> 8
        elif i == 9: s.rsp = c.csd() >> 8
        elif acmd and i == 51: s._feed(bytes([2, 0x35, 0x80, 0, 0, 0, 0, 0]))
        elif acmd and i == 13: s._feed(bytes(64))
        elif i == 6 and not acmd: s._feed(bytes([0, 0x64, 0x80, 1] + [0x80, 1] * 5 + [0, 0, 1 if arg & 15 == 1 else 0] + [0] * 47))
        elif i in (17, 18): s.lba, s.left, s.rd = arg, n if i == 18 else 1, True; s._feed(s._sector())
        elif i in (24, 25): s.lba, s.left, s.wr = arg, n if i == 25 else 1, True; s.w = bytearray(); s.i2 |= BWE
        s._refresh(); s._dma()
    def _sector(s): return bytes(s.card.data[s.lba * 512:s.lba * 512 + 512]).ljust(512, b'\0')
    def _feed(s, d): s.buf = d; s.i2 |= BRE
    def _dma(s):
        for d in (s.vm.dma, s.vm.dma2): d.poll()
    def dma_ready(s): return bool(s.buf) or s.wr
    def dma_read(s, n): return s.pull(n)
    def dma_write(s, d): s.push(d)
    def pull(s, n):
        out = b''
        while len(out) < n and s.buf:
            k = n - len(out); out += s.buf[:k]; s.buf = s.buf[k:]
            if not s.buf:
                if s.rd: s.lba += 1; s.left -= 1
                if s.rd and s.left: s._feed(s._sector())
                else: s.rd = False; s.vm.after(500, s._end)
        s._refresh(); return out.ljust(n, b'\0')
    def push(s, d):
        s.w += d
        while s.wr and len(s.w) >= 512:
            s.card.data[s.lba * 512:s.lba * 512 + 512] = s.w[:512]; del s.w[:512]; s.lba += 1; s.left -= 1
            if s.left: s.i2 |= BWE
            else: s.wr = False; s.vm.after(500, s._end)
        s._refresh()
    def _end(s, vm): s.i1 |= ACC_END; s._refresh()
