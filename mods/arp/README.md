# ARP.PAT: non-destructive per-track arpeggio

Installation and user guide: [INSTALLATION.md](../../INSTALLATION.md).
Addresses in the official firmware: [SEQUENCER_MAP.md](../../docs/SEQUENCER_MAP.md).

- Per-track settings in TONE EDIT > ARP (Arp, Motif, Variation, Octave, Hold, Gate), held by the
  `TONEEDIT.PAT` base. Without the base, ARP.PAT does nothing.
- The arpeggio always runs, even with the sequencer stopped: the machine's internal clock (hook
  `0x0102_6F60`, one call per 96th of a quarter note) drives it when the player is not running;
  during playback, the player's clock does (`0x0102_B2F0`).
- The recorder receives the notes you play, not the arpeggio.
- HOLD: released notes stay in the arpeggio; the next note played once everything is released
  replaces the whole set.
- With CHORD, the full chord is arpeggiated. No arpeggio on drum tracks.
- Notes go out through `te_shared.out`, which applies the HARMONIZER and MASTER tracks.
- AUTO1, AUTO2 and PHRASE play like UP.

## Build and tests

```
make REF=/private/path/app1_main.bin
make test REF=/private/path/app1_main.bin MC107=/path/mc107-0.pat
```

`emu_test.py` applies the patches like mc-101-boot (CRCs checked) and runs the machine's real note
player and real bus, from private files.
