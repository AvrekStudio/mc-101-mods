# ARP.PAT : arpège non destructif par piste

Installation et mode d'emploi : [INSTALLATION.md](../../INSTALLATION.md).
Adresses de l'officiel : [CARTE_SEQUENCEUR.md](../../docs/CARTE_SEQUENCEUR.md).

- Réglages par piste dans TONE EDIT > ARP (Arp, Motif, Variation, Octave, Hold, Gate),
  tenus par le socle `TONEEDIT.PAT`. Sans le socle, ARP.PAT ne fait rien.
- L'arpège marche tout le temps, séquenceur arrêté compris : l'horloge interne de la
  machine (crochet `0x0102_6F60`, un appel par 96e de noire) le mène quand le lecteur ne
  tourne pas ; en lecture, c'est l'horloge du lecteur (`0x0102_B2F0`).
- L'enregistreur reçoit les notes jouées, pas l'arpège.
- HOLD : les notes relâchées restent arpégées ; la note suivante, jouée quand tout est
  relâché, remplace l'ensemble.
- Avec CHORD, l'accord entier est arpégé. Pas d'arpège sur les pistes drum.
- Les notes sortent par `te_shared.out`, qui applique les pistes HARMONIZER et MASTER.
- AUTO1, AUTO2 et PHRASE jouent comme UP.

## Construction et tests

```
make REF=/chemin/prive/app1_main.bin
make test REF=/chemin/prive/app1_main.bin MC107=/chemin/mc107-0.pat
```

`emu_test.py` applique les patches comme mc-101-boot (CRC vérifiés) et fait tourner le vrai
lecteur de notes et le vrai bus de la machine, à partir de fichiers privés.
