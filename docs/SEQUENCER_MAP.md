# MC-101 v1.82 sequencer map (work in progress)

Addresses found in the decrypted `App1_Main` (Roland CRC `513FC2D9`). No Roland bytes here, only
addresses and notes on behaviour. "Verified" = read in the disassembly; "hypothesis" = to be confirmed.

## Memory layout

- Image `0x6000_0000..0x6035_65B0`. The "fast" code is copied to ITCM at startup from a copy table
  (verified, table at `0x602C_9924`):
  - `0x6031_279C` → ITCM `0x0100_0000` (0x400 bytes, vectors);
  - `0x6031_2B9C` → ITCM `0x0100_0400` (0x42CA0 bytes);
  - `0x6035_583C` → `0x0105_0000` (0x800 bytes).

  ITCM address X = image `0x6031_279C + (X - 0x0100_0000)`.
- Many SDRAM functions at `0x6001_9xxx..0x6001_Axxx` are `movw/movt ip ; bx ip` relays to ITCM.

## Internal message bus (verified)

Everything travels as 4-byte USB-MIDI packets: `[cable<<4 | CIN, status, data1, data2]`.

- `0x6001_9FD6` builds a packet, `0x6001_9EFA` frees it.
- `0x6001_9FE0` `post(dest, packet)` → ITCM `0x0101_2E18`, dispatch on `dest` 0..9:

| dest | queue | role (hypothesis unless stated) |
|---|---|---|
| 0 | 2 + 1 + 5 | broadcast |
| 1 | `0x605C_6190` via `0x0101_504C` | MIDI output? |
| 2 | `0x2001_5930` via `0x0100_FFE6` | **sound engine** (verified: pads and sequencer send their notes there) |
| 4 | `0x2001_1B68` via `0x0102_ABE0` | **recorder** (receives notes played live, CIN 8..E) |
| 5 | `0x6053_EA1C` via `0x0102_5E40` | ? |
| 9 | `0x6052_3E3C` via `0x0101_3954` | interface queue |

Cable numbers seen: 1 = live playing (pads), 8 = sequencer (playback).

## Live pads (verified)

- `0x6009_9AF0`: pad pressed. Note from `fw_pad_to_note` (`0x6003_744C`).
  Note-on: packet on cable 1, CIN 9, `0x90|channel` → **dest 2 then dest 4**.
- `0x6009_9870`: matching note-off (CIN 8, `0x80|channel`) → dest 2 then 4.
- "Pads" object: `0x6039_38F0` (`+0x1115` = ARP on, set by `0x6009_9ED8` from the ARP screen
  `0x6003_62E0`; `+0x1116` = notes diverted to the arpeggio).
- If `[pads+0x1116]` is not zero, the pad's note does not go to the bus: it goes to the arpeggiator,
  `0x6009_2F56` (note-on, final jump at `0x6009_9C5A`) / `0x6009_2192` (note-off, final jump at
  `0x6009_9890`).

## Arpeggiator (verified)

- Object `0x60AD_4558`. Its settings come from group 5 parameters `0x334..0x33B` (copied by
  `0x6009_98E0`; `0x335` = HOLD → `+0xA9`).
- **Outputs**: two callbacks set at initialisation (`0x6009_9EB8`), through the literals
  `0x6009_9ECC` → `+0xD0C` = note-on `0x6002_F3E2` and `0x6009_9ED4` → `+0xD10` = note-off
  `0x6002_3B30`. Each sends a cable 1 packet **to dest 2 (sound) AND dest 4 (recorder)**: this is what
  makes the arpeggio destructive.
- ARP ON/OFF screen: `0x6003_62E0` (group 3 parameter, `0xCA`).

## Chords (verified)

- `0x6009_9F04`: chord pads. Reads up to 8 notes (parameters `0x343 + 8×chord + i` through
  `0x6001_9F68`, `0xBD` read first) and sends each one to dest 2 and dest 4: destructive for the same
  reason as the arpeggio. Also stores the notes played at `obj + 9×pad + 0x80` (`0x6009_9F7C..9F80`).
- `0x6009_9E34(obj, pad, buf)`: returns the notes played by the pad (screen mode param 55 = 4, CHORD),
  skipping slots > 127; mode 3: one note of the scale.

## Step input from the screen (verified)

The screen **does not use the recorder** for step input:

- `0x6003_4EA8(obj 0x602F_22EC, pad, vel)`: pad pressed/released during step input (called at
  `0x6003_7C80` and `0x6003_7FF0`). Calls `0x6009_9E34` (at `0x6003_4F42`) then, for each note
  returned, `0x6003_4AB0(obj, note, vel)` (at `0x6003_4F7E`).
- `0x6003_4AB0`: step = screen state 52 (`0x6009_BFCC`), track = param (3, 0), clip = `0x6005_51B4()`.
  If the note already exists (`0x6003_0DAC` → `0x0102_C9D0`), it is deleted (`0x6003_0CA8`);
  otherwise it is written by `0x6003_1EF4(obj, track, clip, step, [sp] note, vel, 80, 0, 0)`.
