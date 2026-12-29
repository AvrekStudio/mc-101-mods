#!/usr/bin/env python3
"""Test bench of the TONEEDIT.PAT base in Unicorn, with the real Roland code
loaded from the private copy (never in git):

    python3 emu_test.py app1_main.bin TONEEDIT.PAT [mc107-0.pat [ARP.PAT]]

Real official code executed:
  - TONE EDIT menu: wheel 0x6006_BFF8 and buttons 0x6006_C038 (patched
    limits, ENTER up to our hook 0x6006_C0F4);
  - generic list: 0x6006_DB94 (pages) and 0x6006_DDC6 (current line);
  - parameter manager 0x602C_ADC4: name 0x6003_804C, text
    0x6003_80D0, range 0x6003_8464, change 0x6003_84A4 (and the increment
    function of group 3, 0x6004_6D32), through our vtable;
  - patched NOTE button (0x6003_4A10) and NOTE hold (0x6003_62E0).
Simulated: the parameter engine 0x6009_CB2C / CB9C (dictionary), the
native read / write of group 3 (0x6006_40F0 / 0x6006_417C), the
screen request, the pad mode, the native ARP.
"""
import struct, sys, zlib, subprocess, os
from unicorn import *
from unicorn.arm_const import *

APP, PAT = sys.argv[1], sys.argv[2]
MC107 = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] else None
ARP = sys.argv[4] if len(sys.argv) > 4 and sys.argv[4] else None
HERE = os.path.dirname(os.path.abspath(__file__))

def syms(elf):
    out = {}
    for l in subprocess.run(['arm-none-eabi-nm', elf], capture_output=True, text=True, check=True).stdout.splitlines():
        p = l.split()
        if len(p) == 3: out[p[2]] = int(p[0], 16)
    return out
S = syms(os.path.join(HERE, 'toneedit.elf'))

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

FAIL = []
def check(cond, msg):
    print(('ok     ' if cond else 'FAILED ') + msg)
    if not cond: FAIL.append(msg)

STOP = 0x60FF8000
SP0 = 0x2007F000
GRP3_OBJ = 0x60A8F01C          # GROUPS[3] (table 0x602C_ADC8 of the image)
GRP3_VT = 0x60298C2C           # vtable set by the constructor 0x600A_751C
GRP6_OBJ = 0x60A8FA04          # GROUPS[6]: notes of the pad chords (block 4)
GRP6_VT = 0x6029C564
MGR = 0x602CADC4

