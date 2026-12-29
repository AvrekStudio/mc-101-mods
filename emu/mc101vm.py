#!/usr/bin/env python3
"""Virtual MC-101: core 0 (Cortex-M4F) in Unicorn, to test the mods.

Unlike the mods/*/emu_test.py benches, which call functions one by one,
this machine runs a whole program: interrupts, SysTick,
PendSV (task switching), SVC, 16x2 screen.

Unicorn executes the instructions but handles neither the NVIC nor Cortex-M
exception entry / return: this is done here (ARMv7-M rules, manual DDI 0403,
§ B1.5). Time is virtual: one instruction = CPI cycles, so durations are
approximate and the real processor load is not measured.

No Roland bytes here: the application is loaded from the private copy.
"""
import collections, struct, zlib
from unicorn import *
from unicorn.arm_const import *

APP_BASE, APP_SIZE = 0x60000000, 0x3565B0
APP_CRC = 0x513FC2D9                 # word +0x50 of the header of RPG69_C0A_up.bin 1.82
BOOT_HOOK = 0x1C                     # 4 bytes replaced by mc-101-boot
STOCK_HOOK = bytes([0x00, 0xF0, 0xBC, 0xF8])

# Core 0 regions. SDRAM: 32 MB cover every address seen so far in the
# official firmware (up to 0x6199_xxxx); the real size is not known.
RAM = [(0x01000000, 0x00400000),     # ITCM (sequencer map); core 1 seen at 0x0110_0000
       (0x20000000, 0x00080000),     # DTCM
       (0x60000000, 0x02000000),     # SDRAM
       (0xE0040000, 0x00010000)]     # CoreSight (the official firmware starts core 1 there, 0x0102_416A)
PERIPH, PERIPH_SZ = 0x40000000, 0x00200000
PBB, PBB_SZ = 0x42000000, 0x02000000     # peripheral bit-band alias (ARMv7-M)
SCS = 0xE000E000
DBG = 0xE0000000                     # ITM (traces) and DWT (cycle counter)
# ST7032 screen and system frequency: addresses from mc-101-boot (MPL-2.0),
# proven on the machine.
LCD_CH7, LCD_RS_BB, SYS_HZ_REG = 0x40022C00, 0x424C4374, 0x40026030
SYS_HZ = 180_000_000                 # read on the machine

THREAD_IDLE_PRI = 256                # "no active exception"
SVC, PENDSV, SYSTICK = 11, 14, 15
EXCP_SWI, EXCP_EXIT = 2, 8           # numbers returned by UC_HOOK_INTR


class VMError(Exception):
    pass


def parse_pat(data, name='.pat'):
    """Records of an MC1P .pat [(address, length, type, crc, data)]."""
    if data[:4] != b'MC1P':
        raise VMError(f'{name} : not an MC1P file')
    n, = struct.unpack_from('<H', data, 6)
    body = data[16:]
    if zlib.crc32(body) != struct.unpack_from('<I', data, 12)[0]:
        raise VMError(f'{name} : wrong file CRC')
    o, out = 0, []
    for _ in range(n):
        a, l, k = struct.unpack_from('<IHH', body, o); o += 8
        if k == 0:                                   # Write, original checked
            crc, = struct.unpack_from('<I', body, o); o += 4
            out.append((a, l, k, crc, body[o:o + l])); o += l
        elif k == 1:                                 # Copy from an address
            out.append((a, l, k, None, struct.unpack_from('<I', body, o)[0])); o += 4
        elif k == 2:                                 # Fill
            out.append((a, l, k, None, bytes([body[o]]) * l)); o += 4
        elif k == 3:                                 # WriteRaw
            out.append((a, l, k, None, body[o:o + l])); o += l
        else:
            raise VMError(f'{name}: type {k} unknown')
    if o != len(body):
        raise VMError(f'{name} : {len(body) - o} extra bytes')
    return out


