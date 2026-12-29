#!/usr/bin/env python3
"""Builds TONEEDIT.PAT (MC1P v2) from toneedit.elf.

Usage: python3 build.py toneedit.elf TONEEDIT.PAT [--ref app1_main.bin]
--ref (private copy, never in git) recomputes and checks the expected CRCs
listed below; without --ref those CRCs are used. No Roland bytes in
the .pat: hooks are Writes checked by the CRC of the original contents.
"""
import argparse, struct, zlib, subprocess

ITCM_IMG = 0x6031279C          # ITCM X is loaded from 0x6031_279C + (X - 0x0100_0000)
def img(x): return ITCM_IMG + (x - 0x01000000) if x < 0x60000000 else x

# bl hooks: (address, target symbol, 'bl', origin). Addresses read in the
# disassembly (docs/SEQUENCER_MAP.md, Interface). None is touched
# by mc107-0.pat or by ARP.PAT / CHORD.PAT (checked by emu_test.py).
HOOKS = [
    (0x6006C0F4, 'te_menu_open', 'bl', 'TONE EDIT, ENTER: bl 0x6001_D7F8(screen of the entry)'),
    (0x6004E706, 'te_pages',     'bl', 'NOTE SETTING, creation: bl 0x6006_DB94(widget, pages, 2)'),
    (0x60097A9A, 'te_poll',      'bl', 'pad colours: selected track (bl 0x6009_CB2C)'),
    (0x60038F22, 'te_padmode',   'bl', 'pad mode restored [obj+0xA20] (bl 0x6003_5364)'),
    (0x600695D4, 'te_padmode',   'bl', 'pad mode restored [obj+0x9F8] (bl 0x6003_5364)'),
    (0x6009BADE, 'te_len',       'bl', 'STEP EDIT, LEN: bl 0x6003_1244(obj, a1, a2, a3, note, length)'),
    (0x6006BE50, 'te_len_knob',  'bl', 'STEP EDIT, FX knob (LEN): bl 0x6003_1244, same arguments'),
    (0x60036BA4, 'te_shift_knob', 'bl', 'SHIFT + knob: text shown (bl 0x6009_CF48)'),
    (0x6001D1C2, 'te_key_up', 'bl', 'button released: bl 0x6003_04D6(obj, button)'),
    (0x6001D086, 'te_key_down', 'bl', 'button pressed: bl 0x6003_0530(obj, button)'),
    (0x60092044, 'te_power_off', 'bl', 'OFF held: bl 0x6001_9C34(power-off semaphore, 1)'),
    (0x60092012, 'te_power_tick', 'bl', 'OFF switch task, 50 ms: bl 0x6009_7344(obj, 50)'),
    (0x6001E070, 'te_ui_tick',  'bl', 'screen task, 50 ms: bl 0x6003_7554(obj, 50)'),
    (0x6001CF4A, 'te_wheel',    'bl', 'wheel: bl 0x6003_04EC(obj, 0, detents)'),
    (0x6007FBCC, 'te_saved',    'bl', 'screen 80, project written: bl 0x6009_6444(LCD, 4)'),
    (0x01012E5C, 'v_dest2',      'bw', 'bus dispatch: dest 2 -> sound queue (b.w 0x0100_FFE6)'),
    (0x6004E132, 'te_pad_pages', 'bl', 'PAD EDIT creation: bl 0x6006_DB94(list, pages, n)'),
    (0x60065506, 'te_new_ask',   'bl', 'PROJECT menu, NEW during playback: bl 0x6009_6444(LCD, 0)'),
    (0x60047FFA, 'te_startup',   'bl', 'end of startup: name of the last project, bl 0x6003_F688(obj, name)'),
    (0x60099B88, 'te_pad_note',  'bl', 'pad hit, drum track: bl 0x6003_744C(obj, pad)'),
    (0x60037D3E, 'te_pad_sel',   'bl', 'pad hit, drum track: bl 0x6009_BFDC(99, pad)'),
    (0x600979B2, 'te_leds',      'bl', 'pad colours: bl 0x6009_7A88(obj)'),
    (0x60098996, 'te_led_step', 'bl', 'SEQ, step colours: bl 0x6001_E6B8(32 + i, 1, colour)'),
    (0x600989B2, 'te_led_step', 'bl', 'SEQ, step being played: bl 0x6001_E6B8(32 + i, 3, colour)'),
    (0x01026FF0, 'v_tick10',     'bl', 'sequencer task, 10 ms: bl 0x0103_00C0(obj, 10)'),
    # pitch in the steps
    (0x0102B8FC, 'v_read_prob', 'bl', 'playback, before each slot of the step: bl 0x0102_D728(track, step, slot)'),
    (0x010198EC, 'v_clip_init', 'bl', 'clip created or deleted: bl 0x0101_6302(track, clip)'),
    (0x0102BAC8, 'v_read_prob2', 'bl', 'playback, before each slot of the next step: bl 0x0102_D728'),
    (0x0102B932, 'v_read_cur',  'bl', 'playback: slot of the current step, bl 0x0102_D188(track, step, slot, out)'),
    (0x0102BAFE, 'v_read_next', 'bl', 'playback: slot of the next step (negative START), bl 0x0102_D188'),
    (0x0102EF58, 'v_ins_live',  'bl', 'REC, end of the step: bl 0x0102_C4FC(track, clip, step, note, ...)'),
    (0x010271CA, 'v_rec_on',    'bl', 'REC, note played: bl 0x0102_EC5C(obj, track, note, velocity, x)'),
    (0x0102EBBC, 'v_rec_on',    'bl', 'REC, notes already held at the start: bl 0x0102_EC5C'),
    (0x0102EB22, 'v_rec_step',  'bl', 'REC, moving to the next step: bl 0x0102_EED8(obj, track)'),
    (0x0102EC00, 'v_rec_step',  'bl', 'REC, stop: blne 0x0102_EED8 (same encoding in the IT block)'),
    # MASTER track
    (0x0102F3DA, 'v_seq_trk',   'bl', 'tick: advances a track, bl 0x0102_AE78(object)'),
    (0x0102B62C, 'v_step_prm',  'bl', 'start of step: bl 0x0102_D988(track, object), duration of the step'),
    (0x600659B8, 'te_cr_text',  'bl', 'CREATE, type text: bl 0x6001_71F8(out, format, text)'),
    (0x60031F28, 'te_ins_ui',   'bl', 'step written by the screen, LEN <= 1 step: bl 0x6001_A31E (-> 0x0102_C4FC)'),
    (0x60032084, 'te_ins_ui',   'bl', 'step written by the screen, long note, middle'),
    (0x600320B2, 'te_ins_ui',   'bl', 'step written by the screen, long note, end'),
    (0x600314EE, 'te_get_sub',  'bl', 'read SUB: bl 0x6009_CB2C(0xA1 + track, 0x69A + slot, step, clip)'),
    (0x600515A6, 'te_get_sub',  'bl', 'STEP EDIT, knob: current value, bl 0x6009_CB2C(group, id, step, clip)'),
    (0x60051618, 'te_set_sub',  'bl', 'STEP EDIT, knob: new value, bl 0x6009_CB9C(group, id, v, step, clip)'),
    (0x6009BDEE, 'te_shown',    'bl', 'text of a setting, 1st read: bl 0x6009_CB2C(group, id, step, clip)'),
    (0x6009BE78, 'te_shown_again', 'bl', 'text of a setting, 2nd read: bl 0x6003_839C(base, mark)'),
    (0x60031552, 'te_set_sub',  'bl', 'set SUB: bl 0x6009_CB9C(0xA1 + track, 0x69A + slot, v, step, clip)'),
]
# Data Writes: (address, new bytes or symbol whose address is
# written, origin). The CRC of the original bytes is checked when loading.
WRITES = [
    (0x6006BFE8, 'te_menu', 'TONE EDIT, drawing: literal of the entry table (0x6021_E344)'),
    (0x6006C108, 'te_menu', 'TONE EDIT, ENTER: literal of the entry table (0x6021_E344)'),
    (0x6029978C, 'te_cr_wheel', 'CREATE, vtable: wheel (0x6006_5A25)'),
    (0x60299784, 'te_cr_key',   'CREATE, vtable: buttons (0x6006_5A85)'),
    # index limits: "cmp r0,#4 ; itee ge ; movge r0,#3 ; cmplt r0,#0".
    # Only the byte of the immediate value is written (no official byte
    # copied into the .pat).
    (0x6006C01A, bytes([7]), 'wheel: cmp r0,#4 -> #7'),
    (0x6006C01E, bytes([6]), 'wheel: movge r0,#3 -> #6'),
    (0x6006C07E, bytes([7]), 'buttons 41/43: cmp r0,#4 -> #7'),
    (0x6006C082, bytes([6]), 'buttons 41/43: movge r0,#3 -> #6'),
    (0x6006C0A6, bytes([7]), 'buttons 42/44: cmp r0,#4 -> #7'),
    (0x6006C0AA, bytes([6]), 'buttons 42/44: movge r0,#3 -> #6'),
    # NOTE button: NOTE -> CHORD toggle, "mov.w r1,#4" (4F F0 04 01) before
    # bl 0x6003_5364: value byte (+2) 4 -> 3
    (0x60034A1A, bytes([3]), 'NOTE button: CHORD mode (4) -> NOTE (3)'),
    # holding NOTE (screen state 185): "movs r3,#0" at 0x6003_62E8
    # replaced by "b.n 0x6003_632A" (1F E0), which skips the toggle of param
    # 3/0xCA and the call to 0x6009_9ED8 but keeps the reset of 185
    (0x600362E8, bytes.fromhex('1fe0'), 'holding NOTE: native ARP removed'),
]
THUMB = ('te_cr_wheel', 'te_cr_key')   # function pointers: Thumb bit
CRC = {}   # filled by --ref then frozen in hooks_crc.txt

