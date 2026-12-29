#!/usr/bin/env python3
"""MC-101 virtuelle : cœur 0 (Cortex-M4F) dans Unicorn, pour tester les mods.

Contrairement aux bancs mods/*/emu_test.py, qui appellent des fonctions une à
une, cette machine déroule un programme entier : interruptions, SysTick,
PendSV (changement de tâche), SVC, écran 16x2.

Unicorn exécute les instructions mais ne gère ni le NVIC ni l'entrée / sortie
d'exception des Cortex-M : c'est fait ici (règles ARMv7-M, manuel DDI 0403,
§ B1.5). Le temps est virtuel : une instruction = CPI cycles, donc les durées
sont indicatives et la charge réelle du processeur n'est pas mesurée.

Aucun octet Roland ici : l'application est chargée depuis la copie privée.
"""
import collections, struct, zlib
from unicorn import *
from unicorn.arm_const import *

APP_BASE, APP_SIZE = 0x60000000, 0x3565B0
APP_CRC = 0x513FC2D9                 # mot +0x50 de l'en-tête de RPG69_C0A_up.bin 1.82
BOOT_HOOK = 0x1C                     # 4 octets remplacés par mc-101-boot
STOCK_HOOK = bytes([0x00, 0xF0, 0xBC, 0xF8])

# Régions du cœur 0. SDRAM : 32 Mo couvrent toutes les adresses déjà vues dans
# l'officiel (jusqu'à 0x6199_xxxx) ; la taille réelle n'est pas connue.
RAM = [(0x01000000, 0x00400000),     # ITCM (carte du séquenceur) ; cœur 1 vu en 0x0110_0000
       (0x20000000, 0x00080000),     # DTCM
       (0x60000000, 0x02000000),     # SDRAM
       (0xE0040000, 0x00010000)]     # CoreSight (l'officiel y lance le cœur 1, 0x0102_416A)
PERIPH, PERIPH_SZ = 0x40000000, 0x00200000
PBB, PBB_SZ = 0x42000000, 0x02000000     # alias bit à bit des périphériques (ARMv7-M)
SCS = 0xE000E000
DBG = 0xE0000000                     # ITM (traces) et DWT (compteur de cycles)
# Écran ST7032 et fréquence système : adresses de mc-101-boot (MPL-2.0),
# prouvées sur la machine.
LCD_CH7, LCD_RS_BB, SYS_HZ_REG = 0x40022C00, 0x424C4374, 0x40026030
SYS_HZ = 180_000_000                 # lu sur la machine

THREAD_IDLE_PRI = 256                # « aucune exception active »
SVC, PENDSV, SYSTICK = 11, 14, 15
EXCP_SWI, EXCP_EXIT = 2, 8           # numéros rendus par UC_HOOK_INTR


class VMError(Exception):
    pass


def parse_pat(data, name='.pat'):
    """Enregistrements d'un .pat MC1P [(adresse, longueur, type, crc, données)]."""
    if data[:4] != b'MC1P':
        raise VMError(f'{name} : pas un fichier MC1P')
    n, = struct.unpack_from('<H', data, 6)
    body = data[16:]
    if zlib.crc32(body) != struct.unpack_from('<I', data, 12)[0]:
        raise VMError(f'{name} : CRC du fichier faux')
    o, out = 0, []
    for _ in range(n):
        a, l, k = struct.unpack_from('<IHH', body, o); o += 8
        if k == 0:                                   # Write, original vérifié
            crc, = struct.unpack_from('<I', body, o); o += 4
            out.append((a, l, k, crc, body[o:o + l])); o += l
        elif k == 1:                                 # Copy depuis une adresse
            out.append((a, l, k, None, struct.unpack_from('<I', body, o)[0])); o += 4
        elif k == 2:                                 # Fill
            out.append((a, l, k, None, bytes([body[o]]) * l)); o += 4
        elif k == 3:                                 # WriteRaw
            out.append((a, l, k, None, body[o:o + l])); o += l
        else:
            raise VMError(f'{name} : type {k} inconnu')
    if o != len(body):
        raise VMError(f'{name} : {len(body) - o} octets en trop')
    return out


class Lcd:
    """ST7032 : 2 lignes de 16 (mémoire de 40 par ligne)."""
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
            if not s.ext: s.addr, s.in_cg = b & 0x3F, True   # sinon : icônes, contraste
        elif b & 0x20: s.ext = b & 1                         # jeu d'instructions IS
        elif b == 1:
            for l in s.ram.values(): l[:] = b' ' * 40
            s.addr, s.in_cg = 0, False
        elif b & 0xFE == 2: s.addr, s.in_cg = 0, False
    def lines(s):
        """Texte visible ; les caractères redessinés (0..7) deviennent « · »."""
        return [''.join(chr(c) if 32 <= c < 127 else '·' for c in s.ram[l][:16]) for l in (0, 0x40)]


