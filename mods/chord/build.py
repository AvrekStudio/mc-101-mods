#!/usr/bin/env python3
"""Construit CHORD.PAT (MC1P v2) depuis chord.elf : uniquement du code et des
données en zone libre (WriteRaw / Fill), aucun crochet, aucun octet Roland.

Usage : python3 build.py chord.elf CHORD.PAT
"""
import argparse, struct, zlib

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
    ap = argparse.ArgumentParser(); ap.add_argument('elf'); ap.add_argument('out')
    a = ap.parse_args()
    recs = []
    for name, addr, size, data in sections(a.elf):
        assert 0x60FD0000 <= addr and addr + size <= 0x60FE0000, f'{name} hors zone libre ({addr:#x})'
        if data is None:
            for o in range(0, size, 0xFFFF):
                recs.append(struct.pack('<IHHI', addr + o, min(0xFFFF, size - o), 2, 0))
        else:
            for o in range(0, size, 0x8000):
                c = data[o:o + 0x8000]; recs.append(struct.pack('<IHH', addr + o, len(c), 3) + c)
    body = b''.join(recs)
    pat = b'MC1P' + struct.pack('<HHII', 2, len(recs), 0, zlib.crc32(body) & 0xFFFFFFFF) + body
    open(a.out, 'wb').write(pat)
    print(f'{a.out} : {len(pat)} o, {len(recs)} enregistrements')

if __name__ == '__main__':
    main()
