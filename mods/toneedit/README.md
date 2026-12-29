# TONEEDIT.PAT: the base

Installation and user guide: [INSTALLATION.md](../../INSTALLATION.md).
Addresses in the official firmware: [SEQUENCER_MAP.md](../../docs/SEQUENCER_MAP.md), "Interface".

It adds the settings pages (ARP, CHORD, SIDECHAIN, EUCL, MASTER, HARMONIZER), saves the settings
with the project and owns the entry of the sound engine. `CHORD.PAT` and `ARP.PAT` need it.

The NOTE button no longer switches to CHORD mode; holding NOTE no longer turns on the ARP;
SHIFT+FILTER no longer opens the Chord Designer; NOTE SETTING only keeps its PAD EDIT tab.

## What the base changes

| site | what |
|---|---|
| `0x6006_BFE8`, `0x6006_C108` | TONE EDIT menu table → ours (7 entries) |
| `0x6006_C01A/1E`, `C07E/82`, `C0A6/AA` | index bounds 0..3 → 0..6 |
| `0x6006_C0F4` (bl) | ENTER: remembers whether ARP or CHORD was chosen |
| `0x6004_E706` (bl) | NOTE SETTING creation: a single page (ARP, CHORD or PAD EDIT) |
| `0x6009_7A9A` (bl) | refresh: vtable, followed track, re-read, native ARP OFF |
| `0x6003_8F22`, `0x6006_95D4` (bl) | CHORD mode restored from a saved state → NOTE |
| `0x6003_4A18` | NOTE button: CHORD (4) → NOTE (3) |
| `0x6003_62E8` | holding NOTE: skips the native ARP toggle |
| `0x6009_BADE`, `0x6006_BE50` (bl) | STEP EDIT, LEN (wheel / FX knob): every note in the step, 0.25 to 64 steps with the FX knob |

Storage: group 6 parameters, public ids `0x343 + 16 × track + slot` (the 16 pad chords × 8 notes, saved
by Roland). Slots: 0 Init (0x5A), 1 Arp, 2 Motif, 3 Variation, 4 Octave (+3), 5 Hold, 6 Gate,
7 Chord, 8 Key, 9 Scale, 10 Type, 11 Spread, 12 Sidechain (100 OFF, 101 ON), 13 Depth, 14 Attack,
15 Release. Mirror read by the engines: `0x60FF_0000` (`te_shared.h`).

## Chromatic keyboard for a kit pad

One pitch per pad and per step, relative to the kit's Key Offset, stored in the step's SUB byte
(SUB + 5 × code). Without TONEEDIT, these steps are not read correctly.
Tests: `emu/test_mods.py kit_chromatique` and `hauteur`.

## Step rotation for one pad

NOTE UTILITY, ShiftNote Left or Right line. Tests: `emu/test_mods.py rotation`.

## SHIFT + 4 encoders

The knob has to reach the current value first. On a tone track, ADSR, Filter Type and Env Depth change
all 4 partials together. Hooks `0x6003_6BA4` (`te_shift_knob`) and `0x6001_D1C2` (`te_key_up`). Not
recorded by REC, saved with the project. Tests: `emu/test_mods.py shift`.

## Panic, power-off and power-on questions

SHIFT+PROJECT+PLAY: hook `0x6001_D086` (`te_key_down`). OFF: hooks `0x6009_2044`, `0x6009_2012`,
`0x6001_E070`, `0x6001_CF4A`, `0x6007_FBCC`. Power-on: hook `0x6004_7FFA` (`te_startup`).
Tests: `emu/test_mods.py panic`, `off_` and `allumage`.

## Sidechain

Sources: pads set to ON in PAD EDIT (`SidechainSrc`), on every drum track, played by the sequencer or
by hand. Volume uses CC 11, without touching Level or Mix Level. Hook `0x0102_6FF0` (`te_tick10`,
10 ms). PAD EDIT line: hook `0x6004_E132` (`te_pad_pages`). Slots of a drum track: one per pad,
110 = OFF, 111 = ON. Tests: `emu/test_mods.py sidechain`.

## PROJECT, NEW during playback

NO / YES question instead of "Now Playing". Hook `0x6006_5506` (`te_new_ask`).
Tests: `emu/test_mods.py new`.

## Euclidean engine per pad

`EUCL EDIT` page, right after PAD EDIT. Settings are stored in the clip (+ `0x5BD0`, 7 bytes per pad).
Tests: `emu/test_mods.py eucl`.

## MASTER and HARMONIZER tracks

Tone tracks marked by their slot 0. Their notes stop before the sound engine; the other tracks are
changed after CHORD and ARP, HARMONIZER first, then MASTER. A held note is moved with the track's Pitch
Bend. Tests: `emu/test_mods.py master` and `harmo`.

## Build and tests

```
make REF=/private/path/app1_main.bin
make test REF=/private/path/app1_main.bin MC107=/path/mc107-0.pat
```

`emu_test.py` applies mc107-0.pat, TONEEDIT.PAT and ARP.PAT in both orders, then runs the real code of
the menu, the parameter lists and the parameter manager. It does not test the sound.