def bl(frm, to):
    off = (to & ~1) - ((frm & ~1) + 4)
    assert -0x1000000 <= off <= 0xFFFFFE, f'bl out of range {frm:#x}->{to:#x}'
    s = (off >> 24) & 1; i1 = (off >> 23) & 1; i2 = (off >> 22) & 1
    j1 = (~i1 ^ s) & 1; j2 = (~i2 ^ s) & 1
    return struct.pack('<HH', 0xF000 | (s << 10) | ((off >> 12) & 0x3FF),
                       0xD000 | (j1 << 13) | (j2 << 11) | ((off >> 1) & 0x7FF))

def bw(frm, to):
    """b.w (T4): same encoding as bl (T1), except bit 14 of the 2nd halfword
    (0b10J1J2 instead of 0b11J1J2), hence 0x9000 instead of 0xD000."""
    hw1, hw2 = struct.unpack('<HH', bl(frm, to))
    return struct.pack('<HH', hw1, (hw2 & ~0x4000) & 0xFFFF)

def syms(elf):
    out = {}
    for l in subprocess.run(['arm-none-eabi-nm', elf], capture_output=True, text=True, check=True).stdout.splitlines():
        p = l.split()
        if len(p) == 3: out[p[2]] = int(p[0], 16)
    return out

