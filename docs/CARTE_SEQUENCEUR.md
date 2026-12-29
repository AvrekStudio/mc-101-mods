# Carte du séquenceur MC-101 v1.82 (en cours)

Adresses trouvées dans `App1_Main` déchiffrée (CRC Roland
`513FC2D9`). Aucun octet Roland ici, seulement des adresses et des notes de
comportement. « Vérifié » = lu dans le désassemblage ; « hypothèse » = à confirmer.

## Organisation de la mémoire

- Image `0x6000_0000..0x6035_65B0`. Le code « rapide » est copié en ITCM au
  démarrage selon une table de copie (vérifié, table à `0x602C_9924`) :
  - `0x6031_279C` → ITCM `0x0100_0000` (0x400 o, vecteurs) ;
  - `0x6031_2B9C` → ITCM `0x0100_0400` (0x42CA0 o) ;
  - `0x6035_583C` → `0x0105_0000` (0x800 o).
  Adresse ITCM X = image `0x6031_279C + (X - 0x0100_0000)`.
- Beaucoup de fonctions SDRAM `0x6001_9xxx..0x6001_Axxx` sont des relais
  `movw/movt ip ; bx ip` vers l'ITCM.

## Bus de messages interne (vérifié)

Tout circule sous forme de paquets USB-MIDI de 4 octets :
`[câble<<4 | CIN, statut, données1, données2]`.

- `0x6001_9FD6` construit un paquet, `0x6001_9EFA` le libère.
- `0x6001_9FE0` `post(dest, paquet)` → ITCM `0x0101_2E18`, aiguillage sur `dest` 0..9 :

| dest | file | rôle (hypothèse sauf mention) |
|---|---|---|
| 0 | 2 + 1 + 5 | diffusion |
| 1 | `0x605C_6190` via `0x0101_504C` | sortie MIDI ? |
| 2 | `0x2001_5930` via `0x0100_FFE6` | **moteur de son** (vérifié : pads et séquenceur y envoient leurs notes) |
| 4 | `0x2001_1B68` via `0x0102_ABE0` | **enregistreur** (reçoit les notes jouées en direct, CIN 8..E) |
| 5 | `0x6053_EA1C` via `0x0102_5E40` | ? |
| 9 | `0x6052_3E3C` via `0x0101_3954` | file de l'interface |

Numéros de câble observés : 1 = jeu en direct (pads), 8 = séquenceur (lecture).

## Pads en direct (vérifié)

- `0x6009_9AF0` : appui sur un pad. Note via `fw_pad_to_note` (`0x6003_744C`).
  Note-on : paquet câble 1, CIN 9, `0x90|canal` → **dest 2 puis dest 4**.
- `0x6009_9870` : note-off équivalent (CIN 8, `0x80|canal`) → dest 2 puis 4.
- Objet « pads » : `0x6039_38F0` (`+0x1115` = ARP activé, mis par `0x6009_9ED8`
  depuis l'écran ARP `0x6003_62E0` ; `+0x1116` = notes détournées vers l'arpège).
- Si `[pads+0x1116]` est non nul, la note du pad ne part pas sur le bus : elle va
  à l'arpégiateur, `0x6009_2F56` (note-on, saut final en `0x6009_9C5A`) /
  `0x6009_2192` (note-off, saut final en `0x6009_9890`).

## Arpégiateur (vérifié)

- Objet `0x60AD_4558`. Ses réglages viennent des paramètres groupe 5
  `0x334..0x33B` (`0x6009_98E0` les recopie ; `0x335` = HOLD → `+0xA9`).
- **Sorties** : deux rappels posés à l'initialisation (`0x6009_9EB8`), via les
  littéraux `0x6009_9ECC` → `+0xD0C` = note-on `0x6002_F3E2` et
  `0x6009_9ED4` → `+0xD10` = note-off `0x6002_3B30`.
  Chacun envoie un paquet câble 1 **vers dest 2 (son) ET dest 4 (enregistreur)** :
  c'est ce qui rend l'arpège destructif.
- Écran ARP ON/OFF : `0x6003_62E0` (paramètre groupe 3, `0xCA`).

## Accord (vérifié)