- `0x6003_1EF4` inserts through the relay `0x6001_A31E` → `0x0102_C4FC` at `0x6003_1F28`
  (length ≤ 100) or `0x6003_2084` / `0x6003_20B2` (long note).
- Step parameter engine: `0x6009_CB2C(0xA1+track, id, step, clip)`,
  `0x6009_CB9C(0xA1+track, id, value, step, [sp] clip)`, ids `0x64A + 16×field + slot`
  (MUTE, note, vel, START, length, SUB).
- Only place where the screen reads SUB: `0x6003_14DA(obj, track, clip, step, [sp] slot)`
  (bl `0x6009_CB2C` at `0x6003_14EE`); write: `0x6003_153C`. Length:
  `0x6003_0C3A(obj, track, clip, step, [sp] slot, [sp+4] value)`.
- Address of a step (computed by `0x0102_C4FC`): `[0x2000_0318 + 4×track] + clip × 0x5C40 + 0x3C0 +
  step × 0x60`; clip < 0 → current clip `0x6180_0200 + track + 12`.

## Recorder (dest 4, verified)

- Queue `0x2001_1B68` created by `0x0102_7624`; processing `0x0102_80C0` → `0x0102_7144` (cables 1, 4,
  5; channels 0..7 = tracks).
- Held notes: table pointed to by `0x0102_7328`, 256 bytes per track (note, velocity).
- `0x0102_EC5C(obj, track, note, vel, flag)`: note-on to the recorder; `0x0102_EE04`: note-off.
- `0x0102_EED8`: writes the pending notes to the step through the insertion function
  `0x0102_C4FC(track, clip, step, note, vel, START, length, SUB, MUTE)` (SDRAM relay `0x6001_A31E`,
  also used by the interface `0x6003_1EF4`).

## Clip format (verified)

- Pointers per track: table `0x2000_0318[track]`; clip = `0x5C40` bytes (`369 × 64`), index of the
  current clip at `0x6180_0200 + track + 12`.
- Steps: 128 per clip, `0x60` bytes each, at `clip + 0x3C0 + step × 0x60`. 16 note slots in 6 arrays of
  16 bytes: `+0x00` MUTE (0..100), `+0x10` note (-1 empty), `+0x20` velocity, `+0x30` START,
  `+0x40` length (100 = full step), `+0x50` SUB (0..4; + 5 × pitch with TONEEDIT).
- `clip + 0x390 + step`: one byte per step (to be identified).
- Reading a note: `0x0102_D188(track, step, slot, output)`; probability: `0x0102_D728`.

## Sequencer playback (verified for output)

- Filled from the step: `0x0102_B8F4..0x0102_BB8E` (two calls to `0x0102_D188`, at `0x0102_B932` and
  `0x0102_BAFE`). Player table indexed by note number (128 × 12 bytes).
- ITCM `0x0102_BCEC`: for the current tick, sends note-off then note-on (cable 8) to dest 2. 12-byte
  slots per note (`+6` active, `+7` note, `+8` velocity, `+10` tick on, `+12` tick off).
- Call chain: `0x0102_B21C` ← `0x0102_AE78` ← `0x0102_F374` ← `0x0102_F950` ← `0x0102_6D84` ←
  `0x0102_FDC0` (to be followed up to the clock).
- Motion playback (CC, cable 8): ITCM around `0x0102_AC58`.

## Track clock (verified)

- 96 ticks per quarter note. Ticks per step = `b × 96 / a` with the scale table (DTCM `0x2000_0006`,
  image `0x6035_5842`): 48, 24, 12, 64, 32, 16 (1/8, 1/16, 1/32, 1/4T, 1/8T, 1/16T), computed at
  `0x0102_D9EE..DA02`.
- Track objects: `sequencer + 0x1C + 0x730 × track`; tone tracks → `0x0102_AE78` (call `0x0102_F3DA`),
  drum → `0x0102_E3E6` (type from `0x0102_CAFC`, 2 = drum).
- `0x0102_B21C(P)`: tick loop (catch-up + swing `P+0x40/0x42`); `P+0x34` = tick counter (−1 at start),
  `P+6` = ticks per step, `P+0x38` = current step. Per tick: `bl 0x0102_BCEC(P+0x6C, tick % P+6)` at
  `0x0102_B2F0`.
- Player `P+0x6C`: `+0` channel, `+2` transposition, then 128 × 12 bytes indexed by note (`+6` active,
  `+7` note, `+8` vel, `+10` tick on, `+12` tick off, `+14` 2nd hit, `+16`/`+17` vel). At tick 0, an
  active note whose tick off is < 0 is cut.

## Bus dispatch (verified)

- `0x0101_2E18`: `tbb` on dest; dest 2 = `b.w 0x0100_FFE6(queue, msg)` at `0x0101_2E5C`, queue =
  literal `0x0101_2F40`; dest 0 also calls it at `0x0101_2E38`.
