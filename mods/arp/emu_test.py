#!/usr/bin/env python3
"""Test bench of the arpeggio mod in Unicorn, with the real Roland code loaded
from the private copy (never in git):

    python3 emu_test.py app1_main.bin ARP.PAT [ACCORD.PAT [mc107-0.pat [TONEEDIT.PAT]]]

What runs as real official code:
  - the track's note player 0x0102_BCEC (called by our relay from
    site 0x0102_B2F0, as in the tick loop 0x0102_B21C);
  - message building / freeing, the bus dispatch
    0x0101_2E18 up to our dest 2 hook (0x0101_2E5C);
  - with ACCORD.PAT (an earlier chord mod, not in this repository): its
    output relays (chord expansion) between the player and the bus.
Simulated: the sound engine queue 0x0100_FFE6 (packets are collected there),
the player's note table (filled as 0x0102_B8F4 would), and the
per-track settings: written directly to the mirror of the base
(0x60FF_0000, te_shared.h). The base itself is tested in
mods/toneedit/emu_test.py; here we check that it applies along with ARP.PAT.

Patches are applied like mc-101-boot (CRCs checked): mc107-0.pat
first if given, then ACCORD.PAT and ARP.PAT in both orders.
"""
import struct, sys, zlib, subprocess, os
from unicorn import *
from unicorn.arm_const import *

APP, ARP = sys.argv[1], sys.argv[2]
ACC = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] else None
MC107 = sys.argv[4] if len(sys.argv) > 4 and sys.argv[4] else None
TE = sys.argv[5] if len(sys.argv) > 5 and sys.argv[5] else None
CH = sys.argv[6] if len(sys.argv) > 6 and sys.argv[6] else None
HERE = os.path.dirname(os.path.abspath(__file__))

def syms(elf):
    out = {}
    for l in subprocess.run(['arm-none-eabi-nm', elf], capture_output=True, text=True, check=True).stdout.splitlines():
        p = l.split()
        if len(p) == 3: out[p[2]] = int(p[0], 16)
    return out
S = syms(os.path.join(HERE, 'arp.elf'))
SA = syms(os.path.join(HERE, '../accord/accord.elf')) if ACC else {}

def apply_pat(mu, path):
    pat = open(path, 'rb').read()
    assert pat[:4] == b'MC1P'
    n, = struct.unpack_from('<H', pat, 6); body = pat[16:]
    assert zlib.crc32(body) & 0xFFFFFFFF == struct.unpack_from('<I', pat, 12)[0]
    o = 0; ops = []
    for _ in range(n):
        a, l, k = struct.unpack_from('<IHH', body, o); o += 8
        if k == 0:
            crc, = struct.unpack_from('<I', body, o); o += 4
            cur = bytes(mu.mem_read(a, l))
            assert zlib.crc32(cur) & 0xFFFFFFFF == crc, f'{os.path.basename(path)} : wrong CRC at {a:#x}'
            ops.append((a, body[o:o + l])); o += l
        elif k == 2:
            ops.append((a, bytes([body[o]]) * l)); o += 4
        elif k == 3:
            ops.append((a, body[o:o + l])); o += l
        else:
            raise SystemExit(f'type {k} unexpected')
    for a, d in ops: mu.mem_write(a, d)
    return n

def new_machine(order):
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    mu.mem_map(0x01000000, 0x60000)
    mu.mem_map(0x20000000, 0x80000)
    mu.mem_map(0x60000000, 0x01000000)
    mu.mem_map(0x61800000, 0x10000)
    mu.mem_map(0x61990000, 0x10000)
    mu.mem_write(0x60000000, open(APP, 'rb').read())
    if MC107: apply_pat(mu, MC107)
    for p in order: apply_pat(mu, p)
    # ITCM copy (table 0x602C_9924), code area only, without 0x0104_3100+
    img = bytes(mu.mem_read(0x60312B9C, 0x42CA0)); mu.mem_write(0x01000400, img)
    return mu

