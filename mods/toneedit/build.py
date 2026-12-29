#!/usr/bin/env python3
"""Construit TONEEDIT.PAT (MC1P v2) depuis toneedit.elf.

Usage : python3 build.py toneedit.elf TONEEDIT.PAT [--ref app1_main.bin]
--ref (copie privée, jamais dans git) recalcule et vérifie les CRC attendus
inscrits ci-dessous ; sans --ref on utilise ces CRC. Aucun octet Roland dans
le .pat : les crochets sont des Write vérifiés par CRC du contenu d'origine.
"""
import argparse, struct, zlib, subprocess

ITCM_IMG = 0x6031279C          # ITCM X est chargée depuis 0x6031_279C + (X - 0x0100_0000)
def img(x): return ITCM_IMG + (x - 0x01000000) if x < 0x60000000 else x

# Crochets bl : (adresse, symbole cible, 'bl', origine). Adresses lues dans le
# désassemblage (docs/CARTE_SEQUENCEUR.md § Interface). Aucune n'est touchée
# par mc107-0.pat ni par ARP.PAT / CHORD.PAT (vérifié par emu_test.py).
HOOKS = [
    (0x6006C0F4, 'te_menu_open', 'bl', 'TONE EDIT, ENTER : bl 0x6001_D7F8(écran de l\'entrée)'),
    (0x6004E706, 'te_pages',     'bl', 'NOTE SETTING, création : bl 0x6006_DB94(widget, pages, 2)'),
    (0x60097A9A, 'te_poll',      'bl', 'couleurs des pads : piste sélectionnée (bl 0x6009_CB2C)'),
    (0x60038F22, 'te_padmode',   'bl', 'mode des pads repris [obj+0xA20] (bl 0x6003_5364)'),
    (0x600695D4, 'te_padmode',   'bl', 'mode des pads repris [obj+0x9F8] (bl 0x6003_5364)'),
    (0x6009BADE, 'te_len',       'bl', 'STEP EDIT, LEN : bl 0x6003_1244(obj, a1, a2, a3, note, longueur)'),
    (0x6006BE50, 'te_len_knob',  'bl', 'STEP EDIT, bouton FX (LEN) : bl 0x6003_1244, mêmes arguments'),
    (0x60036BA4, 'te_shift_knob', 'bl', 'SHIFT + bouton : texte affiché (bl 0x6009_CF48)'),
    (0x6001D1C2, 'te_key_up', 'bl', 'touche relâchée : bl 0x6003_04D6(obj, touche)'),
    (0x6001D086, 'te_key_down', 'bl', 'touche enfoncée : bl 0x6003_0530(obj, touche)'),
    (0x60092044, 'te_power_off', 'bl', 'bouton OFF tenu : bl 0x6001_9C34(sémaphore d\'extinction, 1)'),
    (0x60092012, 'te_power_tick', 'bl', 'tâche du bouton OFF, 50 ms : bl 0x6009_7344(obj, 50)'),
    (0x6001E070, 'te_ui_tick',  'bl', 'tâche de l\'écran, 50 ms : bl 0x6003_7554(obj, 50)'),
    (0x6001CF4A, 'te_wheel',    'bl', 'molette : bl 0x6003_04EC(obj, 0, crans)'),
    (0x6007FBCC, 'te_saved',    'bl', 'écran 80, projet écrit : bl 0x6009_6444(LCD, 4)'),
    (0x01012E5C, 'v_dest2',      'bw', 'aiguillage du bus : dest 2 -> file du son (b.w 0x0100_FFE6), repris d\'ARP.PAT'),
    (0x6004E132, 'te_pad_pages', 'bl', 'création de PAD EDIT : bl 0x6006_DB94(liste, pages, n)'),
    (0x60065506, 'te_new_ask',   'bl', 'menu PROJECT, NEW en lecture : bl 0x6009_6444(LCD, 0)'),
    (0x60047FFA, 'te_startup',   'bl', 'fin du démarrage : nom du dernier projet, bl 0x6003_F688(obj, nom)'),
    (0x60099B88, 'te_pad_note',  'bl', 'pad frappé, piste drum : bl 0x6003_744C(obj, pad)'),
    (0x60037D3E, 'te_pad_sel',   'bl', 'pad frappé, piste drum : bl 0x6009_BFDC(99, pad)'),
    (0x600979B2, 'te_leds',      'bl', 'couleurs des pads : bl 0x6009_7A88(obj)'),
    (0x60098996, 'te_led_step', 'bl', 'SEQ, couleur des pas : bl 0x6001_E6B8(32 + i, 1, couleur)'),
    (0x600989B2, 'te_led_step', 'bl', 'SEQ, pas en train d\'être joué : bl 0x6001_E6B8(32 + i, 3, couleur)'),
    (0x01026FF0, 'v_tick10',     'bl', 'tâche du séquenceur, 10 ms : bl 0x0103_00C0(obj, 10)'),
    # hauteur dans les pas
    (0x0102B8FC, 'v_read_prob', 'bl', 'lecture, avant chaque case du pas : bl 0x0102_D728(piste, pas, case)'),
    (0x010198EC, 'v_clip_init', 'bl', 'clip créé ou effacé : bl 0x0101_6302(piste, clip)'),
    (0x0102BAC8, 'v_read_prob2', 'bl', 'lecture, avant chaque case du pas suivant : bl 0x0102_D728'),
    (0x0102B932, 'v_read_cur',  'bl', 'lecture : case du pas en cours, bl 0x0102_D188(piste, pas, case, out)'),
    (0x0102BAFE, 'v_read_next', 'bl', 'lecture : case du pas suivant (START négatif), bl 0x0102_D188'),
    (0x0102EF58, 'v_ins_live',  'bl', 'REC, fin du pas : bl 0x0102_C4FC(piste, clip, pas, note, ...)'),
    (0x010271CA, 'v_rec_on',    'bl', 'REC, note jouée : bl 0x0102_EC5C(obj, piste, note, vélocité, x)'),
    (0x0102EBBC, 'v_rec_on',    'bl', 'REC, notes déjà tenues au départ : bl 0x0102_EC5C'),
    (0x0102EB22, 'v_rec_step',  'bl', 'REC, passage au pas suivant : bl 0x0102_EED8(obj, piste)'),
    (0x0102EC00, 'v_rec_step',  'bl', 'REC, arrêt : blne 0x0102_EED8 (même encodage dans le bloc IT)'),
    # piste MASTER
    (0x0102F3DA, 'v_seq_trk',   'bl', 'tick : avance une piste, bl 0x0102_AE78(objet)'),
    (0x0102B62C, 'v_step_prm',  'bl', 'début de pas : bl 0x0102_D988(piste, objet), durée du pas'),
    (0x600659B8, 'te_cr_text',  'bl', 'CREATE, texte du type : bl 0x6001_71F8(out, format, texte)'),
    (0x60031F28, 'te_ins_ui',   'bl', 'pas écrit par l\'écran, LEN <= 1 pas : bl 0x6001_A31E (-> 0x0102_C4FC)'),
    (0x60032084, 'te_ins_ui',   'bl', 'pas écrit par l\'écran, note longue, milieu'),
    (0x600320B2, 'te_ins_ui',   'bl', 'pas écrit par l\'écran, note longue, fin'),
    (0x600314EE, 'te_get_sub',  'bl', 'lire SUB : bl 0x6009_CB2C(0xA1 + piste, 0x69A + case, pas, clip)'),
    (0x600515A6, 'te_get_sub',  'bl', 'STEP EDIT, bouton : valeur en place, bl 0x6009_CB2C(groupe, n°, pas, clip)'),
    (0x60051618, 'te_set_sub',  'bl', 'STEP EDIT, bouton : nouvelle valeur, bl 0x6009_CB9C(groupe, n°, v, pas, clip)'),
    (0x6009BDEE, 'te_shown',    'bl', 'texte d\'un réglage, 1re lecture : bl 0x6009_CB2C(groupe, n°, pas, clip)'),
    (0x6009BE78, 'te_shown_again', 'bl', 'texte d\'un réglage, 2e lecture : bl 0x6003_839C(base, repère)'),
    (0x60031552, 'te_set_sub',  'bl', 'régler SUB : bl 0x6009_CB9C(0xA1 + piste, 0x69A + case, v, pas, clip)'),
]
# Write de données : (adresse, nouveaux octets ou symbole dont l'adresse est
# écrite, origine). Le CRC des octets d'origine est vérifié au chargement.
WRITES = [
    (0x6006BFE8, 'te_menu', 'TONE EDIT, dessin : littéral de la table des entrées (0x6021_E344)'),
    (0x6006C108, 'te_menu', 'TONE EDIT, ENTER : littéral de la table des entrées (0x6021_E344)'),
    (0x6029978C, 'te_cr_wheel', 'CREATE, vtable : molette (0x6006_5A25)'),
    (0x60299784, 'te_cr_key',   'CREATE, vtable : touches (0x6006_5A85)'),
    # bornes de l'index : « cmp r0,#4 ; itee ge ; movge r0,#3 ; cmplt r0,#0 ».
    # On n'écrit que l'octet de la valeur immédiate (aucun octet de l'officiel
    # recopié dans le .pat).
    (0x6006C01A, bytes([7]), 'molette : cmp r0,#4 -> #7'),
    (0x6006C01E, bytes([6]), 'molette : movge r0,#3 -> #6'),
    (0x6006C07E, bytes([7]), 'touches 41/43 : cmp r0,#4 -> #7'),
    (0x6006C082, bytes([6]), 'touches 41/43 : movge r0,#3 -> #6'),
    (0x6006C0A6, bytes([7]), 'touches 42/44 : cmp r0,#4 -> #7'),
    (0x6006C0AA, bytes([6]), 'touches 42/44 : movge r0,#3 -> #6'),
    # bouton NOTE : bascule NOTE -> CHORD, « mov.w r1,#4 » (4F F0 04 01) avant
    # bl 0x6003_5364 : octet de la valeur (+2) 4 -> 3
    (0x60034A1A, bytes([3]), 'bouton NOTE : mode CHORD (4) -> NOTE (3)'),
    # maintien de NOTE (état écran 185) : « movs r3,#0 » en 0x6003_62E8
    # remplacé par « b.n 0x6003_632A » (1F E0), qui saute la bascule du param
    # 3/0xCA et l'appel 0x6009_9ED8 mais garde la remise à zéro de 185
    (0x600362E8, bytes.fromhex('1fe0'), 'maintien de NOTE : ARP natif retiré'),
]
THUMB = ('te_cr_wheel', 'te_cr_key')   # pointeurs de fonctions : bit Thumb
CRC = {}   # rempli par --ref puis figé dans hooks_crc.txt