class Lcd:
    """ST7032: 2 lines of 16 (40 bytes of memory per line)."""
    def __init__(s):
        s.ram = {0: bytearray(b' ' * 40), 0x40: bytearray(b' ' * 40)}
        s.cg = bytearray(64); s.addr = 0; s.in_cg = False; s.ext = 0; s.log = []
    def write(s, rs, b):
        if rs:
            if s.in_cg:
                s.cg[s.addr & 63] = b; s.addr = (s.addr + 1) & 63
            else:
                line, col = s.addr & 0x40, s.addr & 0x3F
                if col < 40: s.ram[line][col] = b
                s.addr = line | (col + 1) if col < 39 else line ^ 0x40
        elif b & 0x80: s.addr, s.in_cg = b & 0x7F, False
        elif b & 0x40:
            if not s.ext: s.addr, s.in_cg = b & 0x3F, True   # otherwise: icons, contrast
        elif b & 0x20: s.ext = b & 1                         # IS instruction set
        elif b == 1:
            for l in s.ram.values(): l[:] = b' ' * 40
            s.addr, s.in_cg = 0, False
        elif b & 0xFE == 2: s.addr, s.in_cg = 0, False
    def lines(s):
        """Visible text; redrawn characters (0..7) become "·"."""
        return [''.join(chr(c) if 32 <= c < 127 else '·' for c in s.ram[l][:16]) for l in (0, 0x40)]


