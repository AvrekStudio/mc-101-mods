"""Les mods joués sur la MC-101 virtuelle, avec le vrai firmware (fichiers privés).

    MC101_PRIVE=... python3 test_mods.py            tout
    MC101_PRIVE=... python3 test_mods.py trio       TONEEDIT + CHORD + ARP du dépôt
    MC101_PRIVE=... python3 test_mods.py singe 40   gestes au hasard sur le trio (graine 40)
"""
import os
import random
import subprocess
import sys
import tempfile
import mc101vm as V
from machine import Machine, TOUCHES, carte_vierge, essais, prive, MS

ICI = os.path.dirname(os.path.abspath(__file__))
MODS = os.path.join(ICI, '..', 'mods')
TRIO = [os.path.join(MODS, p) for p in ('toneedit/TONEEDIT.PAT', 'chord/CHORD.PAT', 'arp/ARP.PAT')]
TMP = tempfile.mkdtemp(prefix='mc101-')


# --- gestes -----------------------------------------------------------------------------
def page(m, nom):
    """TONE EDIT de la piste sélectionnée, page ARP ou CHORD, premier réglage."""
    m.appuie('SHIFT+SOUND'); m.molette(-7, 60); m.molette({'ARP': 4, 'CHORD': 5, 'SIDECHAIN': 6}[nom]); m.appuie('ENTER')
    assert m.ecran()[0].startswith((nom + ' EDIT', nom + ':')), f'page {nom} non ouverte'

def ferme(m):
    """EXIT revient au menu TONE EDIT, EXIT encore à l'écran principal"""
    m.appuie('EXIT')
    if m.ecran()[0] == 'TONE EDIT MENU:': m.appuie('EXIT')

def regle(m, nom, valeur):
    """Choisit la ligne `nom` à la molette, ENTER, tourne jusqu'à `valeur`, ENTER."""
    def cherche(ok, quoi):
        for sens in (1, -1):
            for _ in range(100):
                if ok(m.ecran()[1]): return
                avant = m.ecran()[1]; m.molette(sens, 110)
                if m.ecran()[1] == avant: m.attend(150)      # écran redessiné en retard, ou bout de liste
                if m.ecran()[1] == avant: break
        assert False, f'{quoi} introuvable'
    cherche(lambda l: l.startswith(nom), nom)
    m.appuie('ENTER')
    cherche(lambda l: l[len(nom):].strip() == valeur, f'{nom} = {valeur}')
    m.appuie('ENTER')

def reglages(m, nom, **r):
    page(m, nom)
    for k, v in r.items(): regle(m, k, v)
    ferme(m)

def lit(m, nom, ligne):
    page(m, nom); m.molette(-8)                          # la page rouvre sur la dernière ligne vue
    for _ in range(8):
        l = m.ecran()[1]
        if l.startswith(ligne): ferme(m); return l[len(ligne):].strip()
        m.molette(1)
        if m.ecran()[1] == l: m.attend(150)              # écran redessiné en retard
    assert False, f'{ligne} absent'

def pad(m, n, duree=60, apres=250):
    """Frappe un pad ; rend [(ms, piste, note, vélocité)] à partir de la frappe."""
    k = m.marque(); m.appuie(f'PAD{n}', duree, apres)
    return m.notes(k)

def debuts(notes, piste): return [n for _, p, n, v in notes if v and p in (piste, piste + 8)]

def bloquees(notes):
    """Notes commencées et jamais finies (la fin est doublée sur piste + 8)."""
    en = set()
    for _, p, n, v in notes: (en.add if v else en.discard)(((p - 1) % 8, n))
    return en

def ecrit_pas(m, pas, *pads):
    m.appuie('SEQ'); m.appuie(f'PAD{pas}'); m.appuie('NOTE')
    for p in pads: m.appuie(f'PAD{p}')
    m.appuie('SEQ')

def lecture(m, ms=1900):
    k = m.marque(); m.appuie('PLAY'); m.attend(ms); r = m.notes(k); m.appuie('PLAY'); m.attend(200)
    return r, m.notes(k)


def accord(note, ecarts=(0, 2, 4), gamme=(0, 2, 4, 5, 7, 9, 11), ton=0):
    """Accord attendu : la note, puis les degrés de la gamme au-dessus d'elle."""
    h = [note] + [x for x in range(note + 1, note + 36) if (x - ton) % 12 in gamme]
    return [h[e] for e in ecarts]


# --- le trio ----------------------------------------------------------------------------
def exit_menu(m):
    """EXIT d'ARP, CHORD, SIDECHAIN : menu TONE EDIT sur la même ligne, puis écran principal ; pages de Roland et NOTE SETTING inchangées"""
    m.appuie('PISTE2'); m.appuie('EXIT'); base = m.ecran()
    for i, nom in ((4, 'ARP'), (5, 'CHORD'), (6, 'SIDECHAIN')):
        page(m, nom); m.molette(2); m.appuie('ENTER'); m.appuie('EXIT'); m.attend(150); assert m.ecran() == ('TONE EDIT MENU:', '·' + nom), m.ecran()
        m.appuie('ENTER'); assert m.ecran()[0].startswith(nom), m.ecran(); m.appuie('EXIT'); m.attend(150); m.molette(-1); assert m.ecran()[1] != '·' + nom
        m.appuie('EXIT'); m.attend(150); assert m.ecran() == base, m.ecran()
    m.appuie('SHIFT+SOUND'); m.molette(-7, 60); m.appuie('ENTER'); assert m.ecran()[0] == 'TONE SETTING:'
    m.appuie('EXIT'); m.attend(150); assert m.ecran()[0] == 'TONE EDIT MENU:'; m.appuie('EXIT'); m.attend(150); assert m.ecran() == base
    page(m, 'CHORD'); m.appuie('PISTE1'); m.attend(200); m.appuie('EXIT'); m.attend(150); m.appuie('EXIT'); m.attend(150)
    m.appuie('PISTE2'); m.attend(150); assert m.ecran() == base, m.ecran(); assert len(debuts(pad(m, 2), 2)) == 1

def accord_au_pad(m):
    """CHORD : un pad joue l'accord, OFF rend la note seule"""
    m.appuie('PISTE2'); seul = debuts(pad(m, 2), 2); assert len(seul) == 1, seul
    reglages(m, 'CHORD', Chord='ON'); n = pad(m, 2); a = debuts(n, 2)
    assert sorted(a) == accord(seul[0]), a
    assert not bloquees(n), bloquees(n)
    reglages(m, 'CHORD', Chord='OFF'); assert debuts(pad(m, 2), 2) == seul

def accord_gamme(m):
    """CHORD suit la gamme : chaque pad a son accord, C D E = C Dm Em ; note hors gamme ; KEY et SCALE suivis"""
    m.appuie('PISTE2'); pads = (1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15)
    seul = {p: debuts(pad(m, p), 2) for p in pads}; seul = {p: n[0] for p, n in seul.items() if n}
    assert len({n % 12 for n in seul.values()}) == 12, seul
    formes = set()
    for reglage, ecarts, gamme, ton in ((dict(Chord='ON'), (0, 2, 4), (0, 2, 4, 5, 7, 9, 11), 0),
                                        (dict(Spread='1-3-5-7'), (0, 2, 4, 6), (0, 2, 4, 5, 7, 9, 11), 0),
                                        (dict(Key='D', Scale='Minor', Spread='1-5-9'), (0, 4, 8), (0, 2, 3, 5, 7, 8, 10), 2)):
        reglages(m, 'CHORD', **reglage)
        for p, n in seul.items():
            r = pad(m, p); a = sorted(debuts(r, 2)); assert a == accord(n, ecarts, gamme, ton), (reglage, n, a)
            assert not bloquees(r), r; formes.add(tuple(x - n for x in a))
    assert len(formes) >= 8, formes

def accord_types(m):
    """SCALE Chromatic : la ligne Spread devient Type, même accord partout ; retour à une gamme = Spread retrouvé"""
    m.appuie('PISTE2'); seul = [debuts(pad(m, p), 2)[0] for p in (2, 3)]
    reglages(m, 'CHORD', Chord='ON', Spread='1-2-5'); page(m, 'CHORD'); m.molette(-8); vues = set()
    for _ in range(6): vues.add(m.ecran()[1].split()[0]); m.molette(1)
    assert vues == {'Chord', 'Key', 'Scale', 'Spread'}, vues
    ferme(m); reglages(m, 'CHORD', Scale='Chromatic')
    for t, e in (('MAJ', (0, 4, 7)), ('SUS4', (0, 5, 7)), ('MIN7', (0, 3, 7, 10)), ('AUG', (0, 4, 8))):
        reglages(m, 'CHORD', Type=t)
        for p, n in zip((2, 3), seul): assert sorted(debuts(pad(m, p), 2)) == [n + x for x in e], t
    reglages(m, 'CHORD', Scale='Major'); assert lit(m, 'CHORD', 'Spread') == '1-2-5'
    assert sorted(debuts(pad(m, 2), 2)) == accord(seul[0], (0, 1, 4))

def accord_dans_un_pas(m):
    """CHORD : le pas ne reçoit que la note jouée, la lecture joue l'accord"""
    m.appuie('PISTE2'); reglages(m, 'CHORD', Chord='ON'); ecrit_pas(m, 1, 2)
    e = m.ecran(); m.molette(1); assert m.ecran() == e, f'plusieurs notes dans le pas : {m.ecran()}'
    m.appuie('EXIT'); r, tout = lecture(m)
    a = sorted(set(debuts(r, 2))); assert a == accord(a[0]), a
    assert not bloquees(tout), bloquees(tout)
    reglages(m, 'CHORD', Chord='OFF'); r, _ = lecture(m); assert set(debuts(r, 2)) == {a[0]}, r

def accord_en_direct(m):
    """CHORD : l'enregistrement en direct n'écrit que la note jouée"""
    m.appuie('PISTE2'); reglages(m, 'CHORD', Chord='ON')
    m.appuie('PLAY'); m.appuie('REC'); m.attend(300); pad(m, 5); m.appuie('REC'); m.attend(300); m.appuie('PLAY')
    reglages(m, 'CHORD', Chord='OFF'); r, _ = lecture(m); assert len(set(debuts(r, 2))) == 1, r

def len_du_pas(m):
    """TONEEDIT : LEN change toutes les notes du pas, au-delà d'un pas aussi"""
    m.appuie('PISTE2'); ecrit_pas(m, 1, 2, 5, 7)
    m.vm.panel.pot(10, 3); m.attend(150); m.vm.panel.pot(10, 9); m.attend(150)
    lens = set()
    for _ in range(3): lens.add((m.ecran()[0][:2], m.ecran()[1].split()[-1])); m.molette(1)
    assert len(lens) == 3 and len({l for _, l in lens}) == 1, lens

def len_echelle(m):
    """TONEEDIT : bouton FX, 256 positions de 0.25 à 64 pas"""
    m.appuie('PISTE2'); ecrit_pas(m, 1, 2); vu = []
    m.vm.watch(0x60031244, lambda vm: vu.append(vm.u32(vm.reg(V.UC_ARM_REG_SP) + 4))); m.vm.mu.ctl_flush_tb()
    for v in range(256): m.vm.panel.pot(10, v); m.attend(30)
    assert vu == [25 * (v + 1) for v in range(256)], vu
    m.attend(150); assert m.ecran()[1].split()[-1] == '64.0', m.ecran()
    m.vm.panel.pot(10, 0); m.attend(200); assert m.ecran()[1].split()[-1] == '0.25', m.ecran()

def duree_lue(position, pas):
    def f(m):
        m.appuie('PISTE2'); m.appuie('SHIFT+CLIP'); m.molette(1); m.appuie('ENTER'); m.molette(112, 30)
        m.attend(150); assert m.ecran()[1].endswith('128'); m.appuie('EXIT')
        ecrit_pas(m, 1, 2, 5); m.vm.panel.pot(10, position); m.attend(200); m.appuie('EXIT'); m.appuie('NOTE')
        r, tout = lecture(m, pas * 117.2 + 400); d = [t for t, p, _, v in r if v]; e = [t for t, p, _, v in r if not v and p == 2]
        assert len(d) == 2 and len(e) == 2 and all(abs(x - d[0] - pas * 117.1875) < 12 for x in e), (d, e)
        assert not bloquees(tout), bloquees(tout)
    f.__name__ = f'duree_{pas}'; f.__doc__ = f'TONEEDIT : deux notes de {pas} pas tiennent {pas} pas en lecture'
    return f

def arpege_au_pad(m):
    """ARP : pad tenu, séquenceur arrêté, notes répétées à la double croche"""
    m.appuie('PISTE2'); reglages(m, 'ARP', Arp='ON'); n = pad(m, 2, 700, 300)
    t = [x for x, p, _, v in n if v]; assert len(t) >= 6, n
    assert all(112 < b - a < 122 for a, b in zip(t, t[1:])), t        # 117 ms à 128 BPM
    assert not bloquees(n)

def arpege_de_l_accord(m):
    """ARP + CHORD : l'accord est arpégé, UP puis DOWN"""
    m.appuie('PISTE2'); reglages(m, 'CHORD', Chord='ON'); reglages(m, 'ARP', Arp='ON')
    a = debuts(pad(m, 2, 700), 2); assert a[:4] == accord(a[0]) + a[:1], a
    reglages(m, 'ARP', Motif='DOWN')
    a = debuts(pad(m, 2, 700), 2); assert a[:4] == accord(min(a))[::-1] + [max(a)], a

def arpege_en_lecture(m):
    """ARP + CHORD : les pas sont arpégés, rien ne reste bloqué à l'arrêt"""
    m.appuie('PISTE2'); ecrit_pas(m, 1, 2); m.vm.panel.pot(10, 15); m.attend(150); m.appuie('EXIT')
    reglages(m, 'CHORD', Chord='ON'); reglages(m, 'ARP', Arp='ON')
    r, tout = lecture(m); a = debuts(r, 2)
    assert len(a) >= 6 and a[:4] == accord(a[0]) + a[:1], a
    assert not bloquees(tout), bloquees(tout)

def arpege_gate_vitesse(m):
    """ARP : Gate et Variation"""
    m.appuie('PISTE2'); reglages(m, 'ARP', Arp='ON', Variation='1/8', Gate='80%'); n = pad(m, 2, 900)
    t = [x for x, p, _, v in n if v]; f = [x for x, p, _, v in n if not v and p == 2]
    assert 225 < t[1] - t[0] < 243, t; assert .74 < (f[0] - t[0]) / (t[1] - t[0]) < .86, (t, f)

def arpege_hold(m):
    """ARP : Hold garde l'arpège, une nouvelle note le remplace, OFF l'arrête"""
    m.appuie('PISTE2'); reglages(m, 'ARP', Arp='ON', Hold='ON'); pad(m, 2)
    k = m.marque(); m.attend(600); a = debuts(m.notes(k), 2); assert len(a) >= 4, a
    pad(m, 7); k = m.marque(); m.attend(600); b = debuts(m.notes(k), 2); assert len(set(b)) == 1 and b[0] != a[0], (a, b)
    reglages(m, 'ARP', Hold='OFF'); k = m.marque(); m.attend(600); assert not debuts(m.notes(k), 2), m.notes(k)
    assert not bloquees(m.notes()), bloquees(m.notes())

def pistes_separees(m):
    """Réglages par piste ; la piste drum n'est pas touchée"""
    d = debuts(pad(m, 3, 500), 1)       # piste 1 déjà choisie : MC-107 passerait à la 5; assert len(d) == 1, d
    m.appuie('PISTE3'); m.appuie('ENTER'); m.attend(800); m.appuie('EXIT')
    reglages(m, 'CHORD', Chord='ON', Spread='1-3-5-7')
    m.appuie('PISTE2'); assert lit(m, 'CHORD', 'Chord') == 'OFF'; assert len(debuts(pad(m, 2), 2)) == 1
    reglages(m, 'ARP', Arp='ON')
    m.appuie('PISTE3'); assert lit(m, 'ARP', 'Arp') == 'OFF'; a = debuts(pad(m, 2), 3); assert len(a) == 4, a
    m.appuie('PISTE1'); assert debuts(pad(m, 3, 500), 1) == d

def bouton_note(m):
    """NOTE ne passe plus en CHORD ; le tenir n'allume plus l'ARP"""
    m.appuie('PISTE2')
    for _ in range(3): m.appuie('NOTE'); assert len(debuts(pad(m, 3), 2)) == 1
    m.enfonce('NOTE'); m.attend(1500); e = m.ecran(); m.relache('NOTE'); m.attend(150)
    assert 'ARP' not in e[0], e; assert len(debuts(pad(m, 3, 600), 2)) == 1

def sauvegarde(m):
    """Les réglages reviennent après sauvegarde du projet et redémarrage"""
    m.appuie('PISTE2'); reglages(m, 'CHORD', Chord='ON', Key='D', Scale='Minor', Spread='1-4-5')
    reglages(m, 'ARP', Arp='ON', Motif='DOWN', Gate='70%')
    m.appuie('PROJECT'); m.molette(1); m.appuie('ENTER'); m.appuie('ENTER'); m.molette(1); m.appuie('ENTER'); m.attend(3500)
    f = os.path.join(TMP, 'projet.img'); open(f, 'wb').write(m.vm.sd.card.data)
    n = rallume(f); os.unlink(f)
    n.appuie('PISTE2'); n.appuie('NOTE')
    vu = [lit(n, 'CHORD', x) for x in ('Chord', 'Key', 'Scale', 'Spread')] + [lit(n, 'ARP', x) for x in ('Arp', 'Motif', 'Gate')]
    assert vu == ['ON', 'D', 'Minor', '1-4-5', 'ON', 'DOWN', '70%'], vu


def singe(graine, n=150):
    """Gestes au hasard, pour chercher un plantage."""
    def f(m):
        r = random.Random(graine); suite = []
        t = [x for x in TOUCHES if x != 'SHIFT'] + 'NOTE NOTE PAD3 PAD5 SEQ PLAY PLAY REC ENTER ENTER EXIT EXIT'.split()
        try:
            m.appuie('PISTE2')
            for _ in range(n):
                x = r.random()
                if x < .1: suite.append('SHIFT+SOUND e5 ENTER ENTER e1'); m.appuie('SHIFT+SOUND'); m.molette(r.randint(0, 6), 60); m.appuie('ENTER'); m.appuie('ENTER'); m.molette(1)
                elif x < .6: a = r.choice(t); suite.append(a); m.appuie(a, r.choice((40, 40, 400)), r.choice((20, 60, 150)))
                elif x < .7: a = 'SHIFT+' + r.choice([y for y in t if y != 'PROJECT']); suite.append(a); m.appuie(a, 40, 60)
                elif x < .9: k = r.choice((-3, -1, 1, 2, 5)); suite.append(f'e{k}'); m.molette(k, 40)
                else: k, v = r.randint(5, 10), r.randint(0, 255); suite.append(f'k{k}:{v}'); m.vm.panel.pot(k, v); m.attend(60)
        except Exception as e:
            # Export raté (« Fail Export! ») : même plantage sans aucun de nos mods, sur les mêmes graines (1, 3, 6)
            if '0x6007f366' in str(e): print(f'      graine {graine} : arrêt à un export raté, vu aussi sans nos mods'); return
            print(' '.join(suite)); raise
    f.__name__ = f'singe_{graine}'; f.__doc__ = f'{n} gestes au hasard'
    return f


