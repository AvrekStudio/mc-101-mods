"""MC-101 front panel: a separate small processor, connected through serial link 4.

Its program is not executed: we speak in its place. 4-byte frames, first byte
0x80 | type, the others on 7 bits (reception assembled at 0x0101_3728, decoded
at 0x0101_2F5C; transmission from 0x600A_07B4..0x600A_0918).

panel -> core 0
  1 n            button n released         2 n              button n pressed
  3 n s q        wheel n, signed step = (s >> 3) << 4 | q
  4 n h l        potentiometer n (7..10: SOUND FILTER MOD FX; 11: battery voltage), value
                 0..255 = (h >> 2) << 7 | l
  7 n h l        pad n, raw                8 n h l          pad n, pressure
  11 n           pad n released            12 n 0 v         pad n hit, force v
  0 0x08 M m     version M.m               0 0x10 h l       revision
  0 0x38 0 0     "I am here" (restarted by core 0 after 3 s of silence, 0x0101_3826)
core 0 -> panel
  5 n c l        LED n: colour (c >> 3) & 7, intensity (c >> 6 & 1) << 7 | l
  6 n c l        LED n, with effect
  0 0x0C / 0x14  version / revision request
"""
import struct

GPIO = 0x40026200                      # port p: +8p output, +8p+4 input (bit-by-bit read 0x6001_CB84)
PIN_RUN = 122                          # read at 0x6001_AB08; when 0, the official firmware reprograms the panel
PIN_SHIFT = 117                        # SHIFT, EXIT (122) and power (25) are wired directly (table 0x0104_307C), 1 at rest
PIN_POWER = 25                         # read at 0x6001_AB34; at 0 for 0.5 s: power-off (task 0x6009_1FB4)
FW_IMAGE = 0x602F2469                  # embedded panel program; version at +0x200 / +0x204 (0x6002_1C74)


class Panel:
    def __init__(s, vm, uart):
        s.vm = vm; s.uart = uart; s.buf = []; s.leds = {}; s.other = []
        uart.on_tx = s._tx
        s.pins = {PIN_RUN: 1, PIN_POWER: 1, PIN_SHIFT: 1}
        for p in range(8): vm.rd[GPIO + 8 * p + 4] = lambda p=p: sum(v << (n & 31) for n, v in s.pins.items() if n >> 5 == p)
        s.version, _, s.build = struct.unpack('<HHH', vm.mem(FW_IMAGE + 0x200, 6))   # otherwise: reprogramming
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

    # --- gestures --------------------------------------------------------------------
    def down(s, n): s.send(2, n)
    def up(s, n): s.send(1, n)
    def turn(s, n, steps): s.send(3, n, (steps >> 4 & 15) << 3, steps & 15)
    def pot(s, n, v): s.send(4, n, v >> 7 << 2, v & 127)
    def pad_on(s, n, vel=100): s.send(12, n, 0, vel)
    def pad_off(s, n): s.send(11, n)
