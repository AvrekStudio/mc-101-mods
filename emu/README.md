# MC-101 virtuelle

Fait tourner le **vrai firmware 1.82** (cœur 0) avec MC-107 et nos mods, sans
la machine : on appuie sur les touches, on tourne la molette et les boutons,
on lit l'écran, et on relève les notes envoyées au moteur de son.

    export MC101_PRIVE=/dossier/prive      # jamais dans git
    make test                              # le socle seul, sans fichier Roland
    python3 test_mods.py                   # trio TONEEDIT/CHORD/ARP
    python3 test_mods.py trio | singe 40 | len_du_pas

```python
from machine import Machine
m = Machine(['mc107-0.pat', 'TONEEDIT.PAT'], carte='carte.img')   # ~20 s
m.appuie('PISTE2'); m.appuie('SHIFT+SOUND'); m.molette(4); m.appuie('ENTER')
m.ecran()                    # ('ARP EDIT: ·T2-01', 'Arp          OFF')
k = m.marque(); m.appuie('PAD2'); m.notes(k)   # [(ms, piste, note, vélocité)]
m.vm.panel.pot(10, 60)       # 7..10 : SOUND FILTER MOD FX (LEN en STEP EDIT)
```

Fichiers privés : `app1_main.bin` (application déchiffrée),
`RPG69_C0A_up_ORIGINE_1.82.bin`, `RPG69_C0C_up.bin`, `RPG69_C1A_up.bin`,
`RPG69_C1C_up.bin`, `mc107-0.pat`. Outils : `pip install unicorn`, paquets
`dosfstools` (carte SD vierge) et `gcc-arm-none-eabi`.

## Les morceaux

| fichier | rôle |
|---|---|
| `mc101vm.py` | Cortex-M4F (Unicorn), interruptions, SysTick, WFI, `.pat` |
| `mc101.py` | la carte : assemble tout, liste des tâches T-Kernel |
| `panel.py`, `uart.py` | façade : touches, molette, potentiomètres, voyants |
| `sdhi.py`, `dmac.py`, `flash.py` | carte SD, DMA, mémoires flash |
| `tempo.py` | horloge du tempo (96 tops par noire) |
| `core1.py`, `dsp.py` | cœur 1 et DSP remplacés par des réponses minimales |
| `machine.py`, `test_mods.py` | gestes, scénarios |

## Ce qui n'est pas vérifiable ici

- Le son : le cœur 1 et le DSP ne sont pas exécutés, on voit seulement les
  notes qu'ils reçoivent. Un plantage du cœur 1 ne se verrait pas.
- La charge réelle : les cycles sont approchés (une instruction = un nombre
  fixe de cycles), donc pas de mesure de vitesse.
- USB, MIDI DIN, échantillons, formatage de la carte (reste à 99 %), écran
  PROJECT > LOAD (reste sur « Processing... » ; le projet courant, lui, est
  bien rechargé à l'allumage).
- Un export raté (« Fail Export! ») plante à `0x6007_F366` dans l'émulateur,
  avec ou sans nos mods : défaut de Roland ou de l'émulateur, non tranché.
