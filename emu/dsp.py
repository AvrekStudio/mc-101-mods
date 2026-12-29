"""Sound DSP: its shared memory, seen by core 0 at 0x4110_0000.

The DSP itself does not exist here: we answer "done" to whatever core 0 waits for.
"""
from unicorn import UC_HOOK_MEM_WRITE
BASE, SIZE = 0x41100000, 0x100000
CTRL = 0x41100010                      # command; bit 31 = accepted, expected at 0x6005_0470
CMD = 0x41122000                       # requested job, 0 = none (0x0101_12B4)
STATUS = 0x41121028                    # answer: 0 / 1 in progress, 2 succeeded (0x0101_1366)


class Dsp:
    def __init__(s, vm):
        s.vm = vm; s.ctrl = []; s.jobs = []
        vm.mu.mem_map(BASE, SIZE)      # literals 0x6003_DF6C, 0x6005_0480
        vm.mu.hook_add(UC_HOOK_MEM_WRITE, s._ctrl, begin=CTRL, end=CTRL + 3)
        vm.mu.hook_add(UC_HOOK_MEM_WRITE, s._job, begin=CMD, end=CMD + 3)
    def _ctrl(s, uc, k, a, n, v, _):
        s.ctrl.append(v); s.vm.after(1000, lambda vm: vm.w32(CTRL, v | 1 << 31))
    def done(s, vm): vm.w32(STATUS, 2)
    def _job(s, uc, k, a, n, v, _):
        if v: s.jobs.append(v); s.vm.after(180_000, s.done)
        else: s.vm.after(1000, lambda vm: vm.w32(STATUS, 0))
