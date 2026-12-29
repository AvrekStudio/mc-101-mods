"""Cœur 1 (moteur de son) remplacé par un correspondant minimal.

Son code (idm1.bin / sdram1.bin, chargé par l'officiel en 0x0110_0000 et
0x6100_0000) n'est pas exécuté : il pilote un DSP inconnu. On répond juste ce
que le cœur 0 attend, et on note tout ce qu'il envoie : c'est la sortie réelle
de l'application vers le son.

Mémoire partagée 0xE004_3000 (fonctions ITCM 0x0102_4000..0x0102_4180) :
  +0x08 cœur 1 vivant, +0x20 file prête
  cœur 0 -> 1 : +0x0C écriture, +0x10 lecture, données +0x38  (64 mots)
  cœur 1 -> 0 : +0x24 écriture, +0x28 lecture, données +0x138 (64 mots), IRQ 6
Un mot = un paquet USB-MIDI de 4 octets.
"""
import struct
from unicorn import UC_HOOK_MEM_WRITE

SH = 0xE0043000
CONSOLE = 0x01180000                   # hors de tout ce qu'utilise l'officiel
IRQ_FROM_CORE1 = 6                     # vecteur 0x0101_0E93


class Core1:
    def __init__(s, vm):
        s.vm = vm; s.sent = []          # [(cycle, paquet)]
        s.on_packet = None; s.blocks = []  # [(cycle, n° de tampon, contenu)]
        # Trois tampons de 0x90 octets en +0x244, drapeaux « occupé » en +0x238
        # (réservés en 0x6009_6510) : le cœur 1 les rend après lecture.
        # Même principe en 0x4004_8000 et 0x4004_8128 : 2 drapeaux puis 2 tampons (0x6003_CABA).
        for g in (0x40048000, 0x40048128):
            for i in (0, 1):
                vm.wr[g + 4 * i] = lambda v, g=g, i=i: v and vm.after(180_000, lambda vm: s._free2(g, i))
        vm.mu.hook_add(UC_HOOK_MEM_WRITE, s._slot, begin=SH + 0x238, end=SH + 0x243)
        # lancement : 0x0101_0E10 écrit 1 en 0x4005_1054
        vm.wr[0x40051054] = lambda v: v & 1 and vm.after(180_000, s.boot)
        vm.mu.hook_add(UC_HOOK_MEM_WRITE, s._wr, begin=SH + 0x0C, end=SH + 0x0F)
    def boot(s, vm):
        # +0 / +4 : console de mise au point du cœur 1 (24 lignes de 50, lues en 0x6001_E864)
        vm.w32(SH, CONSOLE); vm.w32(SH + 4, CONSOLE + 0x800)
        vm.w32(SH + 8, 1); vm.w32(SH + 0x20, 1)
        # « démarré » : quartet bas 1, 2e octet 0x40 (test 0x0101_0EB4..0ECC)
        s.send(bytes([0x01, 0x40, 0, 0]))
    def send(s, pkt):
        vm = s.vm; w = vm.u32(SH + 0x24)
        vm.mu.mem_write(SH + 0x138 + 4 * w, pkt); vm.w32(SH + 0x24, w + 1 & 63); vm.irq(IRQ_FROM_CORE1)
    def _wr(s, uc, kind, addr, size, value, _):
        r = s.vm.u32(SH + 0x10)         # tout ce qui précède `value` est posé
        while r != value & 63:
            p = s.vm.mem(SH + 0x38 + 4 * r, 4); s.sent.append((s.vm.cycles, p))
            # 01 48 n 0 : travail confié au DSP (chargement 0x6002_1A0C, 0x6002_1A84), réponse attendue en 0x0101_1360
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