- Message: 8 bytes, `msg[7] >> 1` = type (3 = 4-byte USB-MIDI packet in `msg[0..3]`), bit 0 =
  allocated; `0x0101_26BC` builds, `0x0101_26D4` reads back, `0x0101_297A` frees.

## Arpeggio: parameters and interface (verified)

- Parameter name table: `0x601E_5FE0 + 4 × id`. ARP group `0x334..0x33C`: Style, Hold, Variation, Motif,
  Kb Velo, Oct Range, Acc Rate, Shfl Rate, Shfl Reso (read as group 5 by `0x6009_98E0`). ON/OFF = param
  3/`0xCA`. A single set for the whole project.
- Motif: 10 values (`0x6009_5F22`). Variation = entry of the style (`0x6022_7ED0`, style 0 = 12
  entries: steps of 480, 240, 160, 120, 80, 60 in 480ths of a quarter note, then the same "x2", two
  notes at once; duration = half the step). Oct Range is signed.
- Writing a parameter: `0x6009_CB9C(group, id, value, -1, [sp] 0)`.
- `0x6009_7A88`: pad colours, reads the track (param 3/0) at `0x6009_7A9A`; triggered again by bit
  `0x40` of `0x605C_4E10`.
- `0x6004_E7C0`: change of an ARP setting → `0x6009_98E0` at `0x6004_E7EE`.

## Interface: screens, TONE EDIT, NOTE SETTING, Chord Designer (verified)

- Screen request: `0x6001_D7F8(id)` writes the id to `0x602C_AD64` (halfword). Screen table:
  `0x601D_06D4 + 16 × id`, 104 screens (0..103); word 0 = pointer to the screen's procedure (msg 1 =
  object creation, vtable).
- **TONE EDIT MENU = screen 47** (procedure `0x6002_D59C`, vtable `0x6029_D340`). Drawing `0x6006_BF8C`
  (title `0x602A_769A`), keys `0x6006_C038`, wheel `0x6006_BFF8`. Current index: `0x602D_15AC`.
  Entries: table `0x6021_E344`, 8 bytes per entry {name, screen id}: SETTING → 0x32, PARTIAL → 0x62,
  MULTI FX → 0x3B, SAMPLE EDIT → 0x5D. Table pointer read at `0x6006_BFE8` (drawing) and `0x6006_C108`
  (ENTER). The number of entries is hard-coded: `cmp r0,#4 ; movge r0,#3` at `0x6006_C01A`,
  `0x6006_C07E`, `0x6006_C0A6`. ENTER (key 17): `0x6001_D7F8(id)`, special case if id = 0x3B (MULTI FX).
- **NOTE SETTING = screen 40** (vtable `0x6029_6444`, creation `0x6004_E668`). Generic parameter list
  with tabs: `0x6006_DB94(widget, pages, n)` called at `0x6004_E706` with `pages = 0x6021_BDE8` (literal
  `0x6004_E7AC`) and `n = 2` (`movs r2,#2` at `0x6004_E6FE`). Page = {items, count, title}; item = 7
  words {group, id, 0…}. PAD EDIT: 4 items `0x6021_BD04`; **ARP EDIT**: 4 items `0x6021_BD74` (group 5,
  ids 0x121, 0x120, 0x123, 0x11F).
- **Chord Designer = screen 94** (vtable `0x6029_B818`, drawing `0x6007_0BFC`, title `0x602A_76FE`).
  Lines KEY, SCALE, ROOT, SPREAD, >WRITE, >WRITE ALL TYP1/2, coded in the screen (not the generic list).
  Opened by SHIFT+FILTER at `0x6009_E9C8` only if screen state 55 = 4 (CHORD keyboard) and SHIFT is held
  (`0x6001_CBD8(0)`).
- **Pad mode**: `0x6003_5364(obj, mode)` writes screen state 55 (3 = NOTE, 4 = CHORD). NOTE ↔ CHORD
  toggle of the NOTE button: `0x6003_4A18` (`mov.w r1,#4`) / `0x6003_4A34` (`#3`). Saved mode restored
  at: `0x6003_8F22` (`[obj+0xA20]`), `0x6006_95D4` (`[obj+0x9F8]`).
- Holding NOTE → ARP ON/OFF: `0x6003_62E0` (param 3/0xCA).

### Pad chord parameters

- Group **6** (not 3): object `0x60A8_FA04` (= `0x602C_ADC8[6]`), vtable `0x6029_C564`; public ids
  0x343..0x3C5 (engine), internal = public − 0x343 (vtable +0xA8 = `0x6007_6F9C`), count 0x83 (+0x6C);
  storage in block 4, slot 0x343 + internal (read `0x6007_6FA4`, write `0x6007_7034`).
- Group 3: ids 0..0xCF only (+0x88 = 0, +0x6C = 208), block 2.
- Screen lists and the manager `0x602C_ADC4` use the internal id.
