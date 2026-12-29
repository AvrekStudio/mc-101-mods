"""Liaisons série de la puce (celles que le firmware ouvre en mode UART).

Canal n : registres en 0x4002_1000 + n * 0x400 (n < 10), lus dans le pilote
officiel, routine d'interruption 0x0102_41B4 et envoi 0x0102_423E :
  +0x04 état des erreurs (bits 11 à 13)     +0x08 donnée (lecture / écriture)
  +0x14 commande ; en lecture, bit 10 = place pour émettre
  +0x18 bits 8 à 15 = nombre d'octets reçus en attente
Interruption de réception : 24 + 4n pour n < 2, 193 + 4n ensuite (même routine,
calcul inverse du numéro de canal).

Canal 4 = processeur de la façade (boutons, pads, molette, voyants) : voir panel.py.
Canal 7 = écran, traité par mc101vm.Lcd.
"""
import collections
BASE = 0x40021000

class Uart:
    def __init__(s, vm, ch):
        s.vm = vm; s.ch = ch; s.rx = collections.deque(); s.sent = []; s.on_tx = None
        s.irq = (24 if ch < 2 else 193) + 4 * ch
        b = BASE + ch * 0x400
        vm.rd[b + 0x04] = lambda: 0
        vm.rd[b + 0x08] = s._read
        vm.rd[b + 0x14] = lambda: vm.regs.get(b + 0x14, 0) | 1 << 10
        vm.rd[b + 0x18] = lambda: vm.regs.get(b + 0x18, 0) & 0xFF | min(len(s.rx), 16) << 8
        vm.wr[b + 0x08] = s._write
        for r in (0x04, 0x14, 0x18): vm.wr.setdefault(b + r, lambda v: None)
    def _read(s): return s.rx.popleft() if s.rx else 0
    def _write(s, v):
        s.sent.append((s.vm.cycles, v & 0xFF))
        if s.on_tx: s.on_tx(v & 0xFF)
    def receive(s, data):
        """Des octets arrivent sur la liaison."""
        s.rx.extend(data); s.vm.irq(s.irq)