def bl(frm, to):
    off = (to & ~1) - ((frm & ~1) + 4)
    assert -0x1000000 <= off <= 0xFFFFFE, f'bl hors portée {frm:#x}->{to:#x}'
    s = (off >> 24) & 1; i1 = (off >> 23) & 1; i2 = (off >> 22) & 1
    j1 = (~i1 ^ s) & 1; j2 = (~i2 ^ s) & 1
    return struct.pack('<HH', 0xF000 | (s << 10) | ((off >> 12) & 0x3FF),
                       0xD000 | (j1 << 13) | (j2 << 11) | ((off >> 1) & 0x7FF))

def bw(frm, to):
    """b.w (T4) : même encodage que bl (T1), sauf le bit 14 du 2e demi-mot
    (0b10J1J2 au lieu de 0b11J1J2), donc 0x9000 au lieu de 0xD000."""
    hw1, hw2 = struct.unpack('<HH', bl(frm, to))
    return struct.pack('<HH', hw1, (hw2 & ~0x4000) & 0xFFFF)

def syms(elf):
    out = {}
    for l in subprocess.run(['arm-none-eabi-nm', elf], capture_output=True, text=True, check=True).stdout.splitlines():
        p = l.split()
        if len(p) == 3: out[p[2]] = int(p[0], 16)
    return out

