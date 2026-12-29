#!/usr/bin/env python3
"""Banc d'essai du mod arpège dans Unicorn, avec le vrai code Roland chargé
depuis la copie privée (jamais dans git) :

    python3 emu_test.py app1_main.bin ARP.PAT [ACCORD.PAT [mc107-0.pat [TONEEDIT.PAT]]]

Ce qui tourne en vrai code de l'officiel :
  - le lecteur de notes de la piste 0x0102_BCEC (appelé par notre relais du
    site 0x0102_B2F0, comme dans la boucle des ticks 0x0102_B21C) ;
  - la construction / libération des messages, l'aiguillage du bus
    0x0101_2E18 jusqu'à notre crochet dest 2 (0x0101_2E5C) ;
  - avec ACCORD.PAT : les relais d'émission du mod accord (dépliage de
    l'accord) entre le lecteur et le bus.
Simulés : la file du moteur de son 0x0100_FFE6 (on y relève les paquets),
la table des notes du lecteur (remplie comme le ferait 0x0102_B8F4), et les
réglages par piste : écrits directement dans le miroir du socle
(0x60FF_0000, te_shared.h). Le socle lui-même est testé dans
mods/toneedit/emu_test.py ; ici on vérifie qu'il s'applique avec ARP.PAT.

Les patchs sont appliqués comme mc-101-boot (CRC vérifiés) : mc107-0.pat
d'abord s'il est donné, puis ACCORD.PAT et ARP.PAT dans les deux ordres.
"""
import struct, sys, zlib, subprocess, os
from unicorn import *
from unicorn.arm_const import *

APP, ARP = sys.argv[1], sys.argv[2]
ACC = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] else None
MC107 = sys.argv[4] if len(sys.argv) > 4 and sys.argv[4] else None
TE = sys.argv[5] if len(sys.argv) > 5 and sys.argv[5] else None
CH = sys.argv[6] if len(sys.argv) > 6 and sys.argv[6] else None
HERE = os.path.dirname(os.path.abspath(__file__))

def syms(elf):
    out = {}
    for l in subprocess.run(['arm-none-eabi-nm', elf], capture_output=True, text=True, check=True).stdout.splitlines():
        p = l.split()
        if len(p) == 3: out[p[2]] = int(p[0], 16)
    return out
S = syms(os.path.join(HERE, 'arp.elf'))
SA = syms(os.path.join(HERE, '../accord/accord.elf')) if ACC else {}

def apply_pat(mu, path):
    pat = open(path, 'rb').read()
    assert pat[:4] == b'MC1P'
    n, = struct.unpack_from('<H', pat, 6); body = pat[16:]
    assert zlib.crc32(body) & 0xFFFFFFFF == struct.unpack_from('<I', pat, 12)[0]
    o = 0; ops = []
    for _ in range(n):
        a, l, k = struct.unpack_from('<IHH', body, o); o += 8
        if k == 0:
            crc, = struct.unpack_from('<I', body, o); o += 4
            cur = bytes(mu.mem_read(a, l))
            assert zlib.crc32(cur) & 0xFFFFFFFF == crc, f'{os.path.basename(path)} : CRC faux en {a:#x}'
            ops.append((a, body[o:o + l])); o += l
        elif k == 2:
            ops.append((a, bytes([body[o]]) * l)); o += 4
        elif k == 3:
            ops.append((a, body[o:o + l])); o += l
        else:
            raise SystemExit(f'type {k} inattendu')
    for a, d in ops: mu.mem_write(a, d)
    return n

def new_machine(order):
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    mu.mem_map(0x01000000, 0x60000)
    mu.mem_map(0x20000000, 0x80000)
    mu.mem_map(0x60000000, 0x01000000)
    mu.mem_map(0x61800000, 0x10000)
    mu.mem_map(0x61990000, 0x10000)
    mu.mem_write(0x60000000, open(APP, 'rb').read())
    if MC107: apply_pat(mu, MC107)
    for p in order: apply_pat(mu, p)
    # copie ITCM (table 0x602C_9924), zone code seulement, sans 0x0104_3100+
    img = bytes(mu.mem_read(0x60312B9C, 0x42CA0)); mu.mem_write(0x01000400, img)
    return mu

