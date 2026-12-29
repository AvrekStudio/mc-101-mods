# TONEEDIT.PAT : le socle

Installation et mode d'emploi : [INSTALLATION.md](../../INSTALLATION.md).
Adresses de l'officiel : [CARTE_SEQUENCEUR.md](../../docs/CARTE_SEQUENCEUR.md), § Interface.

Il ajoute les pages de réglage (ARP, CHORD, SIDECHAIN, EUCL, MASTER, HARMONIZER), sauve les
réglages avec le projet et tient l'entrée du moteur de son. `CHORD.PAT` et `ARP.PAT` en ont besoin.

- Le bouton NOTE ne passe plus en mode CHORD ; maintenir NOTE n'allume plus
  l'ARP ; SHIFT+FILTER n'ouvre plus le Chord Designer ; NOTE SETTING n'a
  plus que son onglet PAD EDIT.
- **Piste MASTER** : piste vide, CREATE, MASTER. Sans son ; sa note
  transpose les pistes choisies (C4 = rien) ; note tenue déplacée par Pitch Bend. SHIFT+SOUND : Scale, Key, Note Style, Speed, Track 1 à 8.
- **Piste HARMONIZER** : CREATE, HARMONIZER. Sans son ; les pistes tone choisies prennent leurs
  notes dans ses accords. SHIFT+SOUND : Mode (NEAR, DEGREE), Max Octave, Track.

## Ce que fait le socle

| site | quoi |
|---|---|
| `0x6006_BFE8`, `0x6006_C108` | table du menu TONE EDIT → la nôtre (7 entrées) |
| `0x6006_C01A/1E`, `C07E/82`, `C0A6/AA` | bornes de l'index 0..3 → 0..6 |
| `0x6006_C0F4` (bl) | ENTER : retient si ARP ou CHORD a été choisi |
| `0x6004_E706` (bl) | création de NOTE SETTING : une seule page (ARP, CHORD ou PAD EDIT) |
| `0x6009_7A9A` (bl) | rafraîchissement : vtable, piste suivie, relecture, ARP natif OFF |
| `0x6003_8F22`, `0x6006_95D4` (bl) | mode CHORD repris d'un état sauvé → NOTE |
| `0x6003_4A18` | bouton NOTE : CHORD (4) → NOTE (3) |
| `0x6003_62E8` | maintien de NOTE : saute la bascule de l'ARP natif |
| `0x6009_BADE`, `0x6006_BE50` (bl) | STEP EDIT, LEN (molette / bouton FX) : toutes les notes du pas, de 0.25 à 64 pas au bouton FX |

Rangement : paramètres groupe 3 `0x343 + 16 × piste + case` (les 16 accords
de pads × 8 notes, sauvés par Roland). Cases : 0 Init (0x5A), 1 Arp, 2 Motif,
3 Variation, 4 Octave (+3), 5 Hold, 6 Gate, 7 Chord, 8 Key, 9 Scale, 10 Type,
11 Spread, 12 Sidechain (100 OFF, 101 ON), 13 Depth, 14 Attack, 15 Release. Nom, plage et texte de ces paramètres : copie de la
vtable de l'objet du groupe 3 (`0x602C_ADC8[3]`) avec 4 entrées remplacées
(+0x18 écrire, +0x1C plage, +0x20 nom, +0x2C texte). Miroir pour les moteurs :
`0x60FF_0000` (`te_shared.h`).

## Clavier chromatique d'un pad de kit

Piste drum, pads affichés : NOTE ouvre le clavier jaune du dernier pad joué, NOTE le
ferme. Pads 1 et 8 : octave. REC enregistre la hauteur jouée ; en SEQ, les pas posés
prennent celle de la dernière touche jaune. Une hauteur par pad et par pas, relative au
Key Offset du kit, rangée dans l'octet SUB du pas (SUB + 5 x code). Sans TONEEDIT,
ces pas ne sont pas lus correctement. Tests :
`emu/test_mods.py kit_chromatique` et `hauteur`.

## SHIFT + 4 encodeurs par pad

Piste drum : choisir SOUND, FILTER, MOD ou FX, tenir SHIFT, frapper le pad, tourner C1 à
C4 : tableau dans INSTALLATION.md. Sans pad frappé : le dernier joué.

## Projet à l'allumage

