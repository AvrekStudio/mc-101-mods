# Virtual MC-101

Runs the **real 1.82 firmware** (core 0) with MC-107 and these mods, without the machine: you press
buttons, turn the wheel and the knobs, read the screen, and collect the notes sent to the sound engine.

    export MC101_PRIVE=/private/folder     # never in git
    make test                              # the base only, no Roland file needed
    python3 test_mods.py                   # TONEEDIT/CHORD/ARP together
    python3 test_mods.py trio | singe 40 | len_du_pas

```python
from machine import Machine
m = Machine(['mc107-0.pat', 'TONEEDIT.PAT'], carte='card.img')   # ~20 s
m.appuie('PISTE2'); m.appuie('SHIFT+SOUND'); m.molette(4); m.appuie('ENTER')
m.ecran()                    # ('ARP EDIT: ·T2-01', 'Arp          OFF')
k = m.marque(); m.appuie('PAD2'); m.notes(k)   # [(ms, track, note, velocity)]
m.vm.panel.pot(10, 60)       # 7..10: SOUND FILTER MOD FX (LEN in STEP EDIT)
```

The names in the code are French: `appuie` = press, `molette` = wheel, `ecran` = screen,
`piste` = track, `marque` = mark, `carte` = card, `singe` = random button presses.

Private files: `app1_main.bin` (decrypted application), `RPG69_C0A_up_ORIGINE_1.82.bin` (the original
`RPG69_C0A_up.bin`), `RPG69_C0C_up.bin`, `RPG69_C1A_up.bin`, `RPG69_C1C_up.bin`, `mc107-0.pat`.
Tools: `pip install unicorn`, packages `dosfstools` (blank SD card) and `gcc-arm-none-eabi`.

## The parts

| file | role |
|---|---|
| `mc101vm.py` | Cortex-M4F (Unicorn), interrupts, SysTick, WFI, `.pat` |
| `mc101.py` | the board: puts everything together, T-Kernel task list |
| `panel.py`, `uart.py` | front panel: buttons, wheel, knobs, LEDs |
| `sdhi.py`, `dmac.py`, `flash.py` | SD card, DMA, flash memories |
| `tempo.py` | tempo clock (96 ticks per quarter note) |
| `core1.py`, `dsp.py` | core 1 and DSP, replaced by minimal answers |
| `machine.py`, `test_mods.py` | gestures, scenarios |

## What cannot be checked here

- Sound: core 1 and the DSP are not executed, you only see the notes they receive. A crash on core 1
  would not show.
- Real load: cycles are approximate (one instruction = a fixed number of cycles), so speed is not
  measured.
- USB, MIDI DIN, samples, card formatting (stays at 99%), and the PROJECT > LOAD screen (stays on
  "Processing..."; the current project does reload at power-on).
- A failed export ("Fail Export!") crashes at `0x6007_F366` in the emulator, with or without these
  mods: whether this comes from the firmware or the emulator is not settled.
