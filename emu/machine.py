"""Une MC-101 qu'on manipule : boutons, molette, pads, écran, notes envoyées au son.

    m = Machine(pats=['mc107-0.pat', 'TONEEDIT.PAT'])   # environ 20 s de démarrage
    m.appuie('PISTE2'); m.appuie('SHIFT+SOUND'); m.molette(4); m.appuie('ENTER')
    m.ecran()  -> ('CHORD EDIT·T2-01', 'Chord        OFF')

Fichiers privés (jamais dans git) : dossier $MC101_PRIVE, noms dans FICHIERS.
`essais(m, [f, g])` lance chaque essai sur une copie (fork) de la machine déjà
démarrée : un seul démarrage sert à tous.
"""
import os
import struct
import subprocess
import sys
import traceback
import mc101
import mc101vm as V
import sdhi

PRIVE = os.environ.get('MC101_PRIVE', '')
APP = 'app1_main.bin'
FLASH = {(1, 0x0C0000): 'RPG69_C0A_up_ORIGINE_1.82.bin', (1, 0x1800000): 'RPG69_C0C_up.bin',
         (2, 0x000000): 'RPG69_C1A_up.bin', (2, 0x400000): 'RPG69_C1C_up.bin'}
MS = 180_000                           # cycles du cœur par milliseconde

# Numéros relevés en appuyant sur chacun, l'un après l'autre, dans l'émulateur.
TOUCHES = dict(SHIFT=0, PROJECT=1, REC=2, PLAY=5, PISTE1=6, PISTE2=7, PISTE3=8, PISTE4=9,
               SOUND=11, FILTER=12, MOD=13, FX=14, TEMPO=15, EXIT=16, ENTER=17,
               CLIP=18, SEQ=19, NOTE=20, SCATTER=21, **{f'PAD{i + 1}': 22 + i for i in range(16)})


def prive(nom): return nom if os.path.sep in nom else os.path.join(PRIVE, nom)


def carte_vierge(chemin, mo=256):
    """Image de carte SDHC : une partition FAT32 (mkfs.fat, paquet dosfstools)."""
    debut, n = 8192, mo * 2048 - 8192
    with open(chemin, 'wb') as f:
        f.write(bytes(446) + struct.pack('<B3xB3xII', 0, 0x0C, debut, n) + bytes(48) + b'\x55\xAA')
        f.truncate(mo << 20)
    subprocess.run(['mkfs.fat', '-F32', '-s4', '--offset', str(debut), '-n', 'MC101', chemin, str(n // 2)],
                   check=True, stdout=subprocess.DEVNULL)
    return chemin


class Machine:
    def __init__(s, pats=(), carte=None, ms=5500):
        s.vm = mc101.MC101(prive(APP), pats=[prive(p) for p in pats],
                           fw={k: prive(v) for k, v in FLASH.items()}, card=sdhi.Card(open(carte, 'rb').read()) if carte else None)
        s.attend(ms)
    def attend(s, ms): s.vm.run(int(ms * MS))
    def enfonce(s, t): s.vm.panel.down(TOUCHES[t])
    def relache(s, t): s.vm.panel.up(TOUCHES[t])
    def appuie(s, combinaison, duree=60, apres=150):
        """'SHIFT+SOUND' : tient les premières, frappe la dernière."""
        *tenues, t = combinaison.split('+')
        for x in tenues: s.enfonce(x); s.attend(30)
        s.enfonce(t); s.attend(duree); s.relache(t)
        for x in reversed(tenues): s.attend(30); s.relache(x)
        s.attend(apres)
    def molette(s, n, apres=120):
        for _ in range(abs(n)): s.vm.panel.turn(0, 1 if n > 0 else -1); s.attend(apres)
    def ecran(s): return tuple(x.rstrip() for x in s.vm.lcd.lines())
    def voyant_pad(s, n):
        """(rouge, vert, bleu) du pad 1..16."""
        return tuple(s.vm.panel.leds.get((52 + 3 * (n - 1) + i, 1), 0) for i in range(3))
    def marque(s): return len(s.vm.core1.sent)
    def notes(s, depuis=0):
        """[(ms, piste, note, vélocité)] envoyées au moteur de son ; vélocité 0 = fin de note."""
        r = []
        for c, p in s.vm.core1.sent[depuis:]:
            if p[0] >> 4 == 1 and p[0] & 15 in (8, 9) and p[1] >> 4 in (8, 9):
                r.append((c / MS, (p[1] & 15) + 1, p[2], p[3] if p[1] >> 4 == 9 else 0))
        return r


def essais(m, fonctions, en_parallele=os.cpu_count() or 1):
    """Chaque fonction(m) sur sa propre copie ; rend le nombre d'échecs."""
    echecs = 0
    for i in range(0, len(fonctions), en_parallele):
        lot = []
        for f in fonctions[i:i + en_parallele]:
            r, w = os.pipe(); p = os.fork()
            if p == 0:
                os.close(r); os.dup2(w, 1); sys.stdout = os.fdopen(1, 'w'); code = 0
                try: f(m)
                except AssertionError as e: print(f'ECHEC {f.__name__} : {e}   écran {m.ecran()}'); code = 1
                except V.VMError as e: print(f'PLANTAGE {f.__name__} : {e}   écran {m.ecran()}'); code = 2
                except Exception: print(traceback.format_exc()); code = 3
                else: print(f'OK    {f.__name__} : {(f.__doc__ or "").strip()}')
                sys.stdout.flush(); os._exit(code)
            os.close(w); lot.append((p, os.fdopen(r)))
        for p, r in lot:
            print(r.read(), end='', flush=True); echecs += os.waitpid(p, 0)[1] != 0
    return echecs
