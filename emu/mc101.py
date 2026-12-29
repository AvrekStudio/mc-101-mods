#!/usr/bin/env python3
"""Carte MC-101 : périphériques du SoC Roland BMC vus par l'application 1.82.

Chaque registre modélisé est déduit de l'usage qu'en fait le code officiel
(adresse citée). Ce qui n'est pas modélisé se comporte comme de la mémoire et
apparaît dans vm.unknown.
"""
import struct
import core1
import dmac
import dsp
import flash
import mc101vm as V
import panel
import sdhi
import tempo
import uart


# Registres d'état que l'officiel attend en boucle : « c'est prêt ».
READY = {
    0x4002601C: 1,          # horloge stable, attendu en 0x6001_C32A
}


# Noyau : micro T-Kernel 2.00.01 (chaîne présente dans l'image).
TK_CRE_TSK_OK = 0x01001EA8   # fin de tk_cre_tsk 0x0100_1DFC : r5 = T_CTSK, r4 = numéro ou erreur
CTX_TASK = 0x200003A4        # tâche en cours (bloc de contrôle), lu par PendSV 0x0100_5DE8
TCB0, TCB_SZ = 0x200139F8, 0x78   # littéral 0x0100_2260 ; écart relevé entre blocs libres


class MC101(V.VM):
    def __init__(s, app, pats=(), fw=(), card=None):
        super().__init__()
        s.load_app(app)
        for p in pats: s.apply_pat(p)
        # IRQ de fin de la voie n : 31 + n (0x0102_4912)
        s.dma = dmac.Dmac(s, 0x40001000, 31); s.dma2 = dmac.Dmac(s, 0x40030000)
        s.ram_like = [(0x40010000, 0x1000), (0x40064000, 0x12000), (0x40048000, 0x250)]
        for a, v in READY.items(): s.rd[a] = lambda v=v: v
        s.flash = flash.Flash(); s.spi = flash.HsSpi(s, 0x40004000, s.flash)
        s.flash2 = flash.Flash(); s.spi2 = flash.HsSpi(s, 0x40032000, s.flash2)
        s.rd[0x4010B000] = lambda: s.cycles & 0xFFFFFFFF      # compteur libre à SYS_HZ (0x6002_22D8)
        # Compteur libre à 5,625 MHz : l'officiel le divise par 5625 pour avoir des ms (0x6002_F502..F50C, délais des
        # travaux de fond). Sans lui, PROJECT NEW attendait pour toujours.
        s.rd[0x4003C018] = lambda: s.cycles // 32 & 0xFFFFFFFF
        # Contenu des flashs : {(n° de flash, adresse) : fichier de mise à jour}
        for (n, a), f in dict(fw).items(): (s.flash if n == 1 else s.flash2).load(a, open(f, 'rb').read())
        s.dsp = dsp.Dsp(s)
        s.uart = {ch: uart.Uart(s, ch) for ch in range(7)}
        s.sd = sdhi.Sdhi(s, card)
        s.tempo = tempo.Tempo(s)
        s.panel = panel.Panel(s, s.uart[4])
        s.core1 = core1.Core1(s)
        s.tcb = {}
        s.watch(TK_CRE_TSK_OK, s._new_task)
        # mc-101-boot saute au début de l'image, avec sa propre pile
        s.mu.reg_write(V.UC_ARM_REG_MSP, 0x01050800); s.pc = V.APP_BASE

    def bus_read(s, a, n):
        if V.PERIPH <= a < V.PERIPH + V.PERIPH_SZ:
            return b''.join(struct.pack('<I', s.regs.get(a + i, 0)) for i in range(0, n, 4))
        return s.mem(a, n)
    def bus_write(s, a, d):
        if V.PERIPH <= a < V.PERIPH + V.PERIPH_SZ:
            for i in range(0, len(d), 4): s.regs[a + i], = struct.unpack_from('<I', d, i)
        else: s.mu.mem_write(a, d)

    # --- tâches ---------------------------------------------------------------------
    def _new_task(s, _):
        tid, p = s.reg(V.UC_ARM_REG_R4), s.reg(V.UC_ARM_REG_R5)
        if tid & 0x80000000: s.tcb[f'échec {len(s.tcb)}'] = None; return
        w = struct.unpack('<5I', s.mem(p, 20))
        s.tcb[tid] = dict(entry=w[2] & ~1, pri=w[3], stack=w[4], lr=s.reg(V.UC_ARM_REG_LR) & ~1)
    def tcb_addr(s, tid): return TCB0 + (tid - 1) * TCB_SZ
    def backtrace(s, sp, n=8, depth=1024):
        """Adresses de retour plausibles trouvées dans la pile (après un bl / blx)."""
        out = []
        for i in range(0, depth, 4):
            v = s.u32(sp + i)
            if not v & 1 or not (0x01000400 < v < 0x01043800 or 0x60000000 < v < 0x60100000 or 0x60F80000 <= v < 0x61000000): continue
            h1, h2 = struct.unpack('<HH', s.mem(v - 5, 4))
            if (h1 & 0xF800 == 0xF000 and h2 & 0xD000 == 0xD000) or h2 & 0xFF87 == 0x4780: out.append(v - 1)
            if len(out) == n: break
        return out
    def tasks(s):
        """[(numéro, entrée, état, pc, pile d'appels)] ; état T-Kernel : 1 prête, 2 attente..."""
        r, cur = [], s.u32(CTX_TASK)
        for tid in sorted(t for t in s.tcb if isinstance(t, int)):
            t = s.tcb_addr(tid)
            if t == cur and not s.active: r.append((tid, s.tcb[tid]['entry'], 'en cours', s.pc, [])); continue
            sp = s.u32(t + 0x6C)
            if not sp: r.append((tid, s.tcb[tid]['entry'], '?', 0, [])); continue
            # contexte : r4-r11, lr du SVC, EXC_RETURN, puis trame matérielle
            r.append((tid, s.tcb[tid]['entry'], s.mem(t + 0x1C, 1)[0], s.u32(sp + 40 + 24), s.backtrace(sp + 40 + 20)))
        return r
