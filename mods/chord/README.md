# CHORD.PAT : accord par piste en temps réel

Installation et mode d'emploi : [INSTALLATION.md](../../INSTALLATION.md).

- Réglages par piste dans TONE EDIT > CHORD (Chord, Key, Scale, Spread ou Type), sauvés
  avec le projet par le socle `TONEEDIT.PAT`.
- Chaque note jouée ou lue dans un pas est la fondamentale ; les autres notes de l'accord
  sont prises dans la gamme : en C Major, C joue C, D joue Dm. Scale sur Chromatic : le même
  type d'accord sur toutes les notes.
- Rien n'est écrit dans les pas : l'enregistreur ne reçoit que les notes jouées.
- Avec `ARP.PAT`, l'arpège prend l'accord entier. Pas d'accord sur les pistes drum.

Aucun crochet : le socle tient l'entrée du moteur de son (dest 2, `0x0101_2E5C`) et appelle
CHORD puis ARP par leurs en-têtes (`te_shared.h`). Sans le socle, CHORD.PAT ne fait rien.

Tests : `make test REF=/chemin/prive/app1_main.bin MC107=/chemin/mc107-0.pat`.
