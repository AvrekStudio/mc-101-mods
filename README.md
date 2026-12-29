![mc-101-mods](docs/images/banniere.png)

# mc-101-mods

De nouvelles fonctions pour la Roland MC-101 (firmware 1.82) : arpèges et accords par piste,
moteur euclidien, sidechain, pistes MASTER et HARMONIZER. Les mods se chargent depuis la carte
SD, par-dessus [MC-107](https://github.com/edco/mc-107), et n'écrivent rien dans la mémoire
flash de la machine.

> [!WARNING]
> **La compatibilité avec tes projets déjà existants n'a pas été recherchée.** Un projet
> enregistré avant l'installation peut s'ouvrir avec des réglages différents ou ne pas jouer
> comme avant. Sauvegarde ta carte SD avant d'installer, et pars d'un projet neuf.

### ➡️ [Installer les mods](INSTALLATION.md)

![Pages de réglage : ARP, CHORD, SIDECHAIN, EUCLIDIEN, MASTER, HARMONIZER](docs/images/ecrans.png)

*Textes d'écran relevés dans l'émulateur du projet.*

## Les fonctions

✅ essayé sur une vraie MC-101 · 🧪 essayé dans l'émulateur, à confirmer sur la machine

### Pistes tone

| | Fonction | Ce que ça fait |
|:-:|---|---|
| ✅ | **ARP par piste** | Motif, vitesse, octaves, HOLD et GATE propres à chaque piste. REC garde tes notes, pas l'arpège. |
| 🧪 | **CHORD dans la gamme** | Une touche joue l'accord qui convient à la tonalité, avec 53 formes, ou 9 types fixes (MAJ, MIN, SUS2, 7TH, etc.). L'ARP peut l'arpéger. |
| ✅ | **SIDECHAIN** | Le volume de la piste baisse à chaque coup de kick, avec Depth, Attack et Release. |
| 🧪 | **Notes longues** | LEN va de 0.25 à 64 pas, et change toutes les notes du pas. |

### Kits drum

| | Fonction | Ce que ça fait |
|:-:|---|---|
| 🧪 | **Moteur euclidien** | Un par pad : deux générateurs, rotations, OR / XOR / AND / SUB, longueur et vélocité. Tes pas sont gardés et reviennent quand tu le coupes. |
| 🧪 | **Clavier chromatique** | Joue un pad comme un instrument, puis enregistre la mélodie avec REC ou SEQ. |
| 🧪 | **Rotation des pas** | Décale un seul pad, un pas à la fois. |
| 🧪 | **Pads sources du sidechain** | Choisis les pads qui déclenchent le sidechain. Un pad muté ne déclenche rien. |

### Pistes spéciales

Une de chaque par projet. Elles ne font aucun son : elles pilotent les autres pistes, depuis
leurs pas ou au clavier.

| | Fonction | Ce que ça fait |
|:-:|---|---|
| 🧪 | **MASTER** | Transpose les pistes choisies, en demi-tons ou dans une gamme. Jouée au clavier avec des notes courtes, elle est confirmée sur la machine. |
| 🧪 | **HARMONIZER** | Tu écris ou tiens des accords, et les pistes tone choisies y prennent leurs notes en gardant leur rythme. |

Une note déjà tenue glisse vers sa nouvelle hauteur, sans nouvelle attaque.

### Au quotidien

| | Fonction | Ce que ça fait |
|:-:|---|---|
| 🧪 | **SHIFT + 4 encodeurs** | 16 réglages directs par piste tone ou par pad : ADSR, filtre, hauteur, effets, etc. |
| ✅ | **Arrêt d'urgence** | SHIFT + PROJECT + PLAY coupe tous les sons et arrête la lecture. |
| ✅ | **Enregistrer en éteignant** | L'interrupteur sur OFF propose d'enregistrer le projet avant l'extinction. |
| 🧪 | **Choix à l'allumage** | Reprendre le dernier projet ou partir d'un projet vide. |
| 🧪 | **NEW en lecture** | Une question évite d'arrêter la musique par erreur. |

Le mode d'emploi de chaque fonction est dans [INSTALLATION.md](INSTALLATION.md#mode-demploi-fonction-par-fonction).

## Bon à savoir

- Il faut une MC-101 en 1.82 avec MC-107 déjà installé.
- Le mode CHORD, le Chord Designer et l'arpège d'origine sont remplacés par ceux des mods.
- La sortie MIDI n'est pas transposée par MASTER ni par HARMONIZER.
- Pour tout retirer, remets ton ancien `firmware.ini` sur la carte SD.

## Pour les développeurs

| Dossier | Contenu |
|---|---|
| [`mods/`](mods) | `toneedit` (le socle), `chord` et `arp` : sources C et fichiers `.PAT` |
| [`emu/`](emu) | une MC-101 virtuelle, sans le son, pour essayer les mods |
| [`docs/`](docs) | [carte des adresses](docs/CARTE_SEQUENCEUR.md) du séquenceur et de l'interface |

Le dépôt ne contient ni firmware Roland, ni ROM, ni clé. L'émulateur et les tests demandent les
fichiers de ta propre machine : ne les publie pas.

## Crédits

Construit sur [MC-107](https://github.com/edco/mc-107) et
[mc-101-boot](https://github.com/edco/mc-101-boot) d'edco. Le code qui en dérive garde sa
licence, [MPL-2.0](https://www.mozilla.org/MPL/2.0/).

Projet personnel, sans lien avec Roland. À utiliser à tes risques.
