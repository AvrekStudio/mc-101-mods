#!/usr/bin/env python3
"""Builds ARP.PAT (MC1P v2) from arp.elf.

Usage: python3 build.py arp.elf ARP.PAT [--ref app1_main.bin]
--ref (private copy, never in git) recomputes and checks the expected CRCs
listed below; without --ref those CRCs are used. No Roland bytes in
the .pat: hooks are Writes checked by the CRC of the original contents.
"""
import argparse, struct, zlib, subprocess

ITCM_IMG = 0x6031279C          # ITCM X is loaded from 0x6031_279C + (X - 0x0100_0000)
def img(x): return ITCM_IMG + (x - 0x01000000) if x < 0x60000000 else x

# (run address, target symbol, type, commented origin). None of these
# addresses is touched by ACCORD.PAT or by mc107-0.pat (checked by
# emu_test.py, which applies the three patches in both orders).
HOOKS = [
    (0x0102B2F0, 'v_tick',       'bl', 'track: one player tick (bl 0x0102_BCEC)'),
    (0x01026F60, 'v_clk',        'bl', 'sequencer task: internal clock, 1 per 96th of a quarter note (bl 0x0102_61B0)'),
]
# no hook on dest 2 (0x0101_2E5C): it belongs to the TONEEDIT.PAT base,
# which calls arp_dest2 through the header 0x60FE_0000 (te_shared.h).
# no interface hook (0x6009_7A9A and 0x6004_E7EE): per-track
# settings come from the TONEEDIT.PAT base (mirror 0x60FF_0000).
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
        ok = 0x60FE0000 <= addr and addr + size <= 0x60FF0000 or 0x01043200 <= addr and addr + size <= 0x01043300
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
    if ref is not None:
        open('hooks_crc.txt', 'w').write('\n'.join(lines) + '\n')
    body = b''.join(recs)
    pat = b'MC1P' + struct.pack('<HHII', 2, len(recs), 0, zlib.crc32(body) & 0xFFFFFFFF) + body
    assert len(pat) <= 64 * 1024
    open(a.out, 'wb').write(pat)
    print(f'{a.out} : {len(pat)} bytes, {len(recs)} records')

if __name__ == '__main__':
    main()