def sections(elf):
    d = open(elf, 'rb').read()
    shoff, = struct.unpack_from('<I', d, 0x20); shent, shnum, shstr = struct.unpack_from('<HHH', d, 0x2E)
    sh = [struct.unpack_from('<10I', d, shoff + i * shent) for i in range(shnum)]
    so = sh[shstr][4]
    for name, typ, flags, addr, off, size, *_ in sh:
        if flags & 2 and size:
            n = d[so + name:d.index(b'\0', so + name)].decode()
            yield n, addr, size, None if typ == 8 else d[off:off + size]

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('elf'); ap.add_argument('out'); ap.add_argument('--ref')
    a = ap.parse_args()
    ref = open(a.ref, 'rb').read() if a.ref else None
    stored = {}
    try:
        for l in open('hooks_crc.txt'):
            k, v = l.split(); stored[int(k, 16)] = int(v, 16)
    except FileNotFoundError:
        pass
    S = syms(a.elf); recs = []
    for name, addr, size, data in sections(a.elf):
        ok = 0x60FF0000 <= addr and addr + size <= 0x60FF7000 or 0x01043300 <= addr and addr + size <= 0x01043400
        assert ok, f'{name} hors zone libre ({addr:#x})'
        if data is None:
            recs.append(struct.pack('<IHHI', addr, size, 2, 0))
        else:
            for o in range(0, size, 0x8000):
                c = data[o:o + 0x8000]; recs.append(struct.pack('<IHH', addr + o, len(c), 3) + c)
    lines = []
    for x, sym, kind, why in HOOKS:
        ia = img(x)
        if ref is not None:
            crc = zlib.crc32(ref[ia - 0x60000000: ia - 0x60000000 + 4]) & 0xFFFFFFFF
            assert stored.get(ia, crc) == crc, f'CRC différent en {ia:#x}'
        else:
            crc = stored[ia]
        lines.append(f'{ia:08x} {crc:08x}')
        recs.append(struct.pack('<IHHI', ia, 4, 0, crc) + (bl if kind == 'bl' else bw)(x, S[sym]))
    for x, new, why in WRITES:
        data = struct.pack('<I', S[new] | (new in THUMB)) if isinstance(new, str) else new
        if ref is not None:
            crc = zlib.crc32(ref[x - 0x60000000: x - 0x60000000 + len(data)]) & 0xFFFFFFFF
            assert stored.get(x, crc) == crc, f'CRC différent en {x:#x}'
        else:
            crc = stored[x]
        lines.append(f'{x:08x} {crc:08x}')
        recs.append(struct.pack('<IHHI', x, len(data), 0, crc) + data)
    if ref is not None:
        open('hooks_crc.txt', 'w').write('\n'.join(lines) + '\n')
    body = b''.join(recs)
    pat = b'MC1P' + struct.pack('<HHII', 2, len(recs), 0, zlib.crc32(body) & 0xFFFFFFFF) + body
    assert len(pat) <= 64 * 1024
    open(a.out, 'wb').write(pat)
    print(f'{a.out} : {len(pat)} o, {len(recs)} enregistrements')

if __name__ == '__main__':
    main()