class VM:
    CPI = 1                          # cycles counted per instruction
    SLICE = 2000                     # instructions between two interrupt checks
    EARLY = 50                       # see _run_slice
    SLICE_MASKED = 1                 # same when only BASEPRI / PRIMASK holds back an exception:
                                     # it must fire right after unmasking, otherwise a task
                                     # put to sleep by T-Kernel keeps popping its stack (really seen)

    def __init__(s):
        mu = s.mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        mu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M4)
        for a, n in RAM: mu.mem_map(a, n)
        mu.mmio_map(PERIPH, PERIPH_SZ, s._pr, None, s._pw, None)
        mu.mmio_map(PBB, PBB_SZ, s._bbr, None, s._bbw, None)
        mu.mmio_map(DBG, 0x3000, s._dbgr, None, s._dbgw, None)
        mu.mmio_map(SCS, 0x1000, s._scsr, None, s._scsw, None)
        s.cycles = 0; s.regs = {}; s.unknown = collections.Counter()
        s.rd, s.wr = {}, {}          # modelled peripherals: address -> function
        s.pending = set(); s.enabled = set(); s.prio = collections.Counter()
        s.active = []; s.vtor = 0; s.prigroup = 0; s.scs = {}
        s.st_ctrl = s.st_load = 0; s.st_next = None; s.st_flag = False
        s._ev = None; s._commit = s._replay = False; s.fault = None; s.calls = {}; s.timers = []; s.trace = collections.deque(maxlen=40); s.dma_dev = {}; s.ram_like = []       # (address, size): memory among the peripherals
        s.dbg = {}; s.itm = []; s.lcd = Lcd(); s.lcd_rs = 0
        s.regs[SYS_HZ_REG] = SYS_HZ
        s.rd[LCD_CH7 + 0x04] = lambda: 0x300                 # byte sent (bits 8 and 9)
        s.rd[LCD_CH7 + 0x18] = lambda: 0                     # transmit queue empty
        s.wr[LCD_CH7 + 0x08] = lambda v: s.lcd.write(s.lcd_rs, v & 0xFF)
        mu.hook_add(UC_HOOK_INTR, s._intr)
        mu.hook_add(UC_HOOK_MEM_INVALID, s._bad)

    # --- loading ---------------------------------------------------------------
    def load_app(s, path):
        img = bytearray(open(path, 'rb').read()[:APP_SIZE])
        ref = bytearray(img); ref[BOOT_HOOK:BOOT_HOOK + 4] = STOCK_HOOK
        if len(img) != APP_SIZE or zlib.crc32(ref) != APP_CRC:
            raise VMError(f'{path} : this is not application 1.82 (expected CRC {APP_CRC:08X})')
        s.mu.mem_write(APP_BASE, bytes(ref))
    def apply_pat(s, path):
        """Like mc-101-boot: every CRC is checked before writing."""
        ops = parse_pat(open(path, 'rb').read(), path)
        for a, l, k, crc, _ in ops:
            if k == 0 and zlib.crc32(s.mem(a, l)) != crc:
                raise VMError(f'{path} : unexpected original bytes at {a:#010x}')
        for a, l, k, _, d in ops: s.mu.mem_write(a, s.mem(d, l) if k == 1 else bytes(d))
        return len(ops)

    # --- handy access ------------------------------------------------------------
    def mem(s, a, n): return bytes(s.mu.mem_read(a, n))
    def u32(s, a): return struct.unpack('<I', s.mem(a, 4))[0]
    def w32(s, a, v): s.mu.mem_write(a, struct.pack('<I', v & 0xFFFFFFFF))
    def reg(s, r): return s.mu.reg_read(r)
    def watch(s, addr, fn):
        """fn(vm) every time addr is reached (without changing the flow)."""
        s.mu.hook_add(UC_HOOK_CODE, lambda uc, a, n, _: fn(s), begin=addr, end=addr)
    def irq(s, n): s.pending.add(16 + n)
    def after(s, cycles, fn):
        """fn(vm) in `cycles` virtual cycles (gestures, hardware answers)."""
        s.timers.append((s.cycles + cycles, len(s.timers), fn)); s.timers.sort(key=lambda t: t[:2])

    # --- peripherals ---------------------------------------------------------------
    # Register not modelled: behaves like memory, and the access is
    # counted with its calling address to know what to model next.
    def _ram(s, a): return any(b <= a < b + n for b, n in s.ram_like)
    def _pread(s, a):
        if a in s.rd: return s.rd[a]()
        if a != SYS_HZ_REG and a not in s.wr and not s._ram(a): s.unknown[('R', a, s.reg(UC_ARM_REG_PC))] += 1
        return s.regs.get(a, 0)
    def _pwrite(s, a, v):
        s.regs[a] = v
        if a in s.wr: s.wr[a](v)
        elif not s._ram(a): s.unknown[('W', a, s.reg(UC_ARM_REG_PC))] += 1
    def _pr(s, uc, off, size, _):
        a = PERIPH + off
        return s._pread(a & ~3) >> 8 * (a & 3) & (1 << 8 * size) - 1
    def _pw(s, uc, off, size, v, _):
        a = PERIPH + off
        if size < 4:
            sh = 8 * (a & 3); m = (1 << 8 * size) - 1 << sh
            v = s.regs.get(a & ~3, 0) & ~m | v << sh & m
        s._pwrite(a & ~3, v)
    def _bbr(s, uc, off, size, _):
        if PBB + off == LCD_RS_BB: return s.lcd_rs
        a = PERIPH + (off >> 5)
        return s._pread(a & ~3) >> (8 * (a & 3) + (off >> 2 & 7)) & 1
    def _bbw(s, uc, off, size, v, _):
        if PBB + off == LCD_RS_BB: s.lcd_rs = v & 1
        a = PERIPH + (off >> 5); bit = 1 << (8 * (a & 3) + (off >> 2 & 7)); a &= ~3
        s._pwrite(a, s.regs.get(a, 0) & ~bit | (bit if v & 1 else 0))

    def _dbgr(s, uc, off, size, _):
        if off == 0x1004: return s.cycles & 0xFFFFFFFF        # DWT_CYCCNT
        return 1 if off < 0x80 else s.dbg.get(off, 0)         # ITM port always ready
    def _dbgw(s, uc, off, size, v, _):
        s.dbg[off] = v
        if off < 0x80: s.itm.append((off // 4, v))

    # --- system block: NVIC, SysTick, SCB ---------------------------------------------
    def _scsr(s, uc, off, size, _):
        w = off & ~3; v = s.scs.get(w, 0)
        if w == 0x010:
            s._tick(); v = s.st_ctrl | (s.st_flag << 16); s.st_flag = False
        elif w == 0x014: v = s.st_load
        elif w == 0x018: v = max(0, s.st_next - s.cycles) if s.st_next else 0
        elif 0x100 <= w < 0x120 or 0x180 <= w < 0x1A0: v = s._bits(s.enabled, w & 0x1F)
        elif 0x200 <= w < 0x220 or 0x280 <= w < 0x2A0: v = s._bits(s.pending, w & 0x1F)
        elif 0x400 <= w < 0x500: v = sum(s.prio[16 + w - 0x400 + i] << 8 * i for i in range(4))
        elif 0xD18 <= w < 0xD24: v = sum(s.prio[4 + w - 0xD18 + i] << 8 * i for i in range(4))
        elif w == 0xD00: v = 0x410FC241                       # CPUID Cortex-M4 r0p1
        elif w == 0xD04:
            v = (s.active[-1] if s.active else 0) | (PENDSV in s.pending) << 28 | (SYSTICK in s.pending) << 26
        elif w == 0xD08: v = s.vtor
        elif w == 0xD0C: v = 0xFA050000 | s.prigroup << 8
        return v >> 8 * (off & 3) & (1 << 8 * size) - 1
    @staticmethod
    def _bits(st, byte): return sum(1 << b for b in range(32) if 16 + byte * 8 + b in st)
    def _scsw(s, uc, off, size, v, _):
        # Stopping Unicorn here leaves it BEFORE the instruction: it is replayed alone
        # (_run_slice), and the write takes effect on the 2nd pass. Priorities
        # are thus re-evaluated right after, as on the machine.
        if not s._commit:
            s._replay = True; uc.emu_stop(); return
        w = off & ~3
        irqs = {16 + (w & 0x1F) * 8 + 8 * (off & 3) + b for b in range(32) if v >> b & 1}
        if 0x400 <= off < 0x500:
            for i in range(size): s.prio[16 + off - 0x400 + i] = v >> 8 * i & 0xFF
        elif 0xD18 <= off < 0xD24:
            for i in range(size): s.prio[4 + off - 0xD18 + i] = v >> 8 * i & 0xFF
        elif 0x100 <= w < 0x120: s.enabled |= irqs
        elif 0x180 <= w < 0x1A0: s.enabled -= irqs
        elif 0x200 <= w < 0x220: s.pending |= irqs
        elif 0x280 <= w < 0x2A0: s.pending -= irqs
        elif w == 0x010:
            if v & 1 and not s.st_ctrl & 1: s.st_next = s.cycles + s.st_load + 1
            if not v & 1: s.st_next = None
            s.st_ctrl = v & 7
        elif w == 0x014: s.st_load = v & 0xFFFFFF
        elif w == 0x018:
            s.st_flag = False
            if s.st_ctrl & 1: s.st_next = s.cycles + s.st_load + 1
        elif w == 0xD04:
            if v & 1 << 28: s.pending.add(PENDSV)
            if v & 1 << 27: s.pending.discard(PENDSV)
            if v & 1 << 26: s.pending.add(SYSTICK)
            if v & 1 << 25: s.pending.discard(SYSTICK)
        elif w == 0xD08: s.vtor = v & ~0x7F
        elif w == 0xD0C:
            if v >> 16 == 0x05FA:
                s.prigroup = v >> 8 & 7
                if v & 4: s.fault = 'restart requested by the program (SYSRESETREQ)'
        elif w == 0xF00: s.pending.add(16 + (v & 0x1FF))
        else: s.scs[w] = v

    # --- exceptions -----------------------------------------------------------------
    def _group(s, p): return p >> s.prigroup + 1 if s.prigroup < 7 else 0
    def _cur_prio(s):
        """Execution priority (groups): active exceptions then BASEPRI / PRIMASK."""
        p = min([s._group(s.prio[n]) for n in s.active], default=THREAD_IDLE_PRI)
        b = s.reg(UC_ARM_REG_BASEPRI) & 0xFF
        if b: p = min(p, s._group(b))
        if s.reg(UC_ARM_REG_PRIMASK) & 1: p = min(p, 0)
        return -1 if s.reg(UC_ARM_REG_FAULTMASK) & 1 else p
    def _next(s):
        c = [n for n in s.pending if n < 16 or n in s.enabled]
        return min(c, key=lambda n: (s.prio[n], n)) if c else None
    def _enter(s, n):
        mu = s.mu; r = mu.reg_read
        ctrl = r(UC_ARM_REG_CONTROL); sp = r(UC_ARM_REG_SP); xpsr = r(UC_ARM_REG_XPSR)
        fp = ctrl >> 2 & 1                                    # FPCA: the task has used the FPU
        frame = struct.pack('<8I', *(r(x) & 0xFFFFFFFF for x in (
            UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R12, UC_ARM_REG_LR)),
            r(UC_ARM_REG_PC) & ~1, xpsr & ~0x200 | 1 << 24 | (sp & 4) << 7)
        if fp:
            frame += struct.pack('<18I', *(r(UC_ARM_REG_S0 + i) for i in range(16)), r(UC_ARM_REG_FPSCR), 0)
        nsp = sp - len(frame) & ~7
        mu.mem_write(nsp, frame)
        psp = not s.active and ctrl & 2
        lr = (0xFFFFFFF1 if s.active else 0xFFFFFFFD if psp else 0xFFFFFFF9) & ~(fp << 4)
        mu.reg_write(UC_ARM_REG_SP, nsp)
        s.active.append(n); s.pending.discard(n)
        mu.reg_write(UC_ARM_REG_XPSR, 1 << 24 | n)            # Handler mode, IT cleared
        mu.reg_write(UC_ARM_REG_CONTROL, ctrl & 1)            # main stack, FPCA = 0
        mu.reg_write(UC_ARM_REG_LR, lr)
        vec = s.u32(s.vtor + 4 * n)
        if not vec & 1: raise VMError(f'exception {n}: invalid vector {vec:#010x}')
        s.trace.append(('enter', n, s.pc, nsp, lr)); s.pc = vec & ~1
    def _leave(s, exc):
        mu = s.mu
        if not s.active: raise VMError(f'exception return outside an exception ({exc:#x})')
        s.active.pop()
        psp = exc & 0xC == 0xC; thread = bool(exc & 8); fp = not exc & 0x10
        if thread == bool(s.active): raise VMError(f'inconsistent exception return ({exc:#x})')
        sp = mu.reg_read(UC_ARM_REG_PSP if psp else UC_ARM_REG_SP)
        f = struct.unpack('<8I', s.mem(sp, 32)); size = 32
        if fp:
            v = struct.unpack('<17I', s.mem(sp + 32, 68)); size = 104
            for i in range(16): mu.reg_write(UC_ARM_REG_S0 + i, v[i])
            mu.reg_write(UC_ARM_REG_FPSCR, v[16])
        nsp = sp + size + (4 if f[7] & 0x200 else 0)
        mu.reg_write(UC_ARM_REG_PSP if psp else UC_ARM_REG_MSP, nsp)
        mu.reg_write(UC_ARM_REG_XPSR, f[7] & ~0x3FF | (s.active[-1] if s.active else 0))
        mu.reg_write(UC_ARM_REG_CONTROL, mu.reg_read(UC_ARM_REG_CONTROL) & 1 | (thread and psp) << 1 | fp << 2)
        for x, y in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R12, UC_ARM_REG_LR), f):
            mu.reg_write(x, y)
        s.pc = f[6] & ~1; s.trace.append(('exit', exc & 0xFF, s.pc, sp, 0))
    def _intr(s, uc, n, _):
        s._ev = (n, uc.reg_read(UC_ARM_REG_PC)); uc.emu_stop()
    def _bad(s, uc, kind, addr, size, v, _):
        s.fault = (f'invalid memory access {addr:#010x} from {uc.reg_read(UC_ARM_REG_PC):#010x} '
                   f'(return {uc.reg_read(UC_ARM_REG_LR):#010x})')
        return False

    # --- time and main loop --------------------------------------------------------------
    def _tick(s):
        while s.st_next is not None and s.cycles >= s.st_next:
            s.st_next += s.st_load + 1; s.st_flag = True
            if s.st_ctrl & 2: s.pending.add(SYSTICK)
    def _horizon(s):
        """Next known deadline, in cycles."""
        t = [x for x in (s.st_next, s.timers[0][0] if s.timers else None) if x is not None]
        return min(t, default=None)
    def reset(s, vectors):
        """Startup: stack and entry point read from the vector table."""
        s.vtor = vectors
        s.mu.reg_write(UC_ARM_REG_MSP, s.u32(vectors)); s.pc = s.u32(vectors + 4) & ~1
    def run(s, cycles=None, until=None):
        """Advances `cycles` virtual cycles, or until until(vm) is true."""
        mu = s.mu; end = None if cycles is None else s.cycles + cycles
        while end is None or s.cycles < end:
            if until and until(s): return True
            while s.timers and s.timers[0][0] <= s.cycles: s.timers.pop(0)[2](s)
            s._tick()
            n = s._next(); cur = s._cur_prio()
            if n is not None and s._group(s.prio[n]) < cur:
                mu.reg_write(UC_ARM_REG_PC, s.pc | 1); s._enter(n); n = None
            # Held back by an active exception: leaving that exception is what
            # releases it, and _run_slice already stops there: normal slice.
            act = min([s._group(s.prio[x]) for x in s.active], default=THREAD_IDLE_PRI)
            k = s.SLICE_MASKED if n is not None and s._group(s.prio[n]) < act else s.SLICE
            h = s._horizon()
            if h is not None: k = min(k, max(1, (h - s.cycles) // s.CPI))
            s._ev = None
            wfi = s._run_slice(k)
            if s.fault: raise VMError(s.fault)
            if s._ev:
                kind, pc = s._ev
                if kind == EXCP_SWI:
                    s.pending.add(SVC)
                    if s._group(s.prio[SVC]) >= s._cur_prio():
                        raise VMError(f'masked SVC at {pc:#010x} (HardFault on the machine)')
                elif kind == EXCP_EXIT: s._leave(pc | 1)
                else:
                    raise VMError(f'processor exception {kind} at {pc:#010x} (return {s.reg(UC_ARM_REG_LR):#010x})')
            elif wfi and s._next() is None:
                h = s._horizon()                              # sleep: jump to the deadline
                if h is None: raise VMError(f'WFI with nothing to wake up, at {s.pc:#010x}')
                s.cycles = max(s.cycles, h if end is None else min(h, end))
        return False
    def _start(s, k):
        try: s.mu.emu_start(s.pc | 1, 0xFFFFFFFE, count=k)
        except UcError as e:
            if not s.fault and not s._ev:
                s.fault = f'{e} at {s.reg(UC_ARM_REG_PC):#010x}'
        s.pc = s.reg(UC_ARM_REG_PC) & ~1
    def _run_slice(s, k):
        """Runs at most k instructions; true if stopped by a WFI."""
        s._replay = False
        s._start(k)
        if s._replay and not s.fault:
            s._commit = True; s._start(1); s._commit = False
        # Unicorn does not say how many instructions ran before an early
        # stop: at most EARLY are counted then.
        s.cycles += (min(k, s.EARLY) if s._replay or s._ev else k) * s.CPI
        if s._ev or s.fault or s._replay: return False
        return s.mem(s.pc - 2, 2) == b'\x30\xbf'              # WFI = 0xBF30