# --- simulations ----------------------------------------------------------------
class Sim:
    def __init__(s, mu):
        s.mu = mu; s.out = []; s.tick = 0
        s.params = {(3, 0): 0, (3, 0xCA): 0, (5, 0x335): 0, (5, 0x336): 3,
                    (5, 0x337): 0, (5, 0x339): 0}
        s.sets = []; s.calls = []
        s.chords = {3: [60, 64, 67, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF]}
        for a in (0x0100FFE6, 0x6009CB2C, 0x6009CB9C, 0x60099ED8, 0x600998E0,
                  0x01018A28, 0x01018A40, 0x01018A4E):
            mu.hook_add(UC_HOOK_CODE, s.hook, begin=a, end=a)
    def ret(s, uc, val=None):
        if val is not None: uc.reg_write(UC_ARM_REG_R0, val & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
    def hook(s, uc, addr, size, _):
        r = lambda x: uc.reg_read(x)
        sg = lambda v: v - (1 << 32) if v & 0x80000000 else v
        if addr == 0x0100FFE6:                       # sound engine queue
            pkt = bytes(uc.mem_read(r(UC_ARM_REG_R1), 4))
            s.out.append((s.tick, pkt)); s.ret(uc, 1)
        elif addr == 0x6009CB2C:
            s.ret(uc, s.params.get((r(UC_ARM_REG_R0), r(UC_ARM_REG_R1)), 0))
        elif addr == 0x6009CB9C:
            k = (r(UC_ARM_REG_R0), r(UC_ARM_REG_R1)); v = sg(r(UC_ARM_REG_R2))
            s.params[k] = v; s.sets.append((k, v)); s.ret(uc)
        elif addr == 0x60099ED8:
            s.calls.append(('arp_sw', r(UC_ARM_REG_R1))); s.ret(uc)
        elif addr == 0x600998E0:
            s.calls.append(('arp_apply',)); s.ret(uc)
        elif addr in (0x01018A28, 0x01018A40): s.ret(uc)        # chord parameter access
        elif addr == 0x01018A4E:
            pid = r(UC_ARM_REG_R1) - 0x343
            s.ret(uc, s.chords.get(pid // 8, [0xFF] * 8)[pid % 8])

STOP = 0x60FF8000
SP0 = 0x2007F000
def bl_target(mu, site):
    hw1, hw2 = struct.unpack('<HH', bytes(mu.mem_read(site, 4)))
    s = (hw1 >> 10) & 1; j1 = (hw2 >> 13) & 1; j2 = (hw2 >> 11) & 1
    i1 = ~(j1 ^ s) & 1; i2 = ~(j2 ^ s) & 1
    off = (s << 24) | (i1 << 23) | (i2 << 22) | ((hw1 & 0x3FF) << 12) | ((hw2 & 0x7FF) << 1)
    if s: off -= 1 << 25
    return site + 4 + off

def call_site(mu, site, regs, stack=b''):
    """Runs the target of the (patched) bl at the site, stops on return."""
    mu.mem_write(STOP, b'\xfe\xe7')
    sp = SP0 - len(stack) - 64; mu.mem_write(sp, stack + b'\0' * 64)
    for k, v in regs.items(): mu.reg_write(k, v & 0xFFFFFFFF)
    mu.reg_write(UC_ARM_REG_SP, sp)
    mu.reg_write(UC_ARM_REG_LR, STOP | 1)
    mu.emu_start(bl_target(mu, site) | 1, STOP, count=2_000_000)
    return mu.reg_read(UC_ARM_REG_R0)

# --- simulated note player (128 × 12-byte table, fields seen in 0x0102_BCEC) ---
P_BASE = 0x60900000                      # track object P; player = P + 0x6C
def ply(t): return P_BASE + t * 0x1000 + 0x6C
def trk(t): return P_BASE + t * 0x1000
TPS = 24                                 # 1/16: 24 ticks per step (96 per quarter note)
NOFF = 0x7FFF                            # end outside this step

def setup_player(mu, t):
    mu.mem_write(trk(t), b'\0' * 0x6C)
    e = bytearray(128 * 12 + 8)
    for i in range(128):
        o = i * 12
        e[o + 6] = 0
        struct.pack_into('<hhh', e, o + 10, -1, -1, -1)
    e[0] = t                              # +0 channel (= track)
    struct.pack_into('<h', e, 2, 0)       # +2 transposition
    mu.mem_write(ply(t), bytes(e))

def run(sim, notes, ticks, tracks=(0,), on_tick=None):
    """notes = [(track, note, vel, start, end)] in absolute ticks. Before each
    tick, the table is filled as the step filling would do, then the
    patched site 0x0102_B2F0 is called for each track."""
    mu = sim.mu
    for T in range(ticks):
        sim.tick = T
        if on_tick: on_tick(T)
        loc = T % TPS
        for t in tracks:
            mu.mem_write(trk(t) + 0x34, struct.pack('<i', T))
            if loc == 0:
                for (tt, n, v, a, b) in notes:
                    if tt != t: continue
                    o = ply(t) + n * 12
                    if a // TPS == T // TPS:
                        mu.mem_write(o + 10, struct.pack('<h', a % TPS))
                        mu.mem_write(o + 16, bytes([v]))
                    if a // TPS <= T // TPS <= b // TPS and b > a:
                        mu.mem_write(o + 12, struct.pack('<h', b % TPS if b // TPS == T // TPS else NOFF))
            call_site(mu, 0x0102B2F0, {UC_ARM_REG_R0: ply(t), UC_ARM_REG_R1: loc,
                                        UC_ARM_REG_R4: trk(t)})

TE_SH = 0x60FF0000                       # mirror of the base (te_shared.h)
def set_track(sim, t, on=1, motif=0, var=3, oct=0, hold=0, gate=50):
    mu = sim.mu
    mu.mem_write(TE_SH, struct.pack('<I', 0x54454431))
    for i, v in enumerate((on, motif, var, oct, hold, gate)):
        mu.mem_write(TE_SH + 8 + 8 * i + t, struct.pack('<b', v))

def ev(sim):
    """[(tick, 'on'/'off', channel, note, vel)]"""
    r = []
    for T, p in sim.out:
        kind = 'on' if (p[1] & 0xF0) == 0x90 and p[3] else 'off'
        r.append((T, kind, p[1] & 0x0F, p[2], p[3] if kind == 'on' else 0))
    return r

def ons(sim, ch=0):
    return [(T, n) for T, k, c, n, v in ev(sim) if k == 'on' and c == ch]

def live(sim, t, note, vel, on):
    """Note played live (cable 1) posted on the bus to dest 2 (real
    dispatch 0x0101_2E18 up to our hook)."""
    mu = sim.mu; msg = 0x2007E000
    pk = bytes([0x19, 0x90 | t, note, vel]) if on else bytes([0x18, 0x80 | t, note, 0])
    mu.mem_write(msg, pk + bytes([0, 0, 0, 3 << 1]))
    mu.mem_write(STOP, b'\xfe\xe7')
    mu.reg_write(UC_ARM_REG_R0, 2); mu.reg_write(UC_ARM_REG_R1, msg)
    mu.reg_write(UC_ARM_REG_SP, SP0); mu.reg_write(UC_ARM_REG_LR, STOP | 1)
    mu.emu_start(0x01012E18 | 1, STOP, count=100000)

def clocks(sim, n, keep=False):
    """n passes of the internal clock: patched site 0x0102_6F60 (r0 = 5),
    real advance of the scheduler 0x6001_AA5C then our clock."""
    for _ in range(n):
        if not keep: sim.tick += 1
        call_site(sim.mu, 0x01026F60, {UC_ARM_REG_R0: 5})

def check(cond, msg, detail=None):
    if not cond:
        print('FAILURE:', msg)
        if detail is not None: print('   ', detail)
        sys.exit(1)
    print('OK', msg)

# =============================================================================
def scenarios(label, order):
    print(f'--- {label} ---')
    def fresh():
        mu = new_machine(order); sim = Sim(mu)
        for t in range(8): setup_player(mu, t)
        return sim
    with_acc = ACC in order

    # 1. single note, 1/16, gate 50 %, 4 steps
    sim = fresh(); set_track(sim, 0)
    run(sim, [(0, 60, 100, 0, 96)], 110)
    e = ev(sim)
    exp = []
    for k in range(4): exp += [(24 * k, 'on', 0, 60, 100), (24 * k + 12, 'off', 0, 60, 0)]
    check(e == exp, 'single note: repeated every 1/16, gate 50 %, nothing after the end', e)

    # 2. three notes in the step, UP / DOWN / UP&DOWN
    for motif, name, seq in ((0, 'UP', [60, 64, 67, 60, 64, 67, 60, 64]),
                             (1, 'DOWN', [67, 64, 60, 67, 64, 60, 67, 64]),
                             (2, 'UP&DOWN', [60, 64, 67, 64, 60, 64, 67, 64])):
        sim = fresh(); set_track(sim, 0, motif=motif)
        run(sim, [(0, n, 90, 0, 192) for n in (67, 60, 64)], 200)
        check([n for T, n in ons(sim)] == seq and [T for T, n in ons(sim)] == list(range(0, 192, 24)),
              f'3 notes of the step in {name}', ons(sim))
    # NOTE ORDER: order of arrival in the step (order of the player slots)
    sim = fresh(); set_track(sim, 0, motif=4)
    run(sim, [(0, 64, 90, 0, 48), (0, 60, 90, 48, 96)], 100)
    check([n for T, n in ons(sim)] == [64, 64, 60, 60], 'NOTE ORDER follows the held notes', ons(sim))

    # 3. octave +1 and -1
    sim = fresh(); set_track(sim, 0, oct=1)
    run(sim, [(0, 60, 90, 0, 96), (0, 64, 90, 0, 96)], 100)
    check([n for T, n in ons(sim)] == [60, 64, 72, 76], 'OCTAVE +1', ons(sim))
    sim = fresh(); set_track(sim, 0, oct=-1)
    run(sim, [(0, 60, 90, 0, 96), (0, 64, 90, 0, 96)], 100)
    check([n for T, n in ons(sim)] == [48, 52, 60, 64], 'OCTAVE -1', ons(sim))

    # 4. speeds: 1/8 (var 1), 1/4T (var 2), 1/32 (var 5)
    for var, r in ((1, 48), (2, 64), (5, 12), (0, 96)):
        sim = fresh(); set_track(sim, 0, var=var)
        run(sim, [(0, 60, 90, 0, 192)], 200)
        check([T for T, n in ons(sim)] == list(range(0, 192, r)), f'VARIATION {var} : one step every {r} ticks', ons(sim))

    # 5. x2 (1/16x2 = var 9): two notes at once
    sim = fresh(); set_track(sim, 0, var=9)
    run(sim, [(0, n, 90, 0, 48) for n in (60, 64, 67)], 50)
    check(ons(sim) == [(0, 60), (0, 64), (24, 67), (24, 60)], '1/16x2: two notes per step', ons(sim))

    # 6. CHORD: all notes together on each step; GLISSANDO
    sim = fresh(); set_track(sim, 0, motif=6)
    run(sim, [(0, n, 90, 0, 48) for n in (60, 64, 67)], 50)
    check(ons(sim) == [(0, 60), (0, 64), (0, 67), (24, 60), (24, 64), (24, 67)], 'CHORD', ons(sim))
    sim = fresh(); set_track(sim, 0, motif=5, var=5)
    run(sim, [(0, 60, 90, 0, 96), (0, 63, 90, 0, 96)], 96)
    check([n for T, n in ons(sim)] == [60, 61, 62, 63, 62, 61, 60, 61], 'GLISSANDO back and forth', ons(sim))

    # 7. gate 100 %: note-off and note-on on the same tick, off first
    sim = fresh(); set_track(sim, 0, gate=100)
    run(sim, [(0, 60, 90, 0, 48), (0, 64, 90, 0, 48)], 60)
    e = ev(sim)
    check(e[:4] == [(0, 'on', 0, 60, 90), (24, 'off', 0, 60, 0), (24, 'on', 0, 64, 90), (48, 'off', 0, 64, 0)],
          'GATE 100 %: tied notes, note-off before the note-on', e)

    # 8. notes overlapping from one step to the next
    sim = fresh(); set_track(sim, 0)
    run(sim, [(0, 60, 90, 0, 48), (0, 67, 90, 24, 96)], 100)
    check([n for T, n in ons(sim)] == [60, 67, 67, 67], 'overlapping notes: 67 joins the arpeggio, 60 leaves it when it ends', ons(sim))

    # 9. ARP OFF track unchanged (track 1), two independent ON tracks
    sim = fresh(); set_track(sim, 0); set_track(sim, 2, motif=1, var=1)
    run(sim, [(0, 60, 90, 0, 48), (1, 50, 70, 0, 30), (2, 40, 80, 0, 96), (2, 43, 80, 0, 96)], 100, tracks=(0, 1, 2))
    e1 = [x for x in ev(sim) if x[2] == 1]
    check(e1 == [(0, 'on', 1, 50, 70), (30, 'off', 1, 50, 0)], 'ARP OFF track: sequencer notes unchanged', e1)
    check(ons(sim, 2) == [(0, 43), (48, 40)] and ons(sim, 0) == [(0, 60), (24, 60)],
          'two ARP ON tracks, each with its settings', (ons(sim, 0), ons(sim, 2)))

    # 10. ARP turned on during a note: its note-off goes through (no stuck note)
    sim = fresh()
    run(sim, [(0, 60, 90, 0, 40)], 50, on_tick=lambda T: set_track(sim, 0) if T == 10 else None)
    e = ev(sim)
    check(e == [(0, 'on', 0, 60, 90), (40, 'off', 0, 60, 0)], 'ARP ON during a note: the normal note ends', e)
    # ARP turned off during the arpeggio: arpeggio note cut, the rest plays normally
    sim = fresh(); set_track(sim, 0, gate=100)
    run(sim, [(0, 60, 90, 0, 40), (0, 62, 90, 48, 60)], 70,
        on_tick=lambda T: set_track(sim, 0, on=0) if T == 30 else None)
    e = ev(sim)
    check(e == [(0, 'on', 0, 60, 90), (24, 'off', 0, 60, 0), (24, 'on', 0, 60, 90), (30, 'off', 0, 60, 0),
                (48, 'on', 0, 62, 90), (60, 'off', 0, 62, 0)], 'ARP OFF while running: arpeggio cut, normal notes afterwards', e)

    # 11. stop (end forced at tick 0: note-off of all notes, 0x0102_BD7E)
    sim = fresh(); set_track(sim, 0, gate=100)
    run(sim, [(0, 60, 90, 0, 0x7FFF)], 24 + 30)   # end never reached -> NOFF
    # simulated stop: the player sends the note-off of the held note
    mu = sim.mu
    mu.mem_write(ply(0) + 60 * 12 + 12, struct.pack('<h', -1))
    sim.tick = 999
    call_site(mu, 0x0102B2F0, {UC_ARM_REG_R0: ply(0), UC_ARM_REG_R1: 0, UC_ARM_REG_R4: trk(0)})
    e = ev(sim)
    check(e[-1] == (999, 'off', 0, 60, 0) and sum(1 for x in e if x[1] == 'on') == sum(1 for x in e if x[1] == 'off'),
          'stop: the arpeggio note ends right away, no stuck note', e[-3:])

    # 11b. tick counter reset (restart): the arpeggio starts again right away
    sim = fresh(); set_track(sim, 0)
    run(sim, [(0, 60, 90, 0, 0x7FFF)], 60)
    n0 = len(ons(sim)); sim.out.clear()
    run(sim, [], 30)                      # the tick starts again from 0, note still held
    check([T for T, n in ons(sim)] == [0, 24], 'restart (tick reset to 0): the arpeggio starts again on the grid', ons(sim))

    # 11c. drum track (type 2, 0x0102_CAFC): nothing is diverted
    sim = fresh(); set_track(sim, 5)
    mu = sim.mu
    mu.mem_write(0x61991810 + 5 * 256 + 0x204, bytes([2]))
    msg = 0x2007E000
    mu.mem_write(msg, bytes([0x89, 0x95, 36, 100, 0, 0, 0, 3 << 1]))
    mu.mem_write(STOP, b'\xfe\xe7')
    mu.reg_write(UC_ARM_REG_R0, 2); mu.reg_write(UC_ARM_REG_R1, msg)
    mu.reg_write(UC_ARM_REG_SP, SP0); mu.reg_write(UC_ARM_REG_LR, STOP | 1)
    mu.emu_start(0x01012E18 | 1, STOP, count=100000)
    check(sim.out == [(0, bytes([0x89, 0x95, 36, 100]))], 'drum track with ARP ON: notes intact', sim.out)

    # 12. chord note of the earlier ACCORD mod
    sim = fresh(); set_track(sim, 0)
    if with_acc:
        sim.mu.mem_write(SA['play_mark'] + 0 * 128 + 62, bytes([4]))      # note 62 = chord of pad 3
    run(sim, [(0, 62, 100, 0, 96)], 100)
    seq = [n for T, n in ons(sim)]
    if with_acc:
        check(seq == [62, 66, 69, 62], 'chord note (ACCORD.PAT): the whole chord is arpeggiated (D major)', ons(sim))
    else:
        check(seq == [62, 62, 62, 62], 'without ACCORD.PAT: only the root is arpeggiated', ons(sim))
    check(sum(1 for x in ev(sim) if x[1] == 'on') == sum(1 for x in ev(sim) if x[1] == 'off'), 'chord note: as many note-offs as note-ons')

    # 13. live playing (pads, keyboard: cable 1), sequencer STOPPED:
    # the internal clock (site 0x0102_6F60, 1 call per 96th of a quarter note) drives
    sim = fresh(); set_track(sim, 0)
    live(sim, 0, 60, 100, True); live(sim, 0, 64, 100, True)
    check(sim.out == [], 'keyboard, ARP ON: notes absorbed (no direct sound)', sim.out)
    clocks(sim, 96)
    check(ons(sim) == [(1, 60), (25, 64), (49, 60), (73, 64)], 'keyboard, sequencer stopped: UP arpeggio at 1/16', ons(sim))
    check(all(T - a == 12 for (a, n), (T, k, c, m, v) in zip(ons(sim), [x for x in ev(sim) if x[1] == 'off'])),
          'keyboard: GATE 50 % (12 ticks)', ev(sim))
    live(sim, 0, 60, 0, False); live(sim, 0, 64, 0, False)
    n0 = len(sim.out); clocks(sim, 48)
    check(len(sim.out) - n0 <= 1 and sum(1 for x in ev(sim) if x[1] == 'on') == sum(1 for x in ev(sim) if x[1] == 'off'),
          'keyboard released: the arpeggio stops, all notes off', ev(sim)[-3:])
    # HOLD: released, the arpeggio goes on; the next note replaces the set
    sim = fresh(); set_track(sim, 0, hold=1)
    live(sim, 0, 60, 100, True); live(sim, 0, 67, 100, True)
    live(sim, 0, 60, 0, False); live(sim, 0, 67, 0, False)
    clocks(sim, 48)
    check([n for T, n in ons(sim)] == [60, 67], 'HOLD: the arpeggio goes on after release', ons(sim))
    live(sim, 0, 62, 100, True); live(sim, 0, 62, 0, False); sim.out.clear()
    clocks(sim, 48)
    check([n for T, n in ons(sim)] == [62, 62], 'HOLD: new note = new set', ons(sim))
    set_track(sim, 0, hold=0); clocks(sim, 30)
    check(sum(1 for x in ev(sim) if x[1] == 'on') == sum(1 for x in ev(sim) if x[1] == 'off') and
          ons(sim)[-1][0] < sim.tick - 20, 'HOLD turned off: the arpeggio stops', ev(sim)[-3:])
    # ARP OFF: the keyboard passes unchanged
    sim = fresh(); set_track(sim, 0, on=0)
    live(sim, 0, 60, 100, True); clocks(sim, 30); live(sim, 0, 60, 0, False)
    check([p for T, p in sim.out] == [bytes([0x19, 0x90, 60, 100]), bytes([0x18, 0x80, 60, 0])],
          'keyboard, ARP OFF: notes unchanged', sim.out)
    # drum track: the keyboard passes unchanged
    sim = fresh(); set_track(sim, 5)
    sim.mu.mem_write(0x61991810 + 5 * 256 + 0x204, bytes([2]))
    live(sim, 5, 36, 100, True); clocks(sim, 30)
    check([p for T, p in sim.out] == [bytes([0x19, 0x95, 36, 100])], 'keyboard, drum track: note unchanged', sim.out)
    # playback running: the player drives, the internal clock does not double it
    sim = fresh(); set_track(sim, 0)
    run(sim, [(0, 60, 90, 0, 96)], 100, on_tick=lambda T: clocks(sim, 1, keep=True))
    check([T for T, n in ons(sim)] == [0, 24, 48, 72], 'playback + internal clock: a single arpeggio, locked to the player', ons(sim))

    # 14. without the base (invalid mirror): no track arpeggiates
    sim = fresh(); set_track(sim, 0)
    sim.mu.mem_write(TE_SH, struct.pack('<I', 0))
    run(sim, [(0, 60, 90, 0, 48)], 60)
    check(ev(sim) == [(0, 'on', 0, 60, 90), (48, 'off', 0, 60, 0)], 'without TONEEDIT.PAT: ARP OFF everywhere', ev(sim))

    # 15. setting changed in the mirror during playback: followed right away
    sim = fresh(); set_track(sim, 1, var=3)
    run(sim, [(1, n, 90, 0, 96) for n in (60, 64)], 100, tracks=(1,),
        on_tick=lambda T: set_track(sim, 1, motif=1, var=1) if T == 1 else None)
    check(ons(sim, 1) == [(0, 60), (48, 60)], 'mirror settings followed live (DOWN 1/8)', ons(sim, 1))

def alone(label, order):
    # without the base, notes no longer go through ARP.PAT (the dest 2 hook
    # belongs to the base): they go to the sound unchanged
    print(f'--- {label} ---')
    mu = new_machine(order); sim = Sim(mu)
    for t in range(8): setup_player(mu, t)
    set_track(sim, 0)
    run(sim, [(0, 60, 90, 0, 48)], 60)
    check(ev(sim) == [(0, 'on', 0, 60, 90), (48, 'off', 0, 60, 0)], 'ARP.PAT without the base: notes intact', ev(sim))

if __name__ == '__main__':
    alone('ARP.PAT alone' + (' (+ mc107-0.pat)' if MC107 else ''), [ARP])
    assert TE, 'TONEEDIT.PAT required (the base owns the note entry)'
    orders = [('TONEEDIT then ARP', [TE, ARP]), ('ARP then TONEEDIT', [ARP, TE])]
    if CH:
        orders += [('TONEEDIT, CHORD, ARP', [TE, CH, ARP]), ('ARP, CHORD, TONEEDIT', [ARP, CH, TE])]
    for label, order in orders:
        if MC107: label += ' (+ mc107-0.pat)'
        scenarios(label, order)
    print('ALL TESTS PASS')
