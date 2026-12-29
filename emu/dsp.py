"""DSP du son : sa mémoire partagée, vue du cœur 0 en 0x4110_0000.

Le DSP lui-même n'existe pas ici : on répond « fait » aux attentes du cœur 0.
"""
from unicorn import UC_HOOK_MEM_WRITE
BASE, SIZE = 0x41100000, 0x100000
CTRL = 0x41100010                      # commande ; bit 31 = acceptée, attendu en 0x6005_0470
CMD = 0x41122000                       # travail demandé, 0 = aucun (0x0101_12B4)
STATUS = 0x41121028                    # réponse : 0 / 1 en cours, 2 réussi (0x0101_1366)


class Dsp:
    def __init__(s, vm):
        s.vm = vm; s.ctrl = []; s.jobs = []
        vm.mu.mem_map(BASE, SIZE)      # littéraux 0x6003_DF6C, 0x6005_0480
        vm.mu.hook_add(UC_HOOK_MEM_WRITE, s._ctrl, begin=CTRL, end=CTRL + 3)
        vm.mu.hook_add(UC_HOOK_MEM_WRITE, s._job, begin=CMD, end=CMD + 3)
    def _ctrl(s, uc, k, a, n, v, _):
        s.ctrl.append(v); s.vm.after(1000, lambda vm: vm.w32(CTRL, v | 1 << 31))
    def done(s, vm): vm.w32(STATUS, 2)
    def _job(s, uc, k, a, n, v, _):
        if v: s.jobs.append(v); s.vm.after(180_000, s.done)
        else: s.vm.after(1000, lambda vm: vm.w32(STATUS, 0))
