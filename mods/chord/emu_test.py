#!/usr/bin/env python3
"""Test bench of CHORD.PAT in Unicorn, with the real Roland code loaded
from the private copy (never in git):

    python3 emu_test.py app1_main.bin CHORD.PAT TONEEDIT.PAT ARP.PAT [mc107-0.pat]

Reuses the ARP.PAT bench (mods/arp/emu_test.py): real bus dispatch
0x0101_2E18 up to the hook of the base (dest 2), real note player of the
track 0x0102_BCEC, real internal clock (site 0x0102_6F60); the sound queue
0x0100_FFE6 is simulated (packets are collected there). Per-track settings
are written to the mirror of the base (0x60FF_0000, te_shared.h).
"""
import sys, os, struct
APP, CH, TE, ARP = sys.argv[1:5]
MC107 = sys.argv[5] if len(sys.argv) > 5 and sys.argv[5] else ''
HERE = os.path.dirname(os.path.abspath(__file__))
sys.argv = ['emu_test.py', APP, ARP, '', MC107, TE, CH]
sys.path.insert(0, os.path.join(HERE, '../arp'))
import emu_test as A

SH = 0x60FF0000
def set_chord(sim, t, on=1, iv=(0, 4, 7, 12), par_note={}):
    """iv for every pitch, except those of par_note {pitch: intervals}"""
    mu = sim.mu
    mu.mem_write(SH, struct.pack('<I', 0x54454431))
    mu.mem_write(SH + 56 + t, struct.pack('<b', on))
    mu.mem_write(SH + 64 + t, struct.pack('<b', len(iv)))
    for pc in range(12):
        v = tuple(par_note.get(pc, iv))
        mu.mem_write(SH + 72 + 48 * t + 4 * pc, struct.pack(f'<{len(v)}b', *v))

def notes(sim, kind, ch=0):
    return [n for T, k, c, n, v in A.ev(sim) if k == kind and c == ch]

def fresh(order):
    mu = A.new_machine(order); sim = A.Sim(mu)
    for t in range(8): A.setup_player(mu, t)
    return sim