CUT, RES, DLY, REV = 7, 8, 9, 10             # boutons SOUND, FILTER, MOD, FX

def bouton(m, n, *vals, ms=60):
    for v in vals: m.vm.panel.pot(n, v); m.attend(ms)
    m.attend(150); return m.ecran()

def nombre(t): return -int(t[1:]) if t[0] == 'L' else int(t.rstrip('R'))      # Pan : L64..63R

def valeur(m, n):
    """Réglage de la piste sélectionnée, relu dans TONE SETTING (indépendant du mod)"""
    nom = {CUT: 'Cutoff', RES: 'Resonance', DLY: 'Delay Send', REV: 'Rev Send'}.get(n, n)
    m.appuie('SHIFT+SOUND'); m.molette(-6); m.appuie('ENTER'); m.molette(-30, 45); m.attend(150)
    for _ in range(26):
        t = m.ecran()[1]
        if t.startswith(nom): break
        m.molette(1, 60); m.attend(60)
    else: raise AssertionError(('introuvable', nom, t))
    m.appuie('EXIT'); m.appuie('EXIT'); return nombre(t.split(nom)[1].split()[0].strip('<>'))

GROUPES = {'FILTER': (('Cutoff', -64, 63), ('Resonance', -64, 63), ('Filter Type', 0, 6), ('Env Depth', -63, 63)),
           'MOD': (('CoarseTune', -48, 48), ('Oct Shift', -3, 3), ('Vib Rate', -64, 63), ('Vib Depth', -64, 63)),
           'FX': (('Delay Send', 0, 127), ('Rev Send', 0, 127), ('Pan', -64, 63), ('Level', 0, 127)),
           'SOUND': (('Attack', 0, 1023), ('Decay', 0, 1023), ('Sustain', 0, 1023), ('Release', 0, 1023))}
PARTIELS = ('Filter Type', 'Env Depth', 'Attack', 'Decay', 'Sustain', 'Release')

def couleurs(m): return [(m.vm.mem(0x605C3FA8 + 32 + i, 1)[0], m.vm.u32(0x605C3FD8 + 4 * (32 + i))) for i in range(16)]

def trames(m, k):
    """Notes (« on », canal, note) et Key Offset (« ko », piste, note, valeur) reçus par le moteur de son, dans l'ordre"""
    r = []; f = []
    for _, p in m.vm.core1.sent[k:]:
        if p[0] == 0x1F: continue                          # horloge, envoyée par une autre tâche entre deux mots
        if p[1] == 0xAB or p[1] == 0x9F or f:
            f.append(bytes(p))
            if len(f) == 4:
                a, b, c, d = f; f = []
                if a[1:].hex() == '9fd303' and c[1:3].hex() == '0900':
                    assert d[1] == 0xAB and int.from_bytes(d[2:4], 'little') == b[3] << 6 | b[2], (a, b, c, d)
                    r.append(('ko', b[2], b[3] + 0x15, c[3] - 256 * (c[3] > 127)))
        elif p[1] >> 4 == 9 and p[0] & 15 == 9: r.append(('on', p[1] & 15, p[2]))
        elif p[1] >> 4 == 8 and p[1] & 15 < 8: r.append(('off', p[1] & 15, p[2]))
    return r

CHROMA = {9: 0, 2: 1, 10: 2, 3: 3, 11: 4, 12: 5, 5: 6, 13: 7, 6: 8, 14: 9, 7: 10, 15: 11, 16: 12}
def piste1(m):
    if not m.ecran()[0].startswith('·T1'): m.appuie('PISTE1')
    assert m.ecran()[0].startswith('·T1'), m.ecran(); m.appuie('CLIP'); m.appuie('NOTE')      # pads affichés, clavier fermé

def frappe(m, n): k = m.marque(); m.appuie(f'PAD{n}'); return trames(m, k)

def kit_chromatique(m):
    """Piste drum, NOTE : clavier jaune du dernier pad joué, 13 touches, octaves, retour aux pads et à la hauteur du kit"""
    piste1(m); normal = couleurs(m); m.appuie('NOTE'); assert m.ecran() == ('CHROMATIC:', 'PAD 1'), m.ecran(); m.attend(300)
    c = couleurs(m); assert [x[0] for x in c] == [0, 1, 1, 0, 1, 1, 1, 0] + [1] * 8, c
    r, v, b = [c[8][1] >> d & 255 for d in (16, 8, 0)]; assert r == v > 100 and b == 0, c[8]; assert all(c[p - 1][1] == c[8][1] for p in CHROMA)
    for p, d in CHROMA.items(): assert frappe(m, p) == [('ko', 0, 0x25, d), ('on', 0, 0x25), ('off', 0, 0x25)], p
    assert frappe(m, 4) == []
    for p, o in ((8, 1), (8, 1), (1, 0), (1, -1), (1, -2), (1, -2)): assert frappe(m, p) == [] and m.ecran()[0] == f'OCT SHIFT: {o:+d}'.replace('+0', '0') and (couleurs(m)[0][0], couleurs(m)[7][0]) == (o < 0, o > 0), (o, m.ecran(), couleurs(m))
    assert frappe(m, 9)[0][3] == -24
    k = m.marque(); m.appuie('NOTE'); assert trames(m, k) == [('ko', 0, 0x25, 0)]; m.attend(300); assert couleurs(m) == normal
    for p, n in ((9, 0x24), (1, 0x25), (16, 0x40)): assert frappe(m, p) == [('on', 0, n), ('off', 0, n)]
    m.appuie('NOTE'); assert frappe(m, 10)[0] == ('ko', 0, 0x40, 2)                 # dernier pad joué : 16
    k = m.marque(); m.appuie('PISTE2'); m.attend(200); assert trames(m, k) == [('ko', 0, 0x40, 0)]      # changer de piste ferme
    assert debuts(pad(m, 9), 2); m.appuie('PISTE1'); assert frappe(m, 2) == [('on', 0, 0x27), ('off', 0, 0x27)]
    m.appuie('NOTE'); k = m.marque(); m.appuie('SEQ'); m.attend(200); assert trames(m, k) == [('ko', 0, 0x27, 0)]       # SEQ aussi
    m.appuie('NOTE'); assert frappe(m, 9) == [('on', 0, 0x24), ('off', 0, 0x24)]

def kit_chromatique_jeu(m):
    """Clavier d'un pad : touches liées, Key Offset du kit, NOTE + pad et NOTE + molette, lecture à la hauteur du kit, piste 3"""
    piste1(m); m.appuie('PAD1'); m.appuie('NOTE')
    k = m.marque(); m.enfonce('PAD9'); m.attend(80); m.enfonce('PAD10'); m.attend(80); m.relache('PAD9'); m.attend(80); assert trames(m, k) == [('ko', 0, 0x25, 0), ('on', 0, 0x25), ('ko', 0, 0x25, 2), ('off', 0, 0x25), ('on', 0, 0x25)], trames(m, k)
    k = m.marque(); m.relache('PAD10'); m.attend(100); assert trames(m, k) == [('off', 0, 0x25)]
    m.appuie('NOTE'); m.enfonce('NOTE'); m.attend(80); m.molette(1); m.relache('NOTE'); m.attend(1200); assert frappe(m, 9) == [('on', 0, 0x24), ('off', 0, 0x24)]
    m.enfonce('NOTE'); m.attend(80); m.appuie('PAD1'); m.appuie('PAD1'); m.relache('NOTE'); m.attend(1200); assert frappe(m, 1)[0][0] == 'on'
    # Key Offset du kit = +5 : le Do du clavier joue à +5, au-delà de +24 rien
    m.appuie('SHIFT+SOUND'); m.appuie('ENTER')
    for _ in range(14):
        if m.ecran()[1].startswith('Key Offset'): break
        m.molette(1, 90)
    m.appuie('ENTER'); m.molette(5); assert m.ecran()[1].endswith('+5'); m.appuie('ENTER'); m.appuie('EXIT'); m.appuie('EXIT'); m.appuie('NOTE')
    assert frappe(m, 9)[0] == ('ko', 0, 0x25, 5); m.appuie('PAD8'); assert frappe(m, 13)[0][3] == 24 and frappe(m, 6) == []; assert not couleurs(m)[5][0]
    k = m.marque(); m.appuie('NOTE'); assert trames(m, k) == [('ko', 0, 0x25, 5)]
    # lecture : le séquenceur garde la hauteur du kit pendant qu'on joue le clavier
    m.appuie('SEQ'); m.appuie('PAD1'); m.appuie('NOTE'); m.appuie('PAD1'); m.appuie('NOTE'); m.appuie('PAD16'); k = m.marque(); m.appuie('PLAY'); m.attend(2200); t = trames(m, k); m.appuie('PLAY')
    i = [j for j, x in enumerate(t) if x[0] == 'on']; assert i and all([x[3] for x in t[:j] if x[0] == 'ko' and x[1:3] == t[j][1:]][-1:] == [5] for j in i), t
    # autre piste drum, puis son du clip
    m.appuie('PISTE3'); m.molette(1); m.appuie('ENTER'); m.attend(1500); m.appuie('PAD2'); m.appuie('NOTE'); assert frappe(m, 9)[:2] == [('ko', 2, 0x27, 0), ('on', 2, 0x27)]

def kit_chromatique_sans_clignoter(m):
    """Clavier d'un pad : une frappe ne change que la couleur du pad frappé, et les 16 pads reviennent à la fermeture"""
    piste1(m); normal = couleurs(m); m.appuie('PAD1'); m.appuie('NOTE'); m.attend(400); ecrits = []; R = lambda i: m.vm.reg(getattr(V, f'UC_ARM_REG_R{i}'))
    m.vm.watch(0x6001E704, lambda vm: ecrits.append((R(0) - 31, R(1), hex(R(2)))) if 32 <= R(0) < 48 else None); m.vm.mu.ctl_flush_tb()      # envoi réel d'une couleur au pad
    for p in (9, 2, 16):
        ecrits.clear(); m.appuie(f'PAD{p}'); assert {e[0] for e in ecrits} == {p} and len(ecrits) == 2, (p, ecrits)
    m.appuie('PAD8'); m.attend(800); ecrits.clear(); m.attend(1000); assert not ecrits, ecrits
    m.appuie('NOTE'); m.attend(300); m.appuie('PAD9'); m.attend(300); assert [x[0] for x in couleurs(m)] == [x[0] for x in normal]; assert all(b & 255 for _, b in couleurs(m)[:8]), couleurs(m)

def kit_chromatique_clip(m):
    """Clavier d'un pad, Sound Src = CLIP : part du Key Offset du son du clip"""
    piste1(m); m.appuie('SHIFT+PISTE1'); m.molette(-10, 60)
    for _ in range(12):
        if 'Sound Src' in m.ecran()[1]: break
        m.molette(1)
    m.appuie('ENTER'); m.molette(1); assert m.ecran()[1].endswith('CLIP'), m.ecran(); m.appuie('ENTER'); m.appuie('EXIT'); m.appuie('EXIT'); m.attend(500)
    m.appuie('PAD1'); m.appuie('SHIFT+SOUND'); m.appuie('ENTER'); m.molette(-20, 50)
    for _ in range(14):
        if m.ecran()[1].startswith('Key Offset'): break
        m.molette(1, 90)
    m.appuie('ENTER'); m.molette(-7); assert m.ecran()[1].endswith('-7'), m.ecran(); m.appuie('ENTER'); m.appuie('EXIT'); m.appuie('EXIT'); m.appuie('PAD1'); m.appuie('NOTE')
    t = frappe(m, 9); assert t[:2] == [('ko', 8, 0x25, -7), ('on', 8, 0x25)], t; assert frappe(m, 13)[0][3] == 0

