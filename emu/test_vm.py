#!/usr/bin/env python3
"""Validates the virtual machine with test_fw.c, without any Roland file."""
import struct, sys, time, zlib, tempfile
import mc101vm as V

def expected(n):
    s = 0
    for i in range(1, n + 1):
        while i != 1: i = 3 * i + 1 if i & 1 else i // 2; s += 1
    return s

FAIL = 0
def check(c, msg):
    global FAIL
    print(('OK    ' if c else 'FAILURE ') + msg); FAIL += not c

def boot(slice_):
    vm = V.VM(); vm.SLICE = slice_
    vm.mu.mem_write(0x60000000, open('test_fw.bin', 'rb').read()); vm.reset(0x60000000)
    return vm
res = lambda vm: dict(zip(('ticks', 'svc', 'irq', 'sum0', 'sum1', 'l0', 'l1', 'fbad', 'nest', 'stop'),
                          struct.unpack('<10I', vm.mem(0x20000000, 40))))
want = expected(300)
for sl in (2000, 7, 1):              # short slices: cuts in the middle of IT blocks
    vm = boot(sl); t = time.time(); n = 3_000_000 if sl > 100 else 600_000
    vm.after(150_000, lambda m: m.pending.add(16 + 3))
    vm.run(n); r = res(vm)
    check(r['sum0'] == want and r['sum1'] == want, f'slice {sl} : calculations of both tasks exact ({want})')
    check(r['fbad'] == 0, f'slice {sl} : FPU registers kept between tasks')
    check(abs(r['ticks'] - n // 10000) <= 2, f'slice {sl} : {r["ticks"]} SysTicks in {n} cycles')
    check(abs(r['svc'] - r['l0'] - r['l1']) <= 1 and r['svc'] > 0, f'slice {sl} : {r["svc"]} SVC')
    check(r['irq'] == 1 and r['nest'] == 2, f'slice {sl} : IRQs nested by priority')
    print(f'       {n / (time.time() - t) / 1e6:.2f} M instructions/s')
check(vm.lcd.lines() == ['MC-101 EMULATED!', 'LCD: OK!        '], f'screen: {vm.lcd.lines()}')
vm = boot(2000); vm.w32(0x20000024, 1); t = time.time(); vm.run(180_000_000)
check(res(vm)['ticks'] > 17000, f'WFI: 1 virtual second in {time.time() - t:.1f} s')

def pat(recs):
    b = b''.join(recs); return b'MC1P' + struct.pack('<HHII', 2, len(recs), 0, zlib.crc32(b)) + b
def tmp(d):
    f = tempfile.NamedTemporaryFile(suffix='.pat'); f.write(d); f.flush(); return f
vm = V.VM(); vm.mu.mem_write(0x60000000, b'ABCDEFGH')
wr = lambda crc: struct.pack('<IHHI', 0x60000000, 4, 0, crc) + b'wxyz'
cp = struct.pack('<IHHI', 0x60F80000, 4, 1, 0x60000004)
with tmp(pat([cp, wr(zlib.crc32(b'ABCD'))])) as f: vm.apply_pat(f.name)
check(vm.mem(0x60000000, 8) == b'wxyzEFGH' and vm.mem(0x60F80000, 4) == b'EFGH', '.PAT: Write and Copy')
with tmp(pat([cp, wr(0)])) as f:
    try: vm.apply_pat(f.name); ok = False
    except V.VMError: ok = True
check(ok, '.PAT: wrong CRC refused')
vm.mu.mem_write(0x60001000, bytes.fromhex('0020 0068'.replace(' ', '')))   # movs r0,#0 ; ldr r0,[r0]
vm.pc = 0x60001000; vm.mu.reg_write(V.UC_ARM_REG_SP, 0x20008000)
try: vm.run(100); m = ''
except V.VMError as e: m = str(e)
check('0x00000000 from 0x60001002' in m, f'crash reported: {m}')
sys.exit(1 if FAIL else 0)