def sections(elf):
    d = open(elf, 'rb').read()
    shoff, = struct.unpack_from('<I', d, 0x20); shent, shnum, shstr = struct.unpack_from('<HHH', d, 0x2E)
    sh = [struct.unpack_from('<10I', d, shoff + i * shent) for i in range(shnum)]
    so = sh[shstr][4]
    for name, typ, flags, addr, off, size, *_ in sh:
        if flags & 2 and size:
            n = d[so + name:d.index(b'\0', so + name)].decode()
            yield n, addr, size, None if typ == 8 else d[off:off + size]

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('elf'); ap.add_argument('out'); ap.add_argument('--ref')
    a = ap.parse_args()
    ref = open(a.ref, 'rb').read() if a.ref else None
    stored = {}
    try:
        for l in open('hooks_crc.txt'):
            k, v = l.split(); stored[int(k, 16)] = int(v, 16)
    except FileNotFoundError:
        pass
    S = syms(a.elf); recs = []
    for name, addr, size, data in sections(a.elf):
        ok = 0x60FF0000 <= addr and addr + size <= 0x60FF7000 or 0x01043300 <= addr and addr + size <= 0x01043400
        assert ok, f'{name} outside the free area ({addr:#x})'
        if data is None:
            recs.append(struct.pack('<IHHI', addr, size, 2, 0))
        else:
            for o in range(0, size, 0x8000):
                c = data[o:o + 0x8000]; recs.append(struct.pack('<IHH', addr + o, len(c), 3) + c)
    lines = []
    for x, sym, kind, why in HOOKS:
        ia = img(x)
        if ref is not None:
            crc = zlib.crc32(ref[ia - 0x60000000: ia - 0x60000000 + 4]) & 0xFFFFFFFF
            assert stored.get(ia, crc) == crc, f'different CRC at {ia:#x}'
        else:
            crc = stored[ia]
        lines.append(f'{ia:08x} {crc:08x}')
        recs.append(struct.pack('<IHHI', ia, 4, 0, crc) + (bl if kind == 'bl' else bw)(x, S[sym]))
    for x, new, why in WRITES:
        data = struct.pack('<I', S[new] | (new in THUMB)) if isinstance(new, str) else new
        if ref is not None:
            crc = zlib.crc32(ref[x - 0x60000000: x - 0x60000000 + len(data)]) & 0xFFFFFFFF
            assert stored.get(x, crc) == crc, f'different CRC at {x:#x}'
        else:
            crc = stored[x]
        lines.append(f'{x:08x} {crc:08x}')
        recs.append(struct.pack('<IHHI', x, len(data), 0, crc) + data)
    if ref is not None:
        open('hooks_crc.txt', 'w').write('\n'.join(lines) + '\n')
    body = b''.join(recs)
    pat = b'MC1P' + struct.pack('<HHII', 2, len(recs), 0, zlib.crc32(body) & 0xFFFFFFFF) + body
    assert len(pat) <= 64 * 1024
    open(a.out, 'wb').write(pat)
    print(f'{a.out} : {len(pat)} bytes, {len(recs)} records')

if __name__ == '__main__':
    main()
