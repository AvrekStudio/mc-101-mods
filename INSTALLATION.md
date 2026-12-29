# Installer les mods sur une MC-101

Il faut une MC-101 en version 1.82 avec [MC-107](https://github.com/edco/mc-107) déjà
installé : ces mods se chargent par-dessus. Le firmware Roland n'est pas fourni ici.

Projet personnel, sans lien avec Roland, à utiliser à tes risques. Sauvegarde d'abord tes
projets et le contenu de ta carte SD. Certaines fonctions n'ont encore été essayées que dans
l'émulateur, qui ne produit pas de son : la [page d'accueil](README.md) dit lesquelles.

> [!WARNING]
> **La compatibilité avec tes projets déjà existants n'a pas été recherchée.** Un projet
> enregistré avant l'installation peut s'ouvrir avec des réglages différents ou ne pas jouer
> comme avant. Sauvegarde ta carte SD avant d'installer, et pars d'un projet neuf.

## Installation

1. Éteins la MC-101 et mets sa carte SD dans l'ordinateur.
2. Télécharge ces trois fichiers, qui vont ensemble, et copie-les dans le dossier
   `firmware/mods/` de la carte (crée `mods` s'il n'existe pas) :
   - [TONEEDIT.PAT](mods/toneedit/TONEEDIT.PAT?raw=true)
   - [CHORD.PAT](mods/chord/CHORD.PAT?raw=true)
   - [ARP.PAT](mods/arp/ARP.PAT?raw=true)
3. Garde une copie de ton `firmware/firmware.ini`, puis ajoute les trois lignes `mods`
   dans sa section `[c0a]`, dans cet ordre :

   ```ini
   [c0a]
   patch = /firmware/mc107/mc107-0.pat
   patch = /firmware/mods/TONEEDIT.PAT
   patch = /firmware/mods/CHORD.PAT
   patch = /firmware/mods/ARP.PAT

   [c1a]
   patch = /firmware/mc107/mc107-1.pat
   ```

4. Éjecte la carte, remets-la et allume la machine normalement.

**Revenir en arrière :** remets ton ancien `firmware.ini`. Les mods sont chargés à chaque
allumage et n'écrivent rien dans la mémoire flash de la machine.

**Si l'écran affiche `ERR: C0A PATCH` ou `ERR: C0A PAT VERIFY` :** un patch est refusé.
Vérifie la version 1.82, les trois fichiers et l'ordre des lignes.

## Ce que ça ajoute

- SHIFT+SOUND : le menu TONE EDIT a 7 entrées, avec ARP, CHORD et SIDECHAIN en plus.
- ARP par piste : ON/OFF, HOLD, MOTIF, VARIATION, OCTAVE, GATE (10 à 100 %). REC garde
  les notes tenues, pas l'arpège.
- CHORD par piste : ON/OFF, KEY, SCALE, SPREAD. ARP peut arpéger l'accord.
- Ces réglages sont sauvés avec le projet. Le mode CHORD, le Chord Designer et l'ARP
  d'origine sont désactivés.

## Mode d'emploi, fonction par fonction

1. STEP EDIT : LEN (bouton FX) va de 0.25 à 64 pas et change toutes les notes du pas.
2. Piste tone sélectionnée, choisir la fonction (SOUND, FILTER, MOD ou FX), puis tenir SHIFT et tourner les 4 encodeurs :
   SOUND = Attack, Decay, Sustain, Release ; FILTER = Cutoff, Resonance, Filter Type, Env Depth ;
   MOD = CoarseTune, Oct Shift, Vib Rate, Vib Depth ; FX = Delay Send, Rev Send, Pan, Level.
   Tourner jusqu'à rejoindre la valeur affichée, ensuite elle suit.
3. SHIFT+PROJECT+PLAY : arrêt d'urgence, coupe tous les sons (HOLD compris) et arrête la lecture.
    L'écran affiche PANIC 1/3 (seulement en lecture), 2/3 puis 3/3. Si la machine gèle, noter le dernier numéro.
