#!/usr/bin/env python3
"""Banc d'essai de CHORD.PAT dans Unicorn, avec le vrai code Roland chargé
depuis la copie privée (jamais dans git) :

    python3 emu_test.py app1_main.bin CHORD.PAT TONEEDIT.PAT ARP.PAT [mc107-0.pat]

Réutilise le banc d'ARP.PAT (mods/arp/emu_test.py) : vrai aiguillage du bus
0x0101_2E18 jusqu'au crochet du socle (dest 2), vrai lecteur de notes de la
piste 0x0102_BCEC, vraie horloge interne (site 0x0102_6F60) ; la file du son
0x0100_FFE6 est simulée (on y relève les paquets). Les réglages par piste
sont écrits dans le miroir du socle (0x60FF_0000, te_shared.h).
"""
import sys, os, struct
APP, CH, TE, ARP = sys.argv[1:5]
MC107 = sys.argv[5] if len(sys.argv) > 5 and sys.argv[5] else ''
HERE = os.path.dirname(os.path.abspath(__file__))
sys.argv = ['emu_test.py', APP, ARP, '', MC107, TE, CH]
sys.path.insert(0, os.path.join(HERE, '../arp'))
import emu_test as A

SH = 0x60FF0000
def set_chord(sim, t, on=1, iv=(0, 4, 7, 12), par_note={}):
    """iv pour toutes les hauteurs, sauf celles de par_note {hauteur: écarts}"""
    mu = sim.mu
    mu.mem_write(SH, struct.pack('<I', 0x54454431))
    mu.mem_write(SH + 56 + t, struct.pack('<b', on))
    mu.mem_write(SH + 64 + t, struct.pack('<b', len(iv)))
    for pc in range(12):
        v = tuple(par_note.get(pc, iv))
        mu.mem_write(SH + 72 + 48 * t + 4 * pc, struct.pack(f'<{len(v)}b', *v))

def notes(sim, kind, ch=0):
    return [n for T, k, c, n, v in A.ev(sim) if k == kind and c == ch]

def fresh(order):
    mu = A.new_machine(order); sim = A.Sim(mu)
    for t in range(8): A.setup_player(mu, t)
    return sim

