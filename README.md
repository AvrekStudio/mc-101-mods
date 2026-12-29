![mc-101-mods](docs/images/banner.png)

# mc-101-mods

New features for the Roland MC-101 (firmware 1.82): per-track arpeggios and chords, a Euclidean
engine, sidechain, and MASTER and HARMONIZER tracks. The mods load from the SD card, on top of
[MC-107](https://github.com/edco/mc-107), and write nothing to the machine's flash memory.

> [!WARNING]
> **Compatibility with your existing projects was not a goal.** A project saved before
> installing the mods may open with different settings or play differently. Back up your
> SD card before installing, and start from a new project.

### ➡️ [Install the mods](INSTALLATION.md)

![Settings pages: ARP, CHORD, SIDECHAIN, EUCLIDEAN, MASTER, HARMONIZER](docs/images/screens.png)

*Screen text captured in the project's emulator.*

## Features

✅ tried on a real MC-101 · 🧪 tried in the emulator, still to be confirmed on the machine

### Tone tracks

| | Feature | What it does |
|:-:|---|---|
| ✅ | **Per-track ARP** | Each track has its own motif, speed, octaves, HOLD and GATE. REC keeps the notes you play, not the arpeggio. |
| 🧪 | **CHORD in key** | One key plays the chord that fits the scale, with 53 shapes, or 9 fixed types (MAJ, MIN, SUS2, 7TH, etc.). ARP can arpeggiate it. |
| ✅ | **SIDECHAIN** | The track's volume ducks on every kick, with Depth, Attack and Release. |
| 🧪 | **Long notes** | LEN goes from 0.25 to 64 steps, and changes every note in the step. |

### Drum kits

| | Feature | What it does |
|:-:|---|---|
| 🧪 | **Euclidean engine** | One per pad: two generators, rotations, OR / XOR / AND / SUB, length and velocity. Your own steps are kept and come back when you turn it off. |
| 🧪 | **Chromatic keyboard** | Play a pad like an instrument, then record the melody with REC or SEQ. |
| 🧪 | **Step rotation** | Shift a single pad, one step at a time. |
| 🧪 | **Sidechain source pads** | Choose which pads trigger the sidechain. A muted pad triggers nothing. |

### Special tracks

One of each per project. They make no sound: they drive the other tracks, from their steps or
from the keyboard.

| | Feature | What it does |
|:-:|---|---|
| 🧪 | **MASTER** | Transposes the tracks you choose, in semitones or within a scale. Playing it from the keyboard over short notes is confirmed on the machine. |
| 🧪 | **HARMONIZER** | You write or hold chords, and the tone tracks you choose take their notes from them while keeping their rhythm. |

A note that is already held moves to its new pitch without a new attack.

### Everyday use

| | Feature | What it does |
|:-:|---|---|
| 🧪 | **SHIFT + 4 encoders** | 16 direct settings per tone track or per pad: ADSR, filter, pitch, effects, etc. |
| ✅ | **Panic** | SHIFT + PROJECT + PLAY cuts all sounds and stops playback. |
| ✅ | **Save on power-off** | Setting the switch to OFF offers to save the project before shutting down. |
| 🧪 | **Choice at power-on** | Pick up the last project or start from an empty one. |
| 🧪 | **NEW during playback** | A question keeps you from stopping the music by mistake. |

The [installation guide](INSTALLATION.md#how-to-use-each-feature) explains how to use each feature.

## Good to know

- You need an MC-101 on 1.82 with MC-107 already installed.
- The original CHORD mode, Chord Designer and arpeggiator are replaced by the ones in these mods.
- MIDI output is not transposed by MASTER or HARMONIZER.
- To remove everything, put your previous `firmware.ini` back on the SD card.

## For developers

| Folder | Contents |
|---|---|
| [`mods/`](mods) | `toneedit` (the base), `chord` and `arp`: C sources and `.PAT` files |
| [`emu/`](emu) | a virtual MC-101, without sound, to try the mods |
| [`docs/`](docs) | [address map](docs/SEQUENCER_MAP.md) of the sequencer and the interface |

Comments in the source code are in French.

This repository contains no Roland firmware, no ROM and no key. The emulator and the tests need
files from your own machine: do not publish them.

## Credits

Built on [MC-107](https://github.com/edco/mc-107) and
[mc-101-boot](https://github.com/edco/mc-101-boot) by edco. Code derived from them keeps its
licence, [MPL-2.0](https://www.mozilla.org/MPL/2.0/).

Personal project, not affiliated with Roland. Use at your own risk.