- `0x6009_9F04` : pads d'accord. Lit jusqu'à 8 notes (paramètres groupe 3
  `0x343 + 8×accord + i` via `0x6001_9F68`, `0xBD` lu au début) et envoie
  chacune vers dest 2 et dest 4 : destructif pour la même raison que l'arpège.
  Range aussi les notes jouées en `obj + 9×pad + 0x80` (`0x6009_9F7C..9F80`).
- `0x6009_9E34(obj, pad, buf)` : rend les notes jouées du pad (mode écran
  param 55 = 4, CHORD) en sautant les cases > 127 ; mode 3 : une note de gamme.

## Saisie pas à pas depuis l'écran (vérifié)

L'écran **n'utilise pas l'enregistreur** pour la saisie pas à pas :

- `0x6003_4EA8(obj 0x602F_22EC, pad, vél)` : appui/relâchement d'un pad en
  saisie pas à pas (appelée en `0x6003_7C80` et `0x6003_7FF0`). Appelle
  `0x6009_9E34` (en `0x6003_4F42`) puis, pour chaque note rendue,
  `0x6003_4AB0(obj, note, vél)` (en `0x6003_4F7E`).
- `0x6003_4AB0` : pas = état écran 52 (`0x6009_BFCC`), piste = param (3, 0),
  clip = `0x6005_51B4()`. Si la note existe déjà (`0x6003_0DAC` →
  `0x0102_C9D0`), elle est effacée (`0x6003_0CA8`) ; sinon inscrite par
  `0x6003_1EF4(obj, piste, clip, pas, [sp] note, vél, 80, 0, 0)`.
- `0x6003_1EF4` insère par le relais `0x6001_A31E` → `0x0102_C4FC` en
  `0x6003_1F28` (length ≤ 100) ou `0x6003_2084` / `0x6003_20B2` (note longue).
- Moteur de paramètres des pas : `0x6009_CB2C(0xA1+piste, id, pas, clip)`,
  `0x6009_CB9C(0xA1+piste, id, valeur, pas, [sp] clip)`, ids `0x64A + 16×champ
  + emplacement` (MUTE, note, vél, START, length, SUB).