def cases(m, t=0, clip=0):
    """Pas du clip : {pas : [(note, START, LEN, SUB, hauteur)]} ; hauteur rangée dans l'octet SUB"""
    r = {}; s8 = lambda x: x - 256 * (x > 127)
    for p in range(128):
        b = m.vm.mem(m.vm.u32(0x20000318 + 4 * t) + clip * 0x5C40 + 0x3C0 + p * 0x60, 0x60)
        for i in range(16):
            if b[16 + i] < 128: r.setdefault(p, []).append((b[16 + i], s8(b[0x30 + i]), b[0x40 + i], b[0x50 + i] % 5, b[0x50 + i] // 5 - 25 if b[0x50 + i] > 4 else 0))
    return r

def hauteurs(m, **k): return {p: [(x[0], x[4]) for x in v] for p, v in cases(m, **k).items()}

def octet(m, pas, champ, v, t=0): m.vm.mu.mem_write(m.vm.u32(0x20000318 + 4 * t) + 0x3C0 + pas * 0x60 + champ, bytes([v & 255]))

def jouees(m, ms=2300, note=0x25):
    """Hauteur de chaque note jouée par le séquenceur (0 = kit), en suivant les Key Offset envoyés avant"""
    k = m.marque(); m.appuie('PLAY'); m.attend(ms); t = trames(m, k); m.appuie('PLAY'); m.attend(200); h = {}; r = []      # une hauteur par voix : Roland alterne parfois piste et piste + 8
    for x in t:
        if x[0] == 'ko' and x[2] == note: h[x[1]] = x[3]
        if x[0] == 'on' and x[2] == note: r.append(h.get(x[1], 0))
    return r

def tours(r, motif): return len(r) >= len(motif) and all(x == motif[i % len(motif)] for i, x in enumerate(r))

def melodie(m, *pas):
    """Clavier jaune du pad 1 : (pas, pad de la touche), chacun posé en SEQ"""
    m.appuie('PAD1')
    for i, (p, touche) in enumerate(pas):
        m.appuie('NOTE')
        if i: m.appuie('NOTE')
        assert m.ecran() == ('CHROMATIC:', 'PAD 1'), m.ecran()
        m.appuie(f'PAD{touche}'); m.appuie('SEQ'); m.appuie(f'PAD{p}')

def hauteur_seq(m):
    """SEQ : le pas prend la hauteur de la dernière touche jaune ; pad choisi parmi les 16 ou clavier refermé = hauteur du kit ; effacer et reposer"""
    piste1(m); melodie(m, (1, 10), (3, 13), (5, 9)); m.appuie('PAD6'); m.appuie('NOTE'); m.appuie('PAD1'); m.appuie('SEQ'); m.appuie('PAD7')
    assert hauteurs(m) == {0: [(0x25, 2)], 2: [(0x25, 7)], 4: [(0x25, 0)], 5: [(0x25, 0)], 6: [(0x25, 0)]}, hauteurs(m)
    r = jouees(m); assert tours(r, [2, 7, 0, 0, 0]), r
    m.appuie('NOTE'); m.appuie('NOTE'); m.appuie('PAD1'); m.appuie('PAD1'); m.appuie('PAD16'); m.appuie('SEQ'); m.appuie('PAD1'); assert 0 not in cases(m)       # reposé : -12
    m.appuie('PAD1'); assert hauteurs(m)[0] == [(0x25, -12)], hauteurs(m)
    m.appuie('NOTE'); m.appuie('NOTE'); m.appuie('PAD10'); m.appuie('NOTE'); m.appuie('SEQ'); m.appuie('PAD9'); assert hauteurs(m)[8] == [(0x25, 0)]      # clavier refermé
    # un 2e pad sur un pas déjà pris : chacun sa hauteur
    m.appuie('NOTE'); m.appuie('PAD2'); m.appuie('NOTE'); m.appuie('PAD11'); m.appuie('SEQ'); m.appuie('PAD1'); assert hauteurs(m)[0] == [(0x25, -12), (0x27, 4)], hauteurs(m)
    k = m.marque(); m.appuie('PLAY'); m.attend(300); t = trames(m, k); m.appuie('PLAY')
    for n, h in ((0x25, -12), (0x27, 4)): i = next(i for i, x in enumerate(t) if x[0] == 'on' and x[2] == n); assert ('ko', t[i][1], n, h) in t[:i], t
    # après la lecture, les pads frappés reviennent à la hauteur du kit
    m.appuie('NOTE'); m.appuie('PAD2'); m.appuie('PAD1'); t = trames(m, k); j = [i for i, x in enumerate(t) if x[0] == 'on'][-2:]
    for i in j: assert [0] == ([x[3] for x in t[:i] if x[0] == 'ko' and x[1:3] == t[i][1:]] or [0])[-1:], t

def hauteur_rec(m):
    """REC : chaque touche jaune est enregistrée avec sa hauteur, un pad ordinaire avec celle du kit, et tout est rejoué pareil"""
    piste1(m); m.appuie('PAD1'); m.appuie('NOTE'); m.appuie('REC'); m.attend(100); m.appuie('PLAY'); m.attend(2100)
    for p in (9, 10, 11, 12): m.appuie(f'PAD{p}'); m.attend(300)
    m.appuie('PLAY'); m.attend(200); m.appuie('REC'); m.attend(100)
    joue = [x[4] for p, v in sorted(cases(m).items()) for x in v if x[2] and x[1] >= 0 or x[1] < 0]; h = [c for c in joue]
    assert sorted(set(h)) == [0, 2, 4, 5], cases(m)
    r = jouees(m, 4200); vu = [r[0]] + [b for a, b in zip(r, r[1:]) if a != b]; i = vu.index(0); assert (vu[i:] + vu[:i])[:4] == [0, 2, 4, 5], (r, cases(m))
    m.appuie('NOTE'); m.appuie('REC'); m.attend(100); m.appuie('PLAY'); m.attend(2100); m.appuie('PAD2'); m.attend(300); m.appuie('PLAY'); m.attend(200)
    assert [x[4] for v in cases(m).values() for x in v if x[0] == 0x27] in ([0], [0, 0]), cases(m)

def hauteur_rec_serre(m):
    """REC, deux touches jaunes dans le même pas, ou à cheval sur deux pas : la hauteur retenue est celle de la note que Roland garde"""
    piste1(m); m.appuie('PAD1'); m.appuie('NOTE'); m.appuie('REC'); m.attend(100); m.appuie('PLAY'); m.attend(2100); ecrits = []
    R = lambda i: m.vm.reg(getattr(V, f'UC_ARM_REG_R{i}')); sp = lambda i: m.vm.u32(m.vm.reg(V.UC_ARM_REG_SP) + 4 * i)
    m.vm.watch(0x0102C4FC, lambda vm: ecrits.append((R(2), sp(1) - (sp(1) >> 31 << 32), sp(3) // 5 - 25 if sp(3) > 4 else 0))); m.vm.mu.ctl_flush_tb()
    frappes = []; m.vm.watch(0x0102EC5C, lambda vm: frappes.append((round(vm.cycles / 180000), R(2), R(3)))); m.vm.mu.ctl_flush_tb()
    for i, p in enumerate((9, 10, 11, 12, 13, 14, 15, 16) * 3): m.appuie(f'PAD{p}', 15, 22 + i % 7)
    m.attend(300); m.appuie('PLAY'); m.attend(200); assert len(frappes) >= 20, len(frappes)
    ordre = [0, 2, 4, 5, 7, 9, 11, 12]; h = [x[2] for x in ecrits]; h = [a for a, b in zip(h, h[1:] + [None]) if a != b]
    d = [(ordre.index(b) - ordre.index(a)) % 8 for a, b in zip(h, h[1:])]; assert len(h) > 8 and all(1 <= x <= 5 for x in d), (h, d)

def hauteur_avance(m):
    """Lecture : notes en avance (START négatif), répétées (SUB) et mutées gardent chacune leur hauteur"""
    piste1(m); melodie(m, (1, 10), (2, 13), (3, 9), (4, 11))
    octet(m, 1, 0x30, -30); r = jouees(m); assert tours(r, [2, 7, 0, 4]), r
    octet(m, 2, 0x30, -20); octet(m, 3, 0x30, -45); r = jouees(m); assert tours(r, [2, 7, 0, 4]), r
    octet(m, 0, 0x30, -10); r = jouees(m, 4200); assert tours(r, [2, 7, 0, 4]), r
    for p in range(4): octet(m, p, 0x30, 0)
    octet(m, 0, 0x50, 2 + 5 * 27); octet(m, 1, 0x50, 1 + 5 * 32); r = jouees(m); assert tours(r, [2, 2, 2, 7, 7, 0, 4]), r
    octet(m, 0, 0x50, 4 + 5 * 27); octet(m, 1, 0x50, 5 * 32); octet(m, 1, 0x30, -30); r = jouees(m); n = r.index(7); assert n in (1, 2, 3) and tours(r, [2] * n + [7, 0, 4]), r
    octet(m, 0, 0x50, 5 * 27); octet(m, 1, 0x20, 0)                                 # pas 2 à vélocité 0 : rien n'est joué, la suite reste juste
    r = jouees(m); assert set(r) >= {2, 0, 4} and all(r[(i + 1) % len(r)] == 0 for i, x in enumerate(r[:-1]) if x == 7), r

def hauteur_step_edit(m):
    """STEP EDIT : SUB et LEN affichés et réglés comme avant, la hauteur reste ; NOTE UTILITY (décaler, quantifier) aussi"""
    piste1(m); melodie(m, (1, 10), (3, 13)); m.appuie('SHIFT+PAD1'); assert m.ecran() == ('VEL STA MTE SUB', '100 0   0   OFF'), m.ecran()
    e = bouton(m, 10, 0, 254); assert not e[1].endswith('OFF'), e; assert cases(m)[0][0][3:] == (4, 2), cases(m)
    e = bouton(m, 10, 100); assert 0 < cases(m)[0][0][3] < 4 and hauteurs(m)[0] == [(0x25, 2)], cases(m)
    e = bouton(m, 10, 0); assert e[1].endswith('OFF') and cases(m)[0][0][3:] == (0, 2), (e, cases(m))
    m.appuie('EXIT'); m.appuie('SHIFT+PAD3'); bouton(m, 8, 0, 200); assert cases(m)[2][0][1] != 0 and hauteurs(m)[2] == [(0x25, 7)], cases(m)
    m.appuie('SHIFT+FILTER'); m.molette(-4, 60); m.molette(1); m.appuie('ENTER'); m.attend(300); assert {p: v for p, v in hauteurs(m).items()} == {1: [(0x25, 2)], 3: [(0x25, 7)]}, hauteurs(m)
    m.appuie('EXIT'); m.appuie('EXIT'); m.appuie('EXIT'); m.appuie('SEQ'); m.appuie('SHIFT+PAD4'); m.appuie('SHIFT+FILTER'); m.molette(4, 60); assert m.ecran()[1].endswith('Quantize'); m.appuie('ENTER'); m.molette(1); m.appuie('ENTER'); m.attend(300)
    assert sorted(x for v in hauteurs(m).values() for x in v) == [(0x25, 2), (0x25, 7)], cases(m)

def hauteur_len(m):
    """STEP EDIT, LEN : toutes les notes du pas changent de longueur et gardent chacune leur hauteur, même après une autre touche jaune"""
    piste1(m); melodie(m, (1, 10)); m.appuie('NOTE'); m.appuie('PAD2'); m.appuie('NOTE'); m.appuie('PAD13'); m.appuie('SEQ'); m.appuie('PAD1'); m.appuie('NOTE'); m.appuie('NOTE'); m.appuie('PAD16'); m.appuie('SEQ')
    m.appuie('SHIFT+PAD1'); vu = []
    for _ in range(4):
        if 'LEN' in m.ecran()[0]: break
        vu.append(m.ecran()); m.appuie('ENTER')
    len0 = cases(m)[0]
    for n in (7, 8, 9, 10):
        for pos in ((0, 60), (30,), (2,)): bouton(m, n, *pos)
        if cases(m)[0] != len0: break
    assert sorted(hauteurs(m)[0]) == [(0x25, 2), (0x27, 7)] and len({x[2] for x in cases(m)[0]}) == 1, (cases(m), vu)

def hauteur_kit(m):
    """Key Offset du kit changé : toute la mélodie se décale avec lui, sans dépasser +/-24"""
    piste1(m); melodie(m, (1, 10), (3, 13), (5, 9)); m.appuie('NOTE'); m.appuie('PAD1'); m.appuie('SHIFT+SOUND'); m.appuie('ENTER')
    for _ in range(14):
        if m.ecran()[1].startswith('Key Offset'): break
        m.molette(1, 90)
    m.appuie('ENTER'); m.molette(3); assert m.ecran()[1].endswith('+3'), m.ecran(); m.appuie('ENTER'); m.appuie('EXIT'); m.appuie('EXIT')
    r = jouees(m)[3:]; assert len(r) and set(r) == {5, 10, 3}, r; assert hauteurs(m)[2] == [(0x25, 7)]
    # le clavier part du nouveau réglage, et le pas ne garde que l'écart
    m.appuie('SEQ'); melodie_suite = ('NOTE', 'PAD1', 'NOTE', 'PAD11', 'SEQ', 'PAD7')
    for x in melodie_suite: m.appuie(x)
    assert hauteurs(m)[6] == [(0x25, 4)], hauteurs(m); octet(m, 6, 0x50, 5 * 49); assert 24 in jouees(m)

def hauteur_et_clavier(m):
    """Clavier jaune joué par-dessus la mélodie en lecture : la touche à sa hauteur, les pas suivants à la leur"""
    piste1(m); melodie(m, (1, 10), (3, 13), (5, 9)); m.appuie('NOTE'); m.appuie('NOTE'); k = m.marque(); m.appuie('PLAY')
    for i in range(14): m.appuie('PAD16', 30, 170 + 7 * i)
    m.appuie('PLAY'); m.attend(200); h = {}; r = []
    for x in trames(m, k):
        if x[0] == 'ko': h[x[1]] = x[3]
        if x[0] == 'on': r.append(h.get(x[1], 0))
    s = [x for x in r if x != 12]; assert r.count(12) == 14 and len(s) >= 4 and all((a, b) in ((2, 7), (7, 0), (0, 2), (2, 0), (7, 2), (0, 7)) for a, b in zip(s, s[1:])), r
    m.appuie('NOTE'); assert frappe(m, 1)[-2][0] == 'on'

def tourne(d, k, n): return {(p + k) % n: v for p, v in d.items()}

def rotation_pad(m):
    """NOTE UTILITY : SHIFT + molette tourne le seul pad choisi avec tous ses réglages, sur les 2 lignes ; le clic tourne tout le clip ; Quantize inchangé"""
    piste1(m); melodie(m, (1, 10), (3, 13), (16, 11)); m.appuie('NOTE'); m.appuie('PAD2')
    m.appuie('SEQ'); m.appuie('PAD1'); m.appuie('PAD5'); m.appuie('NOTE'); m.appuie('PAD1'); m.appuie('SEQ')
    for ch, v in ((0, 60), (0x20, 33), (0x30, 25), (0x40, 40), (0x50, 3 + 5 * 27)): octet(m, 0, ch, v)
    def pad_seul(note):
        r = {}
        for p in range(128):
            b = m.vm.mem(m.vm.u32(0x20000318) + 0x3C0 + p * 0x60, 0x60)
            for i in range(16):
                if b[16 + i] == note: r[p] = tuple(b[16 * k + i] for k in range(6))
        return r
    a, b = pad_seul(0x25), pad_seul(0x27); assert sorted(a) == [0, 2, 15] and sorted(b) == [0, 4] and a[0] == (60, 0x25, 33, 25, 40, 138), (a, b)
    m.appuie('SHIFT+PAD9'); m.appuie('SHIFT+FILTER'); assert m.ecran()[1].endswith('Left'), m.ecran()
    def cran(n, k):
        m.enfonce('SHIFT'); m.attend(60); m.molette(n, 90); e = m.ecran(); m.relache('SHIFT'); m.attend(900)
        assert e == ('PAD 1', 'Shift Right' if n > 0 else 'Shift Left') and pad_seul(0x25) == tourne(a, k, 16) and pad_seul(0x27) == b, (e, k, pad_seul(0x25), pad_seul(0x27))
    cran(1, 1); assert m.ecran()[1].endswith('Left'), m.ecran(); cran(-3, -2); cran(18, 16); m.molette(1); assert m.ecran()[1].endswith('Right'), m.ecran(); cran(-1, -1); cran(1, 0)
    m.appuie('PLAY'); cran(2, 2); m.appuie('PLAY'); assert m.ecran()[1].endswith('Right'), m.ecran()
    m.appuie('ENTER'); m.attend(900); assert pad_seul(0x25) == tourne(a, 3, 16) and pad_seul(0x27) == tourne(b, 1, 16)                    # clic : tout le clip
    m.molette(1); z = cases(m); m.enfonce('SHIFT'); m.attend(60); m.molette(-1); m.relache('SHIFT'); assert m.ecran()[1].endswith('Left') and cases(m) == z, m.ecran()
    m.appuie('EXIT'); m.appuie('EXIT'); m.appuie('NOTE'); m.appuie('PAD7'); m.appuie('SEQ'); m.appuie('SHIFT+PAD9'); m.appuie('SHIFT+FILTER')
    m.enfonce('SHIFT'); m.attend(60); m.molette(1); e = m.ecran(); m.relache('SHIFT'); assert e == ('PAD 7', '(Note Empty)') and cases(m) == z, e

def rotation_longueur(m):
    """Rotation d'un pad sur la longueur du clip (32 pas), et piste tone : SHIFT + molette reste à Roland"""
    piste1(m); m.appuie('PAD1'); m.appuie('SEQ'); m.appuie('PAD1'); m.appuie('CLIP'); m.appuie('SHIFT+PAD1')
    m.molette(-15, 40); m.molette(1); assert m.ecran()[1].startswith('Step Length'), m.ecran()
    m.appuie('ENTER'); m.molette(16, 60); vu = m.ecran(); assert vu[1].endswith('32'), vu; m.appuie('ENTER'); m.appuie('EXIT'); m.appuie('EXIT')
    m.appuie('SEQ'); m.appuie('SHIFT+PAD9'); m.appuie('SHIFT+FILTER'); m.enfonce('SHIFT'); m.attend(60); m.molette(-1); m.relache('SHIFT'); assert list(cases(m)) == [31], (cases(m), vu)
    for _ in range(3): m.appuie('EXIT')
    m.appuie('PISTE2'); ecrit_pas(m, 1, 9); m.appuie('EXIT'); m.appuie('SEQ'); z = cases(m, 1); m.appuie('SHIFT+PAD1'); m.appuie('SHIFT+FILTER'); assert z and m.ecran()[0].startswith('NOTE UTIL'), m.ecran()
    m.enfonce('SHIFT'); m.attend(60); m.molette(1); m.relache('SHIFT'); assert cases(m, 1) == z and 'PAD' not in m.ecran()[0], m.ecran()

def hauteur_copie(m):
    """COPY, CLIP ALL : le clip copié garde ses hauteurs ; piste tone : rien n'est rangé dans SUB"""
    piste1(m); melodie(m, (1, 10), (3, 13)); h = hauteurs(m); m.appuie('CLIP'); m.appuie('SHIFT+FX'); assert m.ecran() == ('COPY:', '·CLIP ALL'), m.ecran()
    m.appuie('ENTER'); m.appuie('ENTER'); m.molette(1); assert m.ecran()[1].endswith('·T1-02'), m.ecran()
    m.appuie('ENTER'); m.molette(1); m.appuie('ENTER'); m.attend(1500); assert hauteurs(m, clip=1) == h == {0: [(0x25, 2)], 2: [(0x25, 7)]}, (m.ecran(), hauteurs(m, clip=1))
    m.appuie('EXIT'); m.appuie('PISTE2'); ecrit_pas(m, 1, 9); assert [x[3:] for x in cases(m, 1)[0]] == [(0, 0)] or not cases(m, 1).get(0) or all(x[3:] == (0, 0) for v in cases(m, 1).values() for x in v), cases(m, 1)

def hauteur_sauvegarde(_):
    """Hauteurs enregistrées avec le projet, relues et jouées à l'allumage suivant"""
    m = neuve(img('hp0.img')); piste1(m); melodie(m, (1, 10), (3, 13), (5, 9)); h = hauteurs(m); m.appuie('EXIT')
    n = neuve(enregistre(m, 'hp.img'), 6500); assert hauteurs(n) == h == {0: [(0x25, 2)], 2: [(0x25, 7)], 4: [(0x25, 0)]}, hauteurs(n)
    r = jouees(n); assert tours(r, [2, 7, 0]), r

def shift_boutons(m):
    """SHIFT + 4 boutons, son de la piste : 10 réglages selon FILTER, MOD, FX ; rien ne bouge avant de rejoindre la valeur ; relus dans TONE SETTING"""
    m.appuie('PISTE2'); vu = {}
    for f in ('FILTER', 'MOD', 'FX'):
        m.appuie(f); m.attend(100)
        for n, (nom, mn, mx) in enumerate(GROUPES[f], 7):
            if nom in PARTIELS: continue
            av = valeur(m, nom); m.enfonce('SHIFT'); m.attend(100); milieu = 254 if av < mx else 0
            e = bouton(m, n, milieu); assert e[0] == 'TRACK 2:' and e[1].startswith(nom) and nombre(e[1].split()[-1]) == av, (nom, av, e)
            e = bouton(m, n, 254 - milieu, 60); vu[nom] = nombre(e[1].split()[-1]); assert vu[nom] != av and mn < vu[nom] < 0 + (mn + mx) // 2, (nom, av, e)
            m.relache('SHIFT'); m.attend(100)
    for nom, v in vu.items(): assert valeur(m, nom) == v, (nom, valeur(m, nom), v)
    assert len(vu) == 10

def shift_partiels(m):
    """SHIFT + 4 boutons, partiels : ADSR sous SOUND, Filter Type et Env Depth sous FILTER ; mêmes écritures que la page PARTIAL ; piste 6 aussi"""
    m.appuie('PISTE2'); ecr = []; R = lambda i: m.vm.reg(getattr(V, f'UC_ARM_REG_R{i}'))
    def note(vm): ecr.append((R(0), R(1), R(2) - (R(2) >> 31 << 32), R(3), vm.u32(vm.reg(V.UC_ARM_REG_SP))))
    m.vm.watch(0x6009CB9C, note); m.vm.mu.ctl_flush_tb()
    def tour(f, n, *pos):
        ecr.clear(); m.enfonce('SHIFT'); m.attend(100); e = bouton(m, n, *pos); r = [x for x in ecr if x[0] > 0x30]
        m.relache('SHIFT'); m.attend(100); return e[1], list(dict.fromkeys(r))
    def piste(t):
        for f, n, nom, g, i, fin in (('SOUND', 7, 'Attack', 0x62, 0x7F1, 240), ('SOUND', 8, 'Decay', 0x62, 0x7F3, 240), ('SOUND', 9, 'Sustain', 0x62, 0x7F7, 240),
                                     ('SOUND', 10, 'Release', 0x62, 0x7F4, 240), ('FILTER', 9, 'Filter Type', 0x3E, 0x868, 240), ('FILTER', 10, 'Env Depth', 0x59, 0x7E1, 240)):
            m.appuie(f); m.attend(100); e, r = tour(f, n, 0, 255, fin); assert e.startswith(nom), e
            v = {0x868: 6, 0x7E1: 57}.get(i, 240 * 1023 // 255); assert r[-4:] == [(g + t, i, v, p, 16) for p in range(4)], (nom, r)
            e2, r = tour(f, n, 100 if fin > 200 else 0); assert e2 == e and not r, (nom, 'saute', e2, r)
    piste(1); m.appuie('PISTE2'); m.attend(200); m.appuie('ENTER'); m.attend(900); piste(5)
    # page PARTIAL de Roland : ses boutons repartent de nos valeurs, et le mode VCF change le type visé
    m.appuie('SHIFT+SOUND'); m.molette(-6, 60); m.molette(1); m.appuie('ENTER'); m.molette(13, 90); assert m.ecran()[0].startswith('14:FILTER'), m.ecran()
    bouton(m, 7, 0, 250); m.appuie('EXIT'); m.appuie('EXIT'); m.appuie('FILTER'); m.attend(700); e, r = tour('FILTER', 9, 0, 255)
    assert r[-4:] == [(0x47 + 5, 0x97E, 3, p, 16) for p in range(4)] and 'TYPE' in e.upper(), (e, r)

PAD_REGLAGES = {'SOUND': ('Attack', 'Decay', 'Sustain', 'Release'), 'FILTER': ('Cutoff', 'Resonance', 'Filter Type', 'Env Depth'),
                'MOD': ('Coarse Tune', 'Oct Shift', 'Fine Tune', 'PitchEnvDep'), 'FX': ('Delay Send', 'Rev Send', 'Pan', 'Level')}

def lit_pad(m, n):
    """Réglages du pad n dans les pages PAD EDIT : {(page, ligne): valeur}, écran par écran"""
    m.appuie('SHIFT+SOUND'); m.appuie(f'PAD{n}'); m.appuie('ENTER'); vu = {}
    m.enfonce('SHIFT'); m.attend(60); m.molette(-12, 60); m.relache('SHIFT'); m.attend(100)
    for page, saut, lignes in (('PAD  EDIT', 0, 14), ('TVF/TVA', 7, 8), ('PITCH ENV', 1, 14), ('TVF  ENV', 1, 14), ('TVA  ENV', 1, 9)):
        m.enfonce('SHIFT'); m.attend(60); [m.molette(1, 110) for _ in range(saut)]; m.relache('SHIFT'); m.attend(100)
        for i in range(lignes):
            a, b = m.ecran(); assert a.startswith(page), (page, a); nom, val = b.rsplit(None, 1); vu[page, nom] = val; m.molette(1 if i < lignes - 1 else 0, 110)
            if m.ecran() == (a, b): m.attend(150)      # écran redessiné en retard
    ferme(m); m.appuie('EXIT'); return vu

def shift_pad(m):
    """SHIFT + pad + 4 boutons, piste drum : 16 réglages du pad, écran « PAD n », mêmes valeurs dans PAD EDIT, autres pads intacts"""
    pads(m); avant = lit_pad(m, 6); voisin = lit_pad(m, 7); m.appuie('EXIT'); m.appuie('PAD3'); vus = {}
    for f, noms in PAD_REGLAGES.items():
        m.appuie(f); m.enfonce('SHIFT'); m.attend(80); m.appuie('PAD6'); m.attend(100)
        for k, nom in enumerate(noms):
            bouton(m, 7 + k, 0, 255); e = bouton(m, 7 + k, 200); assert e[0] == 'PAD 6:' and e[1].startswith(nom), (nom, e); vus[nom] = e[1][len(nom):].strip()
        m.relache('SHIFT'); m.attend(600); m.appuie('EXIT')
    apres = lit_pad(m, 6); print('     ', vus); diff = {k: v for k, v in apres.items() if v != avant.get(k)}
    lieu = {'Attack': ('TVA  ENV', 'Time 1'), 'Decay': ('TVA  ENV', 'Time 3'), 'Sustain': ('TVA  ENV', 'Level 3'), 'Release': ('TVA  ENV', 'Time 4'),
            'Cutoff': ('TVF/TVA', 'Cutoff'), 'Resonance': ('TVF/TVA', 'Reso'), 'Filter Type': ('TVF/TVA', 'Filter'), 'Env Depth': ('TVF  ENV', 'Depth'),
            'Oct Shift': ('PAD  EDIT', 'Key Offset'), 'Fine Tune': ('PAD  EDIT', 'Fine Ofst'), 'PitchEnvDep': ('PITCH ENV', 'Depth'),
            'Delay Send': ('PAD  EDIT', 'Delay Send'), 'Rev Send': ('PAD  EDIT', 'Reverb Send'), 'Pan': ('PAD  EDIT', 'Pan'), 'Level': ('PAD  EDIT', 'Level')}
    assert set(lieu.values()) <= set(apres), sorted(apres)
    for nom, l in lieu.items():
        if nom != 'Oct Shift': assert apres[l] == vus[nom], (nom, vus[nom], apres[l])
    assert set(diff) <= set(lieu.values()), diff; assert len(diff) >= 12, diff
    v2 = lit_pad(m, 7); assert v2 == voisin, {k: (voisin.get(k), v) for k, v in v2.items() if v != voisin.get(k)}

def shift_pad_gestes(m):
    """SHIFT + boutons, piste drum : PAD 1 au départ, dernier pad joué, valeur à rejoindre, Oct Shift garde les demi-tons, piste tone inchangée"""
    pads(m); m.appuie('FX'); m.enfonce('SHIFT'); m.attend(80); e = bouton(m, 10, 40, 60); m.relache('SHIFT'); assert e == ('PAD 1:', 'Level        127'), e   # à rejoindre
    m.enfonce('SHIFT'); m.attend(80); m.appuie('PAD9'); e = bouton(m, 9, 0, 255); m.relache('SHIFT'); assert e[0] == 'PAD 9:', e; m.appuie('EXIT'); m.attend(200)
    pads(m); m.appuie('PAD5'); m.appuie('MOD'); m.enfonce('SHIFT'); m.attend(80); e = bouton(m, 7, 0, 255, 150); assert e[0] == 'PAD 5:', e; demi = int(e[1].split()[-1]); assert demi == 4, e
    e = bouton(m, 8, 0, 128, 190); assert e[1].split()[-1] == '+1', e; m.relache('SHIFT'); m.attend(100)
    m.enfonce('SHIFT'); m.attend(80); e = bouton(m, 7, 150, 151); assert e[1].split()[-1] == '+16', e; m.relache('SHIFT')
    m.attend(200); n = pad(m, 5); assert debuts(n, 1), n
    m.appuie('PISTE2'); m.enfonce('SHIFT'); m.attend(80); e = bouton(m, 7, 100, 140); m.relache('SHIFT'); assert 'PAD' not in e[0] and e[0].startswith('TRACK 2'), e

def shift_son_du_clip(m):
    """SHIFT + bouton, Sound Src = CLIP : les partiels du son du clip changent, comme dans la page PARTIAL"""
    m.appuie('PISTE2'); ecrit_pas(m, 1, 2); m.appuie('EXIT'); m.appuie('NOTE'); m.appuie('SHIFT+PISTE2'); m.molette(-10, 60)
    for _ in range(12):
        if 'Sound Src' in m.ecran()[1]: break
        m.molette(1)
    m.appuie('ENTER'); m.molette(1); assert m.ecran()[1].endswith('CLIP'), m.ecran(); m.appuie('ENTER'); m.appuie('EXIT'); m.appuie('EXIT'); m.attend(500)
    ecr = []; R = lambda i: m.vm.reg(getattr(V, f'UC_ARM_REG_R{i}'))
    m.vm.watch(0x6009CB9C, lambda vm: ecr.append((R(0), R(1), R(3), vm.u32(vm.reg(V.UC_ARM_REG_SP)))) if R(0) > 0x30 else None); m.vm.mu.ctl_flush_tb()
    m.appuie('SHIFT+SOUND'); m.molette(-6, 60); m.molette(1); m.appuie('ENTER'); m.molette(-30, 50); m.molette(15, 90); assert m.ecran()[0].startswith('16:ENV AMP')
    bouton(m, 9, 0, 200); roland = ecr[-4:]; m.appuie('EXIT'); m.appuie('EXIT'); ecr.clear()
    m.appuie('SOUND'); m.enfonce('SHIFT'); m.attend(80); bouton(m, 9, 255, 0, 50); m.relache('SHIFT'); assert ecr[-4:] == roland and roland[0][3] != 16, (ecr[-4:], roland)

def shift_reappui(m):
    """SHIFT + bouton : relâcher SHIFT redemande de rejoindre la valeur"""
    m.appuie('PISTE2'); m.enfonce('SHIFT'); m.attend(100)
    e = bouton(m, RES, 0, 254, 200); assert e[1].endswith('+36'), e
    m.relache('SHIFT'); m.attend(60); bouton(m, RES, 100); m.enfonce('SHIFT'); m.attend(60)
    e = bouton(m, RES, 90); assert e[1].endswith('+36'), e
    e = bouton(m, RES, 190, 210); assert e[1].endswith('+41'), e
    m.relache('SHIFT')

def shift_autres_pistes(m):
    """SHIFT + bouton : seule la piste sélectionnée change ; drum = le pad choisi"""
    m.appuie('PISTE2'); a = valeur(m, CUT)
    m.appuie('PISTE3'); m.appuie('SHIFT+SOUND'); m.appuie('ENTER'); m.appuie('ENTER'); m.attend(600); m.appuie('EXIT'); m.appuie('EXIT')
    m.enfonce('SHIFT'); m.attend(100); e = bouton(m, CUT, 0, 254, 20); m.relache('SHIFT'); m.attend(100)
    assert e == ('TRACK 3:', 'Cutoff       -54'), e
    assert valeur(m, CUT) == -54; m.appuie('PISTE2'); assert valeur(m, CUT) == a
    m.appuie('PISTE1'); m.enfonce('SHIFT'); m.attend(100); e = bouton(m, CUT + 1, 0, 254, 20); m.relache('SHIFT')
    assert e[0] == 'PAD 1:' and e[1].startswith('Resonance'), e; m.appuie('PISTE2'); assert valeur(m, CUT) == a

def catch_natif(m):
    """SHIFT + bouton puis SHIFT relâché, Knob Mode CATCH : la fonction normale ne saute pas"""
    m.appuie('SHIFT+FILTER')
    for _ in range(12):                                    # menu SYSTEM, première ligne : Knob Mode
        if 'SYSTEM' in ' '.join(m.ecran()): break
        m.molette(1)
    m.appuie('ENTER'); assert 'DIRECT' in m.ecran()[1] or 'DIRECT' in m.ecran()[0], m.ecran()
    m.appuie('ENTER'); m.molette(1); m.appuie('EXIT'); m.appuie('EXIT'); m.appuie('EXIT')
    m.appuie('PISTE2'); m.appuie('FILTER'); a = valeur(m, CUT)
    bouton(m, RES, 0, 254, *range(240, 126, -8), 128)     # bouton FILTER = Cutoff piste 2, rattrapé à 0
    m.enfonce('SHIFT'); m.attend(100); bouton(m, RES, 60, 200, 250); m.relache('SHIFT'); m.attend(100)
    e = bouton(m, RES, 240, 220); assert e[1].split()[-1] == '0' and valeur(m, CUT) == 0, (e, a)
    e = bouton(m, RES, 120, 100); assert e[1].endswith('-14'), e

def shift_huit_pistes(m):
    """SHIFT + bouton sur la piste 6 (MC-107)"""
    m.appuie('PISTE2'); a = valeur(m, CUT); m.appuie('PISTE2'); m.attend(200)
    m.appuie('SHIFT+SOUND'); m.appuie('ENTER'); m.appuie('ENTER'); m.attend(600); m.appuie('EXIT'); m.appuie('EXIT')
    m.enfonce('SHIFT'); m.attend(100); e = bouton(m, CUT, 0, 254, 20); m.relache('SHIFT'); m.attend(100)
    assert e == ('TRACK 6:', 'Cutoff       -54'), e
    assert valeur(m, CUT) == -54; m.appuie('PISTE2'); m.attend(200); assert valeur(m, CUT) == a, (valeur(m, CUT), a)

def shift_step_edit(m):
    """STEP EDIT : LEN garde son rôle, avec ou sans SHIFT"""
    m.appuie('PISTE2'); ecrit_pas(m, 1, 2); m.vm.panel.pot(10, 7); m.attend(200); assert m.ecran()[1].split()[-1] in ('2.00', '2.0'), m.ecran()
    m.enfonce('SHIFT'); m.attend(100); a = bouton(m, 7, 0, 254); m.relache('SHIFT'); assert 'Cutoff' not in ' '.join(a), a
    m.appuie('EXIT'); m.appuie('NOTE'); assert valeur(m, CUT) == 0

def shift_sauvegarde(m):
    """SHIFT + bouton : le réglage est sauvé avec le projet"""
    m.appuie('PISTE2')
    def lus(m):                                            # bouton tourné trop loin de la valeur : affichée sans être changée
        r = []
        for f in ('SOUND', 'FILTER'):
            m.appuie(f); m.attend(100); m.enfonce('SHIFT'); m.attend(100); r += [bouton(m, n, 255)[1] for n in ((7, 8, 9, 10) if f == 'SOUND' else (9, 10))]; m.relache('SHIFT'); m.attend(100)
        return r
    for f in ('FILTER', 'FX', 'SOUND'):
        m.appuie(f); m.attend(100); m.enfonce('SHIFT'); m.attend(100)
        for n in (7, 8, 9, 10): bouton(m, n, 254, 0, 60)
        m.relache('SHIFT'); m.attend(100)
    v = [valeur(m, n) for n in (CUT, RES, DLY, REV)]; assert v == [-34, -34, 30, 30], v; p = lus(m); assert p[0].split()[-1] == '240', p
    m.appuie('PROJECT'); m.molette(1); m.appuie('ENTER'); m.appuie('ENTER'); m.molette(1); m.appuie('ENTER'); m.attend(3500)
    f = os.path.join(TMP, 'projet2.img'); open(f, 'wb').write(m.vm.sd.card.data)
    n2 = rallume(f); os.unlink(f)
    n2.appuie('PISTE2'); assert [valeur(n2, n) for n in (CUT, RES, DLY, REV)] == v; assert lus(n2) == p, (lus(n2), p)

def panic(m):
    """Geste SHIFT+PROJECT+PLAY ; rend l'écran"""
    m.enfonce('SHIFT'); m.attend(60); m.enfonce('PROJECT'); m.attend(60)
    m.appuie('PLAY', 60, 900); e = m.ecran(); m.relache('PROJECT'); m.relache('SHIFT'); m.attend(100); return e

def panic_hold(m):
    """SHIFT+PROJECT+PLAY : l'arpège gardé par HOLD s'arrête, une nouvelle note rejoue"""
    m.appuie('PISTE2'); reglages(m, 'CHORD', Chord='ON'); reglages(m, 'ARP', Arp='ON', Hold='ON')
    k0 = m.marque(); pad(m, 2, 300, 600); k = m.marque(); m.attend(500); assert debuts(m.notes(k), 2), 'HOLD ne tient pas'
    e = panic(m); assert e == ('PANIC 3/3', 'All Sound Off'), e
    k = m.marque(); m.attend(1500); assert not debuts(m.notes(k), 2), m.notes(k); assert not bloquees(m.notes(k0)), bloquees(m.notes(k0))
    assert debuts(pad(m, 2, 500), 2); panic(m); k = m.marque(); m.attend(600); assert not debuts(m.notes(k), 2)

def panic_lecture(m):
    """SHIFT+PROJECT+PLAY : la lecture s'arrête et reste arrêtée ; à l'arrêt, elle ne démarre pas"""
    m.appuie('PISTE2')
    for p in (1, 5, 9, 13): ecrit_pas(m, p, 2); m.appuie('EXIT')
    m.appuie('NOTE'); k0 = m.marque(); m.appuie('PLAY'); m.attend(700); assert debuts(m.notes(k0), 2)
    panic(m); k = m.marque(); m.attend(2200); assert not debuts(m.notes(k), 2), m.notes(k); assert not bloquees(m.notes(k0)), bloquees(m.notes(k0))
    panic(m); k = m.marque(); m.attend(2200); assert not debuts(m.notes(k), 2), 'la lecture a démarré'
    m.appuie('PLAY'); k = m.marque(); m.attend(1500); assert debuts(m.notes(k), 2), 'PLAY ne marche plus'; m.appuie('PLAY')

def panic_16_canaux(m):
    """SHIFT+PROJECT+PLAY : All Sound Off arrive au moteur de son sur les 16 canaux ; pad tenu ensuite relâché sans dégât"""
    m.appuie('PISTE2'); reglages(m, 'CHORD', Chord='ON'); m.enfonce('PAD2'); m.attend(200); recu = []
    def son(vm):                                           # anneau du cœur du son
        w = vm.reg(V.UC_ARM_REG_R0)
        if w >> 16 & 0xFF == 120 and w & 0xF == 0xB: recu.append(w >> 8 & 15)     # une seule fois chacun, en plus des autres voix
    m.vm.watch(0x0102401A, son); m.vm.mu.ctl_flush_tb()
    panic(m); assert recu == list(range(16)), recu
    m.relache('PAD2'); m.attend(200); assert len(debuts(pad(m, 2), 2)) == 3; assert len(debuts(pad(m, 5), 2)) == 3

def panic_etapes(m):
    """Arrêt d'urgence à l'arrêt, arpège HOLD qui joue : étapes affichées une à une, rien de bloqué, OFF répond"""
    m.appuie('PISTE2'); reglages(m, 'CHORD', Chord='ON'); reglages(m, 'ARP', Arp='ON', Hold='ON')
    pad(m, 2, 300, 600); k0 = m.marque(); vus = []
    m.enfonce('SHIFT'); m.attend(60); m.enfonce('PROJECT'); m.attend(60); m.enfonce('PLAY')
    for _ in range(18): m.attend(50); vus.append(m.ecran()[0])
    for t in ('PLAY', 'PROJECT', 'SHIFT'): m.relache(t)
    assert [v for i, v in enumerate(vus) if v.startswith('PANIC') and v not in vus[:i]] == ['PANIC 2/3', 'PANIC 3/3'], vus
    k = m.marque(); m.attend(1500); assert not debuts(m.notes(k), 2) and not bloquees(m.notes(k0)); assert debuts(pad(m, 2, 400), 2); panic(m)

def volumes(m, depuis=0):
    """[(ms, canal, valeur)] des CC 11 envoyés au cœur du son"""
    return [(c / 180000, (p[1] & 15) + 1, p[3]) for c, p in m.vm.core1.sent[depuis:] if p[0] == 0x1B and p[1] >> 4 == 0xB and p[2] == 11]

def baisse(v, piste, plancher, montee):
    """Une seule baisse de la piste : descend au plancher, remonte sans creux à 127 en `montee` ms ; mêmes valeurs sur la 2e voix"""
    a, b = ([(t, x) for t, c, x in v if c == q] for q in (piste, piste + 8)); assert [x for _, x in a] == [x for _, x in b] and a, v
    i = min(range(len(a)), key=lambda i: a[i][1]); xs = [x for _, x in a]; assert xs[i] == plancher and xs[-1] == 127, xs
    assert xs[:i + 1] == sorted(xs[:i + 1], reverse=True) and xs[i:] == sorted(xs[i:]) and all(x != y for x, y in zip(xs, xs[1:])), xs
    assert abs(a[-1][0] - a[i][0] - montee) <= 25, (a[i], a[-1]); return a[i][0]

def src(m, n):
    """Piste drum sélectionnée : PAD EDIT du pad n, page laissée ouverte sur SidechainSrc ; rend ON ou OFF"""
    m.appuie('SHIFT+SOUND'); m.appuie(f'PAD{n}'); m.appuie('ENTER'); m.molette(-14, 60); m.molette(2)
    assert m.ecran()[0] == f'PAD  EDIT: PAD {n}' and m.ecran()[1].startswith('SidechainSrc '), m.ecran(); return m.ecran()[1][12:].strip()

def pads(m): m.appuie('CLIP'); m.appuie('NOTE')       # 16 pads affichés ; NOTE deux fois ouvrirait le clavier

def source(m, n, on=True):
    """Choisit ou retire le pad n comme source du sidechain"""
    src(m, n); m.appuie('ENTER'); m.molette(1 if on else -1); assert m.ecran()[1].endswith(' ON' if on else 'OFF'), m.ecran()
    m.appuie('ENTER'); m.appuie('EXIT'); m.appuie('EXIT'); pads(m)

def sidechain_pads(m):
    """PAD EDIT : SidechainSrc après Level et Pan, OFF au départ, suit le pad frappé ; plusieurs sources ; un pad non choisi ne fait rien"""
    m.appuie('SHIFT+SOUND'); m.appuie('ENTER'); m.molette(-14, 60); vu = []
    for _ in range(14): vu.append(m.ecran()[1][:12].strip()); m.molette(1)
    assert vu[:4] == ['Level        127'[:12].strip(), 'Pan', 'SidechainSrc', 'Delay Send'] and len(set(vu)) == 14, vu
    m.appuie('EXIT'); m.appuie('EXIT'); source(m, 9); source(m, 3); assert [src(m, 9)] == ['ON']; pad(m, 1); assert m.ecran()[1].endswith('OFF'), m.ecran()
    pad(m, 3); assert m.ecran()[1].endswith(' ON'), m.ecran(); m.appuie('EXIT'); m.appuie('EXIT')
    m.appuie('PISTE2'); reglages(m, 'SIDECHAIN', Sidechain='ON'); m.appuie('PISTE1'); r = []
    for n in range(1, 17): k = m.marque(); pad(m, n, 60, 400); r += [n] if volumes(m, k) else []
    assert r == [3, 9], r; source(m, 9, False); k = m.marque(); pad(m, 9); assert not volumes(m, k); pad(m, 3); assert volumes(m, k)

def sidechain_mute(m):
    """Pad source muté (piste tenue + pad) : plus de baisse, à la main ni en lecture ; une autre source continue ; démuté, ça repart"""
    def mute(txt): m.enfonce('PISTE1'); m.attend(80); m.appuie('PAD9', 60, 60); assert m.ecran()[0] == txt, m.ecran(); m.relache('PISTE1'); m.attend(1200)
    def nb(n): k = m.marque(); pad(m, n, 60, 400); return len(volumes(m, k)) > 0
    source(m, 9); source(m, 3); m.appuie('PISTE2'); reglages(m, 'SIDECHAIN', Sidechain='ON'); m.appuie('PISTE1'); pads(m); assert nb(9)
    mute('Mute Pad:9'); assert not nb(9) and nb(3)
    pad(m, 9)
    for t in ('SEQ', 'PAD1', 'PAD5', 'PAD9', 'PAD13', 'SEQ', 'NOTE'): m.appuie(t)
    k = m.marque(); lecture(m); assert not volumes(m, k), volumes(m, k)
    mute('Mute Off Pad:9'); assert nb(9); k = m.marque(); r, _ = lecture(m); assert len([x for _, c, x in volumes(m, k) if c == 2 and x == 25]) >= 4 and debuts(r, 1)

def new_lecture(m):
    """NEW en lecture : question ; NO et EXIT gardent la musique, YES arrête puis « Prj is not saved » ; à l'arrêt rien ne change"""
    m.appuie('PISTE2'); ecrit_pas(m, 1, 2); m.appuie('EXIT'); pads(m); m.appuie('PLAY'); m.attend(300)
    m.appuie('PROJECT'); m.molette(-6, 60); m.molette(2); assert 'NEW' in m.ecran()[1]
    def joue(): k = m.marque(); m.attend(2100); return bool(debuts(m.notes(k), 2))
    q = ("SONG'S PLAYING", 'New prj?[NO] YES')
    m.appuie('ENTER'); assert m.ecran() == q, m.ecran(); assert joue() and m.ecran() == q
    m.appuie('ENTER'); m.attend(200); assert m.ecran() == ('PROJECT:', '·NEW') and joue(), m.ecran()
    m.appuie('ENTER'); m.molette(1); assert m.ecran()[1] == 'New prj? NO[YES]'; m.molette(-1); assert m.ecran() == q
    m.molette(1); m.appuie('EXIT'); m.attend(200); assert m.ecran() == ('PROJECT:', '·NEW') and joue(), m.ecran()
    m.appuie('ENTER'); assert m.ecran() == q; m.molette(1); m.appuie('ENTER'); m.attend(300)
    assert m.ecran()[0] == 'Prj is not saved' and not joue(), m.ecran()
    m.appuie('EXIT'); m.attend(200); m.molette(1); m.molette(-1); assert m.ecran() == ('PROJECT:', '·NEW'), m.ecran()
    m.appuie('ENTER'); assert m.ecran()[0] == 'Prj is not saved', m.ecran()

def new_off(_):
    """NEW en lecture, puis interrupteur sur OFF : la question d'extinction passe devant"""
    m = neuve(); m.appuie('PLAY'); m.attend(300); m.appuie('PROJECT'); m.molette(2); m.appuie('ENTER'); assert m.ecran()[0] == "SONG'S PLAYING"
    assert bouton_off(m)[0] == 'SAVE PROJECT?', m.ecran(); m.appuie('ENTER'); m.attend(600); assert m.coupe

def sidechain_page(m):
    """SIDECHAIN : 4 réglages, OFF par défaut, bornes ; OFF n'envoie rien"""
    m.appuie('PISTE2'); assert [lit(m, 'SIDECHAIN', x) for x in ('Sidechain', 'Depth', 'Attack', 'Release')] == ['OFF', '80%', '0ms', '200ms']
    for r in ({'Depth': '100%'}, {'Depth': '0%'}, {'Attack': '100ms'}, {'Release': '1000ms'}, {'Release': '10ms'}): reglages(m, 'SIDECHAIN', **r)
    k = m.marque(); m.appuie('PISTE1'); pad(m, 1); assert not volumes(m, k), volumes(m, k)

def sidechain_pad(m):
    """SIDECHAIN ON : le pad 1 de la piste 1 baisse la piste 2 seule, avant la note ; les autres pads non ; OFF en pleine baisse rend le volume"""
    source(m, 1); m.appuie('PISTE2'); reglages(m, 'SIDECHAIN', Sidechain='ON'); m.appuie('PISTE1'); m.attend(300)
    k = m.marque(); n = pad(m, 1, 60, 500); v = volumes(m, k); assert {c for _, c, _ in v} == {2, 10}, v
    baisse(v, 2, 25, 200); assert v[0][0] <= [t for t, p, x, y in n if y][0], (v[0], n)
    k = m.marque(); pad(m, 2); pad(m, 5); assert not volumes(m, k)
    m.appuie('PISTE2'); k = m.marque(); pad(m, 1); assert not volumes(m, k), 'un pad de la piste tone déclenche'
    reglages(m, 'SIDECHAIN', Release='1000ms'); m.appuie('PISTE1'); pad(m, 1, 60, 0); m.appuie('PISTE2'); reglages(m, 'SIDECHAIN', Sidechain='OFF')
    m.attend(1200); assert [x for _, c, x in volumes(m) if c == 2][-1] == 127

def sidechain_attaque(m):
    """SIDECHAIN : Attack 50 ms, Depth 100 %, Release 500 ms respectés ; une 2e frappe repart d'où on en est"""
    source(m, 1); m.appuie('PISTE2'); reglages(m, 'SIDECHAIN', Sidechain='ON', Depth='100%', Attack='50ms', Release='500ms'); m.appuie('PISTE1'); pads(m)
    k = m.marque(); pad(m, 1, 60, 900); v = volumes(m, k); bas = baisse(v, 2, 0, 500); assert 30 <= bas - v[0][0] <= 60, (v[0], bas)
    k = m.marque(); pad(m, 1, 60, 150); pad(m, 1, 60, 900); xs = [x for _, c, x in volumes(m, k) if c == 2]; assert xs.count(0) == 2 and xs[-1] == 127, xs

def sidechain_lecture(m):
    """SIDECHAIN en lecture : 4 noires de grosse caisse = 4 baisses, notes tone intactes avec CHORD + ARP, plein volume à l'arrêt ; débit limité"""
    source(m, 1)
    for t in ('CLIP', 'NOTE', 'PAD1', 'SEQ', 'PAD1', 'PAD5', 'PAD9', 'PAD13', 'NOTE'): m.appuie(t)      # pad 1 choisi, puis 4 pas
    m.appuie('PISTE2'); reglages(m, 'CHORD', Chord='ON'); reglages(m, 'ARP', Arp='ON'); ecrit_pas(m, 1, 2); m.appuie('EXIT')
    ref, _ = lecture(m); reglages(m, 'SIDECHAIN', Sidechain='ON'); k = m.marque(); r, tout = lecture(m); v = volumes(m, k)
    coups = [t for t, p, n, x in r if p in (1, 9) and x]; bas = [t for t, c, x in v if c == 2 and x == 25]; assert len(coups) >= 4, r
    assert len(bas) == len(coups) and all(abs(a - b) < 3 for a, b in zip(coups, bas)), (coups, bas)
    assert debuts(r, 2) == debuts(ref, 2) and not bloquees(tout), (debuts(r, 2), debuts(ref, 2))
    m.attend(400); v = [x for x in volumes(m, k) if x[1] == 2]; assert v[-1][2] == 127 and all(b[0] - a[0] > 5 or b[2] == 25 or a[2] == 25 for a, b in zip(v, v[1:])), v

def sidechain_panic(m):
    """SIDECHAIN + arrêt d'urgence en pleine baisse : pas de CC 11 pendant les étapes, puis retour à plein volume"""
    source(m, 1); m.appuie('PISTE2'); reglages(m, 'SIDECHAIN', Sidechain='ON', Release='1000ms'); m.appuie('PISTE1'); pads(m); pad(m, 1, 60, 0)
    e = panic(m); assert e[0] == 'PANIC 3/3', e; m.attend(1500); assert [x for _, c, x in volumes(m) if c == 2][-1] == 127
    k = m.marque(); pads(m); pad(m, 1, 60, 1200); baisse(volumes(m, k), 2, 25, 1000)

def enregistre(m, nom):
    """PROJECT, SAVE ; rend l'image de la carte"""
    m.appuie('PROJECT'); m.molette(1); m.appuie('ENTER'); m.appuie('ENTER'); m.molette(1); m.appuie('ENTER'); m.attend(3500)
    f = os.path.join(TMP, nom); open(f, 'wb').write(m.vm.sd.card.data); return f

def allumage_reglages(_):
    """Projet enregistré : CHORD agit dès l'allumage, sans ouvrir de page"""
    m = neuve(img('al.img')); reglages(m, 'CHORD', Chord='ON'); n = neuve(enregistre(m, 'al2.img'), 6500)
    pads(n); assert len(debuts(pad(n, 2), 2)) == 3, n.ecran()

def a_l_allumage(nom):
    """Carte avec un projet enregistré (CHORD ON en piste 2) ; rend l'image et une machine arrêtée sur la question"""
    m = neuve(img('q0-' + nom)); reglages(m, 'CHORD', Chord='ON'); f = enregistre(m, nom)
    n = Machine(['mc107-0.pat'] + TRIO, carte=f, ms=2300); n.coupe = []
    n.vm.watch(0x60091F84, lambda vm: n.coupe.append(n.marque())); n.vm.mu.ctl_flush_tb(); return f, n

def notes_pad(n): n.appuie('PISTE2'); pads(n); return len(debuts(pad(n, 2), 2))

def allumage_sans_reaction(_):
    """Allumage : LAST au départ, 5 s sans réaction = dernier projet ; écran propre pendant le chargement"""
    _, n = a_l_allumage('q1.img'); e = n.ecran(); assert e[0] == 'LOAD PROJECT?' and e[1].startswith('[LAST] EMPTY') and e[1][-1] == 's', e
    n.attend(3500); assert n.ecran()[0] == 'LOAD PROJECT?', n.ecran()
    vus = set()
    for _ in range(40): n.attend(50); vus.add(n.ecran())
    assert any(a == 'Now Loading...' for a, b in vus) and not any('EMPTY' in b for a, b in vus if a == 'Now Loading...'), vus
    n.attend(2500); assert notes_pad(n) == 3

def allumage_last(_):
    """Allumage : la molette annule les 5 s ; les autres touches attendent ; LAST + clic charge"""
    _, n = a_l_allumage('q2.img'); n.molette(1); n.attend(8000); q = ('LOAD PROJECT?', ' LAST [EMPTY]'); assert n.ecran() == q, n.ecran()
    k = n.marque(); [n.appuie(t) for t in ('PLAY', 'SEQ', 'PAD2', 'SHIFT', 'PROJECT')]; assert n.ecran() == q and not n.notes(k), n.ecran()
    n.molette(-1); assert n.ecran()[1] == '[LAST] EMPTY'; n.appuie('ENTER'); n.attend(4500); assert notes_pad(n) == 3

def allumage_vide(_):
    """Allumage : EMPTY = projet vide jouable, carte intacte, LAST reproposé ensuite ; EXIT fait pareil"""
    f, n = a_l_allumage('q3.img'); avant = bytes(n.vm.sd.card.data)
    n.molette(1); n.appuie('ENTER'); n.attend(4500); assert notes_pad(n) == 1 and bytes(n.vm.sd.card.data) == avant, n.ecran()
    ecrit_pas(n, 1, 2); n.appuie('EXIT'); r, _ = lecture(n); assert debuts(r, 2), r
    n.appuie('PROJECT'); n.appuie('EXIT'); n = Machine(['mc107-0.pat'] + TRIO, carte=f, ms=2300); assert n.ecran()[0] == 'LOAD PROJECT?'
    n.appuie('EXIT'); n.attend(4500); assert notes_pad(n) == 1

def allumage_vide_puis_off(_):
    """Allumage à vide, puis OFF et YES : ne remplace pas en silence le dernier projet"""
    f, n = a_l_allumage('q4.img'); n.molette(1); n.appuie('ENTER'); n.attend(4500); n.appuie('PISTE2')
    bouton_off(n); n.molette(1); n.appuie('ENTER'); n.attend(500); assert n.ecran()[0] == 'OVERWRITE FILE?' and not n.coupe, n.ecran()

def allumage_off(_):
    """Interrupteur sur OFF pendant la question : extinction directe"""
    _, n = a_l_allumage('q5.img'); bouton_off(n); assert n.coupe

def allumage_sans_projet(_):
    """Carte vierge ou pas de carte : pas de question"""
    for c in (img('q6.img'), None):
        n = Machine(['mc107-0.pat'] + TRIO, carte=c, ms=1); vus = set()
        for _ in range(60): n.attend(100); vus.add(n.ecran()[0])
        assert 'LOAD PROJECT?' not in vus and notes_pad(n) == 1, vus

def sidechain_sauvegarde(_):
    """SIDECHAIN : réglages sauvés avec le projet, actifs dès l'allumage"""
    m = neuve(img('sc0.img')); m.appuie('PISTE1'); source(m, 1); m.appuie('PISTE2'); reglages(m, 'SIDECHAIN', Sidechain='ON', Depth='50%', Attack='30ms', Release='400ms')
    n = neuve(enregistre(m, 'sc.img'), 6500); n.appuie('PISTE1'); pads(n); k = n.marque(); pad(n, 1, 60, 800); baisse(volumes(n, k), 2, 64, 400)
    n.appuie('PISTE2'); assert [lit(n, 'SIDECHAIN', x) for x in ('Sidechain', 'Depth', 'Attack', 'Release')] == ['ON', '50%', '30ms', '400ms']



def rallume(carte, ms=6500):
    """Allumage avec un dernier projet sur la carte : LAST, puis attend la fin du chargement"""
    n = Machine(['mc107-0.pat'] + TRIO, carte=carte, ms=2300); assert n.ecran()[0] == 'LOAD PROJECT?', n.ecran()
    n.appuie('ENTER'); n.attend(ms - 2300); return n

def neuve(img=None, ms=None):
    """Machine à part (ces essais éteignent) ; m.coupe = heures de coupure du courant"""
    n = rallume(img, ms) if ms else Machine(['mc107-0.pat'] + TRIO, carte=img); n.coupe = []
    n.vm.watch(0x60091F84, lambda vm: n.coupe.append(n.marque())); n.vm.mu.ctl_flush_tb()
    n.appuie('PISTE2'); return n

def bouton_on(m, ms=300):
    """Interrupteur à glissière ramené sur ON (GPIO 25 = 1)"""
    m.vm.panel.pins[25] = 1; m.attend(ms); return m.ecran()

def bouton_off(m, ms=700):
    """Interrupteur glissé sur OFF, et qui Y RESTE (GPIO 25 = 0) ; d'abord ramené sur ON s'il y était déjà"""
    if not m.vm.panel.pins[25]: bouton_on(m)
    m.vm.panel.pins[25] = 0; m.attend(ms); return m.ecran()

def img(nom): return carte_vierge(os.path.join(TMP, nom))

def off_sans_reaction(_):
    """OFF : question, 15 s sans réaction, extinction sans enregistrer (aller-retour bref : rien)"""
    m = neuve(img('o1.img')); vide = bytes(m.vm.sd.card.data)
    bouton_off(m, 200); bouton_on(m); assert 'SAVE' not in m.ecran()[0]
    e = bouton_off(m); assert e[0] == 'SAVE PROJECT?' and '[NO]' in e[1] and e[1].endswith('15s'), e
    m.attend(13500); assert not m.coupe, 'trop tôt'; m.attend(1800); assert m.coupe; assert bytes(m.vm.sd.card.data) == vide

def off_yes(_):
    """OFF, YES + clic pendant la lecture : projet enregistré, relu au démarrage, puis extinction ; 2e fois sans « Overwrite »"""
    m = neuve(img('o2.img')); m.enfonce('SHIFT'); m.attend(60); bouton(m, CUT, 254, 0, 60); m.relache('SHIFT'); ecrit_pas(m, 1, 2); m.appuie('EXIT')
    m.appuie('PLAY'); m.attend(400); bouton_off(m); m.molette(1); m.appuie('ENTER'); m.attend(400); assert not m.coupe
    m.attend(3000); assert m.coupe, m.ecran()
    f = os.path.join(TMP, 'o2b.img'); open(f, 'wb').write(m.vm.sd.card.data); n = neuve(f, 6500)
    assert valeur(n, CUT) == -34; bouton_off(n); n.molette(1); n.appuie('ENTER'); n.attend(3500); assert n.coupe, n.ecran()

def off_choix(_):
    """OFF : la molette annule le compte à rebours ; EXIT garde allumé ; NO + clic et 2e OFF éteignent"""
    m = neuve(img('o3.img')); bouton_off(m); m.molette(1); m.attend(17000); e = m.ecran()
    assert not m.coupe and e == ('SAVE PROJECT?', ' NO  [YES]'), e
    m.appuie('PLAY'); m.appuie('SEQ'); assert m.ecran() == e; m.appuie('EXIT'); assert m.ecran()[1] == 'Set switch to ON', m.ecran()
    m.attend(17000); assert 'SAVE' not in m.ecran()[0] and not m.coupe   # resté sur OFF : rien de plus
    bouton_on(m); assert not m.coupe; assert bouton_off(m)[0] == 'SAVE PROJECT?'; m.molette(1); m.molette(-1); m.appuie('ENTER'); m.attend(300); assert m.coupe
def off_deux_fois(_):
    """OFF, ON, OFF en moins de 3 s : extinction immédiate"""
    m = neuve(img('o4.img')); bouton_off(m); m.attend(500); bouton_off(m); assert m.coupe
def off_retour_on(_):
    """OFF puis retour sur ON : question annulée, reste allumée ; plus tard OFF repose la question, molette tournée ou non"""
    m = neuve(img('o8.img')); assert bouton_off(m)[0] == 'SAVE PROJECT?'; e = bouton_on(m); assert e == ('POWER OFF', 'Canceled'), e
    m.attend(16000); assert not m.coupe and 'SAVE' not in m.ecran()[0]
    assert bouton_off(m)[0] == 'SAVE PROJECT?'; m.molette(1); bouton_on(m); m.attend(3500); assert not m.coupe and 'SAVE' not in m.ecran()[0]
    e = bouton_off(m); assert e[0] == 'SAVE PROJECT?' and '[NO]' in e[1] and not m.coupe, e
def off_retour_on_ecriture(_):
    """OFF, YES, puis retour sur ON pendant l'écriture : projet enregistré, la machine reste allumée"""
    m = neuve(img('o9.img')); vide = bytes(m.vm.sd.card.data); bouton_off(m); m.molette(1); m.enfonce('ENTER'); m.vm.panel.pins[25] = 1; m.attend(100); m.relache('ENTER')
    m.attend(4000); assert not m.coupe and bytes(m.vm.sd.card.data) != vide; assert bouton_off(m)[0] == 'SAVE PROJECT?'
def off_sans_carte(_):
    """OFF, YES sans carte : message, la machine reste allumée ; OFF pendant ce message éteint"""
    m = neuve(); bouton_off(m); m.molette(1); m.appuie('ENTER'); m.attend(300); assert 'No SD' in ' '.join(m.ecran()), m.ecran(); m.attend(2500); assert not m.coupe
    bouton_off(m); m.attend(3000); assert m.coupe, m.ecran()
def off_autre_projet(_):
    """OFF, YES : un autre projet du même nom sur la carte n'est pas écrasé sans demander"""
    m = neuve(img('o5.img')); bouton_off(m); m.molette(1); m.appuie('ENTER'); m.attend(3500); assert m.coupe
    f = os.path.join(TMP, 'o5b.img'); open(f, 'wb').write(m.vm.sd.card.data); n = neuve(f, 6500)
    n.vm.mu.mem_write(0x6073AB00, b'\0' * 4)                       # comme un projet neuf, jamais enregistré
    bouton_off(n); n.molette(1); n.appuie('ENTER'); n.attend(400); assert n.ecran()[0] == 'OVERWRITE FILE?' and not n.coupe, n.ecran()
    n.appuie('ENTER'); n.attend(200); assert n.ecran()[0] == 'SAVE PROJECT?', n.ecran()
    n.appuie('ENTER'); n.attend(300); n.molette(1); n.appuie('ENTER'); n.attend(3500); assert n.coupe, n.ecran()
def off_pendant_ecriture(_):
    """ON puis OFF pendant l'écriture : attend la fin, puis éteint"""
    m = neuve(img('o6.img')); bouton_off(m); m.molette(1); m.enfonce('ENTER'); bouton_off(m); m.relache('ENTER')
    m.attend(3000); assert m.coupe

def off_carte_pleine(_):
    """OFF, YES carte pleine : « SD CARD FULL », la machine reste allumée"""
    f = img('o7.img'); part = f + '@@4194304'                     # partition au secteur 8192
    libre = int(''.join(c for c in subprocess.run(['mdir', '-i', part], capture_output=True, text=True).stdout.strip().splitlines()[-1] if c.isdigit()))
    b = os.path.join(TMP, 'bourre'); open(b, 'wb').truncate(libre - 20000); subprocess.run(['mcopy', '-i', part, b, '::B.BIN'], check=True); os.unlink(b)
    m = neuve(f); bouton_off(m); m.molette(1); m.appuie('ENTER'); m.attend(1500); assert m.ecran()[0] == 'SD CARD FULL', m.ecran()
    m.appuie('ENTER'); m.attend(1500); assert not m.coupe and bouton_off(m)[0] == 'SAVE PROJECT?'

def eucl_page(m, n):
    """PAD EDIT du pad n, puis SHIFT + un cran : page EUCL EDIT, première ligne"""
    m.appuie('SHIFT+SOUND'); m.appuie(f'PAD{n}'); m.appuie('ENTER'); m.molette(-14, 60); e = m.ecran()
    m.enfonce('SHIFT'); m.attend(60); m.molette(1); m.relache('SHIFT'); m.attend(150); assert m.ecran()[1].startswith('Eucl '), (e, m.ecran())

def eucl(m, n, **r):
    """Règle le moteur du pad n ; Pulse_1='5' pour la ligne « Pulse 1 »"""
    eucl_page(m, n)
    for k, v in r.items(): regle(m, k.replace('_', ' '), v)
    m.appuie('EXIT'); m.appuie('EXIT'); assert 'EDIT:' not in m.ecran()[0] and 'MENU' not in m.ecran()[0], m.ecran()

def reglage_eucl(m, n, clip=0, t=0): return m.vm.mem(m.vm.u32(0x20000318 + 4 * t) + clip * 0x5C40 + 0x5BD0 + 7 * n - 7, 7)

PAS = 60000 / 128 / 4                                      # ms par pas (128 à la noire, projet neuf)

def pose(m, n, *pas):
    """Piste drum, pads affichés : pas du pad n posés en SEQ, retour aux pads"""
    m.appuie(f'PAD{n}'); m.appuie('SEQ'); [m.appuie(f'PAD{p}') for p in pas]; m.appuie('NOTE')

def frappes(m, tours=1, pas=16, piste=1):
    """Lecture : {note : pas joués} sur un tour de clip, et vélocités"""
    k = m.marque(); m.appuie('PLAY'); m.attend(int(PAS * pas * tours) + 40); n = [x for x in m.notes(k) if x[3] and x[1] in (piste, piste + 8)]; m.appuie('PLAY'); m.attend(250)
    assert n, 'rien de joué'
    r = {}
    for ms, _, note, v in n: r.setdefault(note, []).append((ms, v))
    return r

def en_pas(r, t0): return {n: [round((ms - t0) / PAS) for ms, _ in l] for n, l in r.items()}

def bjork(n, k, r=0): return {(i + r) % n for i in range(n) if i * k % n < k}

def eucl_reglages(m):
    """EUCL EDIT : 9 lignes, valeurs de départ, bornes ; les autres pages de PAD EDIT suivent ; chaque pad a les siens"""
    piste1(m); eucl_page(m, 1); vu = []
    for _ in range(9): vu.append(' '.join(m.ecran()[1].split())); m.molette(1)
    assert vu == ['Eucl OFF', 'Pulse 1 4', 'Rotate 1 0', 'Pulse 2 0', 'Rotate 2 0', 'Rotate All 0', 'Operator OR', 'Length CLIP', 'Velocity 100'], vu
    assert m.ecran()[1].split()[0] not in ('Eucl', 'Velocity'), m.ecran(); m.molette(-1)
    regle(m, 'Velocity', '127'); m.appuie('ENTER'); m.molette(2); assert m.ecran()[1].endswith(' 127'); m.appuie('ENTER'); m.appuie('EXIT'); m.appuie('EXIT'); eucl(m, 1, Rotate_1='-3', Pulse_2='7', Operator='SUB'); assert reglage_eucl(m, 1) == bytes([0, 7, 0x80 | 125, 0x80, 0, 0, 127 ^ 100]), reglage_eucl(m, 1).hex()
    eucl(m, 16, Eucl='ON', Length='5'); assert reglage_eucl(m, 16) == bytes([0x80, 0, 0, 0, 0, 5, 0]) and not any(reglage_eucl(m, 15)), reglage_eucl(m, 16).hex()
    eucl_page(m, 1); regle(m, 'Operator', 'SUB'); assert not cases(m)

def eucl_lecture(m):
    """Clip vide, EUCL ON : 4 coups répartis puis 5, à la vélocité réglée ; un tour après l'autre pareil"""
    piste1(m); eucl(m, 1, Eucl='ON', Velocity='90'); r = frappes(m, 2); t0 = r[0x25][0][0]
    assert set(r) == {0x25} and en_pas(r, t0)[0x25][:8] == [0, 4, 8, 12, 16, 20, 24, 28] and {v for _, v in r[0x25]} == {90}, r
    eucl(m, 1, Pulse_1='5'); r = frappes(m); assert en_pas(r, r[0x25][0][0])[0x25][:5] == sorted(bjork(16, 5)), r

def eucl_operateurs(m):
    """Deux générateurs, rotations et opérateurs OR, XOR, AND, SUB ; Rotate All"""
    piste1(m); pose(m, 2, 1); a, b = bjork(16, 4), bjork(16, 6, 2)       # le pad 2 marque le pas 1
    eucl(m, 1, Eucl='ON', Pulse_2='6', Rotate_2='+2')
    def joue(attendu, quoi): r = frappes(m); t0 = r[0x27][0][0]; vu = {x for x in en_pas(r, t0).get(0x25, []) if x < 16}; assert vu == attendu, (quoi, sorted(vu), sorted(attendu))
    joue(a | b, 'OR'); eucl(m, 1, Operator='XOR'); joue(a ^ b, 'XOR'); eucl(m, 1, Operator='AND'); joue(a & b, 'AND'); eucl(m, 1, Operator='SUB'); joue(a - b, 'SUB')
    eucl(m, 1, Rotate_All='-1', Operator='OR'); joue({(x - 1) % 16 for x in a | b}, 'Rotate All')

def eucl_pas_masques(m):
    """EUCL ON masque les seuls pas du pad, OFF les rend ; 16 pads sur le même pas, tous en EUCL : 16 coups"""
    piste1(m); pose(m, 1, 1, 3); pose(m, 2, 1); z = cases(m); eucl(m, 1, Eucl='ON', Pulse_1='2'); assert cases(m) == z
    r = frappes(m); p = en_pas(r, r[0x27][0][0]); assert p[0x25][:2] == [0, 8] and p[0x27][0] == 0, p
    eucl(m, 1, Eucl='OFF'); r = frappes(m); p = en_pas(r, r[0x27][0][0]); assert p[0x25][:2] == [0, 2] and cases(m) == z, p
    b = m.vm.u32(0x20000318) + 0x5BD0; m.vm.mu.mem_write(b, bytes([0x80, 0, 0, 0, 0, 0, 0]) * 16); r = frappes(m); assert len(r) == 16 and all(l[0] == 0 for l in en_pas(r, min(x[0][0] for x in r.values())).values()), r

def eucl_en_direct(m):
    """Réglage tourné pendant la lecture : entendu tout de suite, sans arrêt"""
    piste1(m); eucl(m, 1, Eucl='ON'); eucl_page(m, 1); m.molette(1); m.appuie('ENTER'); m.appuie('PLAY'); m.attend(1000)
    k = m.marque(); m.attend(1000); a = [x for x in m.notes(k) if x[3] and x[1] in (1, 9)]; m.molette(12, 60); m.attend(150); assert m.ecran()[1].endswith(' 16'), m.ecran()
    k = m.marque(); m.attend(1000); b = [x for x in m.notes(k) if x[3] and x[1] in (1, 9)]; m.appuie('PLAY'); assert len(a) == 2 and len(b) in (7, 8, 9), (len(a), len(b))

def eucl_longueur(m):
    """Length 5 sur un clip de 16 pas : le cycle repart avec le clip"""
    piste1(m); eucl(m, 1, Eucl='ON', Pulse_1='1', Length='5'); r = frappes(m, 2); p = en_pas(r, r[0x25][0][0])[0x25]; assert p[:8] == [0, 5, 10, 15, 16, 21, 26, 31], p

def eucl_couleurs(m):
    """SEQ : coups calculés du pad choisi en bleu, ses pas masqués éteints ; un autre pad garde ses pas rouges"""
    piste1(m); pose(m, 1, 2); pose(m, 2, 3); eucl(m, 1, Eucl='ON'); m.appuie('PAD1'); m.appuie('SEQ'); m.attend(300)
    bleu = lambda c: c & 255 and c & 255 > c >> 16; c = [x[1] for x in couleurs(m)]; assert [i for i in range(16) if bleu(c[i])] == [0, 4, 8, 12] and 0xcc not in [x >> 16 for x in c], [hex(x) for x in c]
    m.appuie('NOTE'); m.appuie('PAD2'); m.appuie('SEQ'); m.attend(300); c = [x[1] for x in couleurs(m)]; assert not any(map(bleu, c)) and c[2] >> 16 == 0xcc, [hex(x) for x in c]
    m.appuie('NOTE'); m.appuie('PAD1'); m.appuie('SEQ'); m.appuie('PLAY'); m.attend(3000); m.appuie('PLAY'); m.attend(400); c = [x[1] for x in couleurs(m)]; assert [i for i in range(16) if bleu(c[i])] == [0, 4, 8, 12], [hex(x) for x in c]

def eucl_mute(m):
    """Pad muté (piste tenue + pad) : ses coups calculés se taisent, l'autre pad continue ; démuté, ça repart"""
    piste1(m); eucl(m, 1, Eucl='ON'); eucl(m, 2, Eucl='ON', Pulse_1='2'); assert set(frappes(m)) == {0x25, 0x27}
    def mute(t): m.enfonce('PISTE1'); m.attend(80); m.appuie('PAD1', 60, 60); assert m.ecran()[0] == t, m.ecran(); m.relache('PISTE1'); m.attend(1200)
    mute('Mute Pad:1'); r = frappes(m); assert set(r) == {0x27}, r; mute('Mute Off Pad:1'); assert set(frappes(m)) == {0x25, 0x27}

def eucl_sidechain(m):
    """Les coups calculés d'un pad source déclenchent le sidechain"""
    source(m, 1); m.appuie('PISTE2'); reglages(m, 'SIDECHAIN', Sidechain='ON'); m.appuie('PISTE1'); eucl(m, 1, Eucl='ON', Pulse_1='2')
    k = m.marque(); m.appuie('PLAY'); m.attend(1900); m.appuie('PLAY'); v = volumes(m, k); assert v, v
    eucl(m, 1, Eucl='OFF'); m.attend(800); k = m.marque(); m.appuie('PLAY'); m.attend(1900); m.appuie('PLAY'); assert not volumes(m, k)

def eucl_copie(m):
    """COPY, CLIP ALL : les réglages suivent le clip et restent séparés"""
    piste1(m); pose(m, 2, 1); eucl(m, 1, Eucl='ON', Pulse_1='3', Rotate_2='-2'); z = reglage_eucl(m, 1); m.appuie('SEQ'); m.attend(300); m.appuie('CLIP'); m.attend(300); m.appuie('SHIFT+FX'); m.attend(300); assert m.ecran() == ('COPY:', '·CLIP ALL'), m.ecran()
    m.appuie('ENTER'); m.appuie('ENTER'); m.molette(1); m.appuie('ENTER'); m.molette(1); m.appuie('ENTER'); m.attend(1500); assert reglage_eucl(m, 1, 1) == z != bytes(7), (m.ecran(), z)
    m.appuie('EXIT'); eucl(m, 1, Eucl='OFF'); assert reglage_eucl(m, 1, 1) == z

def eucl_clip_neuf(m):
    """Clip créé sur une place qui avait des réglages : tout repart à OFF, les autres clips ne bougent pas"""
    b = m.vm.u32(0x20000318) + 0x5BD0; m.vm.mu.mem_write(b, b'\x81\2\3\4\5\6\7' * 16); m.vm.mu.mem_write(b + 0x5C40, b'\x81\2\3\4\5\6\7' * 16)
    pads(m); m.appuie('CLIP'); m.attend(300); m.appuie('PAD2'); m.appuie('SHIFT+CLIP'); m.attend(300); assert m.ecran()[0] == 'Create New Clip', m.ecran()
    m.attend(1500); assert not any(reglage_eucl(m, 1, 1) + reglage_eucl(m, 16, 1)) and reglage_eucl(m, 1) == b'\x81\2\3\4\5\6\7', (m.ecran(), reglage_eucl(m, 1, 1).hex())

def eucl_memoire_sale(_):
    """RAM pleine de restes à la mise sous tension : l'initialisation de tous les clips (0x0101_A0E8, la même que PROJECT NEW) remet EUCL à OFF"""
    v = neuve(); debut = [v.vm.u32(0x20000318 + 4 * t) + c * 0x5C40 + 0x5BD0 for t in range(8) for c in range(16)]
    n = Machine(['mc107-0.pat'] + TRIO, ms=0); [n.vm.mu.mem_write(a, b'\x81\2\3\4\5\6\7' * 16) for a in debut]
    n.attend(5500); reste = [hex(a) for a in debut if any(n.vm.mem(a, 112))]; assert not reste and n.ecran()[0].startswith('·T'), (len(reste), reste[:4], n.ecran())

def eucl_sauvegarde(_):
    """Réglages enregistrés avec le projet, relus et joués à l'allumage suivant ; projet neuf : plus rien"""
    m = neuve(img('ec0.img')); piste1(m); eucl(m, 1, Eucl='ON', Pulse_1='3', Rotate_All='+1', Velocity='80'); z = reglage_eucl(m, 1)
    n = neuve(enregistre(m, 'ec.img'), 6500); assert reglage_eucl(n, 1) == z, reglage_eucl(n, 1).hex(); r = frappes(n); assert {v for _, v in r[0x25]} == {80} and en_pas(r, r[0x25][0][0])[0x25][:3] == [0, 6, 11], r

# --- piste MASTER ------------------------------------------------------------------
def cree(m, piste, ligne):
    """Piste vide sélectionnée, CREATE à la ligne voulue (0 TONE, 1 DRUM, 4 MASTER)"""
    m.appuie(piste); m.attend(150); assert m.ecran()[0].startswith('CREATE:'), m.ecran()
    m.molette(-6, 60); m.molette(ligne); assert m.ecran()[1] == '>' + ('TONE', 'DRUM', 0, 0, 'MASTER', 'HARMONIZER')[ligne], m.ecran()
    m.appuie('ENTER'); m.attend(2500); m.appuie('EXIT'); m.attend(150)

def regle_master(m, page='MASTER:', **r):
    """Piste MASTER sélectionnée ; Track_2='OFF', Speed='1/4'..."""
    m.appuie('SHIFT+SOUND'); m.attend(200); assert m.ecran()[0].startswith(page), m.ecran(); m.molette(-13, 60)
    for k, v in r.items(): regle(m, k.replace('_', ' '), v)
    m.appuie('EXIT'); m.attend(150); assert m.ecran()[0].startswith('·T'), m.ecran()

def par_pas(m, piste=2, pas=16, tours=1):
    """Lecture ; {pas : [notes]} de la piste, le premier pas joué = 0"""
    r, tout = lecture(m, tours * pas * PAS + 60); assert not bloquees(tout), bloquees(tout); d = {}; t0 = None
    for ms, p, n, v in r:
        assert p not in (3, 11), 'la piste MASTER a sonné'
        if v and p in (piste, piste + 8):
            t0 = ms if t0 is None else t0; q = round((ms - t0) / PAS)
            if q < tours * pas: d.setdefault(q, []).append(n)
    return {k: sorted(v) for k, v in d.items()}

def do_partout(m):
    """Piste 2 : do (PAD9) aux pas 1, 5, 9, 13"""
    m.appuie('PISTE2')
    for p in (1, 5, 9, 13): ecrit_pas(m, p, 9)
    m.appuie('EXIT')

def master_creer(m):
    """CREATE, 5e ligne MASTER : une seule, muette, SHIFT+SOUND ouvre sa page ; la même place recréée en TONE rejoue"""
    cree(m, 'PISTE3', 4); assert not pad(m, 9), 'MASTER sonne'; regle_master(m)
    m.appuie('PISTE4'); m.attend(150); m.molette(-6, 60); m.molette(4); assert m.ecran() == ('CREATE:    Trk 4', '>MASTER'), m.ecran()
    m.appuie('ENTER'); assert m.ecran()[0] == 'Already Used!', m.ecran(); m.attend(2200); m.molette(-1); assert m.ecran()[1] == '>LOOPER', m.ecran(); m.appuie('EXIT')
    m.vm.mu.mem_write(0x61991810 + 256 * 2 + 0x204, b'\xff'); m.attend(600)                   # piste 3 effacée
    m.appuie('PISTE2'); cree(m, 'PISTE3', 0); assert debuts(pad(m, 9), 3) == [60]; page(m, 'ARP'); ferme(m)
    m.appuie('PISTE2'); assert debuts(pad(m, 9), 2) == [60]

def master_clavier(m):
    """Au clavier, en lecture : D4 tenue monte la piste 2 de 2 demi-tons, relâchée tout revient (LATCH compris) ; 2 touches : la plus grave reste ; Track OFF n'est pas transposée"""
    cree(m, 'PISTE3', 4); do_partout(m); m.appuie('PISTE3'); m.appuie('NOTE'); m.appuie('PLAY'); m.attend(300)
    def jouees2(ms=1000): k = m.marque(); m.attend(ms); return {h for _, h, a in hauteurs_son(m, k) if a}
    for style in ('FREE', 'LATCH'):
        regle_master(m, Note_Style=style); m.enfonce('PAD10'); m.attend(30); assert jouees2() == {(62,)}, style; m.relache('PAD10'); m.attend(30); assert jouees2() == {(60,)}, style
    m.enfonce('PAD10'); m.attend(50); m.enfonce('PAD13'); m.attend(30); assert jouees2() == {(67,)}; m.relache('PAD13'); m.attend(30); assert jouees2() == {(62,)}; m.relache('PAD10')
    regle_master(m, Track_2='OFF'); m.enfonce('PAD10'); m.attend(30); assert jouees2() == {(60,)}; m.relache('PAD10'); m.appuie('PLAY'); m.attend(300); assert not bloquees(m.notes()), m.notes()

def master_latch(m):
    """Lecture, LATCH : agit dès le même pas sur une piste lue avant, tient jusqu'à la note suivante puis jusqu'à la fin de la mesure"""
    cree(m, 'PISTE3', 4); regle_master(m, Note_Style='LATCH'); ecrit_pas(m, 5, 10); ecrit_pas(m, 9, 13); m.appuie('EXIT'); do_partout(m)
    assert par_pas(m, tours=2) == {0: [60], 4: [62], 8: [67], 12: [67], 16: [60], 20: [62], 24: [67], 28: [67]}, par_pas(m, tours=2)
    m.appuie('NOTE'); assert debuts(pad(m, 9), 2) == [60], 'pas revenu à 0 à l\'arrêt'

def master_free(m):
    """Lecture, FREE : seulement pendant la note ; c'est le réglage de départ"""
    cree(m, 'PISTE3', 4);  ecrit_pas(m, 5, 10); m.appuie('EXIT'); do_partout(m); r = par_pas(m); assert r == {0: [60], 4: [62], 8: [60], 12: [60]}, r

def master_gamme(m):
    """Scale Major : l'accord C E G devient D F A puis E G B, sans sortir de la gamme ; Key suivi"""
    cree(m, 'PISTE3', 4); regle_master(m, Scale='Major', Note_Style='LATCH'); ecrit_pas(m, 5, 10); ecrit_pas(m, 9, 11); m.appuie('EXIT'); m.appuie('PISTE2')
    for p in (1, 5, 9): ecrit_pas(m, p, 9, 11, 13)
    m.appuie('EXIT'); r = par_pas(m); assert r == {0: [60, 64, 67], 4: [62, 65, 69], 8: [64, 67, 71]}, r
    m.appuie('PISTE3'); regle_master(m, Key='G'); r = par_pas(m); assert r == {0: [60, 64, 67], 4: [62, 66, 69], 8: [64, 67, 71]}, r

def master_vitesse(m):
    """Speed 1/4 : un pas de MASTER dure 4 pas ; 1/16 : une mesure"""
    cree(m, 'PISTE3', 4); regle_master(m, Speed='1/4', Note_Style='LATCH'); ecrit_pas(m, 1, 9); ecrit_pas(m, 2, 10); ecrit_pas(m, 4, 13); m.appuie('EXIT'); do_partout(m)
    r = par_pas(m); assert r == {0: [60], 4: [62], 8: [62], 12: [67]}, r
    m.appuie('PISTE3'); regle_master(m, Speed='1/16'); r = par_pas(m, tours=3); assert r == {16 * i + j: [60 + (0, 2, 2)[i]] for i in range(3) for j in (0, 4, 8, 12)}, r

def master_arpege(m):
    """Un arpège gardé par HOLD suit MASTER, et s'arrête proprement"""
    cree(m, 'PISTE3', 4); m.appuie('PISTE2'); reglages(m, 'CHORD', Chord='ON'); reglages(m, 'ARP', Arp='ON', Hold='ON'); pad(m, 9)
    k = m.marque(); m.attend(700); assert set(debuts(m.notes(k), 2)) == {60, 64, 67}, m.notes(k)
    m.appuie('PISTE3'); m.appuie('NOTE'); m.enfonce('PAD10'); m.attend(150); k = m.marque(); m.attend(700); assert set(debuts(m.notes(k), 2)) == {62, 66, 69}, m.notes(k)
    m.relache('PAD10'); m.attend(150); k = m.marque(); m.attend(700); assert set(debuts(m.notes(k), 2)) == {60, 64, 67}, m.notes(k)
    m.appuie('PISTE2'); reglages(m, 'ARP', Hold='OFF'); m.attend(300); assert not bloquees(m.notes()), bloquees(m.notes())

def note_longue(m, *pads, bouton=63):
    """Piste 2 : une note (ou un accord) au pas 1, de 16 pas (liée d'une mesure à l'autre, jamais relancée) ou de (bouton + 1) / 4 pas"""
    m.appuie('PISTE2'); ecrit_pas(m, 1, *pads); m.vm.panel.pot(10, bouton); m.attend(150); m.appuie('EXIT')

def hauteurs_son(m, k=0, piste=2):
    """Ce que le moteur de son devrait faire entendre : [(ms, hauteurs tenues, attaque)] de la piste (ses 2 voix), Pitch Bend et Bend Range compris.
    Bend Range vaut 2 si rien n'a été reçu (celui du son n'est pas connu)."""
    r = []; tenues = {}; bend = {}; plage = {}; voix = None; avant = ()
    for i, (c, q) in enumerate(m.vm.core1.sent):
        t = q[1] & 15
        if q[0] == 0x34 and q[1] == 0x88: voix = q[2]
        elif q[0] == 0x37 and q[1] == 0x0A and voix is not None: plage[voix] = q[3]; voix = None; continue
        elif q[0] >> 4 != 1 or t % 8 != piste - 1 or q[1] >> 4 not in (8, 9, 14): continue
        elif q[1] >> 4 == 14: bend[t] = (q[2] | q[3] << 7) - 0x2000
        elif q[1] >> 4 == 9 and q[3]: tenues[t, q[2]] = 1
        else: tenues.pop((t, q[2]), None)
        h = tuple(sorted(round(n + bend.get(u, 0) / 0x2000 * plage.get(u, 2), 1) for u, n in tenues))
        a = q[0] >> 4 == 1 and q[1] >> 4 == 9 and q[3] > 0
        if i >= k and (a or h != avant): r.append((c / MS, h, a))
        avant = h
    return r

def bend_range(m, piste=2):
    """Bend Range reçus par le moteur de son pour la piste"""
    s = [q for _, q in m.vm.core1.sent if q[0] != 0x1F]; return [b[3] for a, b in zip(s, s[1:]) if a[:2] == b'\x34\x88' and a[2] % 8 == piste - 1 and b[:2] == b'\x37\x0a']

def master_note_tenue(m):
    """Note de 16 pas en lecture : touche enfoncée sur MASTER, sa hauteur change tout de suite SANS nouvelle attaque ; relâchée, elle revient, sans attaque non plus"""
    cree(m, 'PISTE3', 4); note_longue(m, 9); m.appuie('PISTE3'); m.appuie('NOTE'); k = m.marque(); m.appuie('PLAY'); m.attend(600); assert debuts(m.notes(k), 2) == [60], m.notes(k)
    def geste(f, p, apres):
        q = m.marque(); f(p); m.attend(200); assert not m.notes(q), m.notes(q); h = hauteurs_son(m, q); assert [x[1:] for x in h] == [((apres,), False)], h
    geste(m.enfonce, 'PAD10', 62); geste(m.relache, 'PAD10', 60); geste(m.enfonce, 'PAD13', 67); q = m.marque(); m.attend(3800); assert not m.notes(q) and not hauteurs_son(m, q), m.notes(q)      # tenue à 67 pendant 2 mesures
    geste(m.enfonce, 'PAD10', 62); geste(m.relache, 'PAD10', 67); geste(m.relache, 'PAD13', 60); geste(m.enfonce, 'PAD10', 62); m.appuie('PLAY'); m.relache('PAD10'); m.attend(300); assert not bloquees(m.notes(k)), m.notes(k)
    m.appuie('PISTE2'); q = m.marque(); m.appuie('PAD9', 100, 200); assert hauteurs_son(m, q)[0][1] == (60,) and debuts(m.notes(q), 2) == [60], hauteurs_son(m, q)

def master_bend_et_attaques(m):
    """Note tenue déplacée, puis notes jouées par-dessus et après : toutes à la bonne hauteur, le Pitch Bend est compensé"""
    cree(m, 'PISTE3', 4); regle_master(m, Note_Style='LATCH'); ecrit_pas(m, 3, 13); m.appuie('EXIT'); note_longue(m, 9); m.appuie('PLAY'); m.attend(700)
    m.appuie('NOTE'); q = m.marque(); m.appuie('PAD10', 100, 100); h = [x[1] for x in hauteurs_son(m, q)]; assert h == [(67, 69), (67,)], h
    m.appuie('PLAY'); m.attend(300); q = m.marque(); m.appuie('PAD11', 100, 100); h = [x[1] for x in hauteurs_son(m, q)]; assert h == [(64,), ()], h
    assert not bloquees(m.notes()), m.notes()

def master_accord_gamme_tenu(m):
    """Accord tenu dans une gamme dont les notes bougeraient d'écarts différents : rien ne bouge, rien n'est relancé"""
    cree(m, 'PISTE3', 4); regle_master(m, Scale='Major'); note_longue(m, 9, 11, 13); m.appuie('PISTE3'); m.appuie('NOTE'); m.appuie('PLAY'); m.attend(500)
    q = m.marque(); m.appuie('PAD10', 300, 300); assert not m.notes(q) and not hauteurs_son(m, q), hauteurs_son(m, q)
    m.appuie('PLAY'); m.attend(300); assert not bloquees(m.notes()), m.notes()

def master_bend_plage_du_son(m):
    """Bend Range réglé par l'utilisateur : renvoyé après usage, jamais modifié dans le projet"""
    cree(m, 'PISTE3', 4); m.appuie('PISTE2'); m.appuie('SHIFT+SOUND'); m.molette(-7, 60); m.appuie('ENTER'); m.attend(200)
    m.molette(9, 60); assert m.ecran()[1].startswith('Bend Range'), m.ecran(); m.appuie('ENTER'); m.molette(-20, 60); m.attend(200); e = m.ecran()[1]; m.appuie('ENTER'); m.appuie('EXIT'); m.appuie('EXIT')
    voulu = int(e.split()[-1]); assert voulu < 24, e
    m.appuie('PISTE3'); note_longue(m, 9); m.appuie('PISTE3'); m.appuie('NOTE'); m.appuie('PLAY'); m.attend(500); q = m.marque(); m.enfonce('PAD10'); m.attend(200); assert hauteurs_son(m, q)[-1][1] == (62,), hauteurs_son(m, q); m.relache('PAD10'); m.attend(50)
    [m.vm.mu.mem_write(m.vm.u32(0x20000318 + 4) + 0x3C0 + p * 0x60 + 16, b'\xff' * 16) for p in range(16)]; m.attend(5600); assert not bloquees(m.notes()) and bend_range(m)[-2:] == [24, voulu], (bend_range(m), m.notes(q))      # pas effacés en lecture : silence de plus de 3 s
    assert [q for _, q in m.vm.core1.sent if q[0] == 0x1E and q[1] & 7 == 1][-1][2:] == b'\x00\x40'
    m.appuie('PLAY'); m.attend(300); m.appuie('PISTE2'); m.appuie('SHIFT+SOUND'); m.molette(-7, 60); m.appuie('ENTER'); m.attend(200); m.molette(-30, 45); m.molette(9, 60); assert m.ecran()[1] == e, m.ecran()

def master_rec_sans_bend(m):
    """REC pendant que MASTER déplace une note tenue : le Pitch Bend n'est pas enregistré"""
    cree(m, 'PISTE3', 4); note_longue(m, 9); m.appuie('NOTE'); m.appuie('REC'); m.attend(100); m.appuie('PLAY'); m.attend(2400); m.appuie('PISTE3'); m.appuie('NOTE'); m.enfonce('PAD10'); m.attend(300); assert hauteurs_son(m)[-1][1] == (62,), hauteurs_son(m); m.relache('PAD10'); m.appuie('PAD11', 600, 900)
    m.appuie('PLAY'); m.attend(500); regle_master(m, Track_2='OFF'); k = m.marque()      # les touches de MASTER sont enregistrées sur sa piste : on ne la suit plus
    m.appuie('PLAY'); m.attend(2500); assert {x[1] for x in hauteurs_son(m, k) if x[1]} == {(60,)} and not [q for _, q in m.vm.core1.sent[k:] if q[0] == 0x1E], hauteurs_son(m, k); m.appuie('PLAY')

def master_touche_repetee(m):
    """40 frappes sur MASTER pendant des notes courtes : toujours la bonne hauteur, le Pitch Bend ne dérive pas"""
    cree(m, 'PISTE3', 4); do_partout(m); m.appuie('PISTE3'); m.appuie('NOTE'); k = m.marque(); m.appuie('PLAY'); m.attend(40)
    for i in range(40): m.appuie(('PAD10', 'PAD13', 'PAD5')[i % 3], 90, 100)
    m.attend(500); h = hauteurs_son(m, k); assert {n for _, x, _ in h for n in x} <= {60, 62, 67, 66}, h
    b = [(q[2] | q[3] << 7) - 8192 for _, q in m.vm.core1.sent[k:] if q[0] == 0x1E and q[1] & 7 == 1]; assert len(b) > 10 and max(map(abs, b)) <= 14 * 342, b
    m.appuie('PLAY'); m.attend(300); assert not bloquees(m.notes()), m.notes()

def master_projet_neuf(m):
    """Projet neuf : PROJECT NEW complet, piste 1 drum, 2 tone, 3 MASTER, 4 tone, des pas ; SHIFT+SOUND ouvre la page MASTER, à l'arrêt et en lecture"""
    cree(m, 'PISTE3', 4); m.appuie('PROJECT'); m.molette(-6, 60); m.molette(2); m.appuie('ENTER'); m.molette(1); m.appuie('ENTER'); m.attend(6500); assert m.ecran()[0].startswith('·T1'), m.ecran()
    m.appuie('PISTE2'); ecrit_pas(m, 1, 9); m.appuie('EXIT'); cree(m, 'PISTE3', 4); cree(m, 'PISTE4', 0); ecrit_pas(m, 5, 9); m.appuie('EXIT'); m.appuie('PISTE3')
    for _ in range(2): m.appuie('SHIFT+SOUND', 60, 250); assert m.ecran() == ('MASTER:   ·T3-01', 'Scale  Chromatic'), m.ecran(); m.appuie('EXIT'); m.appuie('PLAY'); m.attend(300)

def master_pas_et_note_tenue(m):
    """Séquence FREE sur une note de 16 pas : elle monte au pas de MASTER, revient à la fin de ce pas (LEN), jamais relancée ; le clavier passe devant puis rend la main"""
    cree(m, 'PISTE3', 4); m.appuie('SEQ'); m.appuie('PAD5'); m.appuie('NOTE'); m.appuie('PAD10'); m.appuie('SEQ'); m.vm.panel.pot(10, 15); m.attend(150); m.appuie('EXIT'); note_longue(m, 9)      # LEN 4.0
    k = m.marque(); m.appuie('PLAY'); m.attend(3300); h = hauteurs_son(m, k); assert [x[1:] for x in h] == [((60,), True)] + [((62,), False), ((60,), False)] * 2, h; t = [x[0] - h[0][0] for x in h]
    assert all(abs(a - b * PAS) < 15 for a, b in zip(t, (0, 4, 8, 20, 24))), t
    m.appuie('PLAY'); m.attend(300); assert not bloquees(m.notes()), m.notes(); m.appuie('PISTE3'); m.appuie('NOTE'); m.appuie('PLAY'); m.attend(600); q = m.marque(); m.enfonce('PAD13'); m.attend(80); m.relache('PAD13'); m.attend(60)
    h = [x[1:] for x in hauteurs_son(m, q)]; assert h == [((67,), False), ((62,), False)], h; m.appuie('PLAY'); m.attend(300); assert not bloquees(m.notes()), m.notes()

def master_accord_tenu(m):
    """Accord de 16 pas et MASTER en séquence : tout l'accord suit au bon pas, une seule attaque ; Track OFF le ramène"""
    cree(m, 'PISTE3', 4); regle_master(m, Note_Style='LATCH'); ecrit_pas(m, 1, 11); ecrit_pas(m, 9, 10); m.appuie('EXIT'); note_longue(m, 9, 11, 13)
    k = m.marque(); m.appuie('PLAY'); m.attend(3500); h = hauteurs_son(m, k); assert [x[1] for x in h if len(x[1]) == 3] == [(64, 68, 71), (62, 66, 69), (64, 68, 71), (62, 66, 69)] and len(debuts(m.notes(k), 2)) == 3, h
    t = [x[0] for x in h if len(x[1]) == 3]; assert all(abs(b - a - 8 * PAS) < 15 for a, b in zip(t, t[1:])), t
    m.appuie('PISTE3'); q = m.marque(); regle_master(m, Track_2='OFF'); assert hauteurs_son(m, q)[-1][1] == (60, 64, 67) and not debuts(m.notes(q), 2), hauteurs_son(m, q)
    m.appuie('PLAY'); m.attend(300); assert not bloquees(m.notes(k)), m.notes(k)

def master_free_tenue(m):
    """FREE au clavier : la note tenue monte tant que la touche est enfoncée, puis redescend, sans nouvelle attaque"""
    cree(m, 'PISTE3', 4); note_longue(m, 9); m.appuie('PISTE3'); m.appuie('NOTE'); m.appuie('PLAY'); m.attend(500)
    k = m.marque(); m.appuie('PAD10', 300, 200); h = [x[1:] for x in hauteurs_son(m, k)]; assert h == [((62,), False), ((60,), False)], h; m.appuie('PLAY'); m.attend(300); assert not bloquees(m.notes()), m.notes()

def master_drums(m):
    """Piste drum : OFF au départ ; ON, ses pads montent, puis reviennent à la hauteur du kit"""
    cree(m, 'PISTE3', 4); ecrit_pas(m, 5, 10); ecrit_pas(m, 9, 9); m.appuie('EXIT'); m.appuie('PISTE1'); m.appuie('NOTE'); pose(m, 1, 1, 5, 9, 13); m.appuie('EXIT')
    r = jouees(m); assert set(r) == {0}, r
    m.appuie('PISTE3'); regle_master(m, Track_1='ON'); r = jouees(m); assert tours(r, [0, 2, 0, 0]), r

def master_rec(m):
    """REC pendant une transposition : le pas garde la note jouée"""
    cree(m, 'PISTE3', 4); regle_master(m, Note_Style='LATCH'); [ecrit_pas(m, p, 10) for p in (1, 9)]; m.appuie('EXIT'); m.appuie('PISTE2'); m.appuie('NOTE'); m.appuie('REC'); m.attend(100); m.appuie('PLAY'); m.attend(2100); n = pad(m, 9); m.appuie('PLAY'); m.attend(200)
    assert debuts(n, 2)[:1] == [62] and {x[0] for v in cases(m, 1).values() for x in v} == {60}, (n, cases(m, 1))

def master_ralenti_en_lecture(m):
    """Speed changé pendant la lecture, dans les deux sens : rien ne se bloque, la piste 2 garde son rythme"""
    cree(m, 'PISTE3', 4); [ecrit_pas(m, p, q) for p, q in ((1, 9), (2, 10), (3, 11), (4, 13))]; do_partout(m); m.appuie('PISTE3'); k = m.marque(); m.appuie('PLAY'); m.attend(900)
    for v in ('1/16', '1/2', '1'): regle_master(m, Speed=v)
    m.attend(1900); m.appuie('PLAY'); m.attend(300); n = m.notes(k); t = [x for x, p, _, v in n if v and p in (2, 10)]
    assert len(t) > 8 and all(abs(b - a - 4 * PAS) < 3 for a, b in zip(t, t[1:])) and not bloquees(n), n

def master_sauvegarde(_):
    """Piste MASTER et réglages enregistrés avec le projet, actifs à l'allumage suivant"""
    m = neuve(img('ma0.img')); cree(m, 'PISTE3', 4); regle_master(m, Scale='Major', Speed='1/2', Track_1='ON', Note_Style='LATCH'); ecrit_pas(m, 1, 11); m.appuie('EXIT')
    n = neuve(enregistre(m, 'ma.img'), 6500); n.appuie('PISTE3'); n.appuie('NOTE'); assert not pad(n, 11); n.appuie('SHIFT+SOUND'); n.attend(200); n.molette(-13, 60); vu = []
    for _ in range(6): vu.append(n.ecran()[1]); n.molette(1)
    assert [x.split()[-1] for x in vu] == ['Major', 'C', 'LATCH', '1/2', 'ON', 'ON'], vu; n.appuie('EXIT'); n.attend(150); n.appuie('PISTE2'); assert debuts(pad(n, 9), 2) == [60]; ecrit_pas(n, 1, 9); n.appuie('EXIT'); r = par_pas(n); assert r == {0: [64]}, r

def regle_harmo(m, **r): regle_master(m, 'HARMONIZER', **r)
def accord_pas(m, pas, *pads, len_=None):
    """Accord écrit sur la piste sélectionnée"""
    ecrit_pas(m, pas, *pads)
    if len_ is not None: m.vm.panel.pot(10, len_); m.attend(150)
    m.appuie('EXIT')

def harmo_creer(m):
    """CREATE, 6e ligne HARMONIZER : une seule, muette, sa page (sans piste drum ni MASTER) ; MASTER à côté"""
    cree(m, 'PISTE3', 5); assert not pad(m, 9), 'HARMONIZER sonne'; m.appuie('SHIFT+SOUND'); m.attend(200); assert m.ecran() == ('HARMONIZER·T3-01', 'Mode        NEAR'), m.ecran()
    vu = []
    for _ in range(9): vu.append(m.ecran()[1]); m.molette(1)
    assert [x.split() for x in vu[:4]] == [['Mode', 'NEAR'], ['Max', 'Octave', '1'], ['Track', '2', 'ON'], ['Track', '4', 'ON']], vu; m.appuie('EXIT'); m.attend(150)
    m.appuie('PISTE4'); m.attend(150); m.molette(-6, 60); m.molette(9); assert m.ecran()[1] == '>HARMONIZER', m.ecran(); m.appuie('ENTER'); assert m.ecran()[0] == 'Already Used!', m.ecran(); m.attend(2200)
    m.molette(-1); assert m.ecran()[1] == '>MASTER', m.ecran(); m.appuie('ENTER'); m.attend(2500); m.appuie('EXIT'); m.attend(150); m.appuie('SHIFT+SOUND'); m.attend(200); assert m.ecran()[0].startswith('MASTER:'), m.ecran(); m.molette(20, 45); assert 'Track 8' in m.ecran()[1]; m.appuie('EXIT'); m.attend(150)
    m.appuie('PISTE3'); m.appuie('SHIFT+SOUND'); m.attend(200); assert m.ecran()[0].startswith('HARMONIZER'), m.ecran()

def melo(m):
    """Piste 2 : do, ré, mi, sol aux pas 1, 5, 9, 13"""
    m.appuie('PISTE2')
    for p, n in ((1, 9), (5, 10), (9, 11), (13, 13)): ecrit_pas(m, p, n)
    m.appuie('EXIT')

def harmo_near(m):
    """Séquence, NEAR : chaque note va à la note de l'accord la plus proche ; un pas vide garde le dernier accord ; arrêt = notes d'origine"""
    cree(m, 'PISTE3', 5); accord_pas(m, 1, 9, 11, 13); accord_pas(m, 9, 10, 12, 14); melo(m)      # C E G puis D F A
    r = par_pas(m, tours=2); a = {0: [60], 4: [60], 8: [65], 12: [65]}; assert r == {**a, **{16 + k: v for k, v in a.items()}}, r
    m.appuie('NOTE'); assert debuts(pad(m, 10), 2) == [62]

def harmo_degree(m):
    """DEGREE : do = 1re note de l'accord, ré = 2e, mi = 3e, sol = 2e à l'octave ; Max Octave 0 ramène au plus proche"""
    cree(m, 'PISTE3', 5); regle_harmo(m, Mode='DEGREE'); accord_pas(m, 1, 9, 11, 13); melo(m)
    r = par_pas(m); assert r == {0: [60], 4: [64], 8: [67], 12: [76]}, r
    m.appuie('PISTE3'); regle_harmo(m, Max_Octave='0'); r = par_pas(m); assert r == {0: [60], 4: [64], 8: [67], 12: [64]}, r

def harmo_clavier(m):
    """Clavier : l'accord tenu est prioritaire sur la séquence ; relâché, la séquence reprend, ou les notes d'origine"""
    cree(m, 'PISTE3', 5); do_partout(m); m.appuie('PISTE3'); m.appuie('NOTE'); m.appuie('PLAY'); m.attend(300)
    def j(ms=1000): k = m.marque(); m.attend(ms); return {h for _, h, a in hauteurs_son(m, k) if a}
    assert j() == {(60,)}
    for p in (10, 12, 14): m.enfonce(f'PAD{p}'); m.attend(20)      # D F A : do va à ré (écart 2)
    m.attend(40); assert j() == {(62,)}
    m.relache('PAD10'); m.attend(40); assert j() == {(62,)}, 'accord rétréci au relâchement'
    m.relache('PAD12'); m.relache('PAD14'); m.attend(40); assert j() == {(60,)}
    m.appuie('PLAY'); m.attend(300); accord_pas(m, 1, 11, 13, 15); m.appuie('NOTE'); m.appuie('PLAY'); m.attend(300); assert j() == {(59,)}, 'séquence E G B'
    for p in (10, 12, 14): m.enfonce(f'PAD{p}'); m.attend(20)
    m.attend(40); assert j() == {(62,)}
    for p in (10, 12, 14): m.relache(f'PAD{p}')
    m.attend(40); assert j() == {(59,)}; m.appuie('PLAY'); m.attend(300); assert not bloquees(m.notes()), m.notes()

def harmo_note_tenue(m):
    """Une note tenue suit le changement d'accord sans nouvelle attaque et revient au relâchement"""
    cree(m, 'PISTE3', 5); note_longue(m, 9); m.appuie('PISTE3'); m.appuie('NOTE'); m.appuie('PLAY'); m.attend(500); k = m.marque()
    m.enfonce('PAD10'); m.enfonce('PAD12'); m.attend(200); m.relache('PAD10'); m.relache('PAD12'); m.attend(200)
    h = [x[1:] for x in hauteurs_son(m, k)]; assert h == [((62,), False), ((60,), False)], h; m.appuie('PLAY'); m.attend(300); assert not bloquees(m.notes()), m.notes()

def harmo_mute(m):
    """HARMONIZER mutée ou Track OFF : notes d'origine"""
    cree(m, 'PISTE3', 5); accord_pas(m, 1, 10, 12, 14); do_partout(m); assert set(sum(par_pas(m).values(), [])) == {62}
    m.vm.mu.mem_write(0x61991810 + 256 * 2 + 0x218, b'\0'); assert set(sum(par_pas(m).values(), [])) == {60}; m.vm.mu.mem_write(0x61991810 + 256 * 2 + 0x218, b'\1'); assert set(sum(par_pas(m).values(), [])) == {62}
    m.appuie('PISTE3'); regle_harmo(m, Track_2='OFF'); assert set(sum(par_pas(m).values(), [])) == {60}

def harmo_arpege_accord(m):
    """CHORD et ARP suivent : leurs notes sont toutes prises dans l'accord"""
    cree(m, 'PISTE3', 5); accord_pas(m, 1, 10, 12, 14); m.appuie('PISTE2'); reglages(m, 'CHORD', Chord='ON'); m.appuie('PISTE3'); do_partout(m)
    n = {x % 12 for v in par_pas(m).values() for x in v}; assert n and n <= {2, 5, 9}, n
    ecrit_pas(m, 3, 9); m.vm.panel.pot(10, 31); m.attend(150); m.appuie('EXIT'); reglages(m, 'ARP', Arp='ON'); r, tout = lecture(m, 1900); n = {x % 12 for x in debuts(r, 2)}; assert len(debuts(r, 2)) > 6 and len(n) > 1 and n <= {2, 5, 9}, debuts(r, 2); assert not bloquees(tout), tout

def harmo_et_master(m):
    """Les deux pistes : HARMONIZER d'abord, MASTER ensuite, dès le même pas"""
    cree(m, 'PISTE3', 5); accord_pas(m, 1, 10, 12, 14); cree(m, 'PISTE4', 4); [ecrit_pas(m, p, 11) for p in (1, 5, 9, 13)]; m.appuie('EXIT'); do_partout(m)
    r = par_pas(m, tours=2); assert set(sum(r.values(), [])) == {66} and len(r) == 8, r      # do, puis ré, puis + 4

def harmo_et_master_inverse(m):
    """Pareil avec MASTER en piste 3 et HARMONIZER en piste 4"""
    cree(m, 'PISTE4', 5); accord_pas(m, 1, 10, 12, 14); cree(m, 'PISTE3', 4); [ecrit_pas(m, p, 11) for p in (1, 5, 9, 13)]; m.appuie('EXIT'); do_partout(m)
    r = par_pas(m, tours=2); assert set(sum(r.values(), [])) == {66} and len(r) == 8, r

def harmo_rec(m):
    """REC : le pas garde la note jouée"""
    cree(m, 'PISTE3', 5); accord_pas(m, 1, 10, 12, 14); m.appuie('PISTE2'); m.appuie('NOTE'); m.appuie('REC'); m.attend(100); m.appuie('PLAY'); m.attend(2500); n = pad(m, 9); m.appuie('PLAY'); m.attend(200)
    assert debuts(n, 2)[:1] == [62] and {x[0] for v in cases(m, 1).values() for x in v} == {60}, (n, cases(m, 1))

def harmo_sauvegarde(_):
    """Piste HARMONIZER enregistrée avec le projet, active à l'allumage suivant"""
    m = neuve(img('ha0.img')); cree(m, 'PISTE3', 5); regle_harmo(m, Mode='DEGREE', Max_Octave='2'); accord_pas(m, 1, 10, 12, 14); do_partout(m)
    n = neuve(enregistre(m, 'ha.img'), 6500); n.appuie('PISTE3'); n.appuie('SHIFT+SOUND'); n.attend(200); n.molette(-13, 60); vu = []
    for _ in range(3): vu.append(n.ecran()[1].split()[-1]); n.molette(1)
    assert vu == ['DEGREE', '2', 'ON'], vu; n.appuie('EXIT'); n.attend(150); assert set(sum(par_pas(n).values(), [])) == {62}

def singe_harmo(graine):
    f0 = singe(graine, 110)
    def f(m): cree(m, 'PISTE3', 5); accord_pas(m, 1, 9, 12, 14); accord_pas(m, 9, 10, 13); cree(m, 'PISTE4', 4); ecrit_pas(m, 5, 10); do_partout(m); m.appuie('PLAY'); f0(m)
    f.__name__ = f'harmo_singe_{graine}'; f.__doc__ = 'gestes au hasard avec HARMONIZER et MASTER, en lecture'; return f

def singe_master(graine):
    f0 = singe(graine, 110)
    def f(m): cree(m, 'PISTE3', 4); regle_master(m, Track_1='ON', Speed='1/2'); ecrit_pas(m, 2, 10); do_partout(m); m.appuie('PLAY'); f0(m)
    f.__name__ = f'master_singe_{graine}'; f.__doc__ = 'gestes au hasard avec une piste MASTER, en lecture'; return f

ESSAIS = [harmo_creer, harmo_near, harmo_degree, harmo_clavier, harmo_note_tenue, harmo_mute, harmo_arpege_accord, harmo_et_master, harmo_et_master_inverse, harmo_rec, harmo_sauvegarde, singe_harmo(1), singe_harmo(2), singe_harmo(3),
          master_creer, master_clavier, master_latch, master_free, master_gamme, master_vitesse, master_arpege, master_note_tenue, master_bend_et_attaques, master_accord_gamme_tenu, master_bend_plage_du_son, master_rec_sans_bend, master_projet_neuf, master_touche_repetee, master_pas_et_note_tenue, master_accord_tenu, master_free_tenue, master_drums, master_rec, master_ralenti_en_lecture, master_sauvegarde, singe_master(1), singe_master(2), singe_master(3), singe_master(4),
          eucl_reglages, eucl_lecture, eucl_operateurs, eucl_pas_masques, eucl_en_direct, eucl_longueur, eucl_couleurs, eucl_mute, eucl_sidechain, eucl_copie, eucl_clip_neuf, eucl_memoire_sale, eucl_sauvegarde,
          exit_menu, shift_pad, shift_pad_gestes, accord_au_pad, accord_gamme, accord_types, accord_dans_un_pas, accord_en_direct, len_du_pas, len_echelle,
          duree_lue(0, .25), duree_lue(6, 1.75), duree_lue(64, 16.25), duree_lue(255, 64), arpege_au_pad, arpege_de_l_accord,
          arpege_en_lecture, arpege_gate_vitesse, arpege_hold, pistes_separees, bouton_note, sauvegarde,
          shift_boutons, kit_chromatique, kit_chromatique_jeu, kit_chromatique_clip, hauteur_seq, hauteur_rec, hauteur_rec_serre, hauteur_avance, hauteur_step_edit, hauteur_len, hauteur_kit, hauteur_et_clavier, hauteur_copie, hauteur_sauvegarde, rotation_pad, rotation_longueur, kit_chromatique_sans_clignoter, shift_partiels, shift_son_du_clip, shift_reappui, shift_autres_pistes, shift_huit_pistes, shift_step_edit, shift_sauvegarde, catch_natif,
          panic_hold, panic_lecture, panic_16_canaux, panic_etapes,
          allumage_reglages, allumage_sans_reaction, allumage_last, allumage_vide, allumage_vide_puis_off, allumage_off, allumage_sans_projet, new_lecture, new_off, sidechain_page, sidechain_pads, sidechain_mute, sidechain_pad, sidechain_attaque, sidechain_lecture, sidechain_panic, sidechain_sauvegarde,
          off_sans_reaction, off_yes, off_choix, off_deux_fois, off_retour_on, off_retour_on_ecriture, off_sans_carte, off_autre_projet, off_pendant_ecriture, off_carte_pleine]

if __name__ == '__main__':
    quoi = sys.argv[1] if len(sys.argv) > 1 else 'tout'; echecs = 0
    if quoi in ('tout', 'trio', 'singe') or any(f.__name__.startswith(quoi) for f in ESSAIS):
        m = Machine(['mc107-0.pat'] + TRIO, carte=carte_vierge(os.path.join(TMP, 'carte.img')))
        g = int(sys.argv[2]) if len(sys.argv) > 2 else 0
        echecs += essais(m, [singe(g + i) for i in range(8)] if quoi == 'singe' else [f for f in ESSAIS if quoi in ('tout', 'trio', f.__name__) or f.__name__.startswith(quoi)])
    subprocess.run(['rm', '-rf', TMP])
    print('TOUT EST BON' if not echecs else f'{echecs} ÉCHEC(S)'); sys.exit(bool(echecs))