# --- simulations ----------------------------------------------------------------
class Sim:
    def __init__(s, mu):
        s.mu = mu; s.out = []; s.tick = 0
        s.params = {(3, 0): 0, (3, 0xCA): 0, (5, 0x335): 0, (5, 0x336): 3,
                    (5, 0x337): 0, (5, 0x339): 0}
        s.sets = []; s.calls = []
        s.chords = {3: [60, 64, 67, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF]}
        for a in (0x0100FFE6, 0x6009CB2C, 0x6009CB9C, 0x60099ED8, 0x600998E0,
                  0x01018A28, 0x01018A40, 0x01018A4E):
            mu.hook_add(UC_HOOK_CODE, s.hook, begin=a, end=a)
    def ret(s, uc, val=None):
        if val is not None: uc.reg_write(UC_ARM_REG_R0, val & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
    def hook(s, uc, addr, size, _):
        r = lambda x: uc.reg_read(x)
        sg = lambda v: v - (1 << 32) if v & 0x80000000 else v
        if addr == 0x0100FFE6:                       # file du moteur de son
            pkt = bytes(uc.mem_read(r(UC_ARM_REG_R1), 4))
            s.out.append((s.tick, pkt)); s.ret(uc, 1)
        elif addr == 0x6009CB2C:
            s.ret(uc, s.params.get((r(UC_ARM_REG_R0), r(UC_ARM_REG_R1)), 0))
        elif addr == 0x6009CB9C:
            k = (r(UC_ARM_REG_R0), r(UC_ARM_REG_R1)); v = sg(r(UC_ARM_REG_R2))
            s.params[k] = v; s.sets.append((k, v)); s.ret(uc)
        elif addr == 0x60099ED8:
            s.calls.append(('arp_sw', r(UC_ARM_REG_R1))); s.ret(uc)
        elif addr == 0x600998E0:
            s.calls.append(('arp_apply',)); s.ret(uc)
        elif addr in (0x01018A28, 0x01018A40): s.ret(uc)        # accès params accord
        elif addr == 0x01018A4E:
            pid = r(UC_ARM_REG_R1) - 0x343
            s.ret(uc, s.chords.get(pid // 8, [0xFF] * 8)[pid % 8])

STOP = 0x60FF8000
SP0 = 0x2007F000
def bl_target(mu, site):
    hw1, hw2 = struct.unpack('<HH', bytes(mu.mem_read(site, 4)))
    s = (hw1 >> 10) & 1; j1 = (hw2 >> 13) & 1; j2 = (hw2 >> 11) & 1
    i1 = ~(j1 ^ s) & 1; i2 = ~(j2 ^ s) & 1
    off = (s << 24) | (i1 << 23) | (i2 << 22) | ((hw1 & 0x3FF) << 12) | ((hw2 & 0x7FF) << 1)
    if s: off -= 1 << 25
    return site + 4 + off

def call_site(mu, site, regs, stack=b''):
    """Exécute la cible du bl (patché) du site, s'arrête au retour."""
    mu.mem_write(STOP, b'\xfe\xe7')
    sp = SP0 - len(stack) - 64; mu.mem_write(sp, stack + b'\0' * 64)
    for k, v in regs.items(): mu.reg_write(k, v & 0xFFFFFFFF)
    mu.reg_write(UC_ARM_REG_SP, sp)
    mu.reg_write(UC_ARM_REG_LR, STOP | 1)
    mu.emu_start(bl_target(mu, site) | 1, STOP, count=2_000_000)
    return mu.reg_read(UC_ARM_REG_R0)

# --- lecteur de notes simulé (table 128 × 12 o, champs vus dans 0x0102_BCEC) ---
P_BASE = 0x60900000                      # objet piste P ; lecteur = P + 0x6C
def ply(t): return P_BASE + t * 0x1000 + 0x6C
def trk(t): return P_BASE + t * 0x1000
TPS = 24                                 # 1/16 : 24 ticks par pas (96 par noire)
NOFF = 0x7FFF                            # fin hors de ce pas

def setup_player(mu, t):
    mu.mem_write(trk(t), b'\0' * 0x6C)
    e = bytearray(128 * 12 + 8)
    for i in range(128):
        o = i * 12
        e[o + 6] = 0
        struct.pack_into('<hhh', e, o + 10, -1, -1, -1)
    e[0] = t                              # +0 canal (= piste)
    struct.pack_into('<h', e, 2, 0)       # +2 transposition
    mu.mem_write(ply(t), bytes(e))

def run(sim, notes, ticks, tracks=(0,), on_tick=None):
    """notes = [(piste, note, vél, début, fin)] en ticks absolus. Avant chaque
    tick, on remplit la table comme le ferait le remplissage du pas, puis on
    appelle le site patché 0x0102_B2F0 pour chaque piste."""
    mu = sim.mu
    for T in range(ticks):
        sim.tick = T
        if on_tick: on_tick(T)
        loc = T % TPS
        for t in tracks:
            mu.mem_write(trk(t) + 0x34, struct.pack('<i', T))
            if loc == 0:
                for (tt, n, v, a, b) in notes:
                    if tt != t: continue
                    o = ply(t) + n * 12
                    if a // TPS == T // TPS:
                        mu.mem_write(o + 10, struct.pack('<h', a % TPS))
                        mu.mem_write(o + 16, bytes([v]))
                    if a // TPS <= T // TPS <= b // TPS and b > a:
                        mu.mem_write(o + 12, struct.pack('<h', b % TPS if b // TPS == T // TPS else NOFF))
            call_site(mu, 0x0102B2F0, {UC_ARM_REG_R0: ply(t), UC_ARM_REG_R1: loc,
                                        UC_ARM_REG_R4: trk(t)})

TE_SH = 0x60FF0000                       # miroir du socle (te_shared.h)
def set_track(sim, t, on=1, motif=0, var=3, oct=0, hold=0, gate=50):
    mu = sim.mu
    mu.mem_write(TE_SH, struct.pack('<I', 0x54454431))
    for i, v in enumerate((on, motif, var, oct, hold, gate)):
        mu.mem_write(TE_SH + 8 + 8 * i + t, struct.pack('<b', v))

def ev(sim):
    """[(tick, 'on'/'off', canal, note, vél)]"""
    r = []
    for T, p in sim.out:
        kind = 'on' if (p[1] & 0xF0) == 0x90 and p[3] else 'off'
        r.append((T, kind, p[1] & 0x0F, p[2], p[3] if kind == 'on' else 0))
    return r

def ons(sim, ch=0):
    return [(T, n) for T, k, c, n, v in ev(sim) if k == 'on' and c == ch]

def live(sim, t, note, vel, on):
    """Note jouée en direct (câble 1) postée sur le bus vers dest 2 (vrai
    aiguillage 0x0101_2E18 jusqu'à notre crochet)."""
    mu = sim.mu; msg = 0x2007E000
    pk = bytes([0x19, 0x90 | t, note, vel]) if on else bytes([0x18, 0x80 | t, note, 0])
    mu.mem_write(msg, pk + bytes([0, 0, 0, 3 << 1]))
    mu.mem_write(STOP, b'\xfe\xe7')
    mu.reg_write(UC_ARM_REG_R0, 2); mu.reg_write(UC_ARM_REG_R1, msg)
    mu.reg_write(UC_ARM_REG_SP, SP0); mu.reg_write(UC_ARM_REG_LR, STOP | 1)
    mu.emu_start(0x01012E18 | 1, STOP, count=100000)

def clocks(sim, n, keep=False):
    """n passages de l'horloge interne : site patché 0x0102_6F60 (r0 = 5),
    vraie avance de l'ordonnanceur 0x6001_AA5C puis notre horloge."""
    for _ in range(n):
        if not keep: sim.tick += 1
        call_site(sim.mu, 0x01026F60, {UC_ARM_REG_R0: 5})

def check(cond, msg, detail=None):
    if not cond:
        print('ÉCHEC :', msg)
        if detail is not None: print('   ', detail)
        sys.exit(1)
    print('OK', msg)

# =============================================================================
def scenarios(label, order):
    print(f'--- {label} ---')
    def fresh():
        mu = new_machine(order); sim = Sim(mu)
        for t in range(8): setup_player(mu, t)
        return sim
    with_acc = ACC in order

    # 1. note seule, 1/16, gate 50 %, 4 pas
    sim = fresh(); set_track(sim, 0)
    run(sim, [(0, 60, 100, 0, 96)], 110)
    e = ev(sim)
    exp = []
    for k in range(4): exp += [(24 * k, 'on', 0, 60, 100), (24 * k + 12, 'off', 0, 60, 0)]
    check(e == exp, 'note seule : répétée tous les 1/16, gate 50 %, rien après la fin', e)

    # 2. trois notes dans le pas, UP / DOWN / UP&DOWN
    for motif, name, seq in ((0, 'UP', [60, 64, 67, 60, 64, 67, 60, 64]),
                             (1, 'DOWN', [67, 64, 60, 67, 64, 60, 67, 64]),
                             (2, 'UP&DOWN', [60, 64, 67, 64, 60, 64, 67, 64])):
        sim = fresh(); set_track(sim, 0, motif=motif)
        run(sim, [(0, n, 90, 0, 192) for n in (67, 60, 64)], 200)
        check([n for T, n in ons(sim)] == seq and [T for T, n in ons(sim)] == list(range(0, 192, 24)),
              f'3 notes du pas en {name}', ons(sim))
    # NOTE ORDER : ordre d'arrivée dans le pas (ordre des emplacements du lecteur)
    sim = fresh(); set_track(sim, 0, motif=4)
    run(sim, [(0, 64, 90, 0, 48), (0, 60, 90, 48, 96)], 100)
    check([n for T, n in ons(sim)] == [64, 64, 60, 60], 'NOTE ORDER suit les notes tenues', ons(sim))

    # 3. octave +1 et -1
    sim = fresh(); set_track(sim, 0, oct=1)
    run(sim, [(0, 60, 90, 0, 96), (0, 64, 90, 0, 96)], 100)
    check([n for T, n in ons(sim)] == [60, 64, 72, 76], 'OCTAVE +1', ons(sim))
    sim = fresh(); set_track(sim, 0, oct=-1)
    run(sim, [(0, 60, 90, 0, 96), (0, 64, 90, 0, 96)], 100)
    check([n for T, n in ons(sim)] == [48, 52, 60, 64], 'OCTAVE -1', ons(sim))

    # 4. vitesses : 1/8 (var 1), 1/4T (var 2), 1/32 (var 5)
    for var, r in ((1, 48), (2, 64), (5, 12), (0, 96)):
        sim = fresh(); set_track(sim, 0, var=var)
        run(sim, [(0, 60, 90, 0, 192)], 200)
        check([T for T, n in ons(sim)] == list(range(0, 192, r)), f'VARIATION {var} : un pas tous les {r} ticks', ons(sim))

    # 5. x2 (1/16x2 = var 9) : deux notes à la fois
    sim = fresh(); set_track(sim, 0, var=9)
    run(sim, [(0, n, 90, 0, 48) for n in (60, 64, 67)], 50)
    check(ons(sim) == [(0, 60), (0, 64), (24, 67), (24, 60)], '1/16x2 : deux notes par pas', ons(sim))

    # 6. CHORD : toutes les notes ensemble à chaque pas ; GLISSANDO
    sim = fresh(); set_track(sim, 0, motif=6)
    run(sim, [(0, n, 90, 0, 48) for n in (60, 64, 67)], 50)
    check(ons(sim) == [(0, 60), (0, 64), (0, 67), (24, 60), (24, 64), (24, 67)], 'CHORD', ons(sim))
    sim = fresh(); set_track(sim, 0, motif=5, var=5)
    run(sim, [(0, 60, 90, 0, 96), (0, 63, 90, 0, 96)], 96)
    check([n for T, n in ons(sim)] == [60, 61, 62, 63, 62, 61, 60, 61], 'GLISSANDO aller-retour', ons(sim))

    # 7. gate 100 % : note-off et note-on au même tick, off d'abord
    sim = fresh(); set_track(sim, 0, gate=100)
    run(sim, [(0, 60, 90, 0, 48), (0, 64, 90, 0, 48)], 60)
    e = ev(sim)
    check(e[:4] == [(0, 'on', 0, 60, 90), (24, 'off', 0, 60, 0), (24, 'on', 0, 64, 90), (48, 'off', 0, 64, 0)],
          'GATE 100 % : notes liées, note-off avant le note-on', e)

    # 8. notes qui se chevauchent d'un pas à l'autre
    sim = fresh(); set_track(sim, 0)
    run(sim, [(0, 60, 90, 0, 48), (0, 67, 90, 24, 96)], 100)
    check([n for T, n in ons(sim)] == [60, 67, 67, 67], 'notes qui se chevauchent : 67 rejoint l\'arpège, 60 en sort à sa fin', ons(sim))

    # 9. piste ARP OFF inchangée (piste 1), deux pistes ON indépendantes
    sim = fresh(); set_track(sim, 0); set_track(sim, 2, motif=1, var=1)
    run(sim, [(0, 60, 90, 0, 48), (1, 50, 70, 0, 30), (2, 40, 80, 0, 96), (2, 43, 80, 0, 96)], 100, tracks=(0, 1, 2))
    e1 = [x for x in ev(sim) if x[2] == 1]
    check(e1 == [(0, 'on', 1, 50, 70), (30, 'off', 1, 50, 0)], 'piste ARP OFF : notes du séquenceur telles quelles', e1)
    check(ons(sim, 2) == [(0, 43), (48, 40)] and ons(sim, 0) == [(0, 60), (24, 60)],
          'deux pistes ARP ON, chacune ses réglages', (ons(sim, 0), ons(sim, 2)))

    # 10. ARP allumé pendant une note : sa note-off passe (pas de note bloquée)
    sim = fresh()
    run(sim, [(0, 60, 90, 0, 40)], 50, on_tick=lambda T: set_track(sim, 0) if T == 10 else None)
    e = ev(sim)
    check(e == [(0, 'on', 0, 60, 90), (40, 'off', 0, 60, 0)], 'ARP ON en cours de note : la note normale s\'éteint', e)
    # ARP éteint pendant l'arpège : note de l'arpège coupée, la suite joue normalement
    sim = fresh(); set_track(sim, 0, gate=100)
    run(sim, [(0, 60, 90, 0, 40), (0, 62, 90, 48, 60)], 70,
        on_tick=lambda T: set_track(sim, 0, on=0) if T == 30 else None)
    e = ev(sim)
    check(e == [(0, 'on', 0, 60, 90), (24, 'off', 0, 60, 0), (24, 'on', 0, 60, 90), (30, 'off', 0, 60, 0),
                (48, 'on', 0, 62, 90), (60, 'off', 0, 62, 0)], 'ARP OFF en cours : arpège coupé, notes normales ensuite', e)

    # 11. arrêt (fin forcée au tick 0 : note-off de toutes les notes, 0x0102_BD7E)
    sim = fresh(); set_track(sim, 0, gate=100)
    run(sim, [(0, 60, 90, 0, 0x7FFF)], 24 + 30)   # fin jamais atteinte -> NOFF
    # simulation de l'arrêt : le lecteur envoie le note-off de la note tenue
    mu = sim.mu
    mu.mem_write(ply(0) + 60 * 12 + 12, struct.pack('<h', -1))
    sim.tick = 999
    call_site(mu, 0x0102B2F0, {UC_ARM_REG_R0: ply(0), UC_ARM_REG_R1: 0, UC_ARM_REG_R4: trk(0)})
    e = ev(sim)
    check(e[-1] == (999, 'off', 0, 60, 0) and sum(1 for x in e if x[1] == 'on') == sum(1 for x in e if x[1] == 'off'),
          'arrêt : la note de l\'arpège s\'éteint aussitôt, aucune note bloquée', e[-3:])

    # 11b. compteur de ticks remis à zéro (relance) : l'arpège repart aussitôt
    sim = fresh(); set_track(sim, 0)
    run(sim, [(0, 60, 90, 0, 0x7FFF)], 60)
    n0 = len(ons(sim)); sim.out.clear()
    run(sim, [], 30)                      # le tick repart de 0, note toujours tenue
    check([T for T, n in ons(sim)] == [0, 24], 'relance (tick remis à 0) : l\'arpège repart sur la grille', ons(sim))

    # 11c. piste drum (type 2, 0x0102_CAFC) : rien n'est détourné
    sim = fresh(); set_track(sim, 5)
    mu = sim.mu
    mu.mem_write(0x61991810 + 5 * 256 + 0x204, bytes([2]))
    msg = 0x2007E000
    mu.mem_write(msg, bytes([0x89, 0x95, 36, 100, 0, 0, 0, 3 << 1]))
    mu.mem_write(STOP, b'\xfe\xe7')
    mu.reg_write(UC_ARM_REG_R0, 2); mu.reg_write(UC_ARM_REG_R1, msg)
    mu.reg_write(UC_ARM_REG_SP, SP0); mu.reg_write(UC_ARM_REG_LR, STOP | 1)
    mu.emu_start(0x01012E18 | 1, STOP, count=100000)
    check(sim.out == [(0, bytes([0x89, 0x95, 36, 100]))], 'piste drum avec ARP ON : notes intactes', sim.out)

    # 12. note accord du mod 2
    sim = fresh(); set_track(sim, 0)
    if with_acc:
        sim.mu.mem_write(SA['play_mark'] + 0 * 128 + 62, bytes([4]))      # note 62 = accord du pad 3
    run(sim, [(0, 62, 100, 0, 96)], 100)
    seq = [n for T, n in ons(sim)]
    if with_acc:
        check(seq == [62, 66, 69, 62], 'note accord (mod 2) : l\'accord entier est arpégé (ré majeur)', ons(sim))
    else:
        check(seq == [62, 62, 62, 62], 'sans ACCORD.PAT : seule la fondamentale est arpégée', ons(sim))
    check(sum(1 for x in ev(sim) if x[1] == 'on') == sum(1 for x in ev(sim) if x[1] == 'off'), 'note accord : autant de note-off que de note-on')

    # 13. jeu en direct (pads, clavier : câble 1), séquenceur ARRÊTÉ :
    # l'horloge interne (site 0x0102_6F60, 1 appel par 96e de noire) mène
    sim = fresh(); set_track(sim, 0)
    live(sim, 0, 60, 100, True); live(sim, 0, 64, 100, True)
    check(sim.out == [], 'clavier, ARP ON : notes absorbées (pas de son direct)', sim.out)
    clocks(sim, 96)
    check(ons(sim) == [(1, 60), (25, 64), (49, 60), (73, 64)], 'clavier, séquenceur arrêté : arpège UP au 1/16', ons(sim))
    check(all(T - a == 12 for (a, n), (T, k, c, m, v) in zip(ons(sim), [x for x in ev(sim) if x[1] == 'off'])),
          'clavier : GATE 50 % (12 ticks)', ev(sim))
    live(sim, 0, 60, 0, False); live(sim, 0, 64, 0, False)
    n0 = len(sim.out); clocks(sim, 48)
    check(len(sim.out) - n0 <= 1 and sum(1 for x in ev(sim) if x[1] == 'on') == sum(1 for x in ev(sim) if x[1] == 'off'),
          'clavier relâché : l\'arpège s\'arrête, toutes les notes éteintes', ev(sim)[-3:])
    # HOLD : relâché, l'arpège continue ; la note suivante remplace l'ensemble
    sim = fresh(); set_track(sim, 0, hold=1)
    live(sim, 0, 60, 100, True); live(sim, 0, 67, 100, True)
    live(sim, 0, 60, 0, False); live(sim, 0, 67, 0, False)
    clocks(sim, 48)
    check([n for T, n in ons(sim)] == [60, 67], 'HOLD : l\'arpège continue après relâchement', ons(sim))
    live(sim, 0, 62, 100, True); live(sim, 0, 62, 0, False); sim.out.clear()
    clocks(sim, 48)
    check([n for T, n in ons(sim)] == [62, 62], 'HOLD : nouvelle note = nouvel ensemble', ons(sim))
    set_track(sim, 0, hold=0); clocks(sim, 30)
    check(sum(1 for x in ev(sim) if x[1] == 'on') == sum(1 for x in ev(sim) if x[1] == 'off') and
          ons(sim)[-1][0] < sim.tick - 20, 'HOLD coupé : l\'arpège s\'arrête', ev(sim)[-3:])
    # ARP OFF : le clavier passe tel quel
    sim = fresh(); set_track(sim, 0, on=0)
    live(sim, 0, 60, 100, True); clocks(sim, 30); live(sim, 0, 60, 0, False)
    check([p for T, p in sim.out] == [bytes([0x19, 0x90, 60, 100]), bytes([0x18, 0x80, 60, 0])],
          'clavier, ARP OFF : notes telles quelles', sim.out)
    # piste drum : le clavier passe tel quel
    sim = fresh(); set_track(sim, 5)
    sim.mu.mem_write(0x61991810 + 5 * 256 + 0x204, bytes([2]))
    live(sim, 5, 36, 100, True); clocks(sim, 30)
    check([p for T, p in sim.out] == [bytes([0x19, 0x95, 36, 100])], 'clavier, piste drum : note telle quelle', sim.out)
    # lecture en cours : le lecteur mène, l'horloge interne ne double pas
    sim = fresh(); set_track(sim, 0)
    run(sim, [(0, 60, 90, 0, 96)], 100, on_tick=lambda T: clocks(sim, 1, keep=True))
    check([T for T, n in ons(sim)] == [0, 24, 48, 72], 'lecture + horloge interne : un seul arpège, calé sur le lecteur', ons(sim))

    # 14. sans le socle (miroir invalide) : aucune piste n'arpège
    sim = fresh(); set_track(sim, 0)
    sim.mu.mem_write(TE_SH, struct.pack('<I', 0))
    run(sim, [(0, 60, 90, 0, 48)], 60)
    check(ev(sim) == [(0, 'on', 0, 60, 90), (48, 'off', 0, 60, 0)], 'sans TONEEDIT.PAT : ARP OFF partout', ev(sim))

    # 15. réglage changé dans le miroir pendant la lecture : suivi aussitôt
    sim = fresh(); set_track(sim, 1, var=3)
    run(sim, [(1, n, 90, 0, 96) for n in (60, 64)], 100, tracks=(1,),
        on_tick=lambda T: set_track(sim, 1, motif=1, var=1) if T == 1 else None)
    check(ons(sim, 1) == [(0, 60), (48, 60)], 'réglages du miroir suivis en direct (DOWN 1/8)', ons(sim, 1))

def alone(label, order):
    # sans le socle, les notes ne passent plus par ARP.PAT (le crochet de
    # dest 2 est au socle) : elles vont au son telles quelles
    print(f'--- {label} ---')
    mu = new_machine(order); sim = Sim(mu)
    for t in range(8): setup_player(mu, t)
    set_track(sim, 0)
    run(sim, [(0, 60, 90, 0, 48)], 60)
    check(ev(sim) == [(0, 'on', 0, 60, 90), (48, 'off', 0, 60, 0)], 'ARP.PAT sans socle : notes intactes', ev(sim))

if __name__ == '__main__':
    alone('ARP.PAT seul' + (' (+ mc107-0.pat)' if MC107 else ''), [ARP])
    assert TE, 'TONEEDIT.PAT requis (le socle tient l\'entrée des notes)'
    orders = [('TONEEDIT puis ARP', [TE, ARP]), ('ARP puis TONEEDIT', [ARP, TE])]
    if CH:
        orders += [('TONEEDIT, CHORD, ARP', [TE, CH, ARP]), ('ARP, CHORD, TONEEDIT', [ARP, CH, TE])]
    for label, order in orders:
        if MC107: label += ' (+ mc107-0.pat)'
        scenarios(label, order)
    print('TOUS LES TESTS PASSENT')