`LOAD PROJECT?` : LAST (au départ, et après 5 s sans réaction) ou EMPTY, à la molette
puis clic. Rien n'est demandé s'il n'y a pas de dernier projet.

## Rotation des pas d'un pad

Piste drum, SEQ, SHIFT + pad, SHIFT + FILTER (NOTE UTILITY), ligne ShiftNote Left ou
Right : SHIFT + molette tourne le seul pad choisi, un cran par pas ; le clic tourne
tout le clip. Tests : `emu/test_mods.py rotation`.

## SHIFT + 4 boutons

SHIFT tenu sur une piste tone, selon la fonction choisie avant :

| fonction | bouton 1 | bouton 2 | bouton 3 | bouton 4 |
|---|---|---|---|---|
| SOUND | Attack | Decay | Sustain | Release |
| FILTER | Cutoff | Resonance | Filter Type | Env Depth |
| MOD | CoarseTune | Oct Shift | Vib Rate | Vib Depth |
| FX | Delay Send | Rev Send | Pan | Level |

Avec rattrapage de la valeur. ADSR, Filter Type et Env Depth changent les 4 partiels
ensemble. Crochets `0x6003_6BA4` (`te_shift_knob`) et `0x6001_D1C2` (`te_key_up`). Non
enregistré par REC, sauvé avec le projet. Tests : `emu/test_mods.py shift`.

## Arrêt d'urgence et question à l'extinction

SHIFT+PROJECT+PLAY : crochet `0x6001_D086` (`te_key_down`). OFF : crochets
`0x6009_2044`, `0x6009_2012`, `0x6001_E070`, `0x6001_CF4A`, `0x6007_FBCC`.
Tests : `emu/test_mods.py panic` et `emu/test_mods.py off_`.

## Sidechain

Page SIDECHAIN des pistes tone : Sidechain, Depth, Attack, Release. Sources :
pads mis sur ON dans PAD EDIT (`SidechainSrc`, après Level et Pan), sur toutes les
pistes drum, au séquenceur ou à la main. Volume par CC 11, sans
toucher à Level ni Mix Level. Crochet `0x0102_6FF0` (`te_tick10`, 10 ms).
Ligne de PAD EDIT : crochet `0x6004_E132` (`te_pad_pages`). Cases d'une piste drum :
une par pad, 110 = OFF, 111 = ON. Tests : `emu/test_mods.py sidechain`.

## PROJECT, NEW pendant la lecture

Question NO / YES à la place de « Now Playing ». Crochet `0x6006_5506`
(`te_new_ask`). Tests : `emu/test_mods.py new`.

## Moteur euclidien par pad

Page `EUCL EDIT`, juste après PAD EDIT (SHIFT + un cran de molette). Réglages rangés
dans le clip (+ `0x5BD0`, 7 octets par pad). Tests : `emu/test_mods.py eucl`.

## Construction et tests

```
make REF=/chemin/prive/app1_main.bin
make test REF=/chemin/prive/app1_main.bin MC107=/chemin/mc107-0.pat
```

`emu_test.py` (51 vérifications) applique mc107-0.pat, TONEEDIT.PAT et
ARP.PAT dans les deux ordres, puis fait tourner le vrai code : molette et
touches du menu (bornes 0..5), ENTER jusqu'à notre crochet, pages de la
liste générique (`0x6006_DB94`, `0x6006_DDC6`), gestionnaire de paramètres
(nom, texte, plage, modification à la molette jusqu'à l'écriture), bouton
NOTE et maintien de NOTE patchés ; plus le calcul des accords.

## Ce que l'émulateur ne teste pas (seulement sur la machine)

- l'écran réel : création complète de NOTE SETTING, dessin des lignes, EXIT ;
- le vrai moteur de paramètres : lecture / écriture des cases (asynchrone),
  sauvegarde et rechargement du projet ;
- la fréquence du rafraîchissement 0x6009_7A88 (relecture toutes les 32 fois).

## Limites (étape 1)

- La page **CHORD** règle et sauve, mais rien ne sonne encore en accord :
  c'est `CHORD.PAT` (étape 2).
- L'ARP n'agit qu'en lecture du séquenceur ; au clavier, les pads jouent
  sans arpège (étape 3). HOLD n'a pas encore d'effet.
