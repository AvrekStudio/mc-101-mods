"""Flash série (Macronix 256 Mbit) et son contrôleur « HS-SPI » (0x4000_4000).

Contrôleur, d'après le pilote 0x6001_FBA0 / 0x6001_FE18 / ITCM 0x0102_42FC et
0x0102_43F0 (écritures par alias de bits, ex. +0x4C8/4 = bit n) :
  +0x14 bit 1 : octets partis, bit 6 : fin de trame     (0x6001_FE8C, 0x6001_FEAC)
  +0x20 bit 6 : fin de trame                            (0x6001_FC26)
  +0x38 octet 0 : départ, octet 1 : arrêt, octet 2 : boîtier choisi,
        octet 3 : sens (0 = les deux, 4 / 6 = lecture, 8 / 10 = écriture)
  +0x3C : octets de la trame - 1                        (0x6001_FBEC)
  +0x4C bit 10 : le contrôleur envoie lui-même la suite (0x6001_FAB6)
  +0x34 bit 1 : 1 = trame de longueur fixe, 0 = arrêt par le programme
  +0x40 bits 8..15 : octets reçus en attente            (0x0102_439E)
  +0x4C bits 11 et 12 : vider les files, +0x50 : envoi, +0x90 : réception
"""
import collections, struct

SIZE = 32 << 20
# Table SFDP publique du MX25L25635F (fiche technique Macronix).
SFDP = bytes.fromhex('5346445000010 1FF 0000010930 0000FF C200010460 0000FF'.replace(' ', '')).ljust(0x30, b'\xff') + \
    bytes.fromhex('E520F3FFFFFFFF0F44EB086B083B04BBFEFFFFFFFFFF00FFFFFF44EB0C200F5210D800FF')
ADDR4 = {0x13, 0x0C, 0x3C, 0xBC, 0x6C, 0xEC, 0x12, 0x3E, 0x21, 0x5C, 0xDC}
READ = {0x03: 0, 0x0B: 1, 0x5A: 1, 0x13: 0, 0x0C: 1}      # octets muets en mode simple


class Flash:
    def __init__(s, ident=b'\xc2\x20\x19'):
        s.data = bytearray(b'\xff') * SIZE
        s.id = ident; s.four = False; s.bank = 0; s.wel = False; s.log = collections.Counter(); s.dirty = set()
        s.tx = bytearray(); s.sr = 0x40                       # QE = 1
    def load(s, a, d):
        d = d.rstrip(b'\0\xff')           # le bourrage de fin recouvrirait les réglages (0x01FF_0000)
        s.data[a:a + len(d)] = d
    def begin(s): s.tx = bytearray()
    def _addr(s):
        n = 4 if s.four or s.tx[0] in ADDR4 else 3
        if s.tx[0] == 0x5A: n = 3
        return int.from_bytes(s.tx[1:1 + n], 'big') | (s.bank << 24 if n == 3 and s.tx[0] != 0x5A else 0), 1 + n
    def out(s, i, quad=False):
        """Octet reçu : i = rang dans la trame (sens double) ou, en lecture
        seule (quad = True), rang depuis la fin de l'en-tête."""
        if not s.tx: return 0xFF
        op = s.tx[0]; k = i if quad else i - 1
        if k < 0: return 0xFF
        if op in (0x9F, 0xAF): return s.id[k % 3]
        if op == 0x05: return s.sr | s.wel << 1
        if op == 0x15: return 0x07 | s.four << 5
        if op in (0x2B, 0x35, 0x70): return 0
        a, h = s._addr()
        if not quad: k = i - h - READ.get(op, 0)
        if k < 0: return 0xFF
        if op == 0x5A: return SFDP[a + k] if a + k < len(SFDP) else 0xFF
        if k == 0: s.log[(op, a)] += 1
        return s.data[(a + k) % SIZE]
    def end(s):
        if not s.tx: return
        op = s.tx[0]
        if op == 0x06: s.wel = True
        elif op == 0x04: s.wel = False
        elif op == 0xC5 and s.wel: s.bank = s.tx[1]; s.wel = False   # octet haut de l'adresse
        elif op == 0xB7: s.four = True
        elif op in (0xE9, 0x99): s.four = False
        elif op in (0x02, 0x38, 0x12, 0x3E) and s.wel:
            a, h = s._addr(); a %= SIZE
            for i, b in enumerate(s.tx[h:]):
                x = a & ~0xFF | (a + i) & 0xFF; s.data[x] &= b
            s.dirty.add(a >> 12); s.wel = False
        elif op in (0x20, 0x21, 0x52, 0x5C, 0xD8, 0xDC) and s.wel:
            n = {0x20: 0x1000, 0x21: 0x1000, 0x52: 0x8000, 0x5C: 0x8000}.get(op, 0x10000)
            a = s._addr()[0] % SIZE & ~(n - 1); s.data[a:a + n] = b'\xff' * n
            s.dirty.update(range(a >> 12, a + n >> 12)); s.wel = False
        elif op == 0x01 and s.wel: s.wel = False
        if op not in READ: s.log[('op', op)] += 1


