# Installing the mods on an MC-101

You need an MC-101 on version 1.82 with [MC-107](https://github.com/edco/mc-107) already
installed: these mods load on top of it. Roland's firmware is not provided here.

Personal project, not affiliated with Roland, to be used at your own risk. Some features have
only been tried in the emulator, which makes no sound: the [home page](README.md) lists them.

> [!WARNING]
> **Compatibility with your existing projects was not a goal.** A project saved before
> installing the mods may open with different settings or play differently. Back up your
> SD card before installing, and start from a new project.

## Installation

1. Turn off the MC-101 and put its SD card in your computer.
2. Download these three files, which go together, and copy them to the `firmware/mods/`
   folder on the card (create `mods` if it does not exist):
   - [TONEEDIT.PAT](mods/toneedit/TONEEDIT.PAT?raw=true)
   - [CHORD.PAT](mods/chord/CHORD.PAT?raw=true)
   - [ARP.PAT](mods/arp/ARP.PAT?raw=true)
3. Keep a copy of your `firmware/firmware.ini`, then add the three `mods` lines to its
   `[c0a]` section, in this order:

   ```ini
   [c0a]
   patch = /firmware/mc107/mc107-0.pat
   patch = /firmware/mods/TONEEDIT.PAT
   patch = /firmware/mods/CHORD.PAT
   patch = /firmware/mods/ARP.PAT

   [c1a]
   patch = /firmware/mc107/mc107-1.pat
   ```

4. Eject the card, put it back and turn the machine on as usual.

**Going back:** restore your previous `firmware.ini`. The mods are loaded at every power-on and
write nothing to the machine's flash memory.

**If the screen shows `ERR: C0A PATCH` or `ERR: C0A PAT VERIFY`:** a patch was refused.
Check that you are on version 1.82, that all three files are there, and the order of the lines.

## What it adds

- SHIFT+SOUND: the TONE EDIT menu has 7 entries, with ARP, CHORD and SIDECHAIN added.
- Per-track ARP: ON/OFF, HOLD, MOTIF, VARIATION, OCTAVE, GATE (10 to 100%). REC keeps the
  notes you hold, not the arpeggio.
- Per-track CHORD: ON/OFF, KEY, SCALE, SPREAD. ARP can arpeggiate the chord.
- These settings are saved with the project. The original CHORD mode, Chord Designer and ARP
  are disabled.

## How to use each feature

"Wheel" is the VALUE knob, and "click" means pressing it.

### Tone tracks

**Settings with SHIFT + 4 encoders.** Select a tone track and choose a function, then hold SHIFT
and turn the four encoders. Turn until you reach the displayed value; from there the setting follows.

| Function | Encoder 1 | Encoder 2 | Encoder 3 | Encoder 4 |
|---|---|---|---|---|
| SOUND | Attack | Decay | Sustain | Release |
| FILTER | Cutoff | Resonance | Filter Type | Env Depth |
| MOD | CoarseTune | Oct Shift | Vib Rate | Vib Depth |
| FX | Delay Send | Rev Send | Pan | Level |

**Chords in key.** SHIFT+SOUND, CHORD, set `Chord` to ON, then choose `Key` and `Scale`.
- Each key plays its chord in the scale (in C Major: C, Dm, Em, F, G, Am, Bdim).
- `Spread` starts with 1-5, 1-3-5, 1-2-5, 1-4-5, 1-3-6, 1-3-7, 1-5-8 and 1-5-9, followed by the
  45 four-note shapes.
- With `Scale` on Chromatic, `Spread` becomes `Type` (MAJ, MIN, SUS2, SUS4, 7TH, MIN7, MAJ7,
  DIM, AUG): the same chord on every key.

**Note length.** In STEP EDIT, LEN (FX knob) goes from 0.25 to 64 steps and changes every note
in the step.

**Leaving a page.** EXIT from ARP, CHORD or SIDECHAIN returns to the TONE EDIT menu. EXIT again
returns to the main screen.

### Sidechain

1. **Source pads.** On a drum track, press SHIFT+SOUND, hit the pad and click. Set the
   `SidechainSrc` line, after Level and Pan, to ON. You can use several pads, on any drum track.
   They are all OFF by default.
2. **Tone tracks.** Press SHIFT+SOUND, SIDECHAIN, and set `Sidechain` to ON. Then set `Depth`
   (0 to 100%), `Attack` (0 to 100 ms) and `Release` (10 to 1000 ms).

A muted pad (hold track + pad) does not trigger. A pad with Level at 0 still does. Settings and
source pads are saved with the project.

### Drum kits

**Settings with SHIFT + 4 encoders.** On a drum track, choose the function, hold SHIFT, hit the
pad, then turn the encoders without releasing SHIFT. The settings are the same as in the table
above, except for MOD: Coarse Tune, Oct Shift, Fine Tune, Pitch Env Depth.
- If you do not hit a pad, the last one played is used (PAD 1 by default).
- SHIFT + pad also opens the pad's sound list. Press EXIT to leave it.

**Chromatic keyboard.** On a drum track with the pads showing, hit a pad then press NOTE: the
keyboard turns yellow.
- Pads 9 to 16 are the white keys, and 2, 3, 5, 6, 7 the black keys.
- Pads 1 and 8 change octave (from -2 to +1). They light up only when you have moved down or up.
- Press NOTE again to return to the 16 pads.

**Recording the pitch.**
- With REC: while the yellow keyboard is open, each key is recorded at its pitch.
- With SEQ: play a yellow key, press SEQ, and place steps. They take that pitch. To change it,
  press NOTE twice, play another key, then SEQ. To change a step, delete it and place it again.
- After choosing one of the 16 pads, or closing the keyboard with NOTE, steps use the kit's pitch.
- There is one pitch per pad and per step. Changing the pad's Key Offset in the kit shifts the
  whole melody.

**Step rotation.** On a drum track, choose the pad in NOTE mode, press SEQ, then SHIFT + a pad,
then SHIFT + FILTER (NOTE UTILITY). On ShiftNote Left or Right:
- SHIFT + wheel shifts only the chosen pad, one step per notch, in the direction you turn.
- Clicking shifts the whole clip by one step.

**Euclidean engine.** On a drum track, press SHIFT+SOUND, hit the pad, click, then SHIFT + one
notch of the wheel to open the EUCL EDIT page.

| Setting | What it does |
|---|---|
| `Eucl` | ON hides this pad's own steps, OFF brings them back |
| `Pulse 1`, `Rotate 1` | hits and rotation of the first generator |
| `Pulse 2`, `Rotate 2` | hits and rotation of the second generator |
| `Rotate All` | rotates the result |
| `Operator` | OR = all hits, XOR = all except shared hits, AND = shared hits only, SUB = hits of 1 minus hits of 2 |
| `Length` | CLIP, or 1 to 64 steps; the cycle restarts with the clip |
| `Velocity` | velocity of the generated hits |

- Everything can be adjusted during playback. In SEQ, generated hits are blue.
- While `Eucl` is ON, a step you place by hand on this pad is kept, but you cannot see or hear it.
- Settings belong to each clip. They are copied with it and saved with the project.

### MASTER track

Choose an empty track, turn the wheel to MASTER in CREATE, and click. There is one per project.
It makes no sound: its notes transpose the other tracks. C4 changes nothing, D4 goes up
2 semitones, and so on. Place steps as on a tone track, or play the keyboard, which takes
priority over the sequence.

SHIFT+SOUND opens its settings:

| Setting | What it does |
|---|---|
| `Scale`, `Key` | Chromatic = semitones; otherwise D4 = one scale degree up, E4 = two |
| `Note Style` | for the sequence only: FREE (default) = for the length of the step's note; LATCH = held until the next note or the end of the bar |
| `Speed` | 1 to 1/16: at 1/4 a step lasts 4 steps, at 1/16 a full bar |
| `Track 1` to `Track 8` | ON or OFF; by default tone tracks follow and drum tracks do not |

- A note already playing changes pitch without a new attack, using the track's Pitch Bend.
- On the keyboard, the transposition lasts as long as you hold the key.
- ARP and CHORD follow. REC keeps the note you played.
- A note played slightly ahead of a change starts at the old pitch, then slides to the right one.
- If `Scale` is not Chromatic, a held chord whose notes would move by different amounts waits for
  its next attack.
- MIDI output is not transposed.

### HARMONIZER track

In CREATE, turn the wheel to HARMONIZER and click. There is one per project, and it makes no sound.
Write chords in its steps, or hold them on the keyboard, which takes priority over the sequence.
The tone tracks that follow keep their rhythm and take their notes from the chord. Drums do not change.

SHIFT+SOUND opens its settings:

| Setting | What it does |
|---|---|
| `Mode` | NEAR = the closest note in the chord; DEGREE = C plays the 1st note of the chord, D the 2nd, E the 3rd, then the chord repeats an octave up |
| `Max Octave` | 0, 1 or 2: largest distance from the original note; useful in DEGREE |
| `Track` | ON or OFF for each tone track |

- An empty step keeps the last chord.
- On the keyboard, releasing everything returns to the sequence's chord, or to the original notes.
- Stopping, muting the track or setting `Track` to OFF returns to the original notes.
- ARP and CHORD follow, and REC keeps the note you played. HARMONIZER is applied before MASTER.
- A held note changes pitch without a new attack. A held chord may wait for its next attack.

### Everyday use

**Panic.** SHIFT+PROJECT+PLAY cuts all sounds, including HOLD, and stops playback. The screen shows
PANIC 1/3 (only during playback), 2/3, then 3/3. If the machine freezes, write down the last number.

**Saving on power-off.** With the switch on OFF, `SAVE PROJECT?` shows for 15 s, then the machine
shuts down.
- YES + click saves and shuts down. NO + click shuts down.
- Turning the wheel cancels the 15 s limit.
- Switching back to ON cancels, and the machine stays on. EXIT also cancels: set the switch back
  to ON afterwards.
- Switching ON then OFF within 3 s shuts down immediately.

**Power-on.** `LOAD PROJECT?` offers `[LAST] EMPTY`. Choose with the wheel and click. With no input
for 5 s, the last project loads; turning the wheel cancels this delay. EMPTY (or EXIT) opens an
empty project, and the last project stays on the card. If there is no last project, there is no question.

**PROJECT, NEW during playback.** NO or EXIT keeps the music playing. YES stops playback and carries
on as usual: the machine offers to save if needed.