4. Interrupteur sur OFF : « SAVE PROJECT? » pendant 15 s, puis extinction. YES + clic enregistre puis éteint,
    NO + clic éteint, tourner la molette annule les 15 s. Revenir sur ON annule et la machine reste allumée.
    ON puis OFF en moins de 3 s éteint tout de suite. EXIT annule aussi : remettre alors l'interrupteur sur ON.
5. SIDECHAIN, pad source : piste drum, SHIFT+SOUND, frapper le pad, clic : ligne `SidechainSrc` après Level et Pan, sur ON.
    Plusieurs pads possibles, sur toutes les pistes drum. Tous sont OFF au départ.
    Un pad muté (piste tenue + pad) ne déclenche plus ; un pad à Level 0 déclenche toujours.
6. SIDECHAIN, pistes tone : SHIFT+SOUND, SIDECHAIN, `Sidechain` sur ON, puis `Depth` 0 à 100 %, `Attack` 0 à 100 ms,
    `Release` 10 à 1000 ms. Réglages et pads sources sont sauvés avec le projet.
7. PROJECT, NEW pendant la lecture : question NO / YES. NO ou EXIT garde la musique, YES arrête la lecture puis continue
    normalement (la machine propose d'enregistrer si besoin).
8. Clavier chromatique d'un pad de kit. Piste drum, pads affichés, frapper un pad puis appuyer sur NOTE : clavier jaune.
    Pads 9 à 16 = touches blanches, 2 3 5 6 7 = noires, 1 et 8 = octave (de -2 à +1),
    allumés seulement si on est descendu ou monté. NOTE de nouveau = retour aux 16 pads.
9. Enregistrer la hauteur. Avec REC : clavier jaune ouvert, chaque touche est enregistrée à sa hauteur.
    Avec SEQ : jouer une touche jaune, appuyer sur SEQ, poser les pas : ils prennent cette hauteur. Pour en changer,
    NOTE deux fois, jouer une autre touche, SEQ. Pour changer un pas : l'effacer puis le reposer.
    Pad choisi parmi les 16, ou clavier refermé par NOTE : les pas ont la hauteur du kit.
    Une seule hauteur par pad et par pas. Changer le Key Offset du pad dans le kit décale toute la mélodie.
10. Rotation des pas. Piste drum, choisir le pad en mode NOTE, SEQ, SHIFT + un pad, puis SHIFT + FILTER (NOTE UTILITY).
    Sur ShiftNote Left ou Right : SHIFT + molette décale seulement le pad choisi, un cran par pas, dans le sens de la molette.
    Le clic décale tout le clip d'un pas.
11. CHORD dans la gamme. Piste tone, SHIFT+SOUND, CHORD, `Chord` sur ON, `Key` et `Scale` au choix : chaque touche joue
    son accord de la gamme (en C Major : C, Dm, Em, F, G, Am, Bdim). `Spread` commence par 1-5, 1-3-5, 1-2-5, 1-4-5,
    1-3-6, 1-3-7, 1-5-8, 1-5-9, puis les 45 formes à 4 notes. `Scale` sur Chromatic : `Spread` devient `Type`
    (MAJ, MIN, SUS2, SUS4, 7TH, MIN7, MAJ7, DIM, AUG), le même accord sur toutes les touches.
12. Allumage : `LOAD PROJECT?` avec `[LAST] EMPTY`. Molette pour choisir, clic pour valider. Sans réaction pendant 5 s, le
    dernier projet se charge ; tourner la molette annule ce délai. EMPTY (ou EXIT) = projet vide, le dernier projet reste sur la
    carte. Sans dernier projet, pas de question.
13. EXIT depuis ARP, CHORD ou SIDECHAIN revient au menu TONE EDIT ; EXIT encore = écran principal.
14. Pads de kit. Piste drum, choisir la fonction, tenir SHIFT, frapper le pad, puis tourner C1 à C4 sans lâcher SHIFT :
    SOUND = Attack, Decay, Sustain, Release ; FILTER = Cutoff, Resonance, Filter Type, Env Depth ;
    MOD = Coarse Tune, Oct Shift, Fine Tune, Pitch Env Depth ; FX = Delay Send, Rev Send, Pan, Level.
    Sans frapper de pad : le dernier pad joué (PAD 1 au départ). L'écran affiche le pad. Il faut rejoindre la valeur d'abord.
    SHIFT + pad ouvre aussi la liste de sons du pad : EXIT pour en sortir.
15. Moteur euclidien par pad de kit. Piste drum, SHIFT+SOUND, frapper le pad, clic, puis SHIFT + un cran de molette :
    page EUCL EDIT. `Eucl` ON/OFF, `Pulse 1`, `Rotate 1`, `Pulse 2`, `Rotate 2`, `Rotate All`, `Operator` (OR = tous les coups,
    XOR = sauf ceux en commun, AND = seulement ceux en commun, SUB = ceux du 1 moins ceux du 2),
    `Length` (CLIP ou 1 à 64 pas, le cycle repart avec le clip) et `Velocity`.
    Tout se règle pendant la lecture. `Eucl` ON masque les pas de ce pad, OFF les rend. En SEQ, les coups calculés sont bleus.
    Tant que `Eucl` est ON, un pas posé à la main sur ce pad est gardé mais ne se voit pas et ne s'entend pas.
    Les réglages sont propres à chaque clip, copiés avec lui et sauvés avec le projet.
16. Piste MASTER. Choisir une piste vide, tourner la molette jusqu'à MASTER dans CREATE, clic. Une seule par projet.
    Elle ne fait aucun son : ses notes transposent les autres pistes. C4 ne change rien, D4 monte de 2 demi-tons, etc.
    On y pose des pas comme sur une piste tone, ou on joue au clavier (prioritaire sur la séquence).
    SHIFT+SOUND ouvre ses réglages : `Scale` (Chromatic = demi-tons ; sinon D4 = un degré de plus dans la gamme, E4 = deux),
    `Key`, `Note Style`, pour la séquence seulement (FREE, au départ = pendant la note du pas ; LATCH = tenue jusqu'à la note suivante ou la fin de la mesure),
    `Speed` (1 à 1/16 : à 1/4, un pas dure 4 pas, à 1/16 une mesure), puis `Track 1` à `Track 8` sur ON ou OFF.
    Une note déjà en cours change de hauteur sans nouvelle attaque (Pitch Bend de la piste).
    Au clavier, la transposition dure tant que la touche est enfoncée ; relâchée, tout revient.
    Au départ les pistes tone suivent, les drums non. ARP et CHORD suivent, REC garde la note jouée.
    Limites : une note jouée un peu en avance sur un changement part à l'ancienne hauteur, puis glisse à la bonne ;
    si `Scale` n'est pas Chromatic, un accord tenu dont les notes bougeraient d'écarts différents attend sa prochaine attaque ;
    la sortie MIDI n'est pas transposée.
17. Piste HARMONIZER. Dans CREATE, tourner la molette jusqu'à HARMONIZER, clic. Une seule par projet, sans son.
    On y écrit des accords dans les pas, ou on les tient au clavier (prioritaire sur la séquence).
    Les pistes tone qui suivent gardent leur rythme ; leurs notes sont prises dans l'accord. Les drums ne bougent pas.
    SHIFT+SOUND ouvre ses réglages. `Mode` : NEAR = la note de l'accord la plus proche ;
    DEGREE = do joue la 1re note de l'accord, ré la 2e, mi la 3e, puis l'accord recommence à l'octave.
    `Max Octave` (0, 1, 2) : écart maximal avec la note d'origine, utile en DEGREE. `Track` : ON ou OFF pour chaque piste tone.
    Un pas vide garde le dernier accord. Au clavier, tout relâcher rend l'accord de la séquence ou les notes d'origine.
    Arrêt, mute de la piste ou Track OFF : notes d'origine. ARP et CHORD suivent, REC garde la note jouée. HARMONIZER passe avant MASTER.
    Une note tenue change de hauteur sans nouvelle attaque ; un accord tenu peut attendre sa prochaine attaque.