class M:
    def __init__(s, order):
        mu = s.mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        mu.mem_map(0x01000000, 0x60000)
        mu.mem_map(0x20000000, 0x80000)
        mu.mem_map(0x60000000, 0x01000000)
        mu.mem_write(0x60000000, open(APP, 'rb').read())
        s.n = {}
        if MC107: s.n['mc107'] = apply_pat(mu, MC107)
        for p in order: s.n[os.path.basename(p)] = apply_pat(mu, p)
        mu.mem_write(GRP3_OBJ, struct.pack('<I', GRP3_VT))   # objects built
        mu.mem_write(GRP3_OBJ + 0x20, struct.pack('<Ih', 0, 2))
        mu.mem_write(GRP6_OBJ, struct.pack('<I', GRP6_VT))
        mu.mem_write(GRP6_OBJ + 0x20, struct.pack('<Ih', 0, 4))
        s.store = {}; s.writes = []; s.stepp = {}; s.lens = []
        s.params = {(3, 0): 0, (3, 0xCA): 0}
        s.sets = []; s.screens = []; s.modes = []; s.calls = []
        s.state = {}
        stubs = {
            0x6009CB2C: s.get_param, 0x6009CB9C: s.set_param,
            0x6001D7F8: s.screen, 0x6001D884: s.nop, 0x6001CBD8: s.zero,
            0x6009BFDC: s.set_state, 0x6009BFCC: s.get_state,
            0x60035364: s.padmode, 0x60099ED8: s.arp_sw, 0x6009C73A: s.toggle,
            0x60019F5E: s.st_open, 0x60019EBE: s.st_open,
            0x60019F68: s.st_get, 0x60019EC8: s.st_put,
            0x60019F72: s.nop, 0x60019ED2: s.nop,
            0x60031244: s.setlen,
            0x0102CAFC: s.zero,                    # track type: tone
            0x60054BC0: s.zero, 0x6006FB20: s.nop, 0x600961A8: s.nop,
            0x600171F8: s.sprintf_s, 0x6003C6B6: s.nop,
        }
        s.stubs = stubs
        for a in stubs: mu.hook_add(UC_HOOK_CODE, s.hook, begin=a, end=a)
    def ret(s, uc, v=None):
        if v is not None: uc.reg_write(UC_ARM_REG_R0, v & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
    def hook(s, uc, addr, size, _): s.stubs[addr](uc)
    r = lambda s, x: s.mu.reg_read(x)
    def sg(s, v): return v - (1 << 32) if v & 0x80000000 else v
    # engine 0x6009_CB2C / CB9C: simulated for group 3 (track, native ARP),
    # REAL code for the other groups (down to the storage, simulated below)
    def get_param(s, uc):
        g = s.r(UC_ARM_REG_R0)
        if 0xA1 <= g < 0xA9:                  # notes of a step (STEP EDIT)
            key = (g, s.r(UC_ARM_REG_R1), s.sg(s.r(UC_ARM_REG_R2)), s.sg(s.r(UC_ARM_REG_R3)))
            s.ret(uc, s.stepp.get(key, -1)); return
        if g != 3: return
        s.ret(uc, s.params.get((s.r(UC_ARM_REG_R0), s.r(UC_ARM_REG_R1)), 0))
    def set_param(s, uc):
        if s.r(UC_ARM_REG_R0) != 3: return
        k = (s.r(UC_ARM_REG_R0), s.r(UC_ARM_REG_R1)); v = s.sg(s.r(UC_ARM_REG_R2))
        s.params[k] = v; s.sets.append((k, v)); s.ret(uc)
    def screen(s, uc): s.screens.append(s.r(UC_ARM_REG_R0)); s.ret(uc)
    def nop(s, uc): s.ret(uc)
    def zero(s, uc): s.ret(uc, 0)
    def set_state(s, uc): s.state[s.r(UC_ARM_REG_R0)] = s.sg(s.r(UC_ARM_REG_R1)); s.ret(uc)
    def get_state(s, uc): s.ret(uc, s.state.get(s.r(UC_ARM_REG_R0), 0))
    def padmode(s, uc): s.modes.append(s.r(UC_ARM_REG_R1)); s.ret(uc)
    def arp_sw(s, uc): s.calls.append(('arp_sw', s.r(UC_ARM_REG_R1))); s.ret(uc)
    def toggle(s, uc): s.calls.append(('toggle', s.r(UC_ARM_REG_R1))); s.ret(uc)
    # parameter storage (ITCM code 0x0101_8A29.. not loaded):
    # open(h, base, block, sub-block, [sp] part), read(h, slot), write(h, slot, v)
    def st_open(s, uc):
        sp = s.r(UC_ARM_REG_SP); part = s.u32(sp) & 0xFF
        s.mu.mem_write(s.r(UC_ARM_REG_R0), struct.pack('<HHH', s.r(UC_ARM_REG_R2) & 0xFFFF,
                       s.r(UC_ARM_REG_R3) & 0xFFFF, part)); s.ret(uc)
    def st_key(s, h, case):
        b, sb, p = struct.unpack('<HHH', bytes(s.mu.mem_read(h, 6))); return (b, sb, p, case & 0xFFFF)
    def st_get(s, uc): s.ret(uc, s.store.get(s.st_key(s.r(UC_ARM_REG_R0), s.r(UC_ARM_REG_R1)), 0))
    def st_put(s, uc):
        k = s.st_key(s.r(UC_ARM_REG_R0), s.r(UC_ARM_REG_R1)); v = s.sg(s.r(UC_ARM_REG_R2))
        s.store[k] = v; s.writes.append((k, v)); s.ret(uc)
    def setlen(s, uc):
        sp = s.r(UC_ARM_REG_SP)
        s.lens.append((s.r(UC_ARM_REG_R1), s.r(UC_ARM_REG_R2), s.r(UC_ARM_REG_R3),
                       s.u32(sp) & 0xFF, s.u32(sp + 4))); s.ret(uc)
    def slot(s, t, k): return s.store.get((4, 0, 0, PID(t, k)))
    def sprintf_s(s, uc):          # 0x6001_71F8(out, fmt, ...): copies the format
        fmt = s.cstr(s.r(UC_ARM_REG_R1)); s.mu.mem_write(s.r(UC_ARM_REG_R0), fmt + b'\0'); s.ret(uc)
    def cstr(s, a):
        b = bytes(s.mu.mem_read(a, 64)); return b[:b.index(b'\0')]
    def call(s, fn, *args, stack=()):
        mu = s.mu
        mu.mem_write(STOP, b'\xfe\xe7')
        sp = SP0 - 256
        mu.mem_write(sp, b''.join(struct.pack('<i', x) for x in stack) + b'\0' * 64)
        regs = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3]
        for rg, v in zip(regs, args): mu.reg_write(rg, v & 0xFFFFFFFF)
        mu.reg_write(UC_ARM_REG_SP, sp)
        mu.reg_write(UC_ARM_REG_LR, STOP | 1)
        mu.emu_start(fn | 1, STOP, count=3_000_000)
        return mu.reg_read(UC_ARM_REG_R0)
    def u32(s, a): return struct.unpack('<I', bytes(s.mu.mem_read(a, 4)))[0]
    def i8(s, a): return struct.unpack('<b', bytes(s.mu.mem_read(a, 1)))[0]