class VM:
    CPI = 1                          # cycles comptés par instruction
    SLICE = 2000                     # instructions entre deux contrôles d'interruption
    EARLY = 50                       # voir _run_slice
    SLICE_MASKED = 1                 # idem quand seul BASEPRI / PRIMASK retient une exception :
                                     # elle doit partir juste après le démasquage, sinon une tâche
                                     # mise en attente par T-Kernel continue à dépiler (vu en vrai)

    def __init__(s):
        mu = s.mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        mu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M4)
        for a, n in RAM: mu.mem_map(a, n)
        mu.mmio_map(PERIPH, PERIPH_SZ, s._pr, None, s._pw, None)
        mu.mmio_map(PBB, PBB_SZ, s._bbr, None, s._bbw, None)
        mu.mmio_map(DBG, 0x3000, s._dbgr, None, s._dbgw, None)
        mu.mmio_map(SCS, 0x1000, s._scsr, None, s._scsw, None)
        s.cycles = 0; s.regs = {}; s.unknown = collections.Counter()
        s.rd, s.wr = {}, {}          # périphériques modélisés : adresse -> fonction
        s.pending = set(); s.enabled = set(); s.prio = collections.Counter()
        s.active = []; s.vtor = 0; s.prigroup = 0; s.scs = {}
        s.st_ctrl = s.st_load = 0; s.st_next = None; s.st_flag = False
        s._ev = None; s._commit = s._replay = False; s.fault = None; s.calls = {}; s.timers = []; s.trace = collections.deque(maxlen=40); s.dma_dev = {}; s.ram_like = []       # (adresse, taille) : mémoire parmi les périphériques
        s.dbg = {}; s.itm = []; s.lcd = Lcd(); s.lcd_rs = 0
        s.regs[SYS_HZ_REG] = SYS_HZ
        s.rd[LCD_CH7 + 0x04] = lambda: 0x300                 # octet parti (bits 8 et 9)
        s.rd[LCD_CH7 + 0x18] = lambda: 0                     # file d'envoi vide
        s.wr[LCD_CH7 + 0x08] = lambda v: s.lcd.write(s.lcd_rs, v & 0xFF)
        mu.hook_add(UC_HOOK_INTR, s._intr)
        mu.hook_add(UC_HOOK_MEM_INVALID, s._bad)

    # --- chargement ------------------------------------------------------------
    def load_app(s, path):
        img = bytearray(open(path, 'rb').read()[:APP_SIZE])
        ref = bytearray(img); ref[BOOT_HOOK:BOOT_HOOK + 4] = STOCK_HOOK
        if len(img) != APP_SIZE or zlib.crc32(ref) != APP_CRC:
            raise VMError(f'{path} : ce n\'est pas l\'application 1.82 (CRC attendu {APP_CRC:08X})')
        s.mu.mem_write(APP_BASE, bytes(ref))
    def apply_pat(s, path):
        """Comme mc-101-boot : tous les CRC sont vérifiés avant d'écrire."""
        ops = parse_pat(open(path, 'rb').read(), path)
        for a, l, k, crc, _ in ops:
            if k == 0 and zlib.crc32(s.mem(a, l)) != crc:
                raise VMError(f'{path} : octets d\'origine inattendus en {a:#010x}')
        for a, l, k, _, d in ops: s.mu.mem_write(a, s.mem(d, l) if k == 1 else bytes(d))
        return len(ops)

    # --- accès pratiques ---------------------------------------------------------
    def mem(s, a, n): return bytes(s.mu.mem_read(a, n))
    def u32(s, a): return struct.unpack('<I', s.mem(a, 4))[0]
    def w32(s, a, v): s.mu.mem_write(a, struct.pack('<I', v & 0xFFFFFFFF))
    def reg(s, r): return s.mu.reg_read(r)
    def watch(s, addr, fn):
        """fn(vm) à chaque passage en addr (sans modifier le déroulement)."""
        s.mu.hook_add(UC_HOOK_CODE, lambda uc, a, n, _: fn(s), begin=addr, end=addr)
    def irq(s, n): s.pending.add(16 + n)
    def after(s, cycles, fn):
        """fn(vm) dans `cycles` cycles virtuels (gestes, réponses du matériel)."""
        s.timers.append((s.cycles + cycles, len(s.timers), fn)); s.timers.sort(key=lambda t: t[:2])

    # --- périphériques -------------------------------------------------------------
    # Registre non modélisé : se comporte comme de la mémoire, et l'accès est
    # compté avec son adresse d'appel pour savoir quoi modéliser ensuite.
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
        return 1 if off < 0x80 else s.dbg.get(off, 0)         # port ITM toujours prêt
    def _dbgw(s, uc, off, size, v, _):
        s.dbg[off] = v
        if off < 0x80: s.itm.append((off // 4, v))

    # --- bloc système : NVIC, SysTick, SCB -------------------------------------------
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
        # Arrêter Unicorn ici le laisse AVANT l'instruction : on la rejoue seule
        # (_run_slice), et c'est au 2e passage que l'écriture prend effet. Les
        # priorités sont ainsi réévaluées juste après, comme sur la machine.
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
                if v & 4: s.fault = 'redémarrage demandé par le programme (SYSRESETREQ)'
        elif w == 0xF00: s.pending.add(16 + (v & 0x1FF))
        else: s.scs[w] = v

    # --- exceptions -----------------------------------------------------------------
    def _group(s, p): return p >> s.prigroup + 1 if s.prigroup < 7 else 0
    def _cur_prio(s):
        """Priorité d'exécution (groupes) : exceptions actives puis BASEPRI / PRIMASK."""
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
        fp = ctrl >> 2 & 1                                    # FPCA : la tâche a utilisé le FPU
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
        mu.reg_write(UC_ARM_REG_XPSR, 1 << 24 | n)            # mode Handler, IT effacé
        mu.reg_write(UC_ARM_REG_CONTROL, ctrl & 1)            # pile principale, FPCA = 0
        mu.reg_write(UC_ARM_REG_LR, lr)
        vec = s.u32(s.vtor + 4 * n)
        if not vec & 1: raise VMError(f'exception {n} : vecteur invalide {vec:#010x}')
        s.trace.append(('entre', n, s.pc, nsp, lr)); s.pc = vec & ~1
    def _leave(s, exc):
        mu = s.mu
        if not s.active: raise VMError(f'retour d\'exception hors exception ({exc:#x})')
        s.active.pop()
        psp = exc & 0xC == 0xC; thread = bool(exc & 8); fp = not exc & 0x10
        if thread == bool(s.active): raise VMError(f'retour d\'exception incohérent ({exc:#x})')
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
        s.pc = f[6] & ~1; s.trace.append(('sort', exc & 0xFF, s.pc, sp, 0))
    def _intr(s, uc, n, _):
        s._ev = (n, uc.reg_read(UC_ARM_REG_PC)); uc.emu_stop()
    def _bad(s, uc, kind, addr, size, v, _):
        s.fault = (f'accès mémoire invalide {addr:#010x} depuis {uc.reg_read(UC_ARM_REG_PC):#010x} '
                   f'(retour {uc.reg_read(UC_ARM_REG_LR):#010x})')
        return False

    # --- temps et boucle principale ----------------------------------------------------
    def _tick(s):
        while s.st_next is not None and s.cycles >= s.st_next:
            s.st_next += s.st_load + 1; s.st_flag = True
            if s.st_ctrl & 2: s.pending.add(SYSTICK)
    def _horizon(s):
        """Prochaine échéance connue, en cycles."""
        t = [x for x in (s.st_next, s.timers[0][0] if s.timers else None) if x is not None]
        return min(t, default=None)
    def reset(s, vectors):
        """Démarrage : pile et point d'entrée lus dans la table de vecteurs."""
        s.vtor = vectors
        s.mu.reg_write(UC_ARM_REG_MSP, s.u32(vectors)); s.pc = s.u32(vectors + 4) & ~1
    def run(s, cycles=None, until=None):
        """Avance de `cycles` cycles virtuels, ou jusqu'à until(vm) vrai."""
        mu = s.mu; end = None if cycles is None else s.cycles + cycles
        while end is None or s.cycles < end:
            if until and until(s): return True
            while s.timers and s.timers[0][0] <= s.cycles: s.timers.pop(0)[2](s)
            s._tick()
            n = s._next(); cur = s._cur_prio()
            if n is not None and s._group(s.prio[n]) < cur:
                mu.reg_write(UC_ARM_REG_PC, s.pc | 1); s._enter(n); n = None
            # Retenue par une exception active, c'est la sortie de celle-ci qui la
            # libère, et _run_slice s'y arrête déjà : tranche normale.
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
                        raise VMError(f'SVC masqué en {pc:#010x} (HardFault sur la machine)')
                elif kind == EXCP_EXIT: s._leave(pc | 1)
                else:
                    raise VMError(f'exception processeur {kind} en {pc:#010x} (retour {s.reg(UC_ARM_REG_LR):#010x})')
            elif wfi and s._next() is None:
                h = s._horizon()                              # sommeil : saut à l'échéance
                if h is None: raise VMError(f'WFI sans rien pour réveiller, en {s.pc:#010x}')
                s.cycles = max(s.cycles, h if end is None else min(h, end))
        return False
    def _start(s, k):
        try: s.mu.emu_start(s.pc | 1, 0xFFFFFFFE, count=k)
        except UcError as e:
            if not s.fault and not s._ev:
                s.fault = f'{e} en {s.reg(UC_ARM_REG_PC):#010x}'
        s.pc = s.reg(UC_ARM_REG_PC) & ~1
    def _run_slice(s, k):
        """Exécute au plus k instructions ; vrai si l'arrêt vient d'un WFI."""
        s._replay = False
        s._start(k)
        if s._replay and not s.fault:
            s._commit = True; s._start(1); s._commit = False
        # Unicorn ne dit pas combien d'instructions ont tourné avant un arrêt
        # anticipé : on compte alors au plus EARLY.
        s.cycles += (min(k, s.EARLY) if s._replay or s._ev else k) * s.CPI
        if s._ev or s.fault or s._replay: return False
        return s.mem(s.pc - 2, 2) == b'\x30\xbf'              # WFI = 0xBF30
