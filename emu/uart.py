"""Serial links of the chip (those the firmware opens in UART mode).

Channel n: registers at 0x4002_1000 + n * 0x400 (n < 10), read in the official
driver, interrupt routine 0x0102_41B4 and transmission 0x0102_423E:
  +0x04 error status (bits 11 to 13)     +0x08 data (read / write)
  +0x14 command; when read, bit 10 = room to transmit
  +0x18 bits 8 to 15 = number of received bytes waiting
Receive interrupt: 24 + 4n for n < 2, 193 + 4n after that (same routine,
channel number computed back).

Channel 4 = front panel processor (buttons, pads, wheel, LEDs): see panel.py.
Channel 7 = screen, handled by mc101vm.Lcd.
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
        """Bytes arrive on the link."""
        s.rx.extend(data); s.vm.irq(s.irq)