- Seule lecture du SUB par l'écran : `0x6003_14DA(obj, piste, clip, pas,
  [sp] empl.)` (bl `0x6009_CB2C` en `0x6003_14EE`) ; écriture :
  `0x6003_153C`. Length : `0x6003_0C3A(obj, piste, clip, pas, [sp] empl.,
  [sp+4] valeur)`.
- Adresse d'un pas (calcul de `0x0102_C4FC`) : `[0x2000_0318 + 4×piste] +
  clip × 0x5C40 + 0x3C0 + pas × 0x60` ; clip < 0 → clip courant
  `0x6180_0200 + piste + 12`.

## Enregistreur (dest 4, vérifié)

- File `0x2001_1B68` créée par `0x0102_7624` ; traitement `0x0102_80C0` →
  `0x0102_7144` (câbles 1, 4, 5 ; canaux 0..7 = pistes).
- Notes tenues : table `0x0102_7328`-pointée, 256 o par piste (note, vélocité).
- `0x0102_EC5C(obj, piste, note, vél, drapeau)` : note-on à l'enregistreur ;
  `0x0102_EE04` : note-off.
- `0x0102_EED8` : inscrit les notes en attente dans le pas via l'insertion
  `0x0102_C4FC(piste, clip, pas, note, vél, START, longueur, SUB, MUTE)`
  (relais SDRAM `0x6001_A31E`, utilisé aussi par l'interface `0x6003_1EF4`).

## Format d'un clip (vérifié)

- Pointeurs par piste : table `0x2000_0318[piste]` ; clip = `0x5C40` o
  (`369 × 64`), index du clip courant à `0x6180_0200 + piste + 12`.
- Pas : 128 par clip, `0x60` o chacun, à `clip + 0x3C0 + pas × 0x60`.
  16 emplacements de note en 6 tableaux de 16 o :
  `+0x00` MUTE (0..100), `+0x10` note (-1 vide), `+0x20` vélocité,
  `+0x30` START, `+0x40` longueur (100 = pas entier), `+0x50` SUB (0..4 ; + 5 x hauteur avec TONEEDIT).
- `clip + 0x390 + pas` : un octet par pas (à identifier).
- Lecture d'une note : `0x0102_D188(piste, pas, emplacement, sortie)` ;
  probabilité : `0x0102_D728`.

## Lecture du séquenceur (vérifié pour l'émission)

- Remplissage depuis le pas : `0x0102_B8F4..0x0102_BB8E` (deux appels à
  `0x0102_D188`, en `0x0102_B932` et `0x0102_BAFE`). Table du lecteur indexée
  par numéro de note (128 × 12 o).
- ITCM `0x0102_BCEC` : pour le tick courant, émet note-off puis note-on
  (câble 8) vers dest 2. Emplacements de 12 octets par note
  (`+6` actif, `+7` note, `+8` vélocité, `+10` tick on, `+12` tick off).
- Chaîne d'appel : `0x0102_B21C` ← `0x0102_AE78` ← `0x0102_F374` ←
  `0x0102_F950` ← `0x0102_6D84` ← `0x0102_FDC0` (à suivre jusqu'à l'horloge).
- Lecture des « motions » (CC, câble 8) : ITCM vers `0x0102_AC58`.

## Horloge des pistes (vérifié, mod arpège)

- 96 ticks par noire. Ticks par pas = `b × 96 / a` avec la table des échelles
  (DTCM `0x2000_0006`, image `0x6035_5842`) : 48, 24, 12, 64, 32, 16
  (1/8, 1/16, 1/32, 1/4T, 1/8T, 1/16T), calcul `0x0102_D9EE..DA02`.
- Objets piste : `séquenceur + 0x1C + 0x730 × piste` ; pistes tone →
  `0x0102_AE78` (appel `0x0102_F3DA`), drum → `0x0102_E3E6`
  (type par `0x0102_CAFC`, 2 = drum).
- `0x0102_B21C(P)` : boucle des ticks (rattrapage + swing `P+0x40/0x42`) ;
  `P+0x34` = compteur de ticks (−1 au départ), `P+6` = ticks par pas,
  `P+0x38` = pas courant. Par tick : `bl 0x0102_BCEC(P+0x6C, tick % P+6)` en
  `0x0102_B2F0`.
- Lecteur `P+0x6C` : `+0` canal, `+2` transposition, puis 128 × 12 o indexés
  par note (`+6` actif, `+7` note, `+8` vél., `+10` tick on, `+12` tick off,
  `+14` 2e coup, `+16`/`+17` vél.). Au tick 0, une note active dont le tick
  off est < 0 est coupée.

## Aiguillage du bus (vérifié, mod arpège)

- `0x0101_2E18` : `tbb` sur dest ; dest 2 = `b.w 0x0100_FFE6(file, msg)` en
  `0x0101_2E5C`, file = littéral `0x0101_2F40` ; dest 0 l'appelle aussi en
  `0x0101_2E38`.
- Message : 8 o, `msg[7] >> 1` = type (3 = paquet USB-MIDI de 4 o dans
  `msg[0..3]`), bit 0 = alloué ; `0x0101_26BC` construit, `0x0101_26D4`
  relit, `0x0101_297A` libère.

## Arpège : paramètres et interface (vérifié, mod arpège)

- Table des noms de paramètres : `0x601E_5FE0 + 4 × id`. Groupe ARP
  `0x334..0x33C` : Style, Hold, Variation, Motif, Kb Velo, Oct Range,
  Acc Rate, Shfl Rate, Shfl Reso (lus groupe 5 par `0x6009_98E0`).
  ON/OFF = param 3/`0xCA`. Un seul jeu pour tout le projet.
- Motif : 10 valeurs (`0x6009_5F22`). Variation = entrée du style
  (`0x6022_7ED0`, style 0 = 12 entrées : pas de 480, 240, 160, 120, 80, 60 en
  480e de noire, puis les mêmes « x2 », deux notes à la fois ; durée = moitié
  du pas). Oct Range signé.
- Écriture d'un paramètre : `0x6009_CB9C(groupe, id, valeur, -1, [sp] 0)`.
- `0x6009_7A88` : couleurs des pads, lit la piste (param 3/0) en
  `0x6009_7A9A` ; relancée par le bit `0x40` de `0x605C_4E10`.
- `0x6004_E7C0` : changement d'un réglage ARP → `0x6009_98E0` en `0x6004_E7EE`.

## Prochaines étapes

1. ~~Arpégiateur et ses sorties~~ (fait).
2. Confirmer dest 4 = enregistreur sur la machine (le premier mod le prouvera).
3. ~~Canal / piste servis par l'arpège~~ (canal = piste ; `ARP.PAT`).
4. ~~Mode accord~~ (fait) ; ~~horloge des pas~~ (fait).

## Interface : écrans, TONE EDIT, NOTE SETTING, Chord Designer (vérifié, étude TONE EDIT)

- Demande d'écran : `0x6001_D7F8(id)` écrit l'id dans `0x602C_AD64` (halfword).
  Table des écrans : `0x601D_06D4 + 16 × id`, 104 écrans (0..103) ; mot 0 =
  pointeur vers la procédure de l'écran (msg 1 = création de l'objet, vtable).
- **TONE EDIT MENU = écran 47** (procédure `0x6002_D59C`, vtable `0x6029_D340`).
  Dessin `0x6006_BF8C` (titre `0x602A_769A`), touches `0x6006_C038`,
  molette `0x6006_BFF8`. Index courant : `0x602D_15AC`.
  Entrées : table `0x6021_E344`, 8 o par entrée {nom, id d'écran} :
  SETTING → 0x32, PARTIAL → 0x62, MULTI FX → 0x3B, SAMPLE EDIT → 0x5D.
  Pointeur de table lu en `0x6006_BFE8` (dessin) et `0x6006_C108` (ENTER).
  Nombre d'entrées codé en dur : `cmp r0,#4 ; movge r0,#3` en `0x6006_C01A`,
  `0x6006_C07E`, `0x6006_C0A6`. ENTER (touche 17) : `0x6001_D7F8(id)`, cas
  particulier si id = 0x3B (MULTI FX).