def bl_target(mu, site):
    hw1, hw2 = struct.unpack('<HH', bytes(mu.mem_read(site, 4)))
    s = (hw1 >> 10) & 1; j1 = (hw2 >> 13) & 1; j2 = (hw2 >> 11) & 1
    i1 = ~(j1 ^ s) & 1; i2 = ~(j2 ^ s) & 1
    off = (s << 24) | (i1 << 23) | (i2 << 22) | ((hw1 & 0x3FF) << 12) | ((hw2 & 0x7FF) << 1)
    if s: off -= 1 << 25
    return site + 4 + off

MENU_IDX = 0x602D15AC
SH = 0x60FF0000                       # te_shared
def sh_off(name):
    o = {'magic': 0, 'gen': 4, 'arp_on': 8, 'motif': 16, 'var': 24, 'oct': 32,
         'hold': 40, 'gate': 48, 'ch_on': 56, 'ch_n': 64, 'ch_iv': 72}
    return SH + o[name]
PID = lambda t, k: 0x343 + 16 * t + k     # public id (engine)
IID = lambda t, k: 16 * t + k             # internal id (screen, vtable)

def main():
    order = [PAT] + ([ARP] if ARP else [])
    m = M(order)
    mu = m.mu
    check(True, f'patches applied, CRCs checked: {m.n}')
    if ARP:
        m2 = M(list(reversed(order)))
        check(True, 'reverse order (ARP.PAT then TONEEDIT.PAT): CRCs checked')

    # --- hooks placed in the right spots
    for site, sym in [(0x6006C0F4, 'te_menu_open'), (0x6004E706, 'te_pages'),
                      (0x60097A9A, 'te_poll'), (0x60038F22, 'te_padmode'),
                      (0x600695D4, 'te_padmode')]:
        check(bl_target(mu, site) == S[sym], f'bl {site:#x} -> {sym}')
    check(m.u32(0x6006BFE8) == S['te_menu'] and m.u32(0x6006C108) == S['te_menu'],
          'menu table replaced (drawing and ENTER)')

    # --- menu wheel: real 0x6006_BFF8(obj, 0, delta), index limited to 0..6
    obj = 0x60900000
    mu.mem_write(MENU_IDX, struct.pack('<i', 0))
    seen = []
    for _ in range(8):
        m.call(0x6006BFF8, obj, 0, 1); seen.append(m.u32(MENU_IDX))
    check(seen == [1, 2, 3, 4, 5, 6, 6, 6], f'wheel down: {seen}')
    for _ in range(7): m.call(0x6006BFF8, obj, 0, -1)
    check(m.u32(MENU_IDX) == 0, 'wheel up: back to 0')
    # buttons 42 (+1) and 41 (-1): real 0x6006_C038
    mu.mem_write(MENU_IDX, struct.pack('<i', 5))
    m.call(0x6006C038, obj, 42); a = m.u32(MENU_IDX)
    m.call(0x6006C038, obj, 42); b = m.u32(MENU_IDX)
    m.call(0x6006C038, obj, 41); c = m.u32(MENU_IDX)
    check((a, b, c) == (6, 6, 5), f'buttons 42/41: {a}, {b}, {c}')
    # drawing: the entry name comes from our table
    tbl = S['te_menu']
    names = [m.cstr(m.u32(tbl + 8 * i)) for i in range(7)]
    ids = [m.u32(tbl + 8 * i + 4) for i in range(7)]
    check(names == [b'SETTING', b'PARTIAL', b'MULTI FX', b'SAMPLE EDIT', b'ARP', b'CHORD', b'SIDECHAIN'],
          f'entries: {names}')
    check(ids == [0x32, 0x62, 0x3B, 0x5D, 0x28, 0x28, 0x28], f'screens: {[hex(x) for x in ids]}')

    # --- ENTER on ARP (track 2), new project: default values written
    m.params[(3, 0)] = 2
    mu.mem_write(MENU_IDX, struct.pack('<i', 4))
    m.call(0x6006C038, obj, 17)
    check(m.screens[-1] == 0x28, f'ENTER ARP -> screen {m.screens[-1]:#x}')
    check(m.u32(GRP6_OBJ) == S['te_vt'] and m.u32(GRP3_OBJ) == GRP3_VT,
          'group 6 vtable replaced (group 3 intact)')
    check(m.u32(sh_off('magic')) == 0x54454431, 'mirror initialised')
    check(m.slot(2, 0) == 0x5A and all(m.slot(t, 0) is None for t in (0, 1, 3, 7)),
          'default values written for the open track only')
    check(len(m.writes) == 16 and all(k[:3] == (4, 0, 0) for k, v in m.writes),
          f'16 writes to block 4 of the pad chords (no burst): {len(m.writes)}')
    check([m.i8(sh_off('var') + t) for t in range(8)] == [3] * 8, 'default VARIATION 1/16')
    check([m.i8(sh_off('gate') + t) for t in range(8)] == [50] * 8, 'default GATE 50 %')
    def table(t, pc): return [m.i8(sh_off('ch_iv') + 48 * t + 4 * pc + j) for j in range(m.i8(sh_off('ch_n') + t))]
    iv = [table(2, pc) for pc in (0, 2, 11)]
    check(iv == [[0, 4, 7], [0, 3, 7], [0, 3, 6]], f'default chord (C Major, 1-3-5): C, Dm, Bdim {iv}')

    # --- NOTE SETTING creation: te_pages + real 0x6006_DB94 / 0x6006_DDC6
    w = 0x60910000
    mu.mem_write(w, b'\0' * 0x200)
    m.call(S['te_pages'], w, 0x6021BDE8, 2)
    pages = m.u32(w + 0x74); npg = m.u32(w + 0x78); tot = m.u32(w + 0xD0)
    check(npg == 1 and tot == 6 and m.cstr(m.u32(pages + 8)) == b'ARP EDIT:',
          f'ARP page alone: {npg} page, {tot} lines')
    got = []
    for i in range(6):
        mu.mem_write(w + 0x7C, struct.pack('<i', i))
        it = m.call(0x6006DDC6, w, i)
        got.append((m.u32(it), m.u32(it + 4)))
    check(got == [(6, IID(2, k)) for k in (1, 2, 3, 4, 5, 6)], f'lines of track 2: {got}')
    # NOTE SETTING opened normally: PAD EDIT only
    mu.mem_write(w, b'\0' * 0x200)
    m.call(S['te_pages'], w, 0x6021BDE8, 2)
    check(m.u32(w + 0x74) == 0x6021BDE8 and m.u32(w + 0x78) == 1 and m.u32(w + 0xD0) == 4,
          'NOTE SETTING: PAD EDIT only (native ARP removed)')
    # ENTER on CHORD
    mu.mem_write(MENU_IDX, struct.pack('<i', 5))
    m.call(0x6006C038, obj, 17)
    mu.mem_write(w, b'\0' * 0x200)
    m.call(S['te_pages'], w, 0x6021BDE8, 2)
    check(m.u32(w + 0xD0) == 4 and m.cstr(m.u32(m.u32(w + 0x74) + 8)) == b'CHORD EDIT:',
          'ENTER CHORD: CHORD page (4 lines)')
    # ENTER on SETTING: screen 0x32, no mode
    mu.mem_write(MENU_IDX, struct.pack('<i', 0))
    m.call(0x6006C038, obj, 17)
    mu.mem_write(w, b'\0' * 0x200)
    m.call(S['te_pages'], w, 0x6021BDE8, 2)
    check(m.screens[-1] == 0x32 and m.u32(w + 0xD0) == 4, 'ENTER SETTING unchanged')

    # --- parameter manager through our vtable
    hd = 0x60920000
    def handle(g, pid): mu.mem_write(hd, struct.pack('<hhh', g, pid, 0))
    out = 0x60921000
    def name(pid):
        handle(6, pid); m.call(0x6003804C, MGR, out, hd); return m.cstr(out)
    def text(pid, v):
        handle(6, pid); m.call(0x600380D0, MGR, out, hd, v); return m.cstr(out)
    def rng(pid):
        handle(6, pid); m.call(0x60038464, MGR, hd, out, out + 4)
        return struct.unpack('<ii', bytes(mu.mem_read(out, 8)))
    check([name(IID(2, k)) for k in (1, 2, 3, 4, 5, 6)] ==
          [b'Arp', b'Motif', b'Variation', b'Octave', b'Hold', b'Gate'], 'ARP names')
    check([name(IID(7, k)) for k in (7, 8, 9, 10, 11)] ==
          [b'Chord', b'Key', b'Scale', b'Type', b'Spread'], 'CHORD names (track 8)')
    check(text(IID(0, 2), 4) == b'NOTE ORDER' and text(IID(0, 3), 9) == b'1/16x2'
          and text(IID(0, 4), 0) == b'-3' and text(IID(0, 4), 6) == b'+3'
          and text(IID(0, 4), 3) == b'0' and text(IID(0, 6), 75) == b'75%'
          and text(IID(0, 6), 100) == b'100%' and text(IID(0, 1), 1) == b'ON',
          'ARP texts (MOTIF, VARIATION, OCTAVE, GATE, ON)')
    check(text(IID(0, 8), 1) == b'C#' and text(IID(0, 9), 33) == b'Ryukyu'
          and text(IID(0, 11), 30) == b'1-3-5-8' and text(IID(0, 11), 52) == b'1-6-7-9'
          and text(IID(0, 11), 0) == b'1-5' and text(IID(0, 11), 1) == b'1-3-5' and text(IID(0, 10), 8) == b'AUG',
          'CHORD texts (KEY, SCALE, SPREAD, TYPE)')
    check(rng(IID(0, 6)) == (10, 100) and rng(IID(0, 4)) == (0, 6) and rng(IID(0, 11)) == (0, 52),
          f'ranges: GATE {rng(IID(0, 6))}, OCTAVE {rng(IID(0, 4))}, SPREAD {rng(IID(0, 11))}')
    # parameter that is not ours (internal id 130 of group 6): original
    # function 0x6007_6E50 called
    hits = []
    hk = mu.hook_add(UC_HOOK_CODE, lambda uc, a, sz, _: hits.append(a), begin=0x60076E50, end=0x60076E50)
    name(130); mu.hook_del(hk)
    check(hits == [0x60076E50], 'other group 6 parameter: original name')

    # --- change with the wheel: real 0x6003_84A4 -> 0x6004_6D32 -> write
    def edit(pid, delta, shift=0):
        handle(6, pid); m.call(0x600384A4, MGR, hd, delta, shift)
    edit(IID(2, 6), 1)
    check(m.slot(2, 6) == 51 and m.i8(sh_off('gate') + 2) == 51, 'GATE +1: 51 % (mirror updated)')
    for _ in range(80): edit(IID(2, 6), 1)
    check(m.slot(2, 6) == 100, f'GATE limited to 100: {m.slot(2, 6)}')
    edit(IID(2, 1), 1)
    check(m.i8(sh_off('arp_on') + 2) == 1, 'ARP ON track 2')
    for _ in range(5): edit(IID(2, 4), -1)
    check(m.i8(sh_off('oct') + 2) == -3, f'OCTAVE limited to -3: {m.i8(sh_off("oct") + 2)}')
    edit(IID(2, 9), -2)                                   # Major -> Chromatic
    iv = [table(2, pc) for pc in range(12)]
    check(iv == [[0, 4, 7]] * 12, f'SCALE Chromatic, MAJ on all 12 notes: {iv}')
    check(m.i8(sh_off('arp_on') + 1) == 0, 'track 1 intact')

    # --- end to end, as on the machine: ARP page of track 2, cursor
    # line, real 0x6006_D53C (wheel in edit mode, vtable +0x6C of the
    # list) -> manager -> group 6 -> storage; read back through the engine
    m.params[(3, 0)] = 2
    mu.mem_write(MENU_IDX, struct.pack('<i', 4)); m.call(0x6006C038, obj, 17)
    mu.mem_write(w, b'\0' * 0x200); m.call(S['te_pages'], w, 0x6021BDE8, 2)
    mu.mem_write(w + 0xE0, struct.pack('<i', -1))
    def wheel(row, d):
        mu.mem_write(w + 0x7C, struct.pack('<i', row)); m.call(0x6006D53C, w, d, 0)
    before = m.slot(2, 2)
    wheel(1, 1); wheel(1, 1)                            # MOTIF +2
    check(m.slot(2, 2) == before + 2 and m.i8(sh_off('motif') + 2) == before + 2,
          f'screen: MOTIF {before} -> {m.slot(2, 2)} (stored, mirror updated)')
    wheel(0, -1)                                        # ARP ON -> OFF
    check(m.slot(2, 1) == 0 and m.i8(sh_off('arp_on') + 2) == 0, 'screen: ARP OFF')
    wheel(0, 1)
    check(m.slot(2, 1) == 1, 'screen: ARP ON')
    got = m.call(0x6009CB2C, GRP6 := 6, PID(2, 2), -1, 0)
    check(got == m.slot(2, 2), f'engine (6, {PID(2, 2):#x}) reads the value back: {got}')

    # --- refresh (pad colours): track change, native ARP
    m.params[(3, 0)] = 5; m.params[(3, 0xCA)] = 1
    site = 0x60097A9A
    m.call(bl_target(mu, site), 3, 0, -1, 0)
    it = S['arp_items'] if 'arp_items' in S else None
    m.call(S['te_pages'], w, 0x6021BDE8, 2)              # mode 0: no effect here
    check(m.params[(3, 0xCA)] == 0 and ('arp_sw', 0) in m.calls, 'native ARP set back to OFF')
    mu.mem_write(MENU_IDX, struct.pack('<i', 4)); m.call(0x6006C038, obj, 17)
    mu.mem_write(w, b'\0' * 0x200); m.call(S['te_pages'], w, 0x6021BDE8, 2)
    mu.mem_write(w + 0x7C, struct.pack('<i', 0)); itp = m.call(0x6006DDC6, w, 0)
    check(m.u32(itp + 4) == IID(5, 1), 'lines follow track 5')
    check(m.slot(5, 0) == 0x5A, 'track 5 initialised when selected')
    # project reloaded (values changed "behind our back"): read again within 32 passes (+4 after a write)
    m.store[(4, 0, 0, PID(3, 0))] = 0x5A; m.store[(4, 0, 0, PID(3, 3))] = 7
    for _ in range(40): m.call(bl_target(mu, site), 3, 0, -1, 0)
    check(m.i8(sh_off('var') + 3) == 7, 'project reloaded: VARIATION read again')

    # --- STEP EDIT, LEN (site 0x6009_BADE): same length for all the notes of the
    check(bl_target(mu, 0x6009BADE) == S['te_len'], 'bl 0x6009_BADE -> te_len')
    # step: track 2 (a1), clip 0 (a2), step 5 (a3); slots 0, 3, 7 = 60, 64, 67;
    # 64 twice (slot 9); the other slots empty
    for i, n in ((0, 60), (3, 64), (7, 67), (9, 64)):
        m.stepp[(0xA1 + 2, 0x65A + i, 5, 0)] = n
    m.lens.clear()
    m.call(bl_target(mu, 0x6009BADE), 0x602CA2EC, 2, 0, 5, stack=(64, 250))
    check(m.lens == [(2, 0, 5, 64, 250), (2, 0, 5, 60, 250), (2, 0, 5, 67, 250)],
          f'LEN: the chosen note, then the others of the step, same length, once each: {m.lens}')
    m.stepp.clear(); m.stepp[(0xA1, 0x65A, 0, 0)] = 48; m.lens.clear()
    m.call(bl_target(mu, 0x6009BADE), 0x602CA2EC, 0, 0, 0, stack=(48, 100))
    check(m.lens == [(0, 0, 0, 48, 100)], f'LEN, single note: Roland behaviour: {m.lens}')

    # --- pad mode restored from a saved state
    m.modes.clear()
    m.call(S['te_padmode'], 0, 4); m.call(S['te_padmode'], 0, 3); m.call(S['te_padmode'], 0, 1)
    check(m.modes == [3, 3, 1], f'CHORD mode restored -> NOTE: {m.modes}')
    # NOTE button (real code 0x6003_4A10, r4 = current mode 3, r5 = 0)
    m.modes.clear()
    mu.reg_write(UC_ARM_REG_R4, 3); mu.reg_write(UC_ARM_REG_R5, 0); mu.reg_write(UC_ARM_REG_R7, 0)
    mu.mem_write(STOP, b'\xfe\xe7')
    mu.reg_write(UC_ARM_REG_SP, SP0 - 256)
    mu.emu_start(0x60034A10 | 1, 0x60034A2A, count=10000)
    check(m.modes == [3], f'NOTE button in NOTE mode: stays NOTE {m.modes}')
    # holding NOTE (real code 0x6003_62E0, state 185 = 1)
    m.calls.clear(); m.state[185] = 1
    mu.reg_write(UC_ARM_REG_SP, SP0 - 256)
    mu.emu_start(0x600362E0 | 1, 0x6003633C, count=10000)
    check(not any(c[0] in ('toggle', 'arp_sw') for c in m.calls) and m.state[185] == 0,
          f'holding NOTE: no ARP toggle, state 185 reset to 0 ({m.calls})')

    # --- chord computation
    def chord(key, sc, pc, sp, ty=0):
        buf = 0x60922000
        n = m.call(S['te_chord_calc'], key, sc, sp, ty, stack=(pc, buf))
        return [m.i8(buf + j) for j in range(n)]
    SP = lambda s: next(i for i in range(53) if text(IID(0, 11), i) == s)
    s7, s8 = SP(b'1-3-5-7'), SP(b'1-3-5-8')
    check([chord(0, 2, pc, s7) for pc in (0, 2, 4, 5, 7, 9, 11)] ==
          [[0, 4, 7, 11], [0, 3, 7, 10], [0, 3, 7, 10], [0, 4, 7, 11], [0, 4, 7, 10], [0, 3, 7, 10], [0, 3, 6, 10]],
          'C Major, 1-3-5-7: Cmaj7 Dm7 Em7 Fmaj7 G7 Am7 Bm7b5')
    check(chord(2, 2, 2, SP(b'1-3-5')) == [0, 4, 7] and chord(2, 2, 4, SP(b'1-3-5')) == [0, 3, 7], 'D Major, 1-3-5: D, Em')
    check(chord(9, 1, 9, s8) == [0, 3, 7, 12], 'A Minor, note A, 1-3-5-8')
    check(chord(0, 2, 1, SP(b'1-3-5')) == [0, 3, 6], 'C Major, C# outside the scale, 1-3-5: C# E G')
    check(chord(2, 1, 1, SP(b'1-5-9')) == [0, 6, 13], 'D Minor, C# outside the scale, 1-5-9: C# G D')
    check(chord(0, 2, 0, SP(b'1-5')) == [0, 7] and chord(0, 2, 0, SP(b'1-5-9')) == [0, 7, 14]
          and chord(0, 2, 0, SP(b'1-2-5')) == [0, 2, 7], '1-5, 1-5-9, 1-2-5')
    check([chord(5, 0, 3, 40, y) for y in range(9)] == [[0, 4, 7], [0, 3, 7], [0, 2, 7], [0, 5, 7], [0, 4, 7, 10],
          [0, 3, 7, 10], [0, 4, 7, 11], [0, 3, 6], [0, 4, 8]], 'Chromatic: the 9 types')
    check(chord(0, 8, 0, SP(b'1-6-7-9')) == [0, 12, 15, 19], 'C MinPenta, 1-6-7-9: C C\' Eb\' G\'')

    print('\n' + ('ALL TESTS PASS' if not FAIL else f'{len(FAIL)} FAILURE(S)'))
    sys.exit(1 if FAIL else 0)

main()
