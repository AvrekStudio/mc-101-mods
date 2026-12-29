"""Core 1 (sound engine) replaced by a minimal counterpart.

Its code (idm1.bin / sdram1.bin, loaded by the official firmware at 0x0110_0000 and
0x6100_0000) is not executed: it drives an unknown DSP. We only answer what
core 0 expects, and record everything it sends: this is the application's
real output to the sound.

Shared memory 0xE004_3000 (ITCM functions 0x0102_4000..0x0102_4180):
  +0x08 core 1 alive, +0x20 queue ready
  core 0 -> 1: +0x0C write, +0x10 read, data +0x38  (64 words)
  core 1 -> 0: +0x24 write, +0x28 read, data +0x138 (64 words), IRQ 6
One word = one 4-byte USB-MIDI packet.
"""
import struct
from unicorn import UC_HOOK_MEM_WRITE

SH = 0xE0043000
CONSOLE = 0x01180000                   # outside everything the official firmware uses
IRQ_FROM_CORE1 = 6                     # vector 0x0101_0E93


class Core1:
    def __init__(s, vm):
        s.vm = vm; s.sent = []          # [(cycle, packet)]
        s.on_packet = None; s.blocks = []  # [(cycle, buffer number, contents)]
        # Three 0x90-byte buffers at +0x244, "busy" flags at +0x238
        # (reserved at 0x6009_6510): core 1 gives them back after reading.
        # Same principle at 0x4004_8000 and 0x4004_8128: 2 flags then 2 buffers (0x6003_CABA).
        for g in (0x40048000, 0x40048128):
            for i in (0, 1):
                vm.wr[g + 4 * i] = lambda v, g=g, i=i: v and vm.after(180_000, lambda vm: s._free2(g, i))
        vm.mu.hook_add(UC_HOOK_MEM_WRITE, s._slot, begin=SH + 0x238, end=SH + 0x243)
        # start: 0x0101_0E10 writes 1 to 0x4005_1054
        vm.wr[0x40051054] = lambda v: v & 1 and vm.after(180_000, s.boot)
        vm.mu.hook_add(UC_HOOK_MEM_WRITE, s._wr, begin=SH + 0x0C, end=SH + 0x0F)
    def boot(s, vm):
        # +0 / +4: core 1 debug console (24 lines of 50, read at 0x6001_E864)
        vm.w32(SH, CONSOLE); vm.w32(SH + 4, CONSOLE + 0x800)
        vm.w32(SH + 8, 1); vm.w32(SH + 0x20, 1)
        # "started": low nibble 1, 2nd byte 0x40 (test 0x0101_0EB4..0ECC)
        s.send(bytes([0x01, 0x40, 0, 0]))
    def send(s, pkt):
        vm = s.vm; w = vm.u32(SH + 0x24)
        vm.mu.mem_write(SH + 0x138 + 4 * w, pkt); vm.w32(SH + 0x24, w + 1 & 63); vm.irq(IRQ_FROM_CORE1)
    def _wr(s, uc, kind, addr, size, value, _):
        r = s.vm.u32(SH + 0x10)         # everything before `value` is set
        while r != value & 63:
            p = s.vm.mem(SH + 0x38 + 4 * r, 4); s.sent.append((s.vm.cycles, p))
            # 01 48 n 0: job given to the DSP (loading 0x6002_1A0C, 0x6002_1A84), answer expected at 0x0101_1360
            if p[:2] == b'\x01\x48': s.vm.after(180_000, s.vm.dsp.done)
            if s.on_packet: s.on_packet(p)
            r = r + 1 & 63
        s.vm.w32(SH + 0x10, r)
    def _slot(s, uc, kind, addr, size, value, _):
        if value: s.vm.after(180_000, lambda vm, n=(addr - SH - 0x238) // 4: s._free(n))
    def _free(s, n):
        s.blocks.append((s.vm.cycles, n, s.vm.mem(SH + 0x244 + 0x90 * n, 0x90))); s.vm.w32(SH + 0x238 + 4 * n, 0)
    def _free2(s, g, i):
        s.blocks.append((s.vm.cycles, (g, i), s.vm.bus_read(g + 8 + 0x90 * i, 0x90))); s.vm.regs[g + 4 * i] = 0