- **NOTE SETTING = écran 40** (vtable `0x6029_6444`, création `0x6004_E668`).
  Liste de paramètres générique à onglets : `0x6006_DB94(widget, pages, n)`
  appelée en `0x6004_E706` avec `pages = 0x6021_BDE8` (littéral
  `0x6004_E7AC`) et `n = 2` (`movs r2,#2` en `0x6004_E6FE`).
  Page = {items, nombre, titre} ; item = 7 mots {groupe, id, 0…}.
  PAD EDIT : 4 items `0x6021_BD04` ; **ARP EDIT** : 4 items `0x6021_BD74`
  (groupe 5, ids 0x121, 0x120, 0x123, 0x11F).
- **Chord Designer = écran 94** (vtable `0x6029_B818`, dessin `0x6007_0BFC`,
  titre `0x602A_76FE`). Lignes KEY, SCALE, ROOT, SPREAD, >WRITE,
  >WRITE ALL TYP1/2, codées dans l'écran (pas la liste générique).
  Ouvert par SHIFT+FILTER en `0x6009_E9C8` seulement si l'état écran 55 = 4
  (clavier CHORD) et SHIFT tenu (`0x6001_CBD8(0)`).
- **Mode des pads** : `0x6003_5364(obj, mode)` écrit l'état écran 55
  (3 = NOTE, 4 = CHORD). Bascule NOTE ↔ CHORD du bouton NOTE :
  `0x6003_4A18` (`mov.w r1,#4`) / `0x6003_4A34` (`#3`). Restaurations du mode
  sauvé : `0x6003_8F22` (`[obj+0xA20]`), `0x6006_95D4` (`[obj+0x9F8]`).
- Maintien de NOTE → ARP ON/OFF : `0x6003_62E0` (param 3/0xCA), déjà connu.

### Paramètres des accords de pads
- Groupe **6** (pas 3) : objet 0x60A8_FA04 (= 0x602C_ADC8[6]), vtable
  0x6029_C564 ; n° public 0x343..0x3C5 (moteur), interne = public − 0x343
  (vtable +0xA8 = 0x6007_6F9C), nombre 0x83 (+0x6C) ; stockage bloc 4, case
  0x343 + interne (lecture 0x6007_6FA4, écriture 0x6007_7034).
- Groupe 3 : n° 0..0xCF seulement (+0x88 = 0, +0x6C = 208), bloc 2.
- Les listes d'écran et le gestionnaire 0x602C_ADC4 utilisent le n° interne.