def scenarios(label, order):
    print(f'--- {label} ---')
    check = A.check
    # 1. clavier, CHORD ON, sans ARP : l'accord complet, puis ses note-off
    sim = fresh(order); A.set_track(sim, 0, on=0); set_chord(sim, 0)
    A.live(sim, 0, 60, 100, True)
    check(notes(sim, 'on') == [60, 64, 67, 72] and all(v == 100 for T, k, c, n, v in A.ev(sim)),
          'clavier, CHORD ON : 60 -> 60 64 67 72, même vélocité', A.ev(sim))
    A.live(sim, 0, 60, 0, False)
    check(sorted(notes(sim, 'off')) == [60, 64, 67, 72], 'note-off : les 4 notes s\'éteignent', A.ev(sim))
    check([p[0] >> 4 for T, p in sim.out] == [1] * 8, 'câble d\'origine gardé (1 = jeu en direct)', sim.out)
    # 2. séquenceur (câble 8) : la note du pas = fondamentale
    sim = fresh(order); A.set_track(sim, 0, on=0); set_chord(sim, 0, iv=(0, 3, 7, 10))
    A.run(sim, [(0, 62, 90, 0, 48)], 60)
    check(A.ev(sim) == [(0, 'on', 0, 62, 90), (0, 'on', 0, 65, 90), (0, 'on', 0, 69, 90), (0, 'on', 0, 72, 90),
                        (48, 'off', 0, 62, 0), (48, 'off', 0, 65, 0), (48, 'off', 0, 69, 0), (48, 'off', 0, 72, 0)],
          'séquenceur : note du pas 62 -> accord, fin au même tick', A.ev(sim))
    # 3. CHORD OFF : la note seule
    sim = fresh(order); A.set_track(sim, 0, on=0); set_chord(sim, 0, on=0)
    A.live(sim, 0, 60, 100, True); A.live(sim, 0, 60, 0, False)
    check(notes(sim, 'on') == [60] and notes(sim, 'off') == [60], 'CHORD OFF : note seule', A.ev(sim))
    # 4. réglage changé pendant la note : la note-off éteint les notes de la note-on
    sim = fresh(order); A.set_track(sim, 0, on=0); set_chord(sim, 0)
    A.live(sim, 0, 60, 100, True)
    set_chord(sim, 0, iv=(0, 3, 7, 10))
    A.live(sim, 0, 60, 0, False)
    check(sorted(notes(sim, 'off')) == [60, 64, 67, 72], 'réglage changé : note-off = notes de la note-on', A.ev(sim))
    set_chord(sim, 0, on=0); sim.out.clear()
    A.live(sim, 0, 60, 100, True); A.live(sim, 0, 60, 0, False)
    check(notes(sim, 'on') == [60], 'CHORD coupé ensuite : note seule', A.ev(sim))
    # 5. deux accords qui partagent une note
    sim = fresh(order); A.set_track(sim, 0, on=0); set_chord(sim, 0, iv=(0, 4, 7, 7))
    A.live(sim, 0, 60, 100, True); A.live(sim, 0, 64, 100, True)
    check(notes(sim, 'on') == [60, 64, 67, 68, 71], 'accords 60 et 64 : 64 n\'est pas rejouée', A.ev(sim))
    A.live(sim, 0, 60, 0, False)
    check(sorted(notes(sim, 'off')) == [60, 67], 'fin de 60 : 64 reste (tenue par l\'accord de 64)', A.ev(sim))
    A.live(sim, 0, 64, 0, False)
    check(sorted(notes(sim, 'off')) == [60, 64, 67, 68, 71], 'fin de 64 : tout est éteint', A.ev(sim))
    # 6. piste drum : rien
    sim = fresh(order); set_chord(sim, 5)
    sim.mu.mem_write(0x61991810 + 5 * 256 + 0x204, bytes([2]))
    A.live(sim, 5, 36, 100, True)
    check(notes(sim, 'on', 5) == [36], 'piste drum : pas d\'accord', A.ev(sim))
    # 7. autre piste non touchée
    sim = fresh(order); A.set_track(sim, 1, on=0); set_chord(sim, 0); set_chord(sim, 1, on=0)
    A.live(sim, 1, 60, 100, True)
    check(notes(sim, 'on', 1) == [60], 'CHORD par piste : piste 2 non touchée', A.ev(sim))
    # 7 bis. l'accord dépend de la note jouée, 3 notes
    sim = fresh(order); A.set_track(sim, 0, on=0); set_chord(sim, 0, iv=(0, 4, 7), par_note={2: (0, 3, 7)})
    A.live(sim, 0, 60, 100, True); A.live(sim, 0, 60, 0, False); A.live(sim, 0, 62, 100, True); A.live(sim, 0, 62, 0, False)
    check(notes(sim, 'on') == [60, 64, 67, 62, 65, 69] and sorted(notes(sim, 'off')) == [60, 62, 64, 65, 67, 69],
          'accord par hauteur : 60 -> C majeur, 62 -> D mineur, 3 notes', A.ev(sim))
    if ARP not in order: return
    # 8. CHORD + ARP : l'ARP arpège l'accord entier (clavier, séquenceur arrêté)
    sim = fresh(order); A.set_track(sim, 0); set_chord(sim, 0)
    A.live(sim, 0, 60, 100, True)
    check(sim.out == [], 'CHORD + ARP : rien de direct, tout part à l\'arpège')
    A.clocks(sim, 120)
    check([n for T, n in A.ons(sim)] == [60, 64, 67, 72, 60], 'CHORD + ARP : arpège UP de l\'accord 60 64 67 72', A.ons(sim))
    A.live(sim, 0, 60, 0, False); A.clocks(sim, 30)
    on = sum(1 for x in A.ev(sim) if x[1] == 'on'); off = sum(1 for x in A.ev(sim) if x[1] == 'off')
    check(on == off, 'CHORD + ARP : relâché, aucune note bloquée', A.ev(sim)[-4:])
    # 9. CHORD + ARP, séquenceur : le pas 60 est arpégé en accord
    sim = fresh(order); A.set_track(sim, 0, var=3); set_chord(sim, 0, iv=(0, 4, 7, 7))
    A.run(sim, [(0, 60, 90, 0, 96)], 100)
    check([n for T, n in A.ons(sim)] == [60, 64, 67, 60], 'CHORD + ARP, séquenceur : 60 64 67 60', A.ons(sim))

def alone(label, order):
    print(f'--- {label} ---')
    sim = fresh(order); A.set_track(sim, 0, on=0); set_chord(sim, 0)
    A.live(sim, 0, 60, 100, True)
    A.check(notes(sim, 'on') == [60], 'CHORD.PAT sans socle : note seule (aucun crochet)', A.ev(sim))

if __name__ == '__main__':
    sfx = ' (+ mc107-0.pat)' if MC107 else ''
    alone('CHORD.PAT seul' + sfx, [CH])
    for label, order in [('TONEEDIT, CHORD', [TE, CH]), ('CHORD, TONEEDIT', [CH, TE]),
                         ('TONEEDIT, CHORD, ARP', [TE, CH, ARP]), ('ARP, CHORD, TONEEDIT', [ARP, CH, TE])]:
        scenarios(label + sfx, order)
    print('TOUS LES TESTS PASSENT')