class HsSpi:
    def __init__(s, vm, base, flash):
        s.vm, s.b, s.f = vm, base, flash
        s.rx = collections.deque(); s.txq = bytearray(); s.active = False; s.pos = s.rpos = 0; s.n = None
        vm.rd[base + 0x14] = lambda: 0x42
        vm.rd[base + 0x20] = lambda: 0x40
        vm.rd[base + 0x40] = s.level
        vm.rd[base + 0x90] = s.read
        vm.wr[base + 0x38] = s.ctl; vm.wr[base + 0x4C] = s.fifo; vm.wr[base + 0x50] = s.tx
        vm.wr[base + 0x34] = lambda v: [d.poll() for d in (vm.dma, vm.dma2)]   # bit 8 : demande de DMA
        vm.dma_dev[base + 0x90] = s
        for o in (0x3C, 0x28, 0x1C, 0x24, 0x18): vm.wr[base + o] = lambda v: None
    def _r(s, o): return s.vm.regs.get(s.b + o, 0)
    def _mode(s): return s._r(0x38) >> 24 & 0xF
    def _auto(s): return s.active and s.n is not None and s._mode() < 4 and s._r(0x4C) & 1 << 10
    def level(s):
        n = len(s.rx)
        if s._auto(): n += s.n - s.pos
        elif s.active and s._mode() in (4, 5, 6): n = 16
        return min(n, 16) << 8
    def fifo(s, v):
        if v & 1 << 11: s.rx.clear()
        if v & 1 << 12: s.txq.clear()
        s.vm.regs[s.b + 0x4C] = v & ~(3 << 11)
        s.pump()
    def ctl(s, v):
        s.vm.regs[s.b + 0x38] = v & ~1
        if v & 1:
            s.stop()
            s.active = True; s.pos = s.rpos = 0; s.f.begin()
            s.n = (s._r(0x3C) & 0xFFFF) + 1 if s._r(0x34) & 2 else None
        elif v & 0x100 and s.n is None: s.stop()
        s.pump()
    def stop(s):
        if s.active: s.pump(); s.active = False; s.f.end()
    def tx(s, v): s.txq.append(v & 0xFF); s.pump()
    def pump(s):
        while s.active and s.txq:
            b = s.txq.pop(0); s.f.tx.append(b); s.step()
    def step(s):
        if s._mode() < 4: s.rx.append(s.f.out(s.pos))
        s.pos += 1
        if s.n is not None and s.pos >= s.n and not s._auto(): s.active = False; s.f.end()
    def dma_ready(s): return s._r(0x34) & 0x100 and s.active
    def dma_read(s, n): return bytes(s.byte() for _ in range(n))
    def read(s):
        """Lecture du processeur : 1, 2 ou 4 octets selon +0x4C bits 8..9."""
        return int.from_bytes(bytes(s.byte() for _ in range((1, 2, 4, 4)[s._r(0x4C) >> 8 & 3])), 'little')
    def byte(s):
        if not s.rx and s._auto() and s.pos < s.n: s.step()   # octets muets envoyés par le contrôleur
        if s.rx: return s.rx.popleft()
        if s._mode() in (4, 5, 6):
            v = s.f.out(s.rpos, True); s.rpos += 1; return v
        return 0xFF
