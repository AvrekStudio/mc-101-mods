"""Façade de la MC-101 : un petit processeur à part, relié par la liaison série 4.

Son programme n'est pas exécuté : on parle à sa place. Trames de 4 octets,
premier octet 0x80 | type, les autres sur 7 bits (réception assemblée en
0x0101_3728, décodée en 0x0101_2F5C ; envoi depuis 0x600A_07B4..0x600A_0918).

façade -> cœur 0
  1 n            touche n relâchée         2 n              touche n appuyée
  3 n s q        molette n, pas signé = (s >> 3) << 4 | q
  4 n h l        potentiomètre n (7..10 : SOUND FILTER MOD FX ; 11 : tension de pile), valeur
                 0..255 = (h >> 2) << 7 | l
  7 n h l        pad n, brut               8 n h l          pad n, pression
  11 n           pad n relâché             12 n 0 v         pad n frappé, force v
  0 0x08 M m     version M.m               0 0x10 h l       révision
  0 0x38 0 0     « je suis là » (redémarrée par le cœur 0 après 3 s de silence, 0x0101_3826)
cœur 0 -> façade
  5 n c l        voyant n : couleur (c >> 3) & 7, intensité (c >> 6 & 1) << 7 | l
  6 n c l        voyant n, avec effet
  0 0x0C / 0x14  demande de version / de révision
"""
import struct

GPIO = 0x40026200                      # port p : +8p sortie, +8p+4 entrée (lecture bit à bit 0x6001_CB84)
PIN_RUN = 122                          # lu en 0x6001_AB08 ; à 0, l'officiel reprogramme la façade
PIN_SHIFT = 117                        # SHIFT, EXIT (122) et marche (25) sont câblés en direct (table 0x0104_307C), 1 au repos
PIN_POWER = 25                         # lu en 0x6001_AB34 ; à 0 pendant 0,5 s : extinction (tâche 0x6009_1FB4)
FW_IMAGE = 0x602F2469                  # programme de la façade embarqué ; version en +0x200 / +0x204 (0x6002_1C74)


class Panel:
    def __init__(s, vm, uart):
        s.vm = vm; s.uart = uart; s.buf = []; s.leds = {}; s.other = []
        uart.on_tx = s._tx
        s.pins = {PIN_RUN: 1, PIN_POWER: 1, PIN_SHIFT: 1}
        for p in range(8): vm.rd[GPIO + 8 * p + 4] = lambda p=p: sum(v << (n & 31) for n, v in s.pins.items() if n >> 5 == p)
        s.version, _, s.build = struct.unpack('<HHH', vm.mem(FW_IMAGE + 0x200, 6))   # sinon : reprogrammation
        vm.after(180_000 * 1000, s._alive)
    def _alive(s, vm):
        s.send(0, 0x38, 0, 0); vm.after(180_000 * 1000, s._alive)
    def send(s, op, a, b=0, c=0): s.uart.receive(bytes([0x80 | op, a, b, c]))
    def _tx(s, v):
        if v & 0x80: s.buf = []
        s.buf.append(v)
        if len(s.buf) != 4: return
        op, a, b, c = s.buf[0] & 0x1F, *s.buf[1:]
        if op in (5, 6): s.leds[a | (b & 3 if op == 6 else b & 7) << 7, b >> 3 & 7] = (b >> 6 & 1) << 7 | c
        elif op == 0 and a == 0x0C: s.send(0, 0x08, *divmod(s.version, 100))   # 0x6001_DDFA
        elif op == 0 and a == 0x14: s.send(0, 0x10, *divmod(s.build, 128))     # 0x6001_DDE2
        else: s.other.append(bytes(s.buf))

    # --- gestes ----------------------------------------------------------------------
    def down(s, n): s.send(2, n)
    def up(s, n): s.send(1, n)
    def turn(s, n, steps): s.send(3, n, (steps >> 4 & 15) << 3, steps & 15)
    def pot(s, n, v): s.send(4, n, v >> 7 << 2, v & 127)
    def pad_on(s, n, vel=100): s.send(12, n, 0, vel)
    def pad_off(s, n): s.send(11, n)