def scenarios(label, order):
    print(f'--- {label} ---')
    check = A.check
    # 1. keyboard, CHORD ON, without ARP: the full chord, then its note-offs
    sim = fresh(order); A.set_track(sim, 0, on=0); set_chord(sim, 0)
    A.live(sim, 0, 60, 100, True)
    check(notes(sim, 'on') == [60, 64, 67, 72] and all(v == 100 for T, k, c, n, v in A.ev(sim)),
          'keyboard, CHORD ON: 60 -> 60 64 67 72, same velocity', A.ev(sim))
    A.live(sim, 0, 60, 0, False)
    check(sorted(notes(sim, 'off')) == [60, 64, 67, 72], 'note-off: all 4 notes end', A.ev(sim))
    check([p[0] >> 4 for T, p in sim.out] == [1] * 8, 'original cable kept (1 = live playing)', sim.out)
    # 2. sequencer (cable 8): the note of the step = root
    sim = fresh(order); A.set_track(sim, 0, on=0); set_chord(sim, 0, iv=(0, 3, 7, 10))
    A.run(sim, [(0, 62, 90, 0, 48)], 60)
    check(A.ev(sim) == [(0, 'on', 0, 62, 90), (0, 'on', 0, 65, 90), (0, 'on', 0, 69, 90), (0, 'on', 0, 72, 90),
                        (48, 'off', 0, 62, 0), (48, 'off', 0, 65, 0), (48, 'off', 0, 69, 0), (48, 'off', 0, 72, 0)],
          'sequencer: step note 62 -> chord, ends on the same tick', A.ev(sim))
    # 3. CHORD OFF: the single note
    sim = fresh(order); A.set_track(sim, 0, on=0); set_chord(sim, 0, on=0)
    A.live(sim, 0, 60, 100, True); A.live(sim, 0, 60, 0, False)
    check(notes(sim, 'on') == [60] and notes(sim, 'off') == [60], 'CHORD OFF: single note', A.ev(sim))
    # 4. setting changed during the note: the note-off ends the notes of the note-on
    sim = fresh(order); A.set_track(sim, 0, on=0); set_chord(sim, 0)
    A.live(sim, 0, 60, 100, True)
    set_chord(sim, 0, iv=(0, 3, 7, 10))
    A.live(sim, 0, 60, 0, False)
    check(sorted(notes(sim, 'off')) == [60, 64, 67, 72], 'setting changed: note-off = notes of the note-on', A.ev(sim))
    set_chord(sim, 0, on=0); sim.out.clear()
    A.live(sim, 0, 60, 100, True); A.live(sim, 0, 60, 0, False)
    check(notes(sim, 'on') == [60], 'CHORD turned off afterwards: single note', A.ev(sim))
    # 5. two chords sharing a note
    sim = fresh(order); A.set_track(sim, 0, on=0); set_chord(sim, 0, iv=(0, 4, 7, 7))
    A.live(sim, 0, 60, 100, True); A.live(sim, 0, 64, 100, True)
    check(notes(sim, 'on') == [60, 64, 67, 68, 71], 'chords 60 and 64: 64 is not played again', A.ev(sim))
    A.live(sim, 0, 60, 0, False)
    check(sorted(notes(sim, 'off')) == [60, 67], 'end of 60: 64 stays (held by the chord of 64)', A.ev(sim))
    A.live(sim, 0, 64, 0, False)
    check(sorted(notes(sim, 'off')) == [60, 64, 67, 68, 71], 'end of 64: everything is off', A.ev(sim))
    # 6. drum track: nothing
    sim = fresh(order); set_chord(sim, 5)
    sim.mu.mem_write(0x61991810 + 5 * 256 + 0x204, bytes([2]))
    A.live(sim, 5, 36, 100, True)
    check(notes(sim, 'on', 5) == [36], 'drum track: no chord', A.ev(sim))
    # 7. another track not touched
    sim = fresh(order); A.set_track(sim, 1, on=0); set_chord(sim, 0); set_chord(sim, 1, on=0)
    A.live(sim, 1, 60, 100, True)
    check(notes(sim, 'on', 1) == [60], 'CHORD per track: track 2 not touched', A.ev(sim))
    # 7b. the chord depends on the note played, 3 notes
    sim = fresh(order); A.set_track(sim, 0, on=0); set_chord(sim, 0, iv=(0, 4, 7), par_note={2: (0, 3, 7)})
    A.live(sim, 0, 60, 100, True); A.live(sim, 0, 60, 0, False); A.live(sim, 0, 62, 100, True); A.live(sim, 0, 62, 0, False)
    check(notes(sim, 'on') == [60, 64, 67, 62, 65, 69] and sorted(notes(sim, 'off')) == [60, 62, 64, 65, 67, 69],
          'chord per pitch: 60 -> C major, 62 -> D minor, 3 notes', A.ev(sim))
    if ARP not in order: return
    # 8. CHORD + ARP: the ARP arpeggiates the whole chord (keyboard, sequencer stopped)
    sim = fresh(order); A.set_track(sim, 0); set_chord(sim, 0)
    A.live(sim, 0, 60, 100, True)
    check(sim.out == [], 'CHORD + ARP: nothing direct, everything goes to the arpeggio')
    A.clocks(sim, 120)
    check([n for T, n in A.ons(sim)] == [60, 64, 67, 72, 60], 'CHORD + ARP: UP arpeggio of the chord 60 64 67 72', A.ons(sim))
    A.live(sim, 0, 60, 0, False); A.clocks(sim, 30)
    on = sum(1 for x in A.ev(sim) if x[1] == 'on'); off = sum(1 for x in A.ev(sim) if x[1] == 'off')
    check(on == off, 'CHORD + ARP: released, no stuck note', A.ev(sim)[-4:])
    # 9. CHORD + ARP, sequencer: step 60 is arpeggiated as a chord
    sim = fresh(order); A.set_track(sim, 0, var=3); set_chord(sim, 0, iv=(0, 4, 7, 7))
    A.run(sim, [(0, 60, 90, 0, 96)], 100)
    check([n for T, n in A.ons(sim)] == [60, 64, 67, 60], 'CHORD + ARP, sequencer: 60 64 67 60', A.ons(sim))

def alone(label, order):
    print(f'--- {label} ---')
    sim = fresh(order); A.set_track(sim, 0, on=0); set_chord(sim, 0)
    A.live(sim, 0, 60, 100, True)
    A.check(notes(sim, 'on') == [60], 'CHORD.PAT without the base: single note (no hook)', A.ev(sim))

if __name__ == '__main__':
    sfx = ' (+ mc107-0.pat)' if MC107 else ''
    alone('CHORD.PAT alone' + sfx, [CH])
    for label, order in [('TONEEDIT, CHORD', [TE, CH]), ('CHORD, TONEEDIT', [CH, TE]),
                         ('TONEEDIT, CHORD, ARP', [TE, CH, ARP]), ('ARP, CHORD, TONEEDIT', [ARP, CH, TE])]:
        scenarios(label + sfx, order)
    print('ALL TESTS PASS')
