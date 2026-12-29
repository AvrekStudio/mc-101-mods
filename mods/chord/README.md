# CHORD.PAT: real-time per-track chords

Installation and user guide: [INSTALLATION.md](../../INSTALLATION.md).

- Per-track settings in TONE EDIT > CHORD (Chord, Key, Scale, Spread or Type), saved with the
  project by the `TONEEDIT.PAT` base.
- Each note played or read from a step is the root; the other notes of the chord come from the
  scale: in C Major, C plays C and D plays Dm. With Scale on Chromatic: the same chord type on
  every note.
- Nothing is written to the steps: the recorder only receives the notes you play.
- With `ARP.PAT`, the arpeggio uses the full chord. No chords on drum tracks.

No hooks: the base owns the entry of the sound engine (dest 2, `0x0101_2E5C`) and calls CHORD then
ARP through their headers (`te_shared.h`). Without the base, CHORD.PAT does nothing.

Tests: `make test REF=/private/path/app1_main.bin MC107=/path/mc107-0.pat`.
