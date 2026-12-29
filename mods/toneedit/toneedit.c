/*
 * TONEEDIT.PAT base: per-track ARP and CHORD in the TONE EDIT menu
 * (MC-101 v1.82 + MC-107).
 * Addresses in the official firmware come from the disassembly of the private
 * copy (Roland CRC 513FC2D9), see docs/SEQUENCER_MAP.md (Interface). Hooks and
 * Writes are placed by build.py (checked by CRC); no Roland bytes here.
 *
 * Principle:
 *  - TONE EDIT menu (screen 47): its table of 4 entries {name, screen} is
 *    replaced by ours (7 entries, + ARP, CHORD and SIDECHAIN);
 *  - ARP and CHORD open the generic list screen of NOTE SETTING (screen
 *    40) with ONE page only, ours; NOTE SETTING opened normally keeps
 *    only its PAD EDIT page (the native ARP is removed);
 *  - the settings are stored in the 128 parameters of the 16 pad chords
 *    (group 6, public ids 0x343..0x3C2, saved with the project by Roland,
 *    useless once CHORD mode is removed): 16 slots per track. Their name,
 *    range and displayed text are served by a copy of the function
 *    table (vtable) of the group 6 object, where 4 entries are replaced;
 *  - a "mirror" copy of the settings, at the fixed address 0x60FF_0000
 *    (te_shared.h), is read by ARP.PAT and CHORD.PAT;
 *  - removed: CHORD mode of the NOTE button, ARP when holding NOTE.
 */
#include <stdint.h>
#include "te_shared.h"

__attribute__((section(".shared"))) te_shared_t te_shared;

/* ---- official functions (Thumb addresses, |1) -------------------------- */
/* Parameter engine: read 0x6009_CB2C(group, id, -1, 0), write
 * 0x6009_CB9C(group, id, value, -1, [sp] 0) (calls checked in ARP.PAT
 * and ACCORD.PAT; param (3, 0) = selected track). */
typedef int  (*get_param_t)(int, int, int, int);
typedef void (*set_param_t)(int, int, int, int, int);
#define fw_get_param ((get_param_t)0x6009CB2D)
#define fw_set_param ((set_param_t)0x6009CB9D)
/* Screen request 0x6001_D7F8(id) (writes the id to 0x602C_AD64). */
typedef void (*screen_t)(int);
#define fw_screen ((screen_t)0x6001D7F9)
/* Generic list with tabs: 0x6006_DB94(widget, pages, number of pages)
 * (pages at +0x74, count at +0x78 of the widget, total of lines at +0xD0). */
typedef void (*pages_t)(void *, const void *, int);
#define fw_set_pages ((pages_t)0x6006DB95)
/* Pad mode 0x6003_5364(obj, mode): 3 = NOTE, 4 = CHORD (screen state 55). */
typedef void (*padmode_t)(void *, int);
#define fw_padmode ((padmode_t)0x60035365)
/* Native ARP ON/OFF: 0x6009_9ED8(pads, on), pads object 0x6039_38F0
 * (literal 0x6003_64E0, call from the ARP screen at 0x6003_6326). */
typedef void (*arp_sw_t)(void *, int);
#define fw_arp_sw ((arp_sw_t)0x60099ED9)
#define PADS      ((void *)0x603938F0)
/* Current index of the TONE EDIT menu (read by the drawing 0x6006_BFEC and ENTER
 * 0x6006_C104). */
#define MENU_IDX  (*(volatile int32_t *)0x602D15AC)
/* Table of parameter objects per group: 0x602C_ADC8[group] (288
 * groups; dispatch checked in 0x6003_8040..0x6003_8564). Each object
 * starts with a vtable pointer. */
#define GROUPS    ((void ***)0x602CADC8)

/* Vtable entries of a parameter object (checked on the vtable of
 * group 3, 0x6029_8C2C, and of group 6, 0x6029_C564: write 0x6007_7034,
 * range 0x6007_70D0, name 0x6007_6E50, text 0x6007_6EA8; and the calls of the
 * manager 0x602C_ADC4):
 *  +0x18 write(obj, id, value, part)
 *  +0x1C range(obj, id, int *min, int *max, part)
 *  +0x20 name(obj, char *out, id)                    (0x6003_804C)
 *  +0x2C text of the value(obj, char *out, id, value, [sp] part)
 *        (0x6003_80D0; +0x30, +0x34, +0x90, +0x94 lead to it) */
#define VT_SET   (0x18 / 4)
#define VT_RANGE (0x1C / 4)
#define VT_NAME  (0x20 / 4)
#define VT_TEXT  (0x2C / 4)
#define VT_GET   (0x08 / 4)            /* +0x08 read(obj, id, part) (0x6003_839C) */
#define VT_WORDS 64

typedef void (*vset_t)(void *, int, int, int);
typedef void (*vrange_t)(void *, int, int *, int *, int);
typedef void (*vname_t)(void *, char *, int);
typedef void (*vtext_t)(void *, char *, int, int, int);

static void *te_vt[VT_WORDS];
typedef int  (*vget_t)(void *, int, int);
static vget_t   o_get;
static vset_t   o_set;
static vrange_t o_range;
static vname_t  o_name;
static vtext_t  o_text;

/* ---- storage slots ----------------------------------------------------------- */
/* The 128 notes of the 16 pad chords are in GROUP 6 (object
 * 0x60A8_FA04 = 0x602C_ADC8[6], vtable 0x6029_C564), not in group 3 (which
 * only serves ids 0..0xCF: base +0x88 = 0, count +0x6C = 208). Checked:
 *  - read 0x6007_6FA4 / write 0x6007_7034 of group 6: internal id
 *    0..130 (count +0x6C = 0x83), storage slot = id + 0x343 in block
 *    4 (+0x24 of the object), the same one read when chord pads are played,
 *    0x6009_9F04 (0x343 + 8 × chord + i, block 4);
 *  - public id -> internal id: vtable +0xA8 = 0x6007_6F9C (id - 0x343), applied
 *    by the engine 0x6009_CB2C / CB9C (0x6003_8374); the screen lists
 *    and the manager 0x602C_ADC4 work with INTERNAL ids.
 * So: engine = (6, PID), screen lines and vtable = (6, IID). */
#define GRP      6
#define PID0     0x343            /* "CHORDSET1 Note1" (name table 0x601E_5FE0) */
#define NSLOT    16               /* 16 chords × 8 notes = 128 = 8 tracks × 16 */
#define IID(t, k) (NSLOT * (t) + (k))
#define PID(t, k) (PID0 + IID(t, k))
enum { K_MAGIC, K_ARP, K_MOTIF, K_VAR, K_OCT, K_HOLD, K_GATE,
       K_CHORD, K_KEY, K_SCALE, K_TYPE, K_SPREAD,
       K_SC, K_SCDEPTH, K_SCATT, K_SCREL, K_N };       /* sidechain */
/* Slot K_SC: SC_OFF or SC_OFF + 1 (ON). Any other value: the 4 sidechain
 * settings take their default values there, without
 * touching those of ARP and CHORD (SLOT_MAGIC unchanged). */
#define SC_OFF   100
#define SLOT_MAGIC 0x5A

static const int8_t k_min[K_N] = { 0, 0, 0,  0, 0, 0,  10, 0,  0,  0,  0,  0, SC_OFF, 0, 0, 1 };
static const int8_t k_max[K_N] = { 127, 1, 9, 11, 6, 1, 100, 1, 11, 33, 8, 52, SC_OFF + 1, 20, 10, 100 };
static const int8_t k_def[K_N] = { SLOT_MAGIC, 0, 0, 3, 3, 0, 50, 0, 0, 2, 0, 1, SC_OFF, 16, 0, 20 };
static const char *const k_name[K_N] = {
    "Init", "Arp", "Motif", "Variation", "Octave", "Hold", "Gate",
    "Chord", "Key", "Scale", "Type", "Spread",
    "Sidechain", "Depth", "Attack", "Release" };

static const char *const motif_s[10] = { "UP", "DOWN", "UP&DOWN", "RANDOM",
    "NOTE ORDER", "GLISSANDO", "CHORD", "AUTO1", "AUTO2", "PHRASE" };
static const char *const var_s[12] = { "1/4", "1/8", "1/4T", "1/16", "1/8T",
    "1/32", "1/4x2", "1/8x2", "1/4Tx2", "1/16x2", "1/8Tx2", "1/32x2" };
static const char *const note_s[12] = { "C", "C#", "D", "D#", "E", "F", "F#",
    "G", "G#", "A", "A#", "B" };
/* Scales of the Chord Designer, in the order of the list in the Roland supplement
 * ("List of scales (when KEY is C)", MC-101_update_eng09 p. 19): mask of the
 * 12 semitones starting from C (bit 0 = C). */
static const char *const scale_s[34] = { "Chromatic", "Minor", "Major",
    "Dorian", "Phrygian", "Lydian", "Mixolydian", "Locrian", "MinPenta",
    "MinBlues", "BebopMin", "HarmMinor", "MelMinor", "MajPenta", "MajBlues",
    "BebopMaj", "Altered", "WholeTone", "Dim W-H", "Dim H-W", "GypsyMin",
    "Romanian", "Spanish8", "Bhairav", "Marva", "Purvi", "Todi", "Arabic",
    "Egyptian", "Chinese", "Pelog", "Hirajoshi", "Miyako", "Ryukyu" };
static const uint16_t scale_m[34] = { 0xFFF, 0x5AD, 0xAB5, 0x6AD, 0x5AB,
    0xAD5, 0x6B5, 0x56B, 0x4A9, 0x4E9, 0x6BD, 0x9AD, 0xAAD, 0x295, 0x29D,
    0xBB5, 0x55B, 0x555, 0xB6D, 0x6DB, 0x9CD, 0x6CD, 0x57B, 0x9B3, 0xAD3,
    0x9D3, 0x9CB, 0x575, 0x4A5, 0x8D1, 0x18B, 0x18D, 0x1A3, 0x8B1 };
/* SPREAD: degrees after the root, coded 0xabc (0 = no
 * note). First 8 simple shapes of 2 or 3 notes (1-3-5, 1-2-5...: the Digitone II
 * manual, p. 26, shows those two), then the 45 four-note shapes of the
 * Chord Designer (table 0x6021_EC0C, 32 bytes per entry). */
#define N_SPREAD 53
static const uint16_t spread_d[N_SPREAD] = {
    0x500, 0x350, 0x250, 0x450, 0x360, 0x370, 0x580, 0x590,
    0x234, 0x235, 0x236, 0x237, 0x238, 0x245, 0x246, 0x247, 0x248, 0x256,
    0x257, 0x258, 0x267, 0x268, 0x278, 0x345, 0x346, 0x347, 0x348, 0x349,
    0x356, 0x357, 0x358, 0x359, 0x367, 0x368, 0x369, 0x378, 0x379, 0x456,
    0x457, 0x458, 0x459, 0x467, 0x468, 0x469, 0x478, 0x479, 0x567, 0x568,
    0x569, 0x578, 0x579, 0x678, 0x679 };
/* TYPE, when SCALE = Chromatic: semitones, coded 0xabc as above. */
#define N_TYPE 9
static const char *const type_s[N_TYPE] = { "MAJ", "MIN", "SUS2", "SUS4",
    "7TH", "MIN7", "MAJ7", "DIM", "AUG" };
static const uint16_t type_d[N_TYPE] = { 0x470, 0x370, 0x270, 0x570,
    0x47A, 0x37A, 0x47B, 0x360, 0x480 };

static void scpy(char *d, const char *s) { while ((*d++ = *s++)) ; }
static void scat(char *d, const char *s) { while (*d) d++; scpy(d, s); }
static void sint(char *d, int v, int plus)
{
    char b[8]; int n = 0;
    if (v < 0) { *d++ = '-'; v = -v; } else if (plus && v > 0) *d++ = '+';
    do { b[n++] = (char)('0' + v % 10); v /= 10; } while (v);
    while (n) *d++ = b[--n];
    *d = 0;
}

/* ---- mirror ------------------------------------------------------------------ */
/* Chord of a note: intervals in semitones from the note played, which is
 * always the root; returns the number of notes. pc = pitch 0..11 of the
 * note (0 = C). SCALE = Chromatic: the TYPE chord, the same everywhere. Otherwise
 * degree n = n-th note going up the KEY + SCALE scale from the note played;
 * a note outside the scale counts as degree 1, the others stay inside. */
int te_chord_calc(int key, int scale, int spread, int type, int pc, int8_t *iv)
{
    int n = 1, deg = 1, up = 0;
    if (scale < 0 || scale > 33) scale = 2;
    if (spread < 0 || spread >= N_SPREAD) spread = 1;
    if (type < 0 || type >= N_TYPE) type = 0;
    int d = scale ? spread_d[spread] : type_d[type];
    iv[0] = 0;
    for (int sh = 8; sh >= 0; sh -= 4) {
        int x = d >> sh & 15;
        if (!x) break;
        if (!scale) up = x;
        else while (deg < x)                      /* rising degrees: keep going up */
            deg += scale_m[scale] >> ((pc + ++up - key + 12) % 12) & 1;
        iv[n++] = (int8_t)up;
    }
    return n;
}

static void mirror_one(int t, int k, int v)
{
    te_shared_t *s = &te_shared;
    switch (k) {
    case K_ARP:   s->arp_on[t] = (int8_t)(v != 0); break;
    case K_MOTIF: s->motif[t] = (int8_t)v; break;
    case K_VAR:   s->var[t] = (int8_t)v; break;
    case K_OCT:   s->oct[t] = (int8_t)(v - 3); break;
    case K_HOLD:  s->hold[t] = (int8_t)(v != 0); break;
    case K_GATE:  s->gate[t] = (int8_t)v; break;
    case K_CHORD: s->ch_on[t] = (int8_t)(v != 0); break;
    default: break;
    }
    s->gen++;
}

static int8_t val[TE_NTRK][K_N];       /* known values (for the chord) */

static int8_t items_trk = -1;          /* track shown by the ARP, CHORD, SIDECHAIN pages */
static void chord_line(int t);

/* Table of the 12 chords of the track (one per pitch). Rebuilt only if one of
 * its settings has changed: reload_one comes through here all the time. */
static void chord_update(int t)
{
    static int8_t seen[TE_NTRK][5];
    const int8_t *v = val[t];
    int8_t *o = seen[t];
    if (o[4] && o[0] == v[K_KEY] && o[1] == v[K_SCALE] && o[2] == v[K_TYPE] && o[3] == v[K_SPREAD]) return;
    o[0] = v[K_KEY]; o[1] = v[K_SCALE]; o[2] = v[K_TYPE]; o[3] = v[K_SPREAD]; o[4] = 1;
    for (int pc = 0; pc < 12; pc++) {
        int8_t iv[TE_NCH];
        int n = te_chord_calc(o[0], o[1], o[3], o[2], pc, iv);
        for (int j = 0; j < n; j++) te_shared.ch_iv[t][pc][j] = iv[j];
        te_shared.ch_n[t] = (int8_t)n;            /* same count for all 12 */
    }
    if (t == items_trk) chord_line(t);
}

/* MASTER track: its 16 slots have another meaning, told by slot 0. */
#define M_MAGIC  0x4D
enum { M_SCALE = 1, M_KEY, M_STYLE, M_SPEED, M_T1, M_N = M_T1 + TE_NTRK };
static const int8_t m_max[M_N] = { 127, 33, 11, 1, 4, 1, 1, 1, 1, 1, 1, 1, 1 };
static const char *const m_name[M_T1] = { "Init", "Scale", "Key", "Note Style", "Speed" };
static const char *const m_speed_s[5] = { "1", "1/2", "1/4", "1/8", "1/16" };

/* HARMONIZER track: same principle, another mark. */
#define H_MAGIC  0x48
enum { H_MODE = 1, H_OCT, H_T1, H_N = H_T1 + TE_NTRK };
static const int8_t h_max[H_N] = { 127, 1, 2, 1, 1, 1, 1, 1, 1, 1, 1 };
static const char *const h_name[H_T1] = { "Init", "Mode", "Max Octave" };

/* The 2 special tracks: SP_M = MASTER, SP_H = HARMONIZER. */
enum { SP_M, SP_H, SP_NB };
static volatile int8_t sp_trk[SP_NB] = { -1, -1 };          /* their track, -1 = none */
static volatile int8_t sp_val[SP_NB][M_N];                  /* their settings */
static const uint8_t sp_n[SP_NB] = { M_N, H_N }, sp_t1[SP_NB] = { M_T1, H_T1 };
static const uint8_t sp_magic[SP_NB] = { M_MAGIC, H_MAGIC };
static const int8_t *const sp_max[SP_NB] = { m_max, h_max };
#define master   sp_trk[SP_M]
#define mval     sp_val[SP_M]
#define harm     sp_trk[SP_H]
#define hval     sp_val[SP_H]
static int sp_of(int t) { return t < 0 ? -1 : t == master ? SP_M : t == harm ? SP_H : -1; }

static void store(int t, int k, int v)
{
    if (t < 0 || t >= TE_NTRK || k < 0 || k >= K_N) return;
    if (v < k_min[k]) v = k_min[k];
    if (v > k_max[k]) v = k_max[k];
    val[t][k] = (int8_t)v;
    mirror_one(t, k, v);
    if (k >= K_KEY && k <= K_SPREAD) chord_update(t);
}

#define fw_trk_type  ((int8_t (*)(int))0x0102CAFD)      /* 0 = tone, 1 = drum, -1 = empty */

/* Drum track: it uses neither ARP, nor CHORD, nor SIDECHAIN;
 * its 16 slots say which pads trigger the sidechain (slot n = pad n + 1).
 * PS_OFF and PS_ON are outside the ranges of a tone track and different from
 * SLOT_MAGIC: a track that changes type gets its default values back. */
#define PS_OFF   110
#define PS_ON    111
static volatile uint16_t pad_src[TE_NTRK];              /* bit n = pad n + 1 */

/* Muted pads: hold the track + pad ("Mute Pad:9"). Observed in the
 * emulator: 0x6009_CB9C(7, 0x3E6 + pad, 0/1, track, 0), call 0x6009_C78C. During
 * playback, the official firmware already stops sending the notes of a muted pad;
 * this mask is for pads hit by hand. Read again every 50 ms (te_ui_tick), only
 * where a source is chosen. */
#define PAD_MUTE(p) (0x3E6 + (p))
static volatile uint16_t pad_mute[TE_NTRK];

static int is_drum(int t) { return fw_trk_type(t) == 1; }

static void pad_store(int t, int pad, int v)
{
    if (v == PS_ON) pad_src[t] |= (uint16_t)(1u << pad);
    else            pad_src[t] &= (uint16_t)~(1u << pad);
}

static void mutes_read(void)
{
    for (int t = 0; t < TE_NTRK; t++) {
        uint16_t m = 0;
        for (int p = 0; p < NSLOT; p++)
            if ((pad_src[t] >> p & 1) && fw_get_param(7, PAD_MUTE(p), t, 0) == 1) m |= (uint16_t)(1u << p);
        pad_mute[t] = m;
    }
}

static int slot(int t, int k)          /* setting read back, or default if out of range */
{
    int v = fw_get_param(GRP, PID(t, k), -1, 0);
    return (v < k_min[k] || v > k_max[k]) ? k_def[k] : v;
}

static int sc_known(int t)             /* sidechain already set in this project? */
{
    int v = fw_get_param(GRP, PID(t, K_SC), -1, 0);
    return v == SC_OFF || v == SC_OFF + 1;
}

/* Reads the 8 tracks again. A track whose slot 0 is not SLOT_MAGIC (new
 * project, or made without the mod) takes the default values in the mirror, without
 * writing anything: its slots are only written when the page is opened (init_track),
 * so as not to send ~100 writes at once to the parameter engine. */
static int raw_sp(int t)               /* SP_M, SP_H or -1, read from the project */
{
    int v = fw_trk_type(t) == 0 ? fw_get_param(GRP, PID(t, K_MAGIC), -1, 0) : -1;
    return v == M_MAGIC ? SP_M : v == H_MAGIC ? SP_H : -1;
}

static void reload_one(int t)
{
    if (is_drum(t)) {
        for (int i = 0; i < SP_NB; i++) if (sp_trk[i] == t) sp_trk[i] = -1;
        uint16_t m = 0;                             /* written in one go: read by other tasks */
        for (int p = 0; p < NSLOT; p++)
            if (fw_get_param(GRP, PID(t, p), -1, 0) == PS_ON) m |= (uint16_t)(1u << p);
        pad_src[t] = m;
        for (int k = 1; k < K_N; k++) store(t, k, k_def[k]);
        return;
    }
    pad_src[t] = 0;
    int sp = raw_sp(t);
    if (sp >= 0 && (sp_trk[sp] < 0 || sp_trk[sp] == t)) {
        for (int k = 1; k < K_N; k++) store(t, k, k_def[k]);
        for (int k = 1; k < sp_n[sp]; k++) {
            int v = fw_get_param(GRP, PID(t, k), -1, 0);
            sp_val[sp][k] = (int8_t)(v < 0 || v > sp_max[sp][k] ? 0 : v);
        }
        if (sp_trk[!sp] == t) sp_trk[!sp] = -1;
        sp_trk[sp] = (int8_t)t;
        return;
    }
    for (int i = 0; i < SP_NB; i++) if (sp_trk[i] == t) sp_trk[i] = -1;
    int init = fw_get_param(GRP, PID(t, K_MAGIC), -1, 0) != SLOT_MAGIC;
    int sc = init || !sc_known(t);
    for (int k = 1; k < K_N; k++)
        store(t, k, (k >= K_SC ? sc : init) ? k_def[k] : slot(t, k));
    chord_update(t);
}

static int te_out(void *q, void *msg);
static void reload_all(void)
{
    for (int t = 0; t < TE_NTRK; t++) reload_one(t);
    te_shared.out = te_out;
    te_shared.magic = TE_MAGIC;
}

/* Writes the default values of a track never set before (16 writes, or). */
static void init_track(int t)
{
    if (fw_trk_type(t) != 0 || raw_sp(t) >= 0) return;   /* the slots of a drum track are its pads */
    int old = fw_get_param(GRP, PID(t, K_MAGIC), -1, 0) == SLOT_MAGIC;
    if (old && sc_known(t)) return;
    for (int k = old ? K_SC : 1; k < K_N; k++) {
        fw_set_param(GRP, PID(t, k), k_def[k], -1, 0);
        store(t, k, k_def[k]);
    }
    if (!old) fw_set_param(GRP, PID(t, K_MAGIC), SLOT_MAGIC, -1, 0);
}

/* Drum track, when PAD EDIT opens: slots never set yet go to OFF. */
static void init_pads(int t)
{
    for (int p = 0; p < NSLOT; p++) {
        int v = fw_get_param(GRP, PID(t, p), -1, 0);
        if (v != PS_OFF && v != PS_ON) fw_set_param(GRP, PID(t, p), PS_OFF, -1, 0);
    }
}

static uint8_t quiet;                  /* passes without reading back after a write */
static uint8_t quiet_ui, reload_t;     /* same for te_ui_tick (50 ms steps); track to read again */

/* ---- vtable of group 6 (internal ids) --------------------------------------------------- */
static int ours(int id, int *t, int *k)
{
    int r = id;
    if (r < 0 || r >= NSLOT * TE_NTRK) return 0;
    *t = r / NSLOT; *k = r % NSLOT;
    return *k < K_N && (*k > K_MAGIC || is_drum(*t));
}

/* EUCL EDIT: lines with id EC_ID0 + setting, beyond Roland's 131 ids;
 * read and written in the clip (see "Euclidean engine" below). */
#define EC_ID0   0x100
enum { EC_ON, EC_P1, EC_R1, EC_P2, EC_R2, EC_RALL, EC_OP, EC_LEN, EC_VEL, EC_N };
static int  ec_ui_get(int k);
static void ec_ui_set(int k, int v);
static const int8_t ec_min[EC_N] = { 0, 0, -63, 0, -63, -63, 0, 0, 1 };
static const int8_t ec_max[EC_N] = { 1, 64, 63, 64, 63, 63, 3, 64, 127 };
static const char *const ec_name[EC_N] = { "Eucl", "Pulse 1", "Rotate 1", "Pulse 2", "Rotate 2", "Rotate All", "Operator", "Length", "Velocity" };
static const char *const ec_op_s[4] = { "OR", "XOR", "AND", "SUB" };
static int is_ec(int id) { return id >= EC_ID0 && id < EC_ID0 + EC_N; }

static int v_get(void *o, int id, int part)
{
    return is_ec(id) ? ec_ui_get(id - EC_ID0) : o_get(o, id, part);
}

static void v_set(void *o, int id, int v, int part)
{
    int t, k;
    if (is_ec(id)) { ec_ui_set(id - EC_ID0, v); return; }
    o_set(o, id, v, part);
    if (ours(id, &t, &k)) { int sp = sp_of(t); if (sp >= 0) { if (k < sp_n[sp]) sp_val[sp][k] = (int8_t)v; } else if (is_drum(t)) pad_store(t, k, v); else store(t, k, v); quiet = 4; quiet_ui = 10; }
}

static void v_range(void *o, int id, int *mn, int *mx, int part)
{
    int t, k;
    if (is_ec(id)) { *mn = ec_min[id - EC_ID0]; *mx = ec_max[id - EC_ID0]; return; }
    if (!ours(id, &t, &k)) { o_range(o, id, mn, mx, part); return; }
    int sp = sp_of(t);
    if (sp >= 0) { *mn = 0; *mx = k < sp_n[sp] ? sp_max[sp][k] : 0; return; }
    if (is_drum(t)) { *mn = PS_OFF; *mx = PS_ON; return; }
    *mn = k_min[k]; *mx = k_max[k];
}

static void v_name(void *o, char *out, int id)
{
    int t, k;
    if (is_ec(id)) { scpy(out, ec_name[id - EC_ID0]); return; }
    if (!ours(id, &t, &k)) { o_name(o, out, id); return; }
    int sp = sp_of(t);
    if (sp >= 0 && k >= sp_t1[sp]) { scpy(out, "Track "); sint(out + 6, k - sp_t1[sp] + 1, 0); return; }
    scpy(out, sp == SP_M ? m_name[k] : sp == SP_H ? h_name[k] : is_drum(t) ? "SidechainSrc" : k_name[k]);
}

static void v_text(void *o, char *out, int id, int v, int part)
{
    int t, k;
    if (is_ec(id)) {
        k = id - EC_ID0;
        if (k == EC_ON) scpy(out, v ? "ON" : "OFF");
        else if (k == EC_OP) scpy(out, ec_op_s[v & 3]);
        else if (k == EC_LEN && !v) scpy(out, "CLIP");
        else sint(out, v, ec_min[k] < 0);
        return;
    }
    if (!ours(id, &t, &k)) { o_text(o, out, id, v, part); return; }
    int sp = sp_of(t);
    if (sp >= 0) {
        if (k >= sp_n[sp] || v < 0 || v > sp_max[sp][k]) scpy(out, "---");
        else if (sp == SP_H && k == H_OCT) sint(out, v, 0);
        else if (sp == SP_H && k == H_MODE) scpy(out, v ? "DEGREE" : "NEAR");
        else if (k >= sp_t1[sp]) scpy(out, v ? "ON" : "OFF");
        else scpy(out, k == M_SCALE ? scale_s[v] : k == M_KEY ? note_s[v] : k == M_STYLE ? (v ? "FREE" : "LATCH")
                     : m_speed_s[v]);
        return;
    }
    if (is_drum(t)) { scpy(out, v == PS_ON ? "ON" : "OFF"); return; }
    if (v < k_min[k] || v > k_max[k]) { scpy(out, "---"); return; }
    switch (k) {
    case K_ARP: case K_HOLD: case K_CHORD: scpy(out, v ? "ON" : "OFF"); break;
    case K_MOTIF:  scpy(out, motif_s[v]); break;
    case K_VAR:    scpy(out, var_s[v]); break;
    case K_OCT:    sint(out, v - 3, 1); break;
    case K_GATE:   sint(out, v, 0); scpy(out + (v >= 100 ? 3 : 2), "%"); break;
    case K_SC:     scpy(out, v > SC_OFF ? "ON" : "OFF"); break;
    case K_SCDEPTH: sint(out, v * 5, 0); scat(out, "%"); break;
    case K_SCATT: case K_SCREL: sint(out, v * 10, 0); scat(out, "ms"); break;
    case K_KEY:    scpy(out, note_s[v]); break;
    case K_SCALE:  scpy(out, scale_s[v]); break;
    case K_TYPE:   scpy(out, type_s[v]); break;
    case K_SPREAD: {
        uint16_t d = spread_d[v];
        *out++ = '1';
        for (int sh = 8; sh >= 0 && (d >> sh & 15); sh -= 4) {
            *out++ = '-'; *out++ = (char)('0' + (d >> sh & 15));
        }
        *out = 0;
        break; }
    default: scpy(out, "---");
    }
}

/* Replaces the vtable of the group 6 object with our copy (once, and
 * again if a reloaded project had rebuilt the object). */
static void install(void)
{
    void **obj = GROUPS[GRP];
    if (!obj) return;
    void **vt = (void **)*obj;
    if (vt == te_vt) return;
    for (int i = 0; i < VT_WORDS; i++) te_vt[i] = vt[i];
    o_get   = (vget_t)vt[VT_GET];   te_vt[VT_GET]   = (void *)v_get;
    o_set   = (vset_t)vt[VT_SET];   te_vt[VT_SET]   = (void *)v_set;
    o_range = (vrange_t)vt[VT_RANGE]; te_vt[VT_RANGE] = (void *)v_range;
    o_name  = (vname_t)vt[VT_NAME];  te_vt[VT_NAME]  = (void *)v_name;
    o_text  = (vtext_t)vt[VT_TEXT];  te_vt[VT_TEXT]  = (void *)v_text;
    *obj = te_vt;
}

/* ---- menu and pages ------------------------------------------------------------ */
typedef struct { const char *name; int32_t screen; } menu_t;
/* 4 original entries (names of the official firmware by their address: 0x602B_8F20
 * "SETTING", 0x602C_4470 "PARTIAL", 0x602C_4084 "MULTI FX",
 * 0x602C_3FB4 "SAMPLE EDIT"; screens 0x32, 0x62, 0x3B, 0x5D, read in the
 * original table 0x6021_E344), then ours, to screen 40 (0x28). */
#define SCR_NOTESET 0x28
#define SCR_TEMENU  0x2D               /* TONE EDIT menu (observed in the emulator, SHIFT+SOUND) */
const menu_t te_menu[7] = {
    { (const char *)0x602B8F20, 0x32 }, { (const char *)0x602C4470, 0x62 },
    { (const char *)0x602C4084, 0x3B }, { (const char *)0x602C3FB4, 0x5D },
    { "ARP", SCR_NOTESET }, { "CHORD", SCR_NOTESET },
    { "SIDECHAIN", SCR_NOTESET } };

typedef struct {                       /* line of the generic list, 28 bytes */
    int32_t group, id, part;
    int16_t ro, type;
    void *cb;
    const char *str;
    int32_t x;
} item_t;
typedef struct { item_t *items; int32_t n; const char *title; } page_t;

static item_t arp_items[6], chord_items[4], sc_items[4];
static const uint8_t arp_k[6]   = { K_ARP, K_MOTIF, K_VAR, K_OCT, K_HOLD, K_GATE };
static const uint8_t chord_k[4] = { K_CHORD, K_KEY, K_SCALE, K_SPREAD };
static page_t arp_page   = { arp_items, 6, "ARP EDIT:" };
static page_t chord_page = { chord_items, 4, "CHORD EDIT:" };
static page_t sc_page    = { sc_items, 4, "SIDECHAIN:" };

static item_t ms_items[M_N - 2];        /* MASTER: 4 settings + the 7 other tracks; HARMONIZER */
static page_t ms_page    = { ms_items, M_N - 2, "MASTER:" };

static int8_t own_page;                /* screen 40 shows one of our pages (set by te_pages) */
static int8_t mode;                    /* 1 = ARP, 2 = CHORD, 3 = SIDECHAIN, 4 = MASTER or HARMONIZER, when opened */
static uint8_t poll_n;

static int cur_track(void)
{
    int t = fw_get_param(3, 0, -1, 0);
    return (t >= 0 && t < TE_NTRK) ? t : 0;
}

/* 4th line of CHORD: Spread, or Type when the scale is Chromatic. */
static void chord_line(int t)
{
    chord_items[3].id = IID(t, val[t][K_SCALE] ? K_SPREAD : K_TYPE);
}

/* The lines point at the slots of the selected track; updated on opening and
 * on every refresh (track change). */
static void items_fill(int t)
{
    for (int i = 0; i < 6; i++) {
        arp_items[i].group = GRP; arp_items[i].id = IID(t, arp_k[i]);
    }
    for (int i = 0; i < 4; i++) {
        chord_items[i].group = GRP; chord_items[i].id = IID(t, chord_k[i]);
    }
    chord_line(t);
    for (int i = 0; i < 4; i++) {
        sc_items[i].group = GRP; sc_items[i].id = IID(t, K_SC + i);
    }
    items_trk = (int8_t)t;
}

/* MASTER or HARMONIZER track: the TONE EDIT menu is replaced by its page (ms_tick, 50 ms).
 * HARMONIZER does not act on drum tracks: they are not in its list. */
static int ms_open(void)
{
    install(); reload_all();
    int t = cur_track(), n = 0, sp = sp_of(t);
    if (sp < 0) return 0;
    for (int k = 1; k < sp_n[sp]; k++) {
        int o = k - sp_t1[sp];
        if (o >= 0 && (sp_of(o) >= 0 || (sp == SP_H && is_drum(o)))) continue;
        ms_items[n].group = GRP; ms_items[n++].id = IID(t, k);
    }
    ms_page.n = n;
    ms_page.title = sp == SP_M ? "MASTER:" : "HARMONIZER";
    mode = 4;
    fw_screen(SCR_NOTESET);
    return 1;
}

/* Hook: "bl 0x6001_D7F8" at 0x6006_C0F4 (ENTER in the TONE EDIT menu,
 * id = screen of the chosen entry, read in the table at 0x6006_C0C0). */
void te_menu_open(int id)
{
    int i = MENU_IDX;
    install();
    if (ms_open()) return;
    mode = (i == 4) ? 1 : (i == 5) ? 2 : (i == 6) ? 3 : 0;
    if (mode) { int t = cur_track(); reload_all(); init_track(t); items_fill(t); }
    fw_screen(id);
}

/* Hook: "bl 0x6006_DB94" at 0x6004_E706 (creation of the NOTE
 * SETTING screen, 0x6004_E668: pages 0x6021_BDE8, 2 pages PAD EDIT and ARP EDIT). */
void te_pages(void *w, const void *pages, int n)
{
    (void)n;
    own_page = mode;
    if (mode == 1)      fw_set_pages(w, &arp_page, 1);
    else if (mode == 2) fw_set_pages(w, &chord_page, 1);
    else if (mode == 3) fw_set_pages(w, &sc_page, 1);
    else if (mode == 4) fw_set_pages(w, &ms_page, 1);
    else                fw_set_pages(w, pages, 1);      /* PAD EDIT only */
    mode = 0;
}

/* ---- PAD EDIT: SidechainSrc line ----------------------------------
 * PAD EDIT (creation 0x6004_E068..E168) gives its pages to the same generic
 * list: "bl 0x6006_DB94(list, pages, n)" at 0x6004_E132, table of
 * MC-107 (0x60FC_1000, 11 pages). Page 0 = 13 lines (0x602D_1118), group
 * 0xF1, id 3 Level, 4 Pan, then 5 Delay Send. We give copies, with our
 * line after Pan; if the page does not have this shape, nothing is changed.
 * The +0x10 field of a line, if not null, is a function that returns the
 * real line (0x6006_DE04..DE12, "blx r1"): src_item thus always points at the
 * displayed pad. Displayed pad: 0x6003_31E0(0x60A8_F46C, 99, 0), like the screen at
 * 0x6004_E08A. */
#define fw_ui_state  ((int (*)(void *, int, int))0x600331E1)
#define UI_STATE     ((void *)0x60A8F46C)               /* literal 0x6004_E174 */
#define PE_PAGES     16
#define PE_ITEMS     13
static page_t pe_pages[PE_PAGES];
static item_t pe_items[PE_ITEMS + 1], src_line;
static item_t ec_items[EC_N];                           /* EUCL EDIT page */

static item_t *src_item(void)
{
    int p = fw_ui_state(UI_STATE, 99, 0);
    src_line.group = GRP;
    src_line.id = IID(cur_track(), (p >= 0 && p < NSLOT) ? p : 0);
    return &src_line;
}

void te_pad_pages(void *w, const void *pages, int n)
{
    const page_t *pg = pages;
    const item_t *it = pg[0].items;
    if (n < 1 || n >= PE_PAGES || pg[0].n != PE_ITEMS || it[0].id != 3 || it[1].id != 4
        || !is_drum(cur_track())) {
        fw_set_pages(w, pages, n);
        return;
    }
    install();
    init_pads(cur_track());
    for (int i = 0; i < n; i++) pe_pages[i ? i + 1 : 0] = pg[i];
    for (int i = 0; i < EC_N; i++) {                /* 2nd page: EUCL EDIT */
        ec_items[i] = it[1]; ec_items[i].cb = 0;
        ec_items[i].group = GRP; ec_items[i].id = EC_ID0 + i;
        ec_items[i].str = ec_name[i];
    }
    pe_pages[1].items = ec_items; pe_pages[1].n = EC_N; pe_pages[1].title = "EUCL EDIT:";
    for (int i = 0; i < PE_ITEMS; i++) pe_items[i < 2 ? i : i + 1] = it[i];
    pe_items[2] = it[1];                            /* same display fields as Pan */
    pe_items[2].group = GRP;
    pe_items[2].id = src_item()->id;
    pe_items[2].str = "SidechainSrc";               /* here the name comes from the line, not from v_name */
    pe_items[2].cb = (void *)src_item;
    src_line = pe_items[2]; src_line.cb = 0;
    pe_pages[0].items = pe_items;
    pe_pages[0].n = PE_ITEMS + 1;
    fw_set_pages(w, pe_pages, n + 1);
}

/* ---- SHIFT + 4 knobs: settings of the selected track ---------
 * SHIFT held, tone track selected, the SOUND, FILTER,
 * MOD, FX knobs set Cutoff, Resonance, Delay Send, Rev Send of
 * THIS track; nothing moves until the knob position has reached
 * the current value (same rule as Roland's Knob Mode CATCH).
 *
 * Roland's path (observed in the emulator, knob by knob):
 *  - sound: 0x0102_4F0C (ITCM) stores the new position; with SHIFT held, it
 *    writes nothing and resets the CATCH state of the knob (0x0102_50D4): on
 *    release, CATCH therefore waits again until the value is reached;
 *  - screen: 0x6003_6940(obj, knob 7..10, position 0..255). With SHIFT held
 *    (0x6001_CBD8(0), at 0x6003_6B90), it only displays the value:
 *    text through "bl 0x6009_CF48" at 0x6003_6BA4, then title "TRACK r5+1"
 *    and 500 ms display (0x6009_6298). r9 = position, r5 = track.
 * Hook: this "bl" at 0x6003_6BA4, through te_shift_knob below. STEP EDIT has
 * its own handler (0x6006_BDD4..) and is not affected.
 *
 * Setting: same call as Roland for an assigned knob (0x6009_D2EC):
 *  0x6009_CC14(obj, track) -> current bank (track or clip), < 0 if none
 *  0x6009_D61C(obj, track, bank, id, [sp] value, [sp+4] 1 = store)
 * Read as in 0x6009_CEDC..CF06: open 0x6001_9F5E(ctx, 0x6039_4A08,
 *  group of the track, bank, [sp] 0), read 0x6001_9F68(ctx, id), close
 *  0x6001_9F72(ctx). Group = u16 table 0x600B_10CC[track * 2].
 * Ids: 0x4FF Cutoff, 0x500 Resonance (-64..63), 0x509 Delay Send, 0x50A
 *  Rev Send (0..127), read in the name table 0x601E_A0E4 and range table
 *  0x601D_1ACC (20 bytes: min at +4, max at +8).
 * Text: name 0x6009_EDE0(out, id), value 0x6009_EDF0(out, id, value);
 * scaling 0x6002_F624(position 0..127, min, max). */
#define KNB       ((void *)0x6039370C)          /* literal 0x6003_6BF8 */
#define KNB_DB    ((void *)0x60394A08)          /* literal 0x6009_CF34 */
#define KNB_GRP   ((const uint16_t *)0x600B10CC) /* literal 0x6009_CF44 */
#define KNB_RANGE ((const int32_t *)0x601D1ACC) /* literal 0x6009_EE74 */
#define knb_bank     ((int (*)(void *, int))0x6009CC15)
#define knb_apply    ((void (*)(void *, int, int, int, int, int))0x6009D61D)
#define knb_open     ((void (*)(void *, void *, int, int, int))0x60019F5F)
#define knb_read     ((int (*)(void *, int))0x60019F69)
#define knb_close    ((void (*)(void *))0x60019F73)
#define knb_name     ((void (*)(char *, int))0x6009EDE1)
#define knb_text     ((void (*)(char *, int, int))0x6009EDF1)
#define knb_scale    ((int (*)(int, int, int))0x6002F625)

/* 4 settings per current function (SOUND, FILTER, MOD,
 * FX), the one chosen before holding SHIFT: state 132 (0x6009_BFCC(132), read by
 * Roland at the same place, 0x6003_6B64): 0 FILTER (at power-on), 1 MOD, 2 FX,
 *    3 SOUND (observed in the emulator, Knob Trk MULTI and SINGLE).
 *  - ids >= 0x4F6 and < 0x600: settings of the track sound, path above;
 *  - the others: partial settings, those of the PARTIAL page (13 and 16), written
 *    the same way through 0x6009_CB9C(group, id, value, partial 0..3, bank), call at
 *    0x6005_1618, the same value on all 4 partials. Bank = the one of the track
 *    sound (16, or the clip if Sound Src = CLIP; checked against the PARTIAL page). Group = base + track,
 *    observed in the emulator on tracks 2, 3 and 6. Filter in VCF mode
 *    (0x47 + track, 0x97A = 1): the type is 0x97E, group 0x47 + track. */
#define fw_state     ((int (*)(int))0x6009BFCD)
#define SK_FTYPE     0x868
#define SK_VCF_SW    0x97A
#define SK_VCF_TYPE  0x97E
typedef struct { uint16_t id, grp; const char *name; } sk_t;     /* grp 0 = sound of the track */
static const sk_t sk_param[4][4] = {
    { { 0x4FF, 0, 0 }, { 0x500, 0, 0 }, { SK_FTYPE, 0x3E, "Filter Type" }, { 0x7E1, 0x59, "Env Depth" } },
    { { 0x4F8, 0, 0 }, { 0x507, 0, 0 }, { 0x504, 0, 0 }, { 0x505, 0, 0 } },
    { { 0x509, 0, 0 }, { 0x50A, 0, 0 }, { 0x4F7, 0, 0 }, { 0x4F6, 0, 0 } },
    { { 0x7F1, 0x62, "Attack" }, { 0x7F3, 0x62, "Decay" }, { 0x7F7, 0x62, "Sustain" }, { 0x7F4, 0x62, "Release" } },
};
/* the same ones for a kit pad. These are the parameters of the
 * PAD EDIT pages of MC-107 (table 0x60FC_1000), whose groups 0xF1, 0xFA, 0x103,
 * 0x10C and 0x115 point at the open track; those of a given track follow: + 1 +
 * track. Public ids = id of the page + base, read in the conversion of each group
 * (vtable +0xA8: 0x8B7, 0x8C7, 0x7D3, 0x7E1, 0x7EF). "part" = note of the pad - 0x15,
 * like the page. Vibrato does not exist for a pad: Fine Tune and Pitch Env. */
#define SK_KEYOFS    0x8C0
#define SK_OCT       1                          /* Key Offset, in steps of 12 semitones */
static const sk_t sk_pad[4][4] = {
    { { 0x93E, 0xFB, "Cutoff" }, { 0x941, 0xFB, "Resonance" }, { 0x93D, 0xFB, "Filter Type" }, { 0x7E1, 0x10D, "Env Depth" } },
    { { SK_KEYOFS, 0xF2, "Coarse Tune" }, { SK_OCT, 0xF2, "Oct Shift" }, { 0x8C1, 0xF2, "Fine Tune" }, { 0x7D3, 0x104, "PitchEnvDep" } },
    { { 0x8BC, 0xF2, "Delay Send" }, { 0x8BD, 0xF2, "Rev Send" }, { 0x8BB, 0xF2, "Pan" }, { 0x8BA, 0xF2, "Level" } },
    { { 0x7F1, 0x116, "Attack" }, { 0x7F3, 0x116, "Decay" }, { 0x7F7, 0x116, "Sustain" }, { 0x7F4, 0x116, "Release" } },
};
static int kb_target(void);                     /* chosen pad, below */
static int kb_part(int pad);
enum { SK_NEW, SK_BELOW, SK_ABOVE, SK_ON };     /* position seen by the setting */
static uint8_t sk_state[4];
static int sk_key = -1;                         /* track and bank being followed */
int te_sk_track;                                /* displayed track (r5) */

/* SHIFT released: the next press will have to reach the values again. Hook:
 * "bl 0x6003_04D6(obj, button)" at 0x6001_D1C2, start of the handling of a
 * released button by the screen task (0x6001_D1B8, which then clears the
 * bit read by 0x6001_CBD8); same task as the knob, button 0 = SHIFT. */
static void kb_key(int key, int down);          /* kit pad keyboard, below */
static void kb_tick(void);
static int hp_cell_code(int t, int clip, int step, int note);
static int8_t hp_force = -1;                    /* pitch forced on the next step written */
static int8_t kb_arm;                           /* NOTE pressed, pads already displayed */
#define fw_key_up ((int (*)(void *, int))0x600304D7)
int te_key_up(void *obj, int key)
{
    if (key == 0) sk_key = -1;
    int r = fw_key_up(obj, key);
    kb_key(key, 0);
    return r;
}

/* pos = 0..255, knob = 7..10. Returns the text to display, 0 = leave it to Roland,
 * SK_SHOWN = already displayed (kit pad, title "PAD n"). */
#define fw_popup     ((void (*)(void *, const char *, const char *, int, int))0x60096299)
#define LCD          ((void *)0x602CBB58)                /* literal 0x6003_5DF0 */
#define SK_SHOWN ((const char *)1)
const char *te_shift_knob_c(int pos, int knob)
{
    static char out[20];
    char name[32], val[32];
    uint32_t ctx[8];
    int k = knob - 7, trk = fw_get_param(3, 0, -1, 0);
    if (k < 0 || k > 3 || trk < 0 || trk >= TE_NTRK || (fw_trk_type(trk) & ~1)) return 0;
    int pad = is_drum(trk) ? kb_target() : -1, part = pad < 0 ? 0 : kb_part(pad);
    int bank = knb_bank(KNB, trk), f = fw_state(132) & 3;
    if (bank < 0) return 0;
    int key = (pad + 1) << 20 | f << 16 | trk << 8 | bank;
    if (sk_key != key) {
        sk_key = key;
        for (int i = 0; i < 4; i++) sk_state[i] = SK_NEW;
    }
    const sk_t *p = pad < 0 ? &sk_param[f][k] : &sk_pad[f][k];
    int id = p->id, grp = p->grp + trk, cur, rest = 0, mn, mx;
    if (!p->grp) {
        knb_open(ctx, KNB_DB, KNB_GRP[trk * 2], bank, 0);
        cur = knb_read(ctx, id);
        knb_close(ctx);
    } else {
        if (id == SK_FTYPE && fw_get_param(0x47 + trk, SK_VCF_SW, 0, bank) == 1) {
            id = SK_VCF_TYPE; grp = 0x47 + trk;
        }
        cur = fw_get_param(grp, id == SK_OCT ? SK_KEYOFS : id, part, bank);
    }
    if (id == SK_OCT) { rest = cur % 12; cur /= 12; mn = -2; mx = 2; }   /* the rest of the Key Offset is kept */
    else { mn = KNB_RANGE[id * 5 + 1]; mx = KNB_RANGE[id * 5 + 2]; }
    int v = mx - mn > 127 ? mn + (pos & 0xFF) * (mx - mn) / 255     /* 0..1023: the full resolution of the knob */
                          : knb_scale((pos & 0xFF) >> 1, mn, mx);
    if (sk_state[k] != SK_ON) {
        if (v == cur || (sk_state[k] == SK_BELOW && v > cur) || (sk_state[k] == SK_ABOVE && v < cur))
            sk_state[k] = SK_ON;
        else
            sk_state[k] = v < cur ? SK_BELOW : SK_ABOVE;
    }
    if (sk_state[k] == SK_ON && v != cur) {
        if (!p->grp) knb_apply(KNB, trk, bank, id, v, 1);
        else if (id == SK_OCT) {
            int o = v * 12 + rest;
            fw_set_param(grp, SK_KEYOFS, o < -24 ? -24 : o > 24 ? 24 : o, part, bank);
        }
        else if (pad >= 0) fw_set_param(grp, id, v, part, bank);
        else for (int i = 0; i < 4; i++) fw_set_param(grp, id, v, i, bank);
        cur = v;
    }
    /* 16 characters: name on the left, value on the right (like Roland) */
    if (p->name) scpy(name, p->name); else knb_name(name, id);
    if (id == SK_OCT) sint(val, cur, 1); else knb_text(val, id, cur);
    int n = 0, l = 0;
    while (val[l] && l < 15) l++;
    for (; n < 16 - l && name[n]; n++) out[n] = name[n];
    for (; n < 16 - l; n++) out[n] = ' ';
    for (int i = 0; i < l; i++) out[n++] = val[i];
    out[n] = 0;
    if (pad >= 0) {
        scpy(name, "PAD "); sint(name + 4, pad + 1, 0); scat(name, ":");
        fw_popup(LCD, name, out, 500, 0);
        return SK_SHOWN;
    }
    te_sk_track = trk;
    return out;
}

/* Replaces "bl 0x6009_CF48": r9 = position, r4 = knob (registers preserved
 * by 0x6003_6940), r5 = track of the title. Returning 0 = nothing to display (cbz at
 * 0x6003_6BB8): for a pad, it is already done. Empty track or without sound: jump to
 * 0x6009_CF48 with the original registers and stack. */
__attribute__((naked)) void te_shift_knob(void)
{
    __asm__ volatile(
        "push {r0-r4, lr}\n"
        "mov  r0, r9\n"
        "mov  r1, r4\n"
        "bl   te_shift_knob_c\n"
        "cbz  r0, 1f\n"
        "cmp  r0, #1\n"
        "it   eq\n"
        "moveq r0, #0\n"
        "ldr  r1, =te_sk_track\n"
        "ldr  r5, [r1]\n"
        "add  sp, #20\n"
        "pop  {pc}\n"
        "1: pop {r0-r4, lr}\n"
        "ldr  ip, =0x6009CF49\n"
        "bx   ip\n"
        ".ltorg\n");
}

/* ---- SHIFT+PROJECT+PLAY: emergency stop ------------------
 * Silence all the sounds of the 8 tracks (including the
 * notes kept by ARP HOLD) and stop playback.
 * Hook: "bl 0x6003_0530(obj, button)" at 0x6001_D086, start of the
 * handling of a pressed button by the screen task (0x6001_D07C); a
 * non-zero value makes the button ignored: PLAY does not restart playback.
 *
 * We do what Roland does for PLAY (0x6003_5B3C..0x6003_5C9A):
 *  - playback running: 0x6003_2426(SEQ) or countdown [0x2000_8328] >= 0;
 *    stop: if [0x6180_0205] == 1, 0x6005_0AE4(1), then 0x6003_1EE8(SEQ);
 *  - when stopped, SHIFT+PLAY already sends an "All Sound Off" (CC 120) on the 16
 *    channels (0x6003_5C20..5C64), packet 8B Bc 78 00 to the output 0x2000_0450
 *    (ring of the sound core, 0x0102_401A, without going through the dest 2 queue):
 *    0x6001_9FD6(msg, packet), 0x6001_9EF0(output, msg), 0x6001_9EFA(msg).
 *    we do the same; before that, the same message to dest 2
 *    (0x6001_9FE0(2, msg)): ARP.PAT empties the arpeggio there and sends its note-offs;
 *  - CHORD.PAT forgets its held notes: expand(track, -1, -1, out);
 *  - PLAY LED to redraw: bit 2 of [0x605C_4E10].
 * Display: 0x6009_6298(0x602C_BB58, title, text, ms, [sp] 0). */
#define fw_key       ((int (*)(int))0x6001CBD9)
#define fw_key_down  ((int (*)(void *, int))0x60030531)
#define SEQ          ((void *)0x602F22EC)                /* literal 0x6003_5DE4 */
#define seq_playing  ((int (*)(void *))0x60032427)
#define seq_stop     ((void (*)(void *))0x60031EE9)
#define seq_stop_ext ((void (*)(int))0x60050AE5)
#define SEQ_COUNT    (*(volatile int16_t *)(0x20008310 + 24)) /* literal 0x6003_5DFC */
#define SEQ_EXT      (*(volatile uint8_t *)(0x61800200 + 5))  /* literal 0x6003_5E08 */
#define UI_LEDS      (*(volatile uint16_t *)0x605C4E10)  /* literal 0x6003_5DF8 */
#define bus_build    ((void (*)(void *, const uint8_t *))0x60019FD7)
#define bus_send     ((void (*)(void *, void *))0x60019EF1)
#define bus_post     ((void (*)(int, void *))0x60019FE1)
#define BUS_OUT      ((void *)0x20000450)                /* literal 0x6003_5E04 */
#define bus_free     ((void (*)(void *))0x60019EFB)
enum { KEY_SHIFT = 0, KEY_PROJECT = 1, KEY_PLAY = 5 };

static void transport_stop(void)
{
    if (seq_playing(SEQ) || SEQ_COUNT >= 0) {
        if (SEQ_EXT == 1) seq_stop_ext(1);
        seq_stop(SEQ);
    }
    UI_LEDS |= 4;
}

/* sending all at once froze the real machine (not reproduced in
 * the emulator, which does not run the sound core): the stop, the note-offs of the arpeggio and twice the 16 "All Sound Off"
 * (dest 2 then 0x2000_0450). ASSUMPTION: the sound core cannot take it.
 * So we only do what Roland does itself, one thing at a time,
 * from the 50 ms step of the screen (te_ui_tick):
 *  1/3 stop playback, like PLAY, then 300 ms;
 *  2/3 ARP.PAT gives its notes back (ordinary note-offs) and absorbs the CC 120
 *      received through dest 2; CHORD.PAT forgets its own;
 *  3/3 the 16 "All Sound Off" of SHIFT+PLAY (0x6003_5C20), only once.
 * The number is displayed 100 ms BEFORE the action: in case of a freeze, the screen tells where. */
static uint8_t panic_n;                             /* 0 = nothing, otherwise current step */

static void panic_msg(const char *t, const char *l) { fw_popup(LCD, t, l, 1000, 0); }

static void all_sound_off(int direct, int n)
{
    for (int ch = 0; ch < n; ch++) {
        uint32_t msg[8];
        const uint8_t pkt[4] = { 0x8B, (uint8_t)(0xB0 | ch), 120, 0 };
        bus_build(msg, pkt);
        if (direct) bus_send(BUS_OUT, msg);
        else bus_post(2, msg);
        bus_free(msg);
    }
}

static void panic_start(void)
{
    int run = seq_playing(SEQ) || SEQ_COUNT >= 0;
    panic_n = run ? 1 : 9;                          /* when stopped: straight to step 2 */
    if (run) panic_msg("PANIC 1/3", "Stop");
}

static void ms_forget(void);
static void panic_tick(void)
{
    if (!panic_n) return;
    switch (panic_n++) {
    case 3: transport_stop(); break;
    case 9: panic_msg("PANIC 2/3", "Arp, chord off"); break;
    case 11: {
        const te_chd_hdr_t *c = (const te_chd_hdr_t *)TE_CHD_HDR;
        const te_arp_hdr_t *a = (const te_arp_hdr_t *)TE_ARP_HDR;
        uint8_t out[TE_NCH];
        if (c->magic == TE_CHD_MAGIC)
            for (int t = 0; t < TE_NTRK; t++) c->expand(t, -1, -1, out);
        if (a->magic == TE_ARP_MAGIC) all_sound_off(0, TE_NTRK);
        ms_forget();
        break;
    }
    case 13: panic_msg("PANIC 3/3", "All Sound Off"); break;
    case 15: all_sound_off(1, 16); panic_n = 0; break;
    }
}

static int off_key(int key);
static int boot_key(int key);
static int page_key(int key);
static void pad_chosen(void);
#define KEY_PAD1     22
static int new_key(int key);
#define fw_cur_scr   ((int (*)(void))0x6001CC45)

int te_key_down(void *obj, int key)
{
    if (boot_key(key)) return 1;                    /* power-on question */
    if (off_key(key)) return 1;                     /* power-off question */
    if (new_key(key)) return 1;                     /* NEW during playback question */
    if (key >= KEY_PAD1 && key < KEY_PAD1 + 16 && fw_key(KEY_SHIFT)) pad_chosen();   /* SHIFT + pad */
    if (panic_n && key == KEY_PLAY) return 1;       /* emergency stop running */
    if (page_key(key)) return 1;                    /* EXIT from one of our pages */
    kb_key(key, 1);
    int r = fw_key_down(obj, key);
    if (r || key != KEY_PLAY || !fw_key(KEY_SHIFT) || !fw_key(KEY_PROJECT)) return r;
    panic_start();
    return 1;
}

/* ---- OFF: offer to save the project -----------------
 *
 * POWER is a slide switch, which STAYS on OFF; GPIO 25 gives its position: 1 = ON, 0 = OFF. Going back to ON cancels
 * the question, and the machine is never powered off after saving if
 * the switch is back on ON. OFF again within 3 s: power off.
 *
 * Roland's power-off: the task 0x6009_1FB4 reads the switch every 50 ms
 * (GPIO 25, 0x6001_AB34); OFF 10 times in a row, it calls 0x6009_73C4(
 * 0x6039_281C, 0) (battery watch / auto power-off) then
 * "bl 0x6001_9C34(semaphore, 1)" at 0x6009_2044, which wakes the power-off
 * task (0x6009_1F4C: end of card accesses, then power cut).
 *  - Hook 1, this "bl" at 0x6009_2044 (te_power_off): only the switch goes
 *    through it; empty battery and auto power-off have their own call
 *    (0x6009_2098) and stay as Roland made them.
 *  - Hook 2, "bl 0x6009_7344" at 0x6009_2012, same task, every 50 ms
 *    (te_power_tick): follows the position; fallback, powers off if the screen no longer responds.
 *  - Hook 3, "bl 0x6003_7554" at 0x6001_E070, screen task, every
 *    50 ms (te_ui_tick): display and countdown.
 *  - Hook 4, "bl 0x6003_04EC(obj, 0, detents)" at 0x6001_CF4A, wheel;
 *    non-zero = detent absorbed (te_wheel). Buttons: te_key_down above.
 *  - Hook 5, "bl 0x6009_6444(LCD, 4)" at 0x6007_FBCC: "Complete" of
 *    screen 80 after a successful save (te_saved).
 *
 * Saving = what PROJECT, WRITE, OK does (0x6004_7A90): 0x6003_6F94(ui),
 * card 0x6001_A4C2() (0 absent, 2 protected; messages 25 and 27 through
 * 0x6003_06BC), project name 0x6005_4934() stored at 0x6073_AB00 by
 * 0x6005_66B4, file already there? 0x6005_6684, then screen 80. Roland asks
 * "Overwrite?" as soon as the file exists. Here it is only asked if the
 * current project is not the last one loaded or saved (name different from
 * the one stored at 0x6073_AB00), so as never to overwrite ANOTHER project. */
#define PWR_SEM      (*(void *volatile *)(0x602C9D4C + 24))   /* literal 0x6009_20A8 */
#define PWR_WATCH    ((void *)0x6039281C)                     /* literal 0x6009_20A4 */
#define fw_give      ((void (*)(void *, int))0x60019C35)
#define pwr_watch    ((void (*)(void *, int))0x600973C5)
#define pwr_tick     ((int (*)(void *, int))0x60097345)
#define pwr_sw       ((int (*)(void))0x6001AB35)      /* "bl" at 0x6009_2004; 1 = ON */
#define fw_ui_tick   ((void (*)(void *, int))0x60037555)
#define fw_wheel     ((int (*)(void *, int, int))0x600304ED)
#define fw_lcd_msg   ((void (*)(void *, int))0x60096445)
#define ui_wait      ((void (*)(void *))0x60036F95)
#define UI_OBJ       ((void *)0x60A94430)                     /* literal 0x6004_7B30 */
#define card_state   ((int (*)(void))0x6001A4C3)
#define fw_dialog    ((void (*)(void *, int, int, int, int, int, int, int))0x600306BD)
#define DIALOG       ((void *)0x605C4C70)                     /* literal 0x6004_7B34 */
#define prj_name     ((const char *(*)(void))0x60054935)
#define prj_target   ((int (*)(void *, const char *))0x600566B5)
#define prj_exists   ((int (*)(void *))0x60056685)
#define PRJ_LAST     ((const char *)0x6073AB00)               /* literal 0x6005_66C0 */
#define LCD_ON       (*(volatile uint8_t *)((uint8_t *)LCD + 4)) /* 0 = messages off */
#define SCR_WRITE    80
#define SW_ON        3                              /* 150 ms on ON: debounce */
#define OFF_FAST     60                             /* 3 s */
#define OFF_TICKS    300                            /* 15 s in 50 ms steps */
enum { KEY_EXIT = 16, KEY_ENTER = 17 };
enum { OFF_NONE, OFF_REQ, OFF_ASK, OFF_OVER, OFF_SAVE, OFF_DONE };
static volatile uint8_t off_st, off_wd;             /* state; steps without the screen */
static uint8_t off_yes, off_seen, off_redraw;
static int16_t off_left;                            /* countdown, -1 = cancelled */
static volatile uint8_t off_on, off_fast;           /* steps spent on ON; rest of the 3 s */
static volatile int16_t off_age;                    /* steps since writing started */

enum { BOOT_NONE, BOOT_ASK };
static uint8_t boot_st;                             /* power-on question, below */

static void off_now(void)
{
    off_st = OFF_NONE;
    pwr_watch(PWR_WATCH, 0);
    fw_give(PWR_SEM, 1);
}

/* Hook 1, switch task, only once per move to OFF. While writing, the machine is not powered off (the card
 * would be damaged), unless it takes more than 30 s or has failed. */
void te_power_off(void *sem, int v)
{
    (void)sem; (void)v;
    int st = off_st, scr = fw_cur_scr();
    if (boot_st != BOOT_NONE) { off_now(); return; }  /* nothing to save */
    if (st == OFF_NONE && scr != SCR_WRITE && !off_fast) {
        off_wd = 0;
        off_st = OFF_REQ;
        pwr_watch(PWR_WATCH, 1);                    /* the watch goes on */
        return;
    }
    if (st == OFF_DONE || (st == OFF_SAVE && scr == SCR_WRITE && off_age < 600)) return;
    off_now();                                      /* 2nd OFF: right away */
}

/* Hook 2: position of the switch; the screen has not moved the question forward for 2 s. */
int te_power_tick(void *obj, int ms)
{
    if (!pwr_sw()) off_on = 0;
    else if (off_on < SW_ON) off_on++;
    if (off_fast) off_fast--;
    if (off_st == OFF_REQ || off_st == OFF_ASK || off_st == OFF_OVER) {
        if (++off_wd > 40) off_now();
    } else if (off_st == OFF_SAVE && off_age < 30000) off_age++;
    return pwr_tick(obj, ms);
}

static void off_draw(void)
{
    char l[17];
    const char *t = off_yes ? " NO  [YES]      " : "[NO]  YES       ";
    for (int i = 0; i < 17; i++) l[i] = t[i];
    if (off_left >= 0) {
        int s = (off_left + 19) / 20;
        if (s > 9) l[13] = (char)('0' + s / 10);
        l[14] = (char)('0' + s % 10); l[15] = 's';
    }
    uint8_t on = LCD_ON;                            /* some screens turn them off */
    LCD_ON = 1;
    fw_popup(LCD, off_st == OFF_OVER ? "OVERWRITE FILE?" : "SAVE PROJECT?", l, 2000, 0);
    LCD_ON = on;
}

static void off_cancel(const char *t, int ms)
{
    off_st = OFF_NONE;
    if (t) { uint8_t on = LCD_ON; LCD_ON = 1; fw_popup(LCD, "POWER OFF", t, ms, 0); LCD_ON = on; }
}

static int same(const char *a, const char *b)
{
    while (*a && *a == *b) { a++; b++; }
    return *a == *b;
}

static void off_save(void)
{
    transport_stop();
    ui_wait(UI_OBJ);
    int c = card_state();
    if (c == 0 || c == 2) {                         /* "No SD CARD", "Protected" */
        off_cancel(0, 0);
        fw_dialog(DIALOG, c ? 27 : 25, 0, 0, 0, -1, 0, -1);
        return;
    }
    const char *n = prj_name();
    if (off_st == OFF_ASK) {
        int known = PRJ_LAST[0] && same(PRJ_LAST, n);
        prj_target(0, n);
        if (!known && prj_exists(0)) {
            off_st = OFF_OVER; off_yes = 0; off_draw();
            return;
        }
    }
    off_seen = 0; off_age = 0;
    off_st = OFF_SAVE;
    fw_screen(SCR_WRITE);
}

static int off_key(int key)
{
    if (off_st != OFF_ASK && off_st != OFF_OVER) return 0;
    if (key == KEY_EXIT) off_cancel("Set switch to ON", 2000);   /* it is still on OFF */
    else if (key == KEY_ENTER) {
        if (off_yes) off_save();
        else if (off_st == OFF_ASK) off_now();
        else { off_st = OFF_ASK; off_yes = 1; off_draw(); }   /* do not overwrite */
    }
    return 1;
}

/* EXIT from ARP, CHORD or SIDECHAIN goes back to the TONE EDIT menu, like the
 * SETTING, PARTIAL and MULTI FX pages. Screen 40 is made for NOTE SETTING: its
 * way back (0x6001_D7E0, called at 0x6004_E824) goes to the main screen. */
static int page_key(int key)
{
    if (key != KEY_EXIT || !own_page || own_page == 4 || fw_cur_scr() != SCR_NOTESET) return 0;
    fw_screen(SCR_TEMENU);
    return 1;
}

/* ---- power-on: last project or empty project -----------------------
 * End of startup (0x6004_7F6A..8044, screen task): "bl 0x6003_F688(obj,
 * name)" at 0x6004_7FFA reads the name of the last project in PROJECT/startup.txt,
 * -1 if there is none. With a name: target project (0x6005_66B4), present on the
 * card (0x6005_6684), name displayed (0x6003_31B8), screen 79 = loading. Otherwise
 * 0x6004_8028..803E: empty project, 4 calls. Both paths end at
 * 0x6004_8042 ("started"). Hook: this "bl". If there is a last project, we
 * keep its name and jump to that end without loading anything; the question is displayed,
 * then the answer makes the calls of the official firmware, in the same task. Followed step
 * by step in the emulator. */
#define prj_blank    ((void (*)(int))0x600513A5)    /* bl at 0x6004_802A, 1 */
#define ui_ready     ((void (*)(void *))0x600352B5) /* bl at 0x6004_8030 */
#define ui_mode      ((void (*)(void *, int))0x60035365)   /* bl at 0x6004_803E, 3 */
#define SCR_BLANK    32
#define fw_startup   ((int (*)(void *, char *))0x6003F689)
#define fw_title     ((void (*)(void *, const char *))0x600331B9)
#define SCR_LOAD     79
#define BOOT_TICKS   100                            /* 5 s in 50 ms steps */
static char boot_name[64];
static uint8_t boot_empty, boot_redraw;
static int8_t boot_left;                            /* countdown, -1 = cancelled */

/* Returns 2 if the question is asked, otherwise what the official firmware returns. */
__attribute__((used)) int boot_read(void *obj, char *name)
{
    int r = fw_startup(obj, name), n = 0;
    if (r == -1) return r;
    while (name[n]) if (++n >= (int)sizeof boot_name) return r;   /* unexpected name: like Roland */
    prj_target(0, name);
    if (!prj_exists(0)) return r;                   /* deleted: like Roland, empty project */
    scpy(boot_name, name);
    boot_empty = 0; boot_redraw = 0; boot_left = BOOT_TICKS;
    boot_st = BOOT_ASK;
    return 2;
}

__attribute__((naked)) void te_startup(void)
{
    __asm__ volatile(
        "push {r4, lr}\n bl boot_read\n pop {r4, lr}\n"
        "cmp r0, #2\n it ne\n bxne lr\n"
        "ldr r1, =0x60048043\n bx r1\n .ltorg\n");
}

static void boot_draw(int ms)
{
    char l[17];
    scpy(l, boot_empty ? " LAST [EMPTY]   " : "[LAST] EMPTY    ");
    if (boot_left >= 0) { l[14] = (char)('0' + (boot_left + 19) / 20); l[15] = 's'; }
    uint8_t on = LCD_ON;
    LCD_ON = 1;
    fw_popup(LCD, "LOAD PROJECT?", l, ms, 0);
    LCD_ON = on;
}

static void boot_end(int empty)
{
    boot_st = BOOT_NONE;
    fw_popup(LCD, "                ", "                ", 50, 0);   /* goes away */
    if (empty) {
        *(char *)PRJ_LAST = 0;                      /* this project is not the last one loaded */
        prj_blank(1); ui_ready(UI_OBJ); fw_screen(SCR_BLANK); ui_mode(UI_OBJ, 3);
        return;
    }
    prj_target(0, boot_name);
    fw_title(UI_STATE, boot_name);
    fw_screen(SCR_LOAD);
}

static int boot_key(int key)
{
    if (boot_st == BOOT_NONE) return 0;
    if (key == KEY_ENTER || key == KEY_EXIT) boot_end(key == KEY_EXIT || boot_empty);
    return 1;
}

static void boot_tick(void)
{
    if (boot_st == BOOT_NONE) return;
    if (boot_left == 0) { boot_end(0); return; }
    if (boot_redraw++ % 10 == 0) boot_draw(2000);
    if (boot_left > 0) boot_left--;
}

/* ---- PROJECT, NEW during playback: question --------------------
 * PROJECT menu, buttons: 0x6006_544C(obj, button). ENTER (17) on NEW (screen
 * 12): playback running (0x6001_A24C, at 0x6006_54FC)? "bl 0x6009_6444(LCD, 0)"
 * at 0x6006_5506 = "Now Playing", and that is all. Hook: this "bl".
 * YES: playback is stopped, we wait until it is, then ENTER is given again to
 * this same menu, which follows its normal path ("Prj is not saved, WRITE / NEW"). */
#define fw_playing   ((int (*)(void))0x6001A24D)
#define prj_menu_key ((int (*)(void *, int))0x6006544D)
enum { NEW_NONE, NEW_ASK, NEW_STOP };
static uint8_t new_st, new_yes, new_n;
static int new_scr;

static void new_draw(int ms)
{
    fw_popup(LCD, "SONG'S PLAYING", new_yes ? "New prj? NO[YES]" : "New prj?[NO] YES", ms, 0);
}

void te_new_ask(void *lcd, int n)
{
    if (off_st != OFF_NONE) { fw_lcd_msg(lcd, n); return; }
    new_scr = fw_cur_scr(); new_yes = 0; new_n = 0;
    new_st = NEW_ASK;
    new_draw(2000);
}

static int new_key(int key)
{
    if (new_st == NEW_NONE) return 0;
    if (new_st == NEW_ASK && (key == KEY_EXIT || key == KEY_ENTER)) {
        new_n = 0;
        new_st = (key == KEY_ENTER && new_yes) ? NEW_STOP : NEW_NONE;
        if (new_st == NEW_STOP) transport_stop();
        new_draw(50);                               /* goes away: the menu comes back */
    }
    return 1;
}

static void new_tick(void)
{
    if (new_st == NEW_NONE) return;
    if (off_st != OFF_NONE || fw_cur_scr() != new_scr) { new_st = NEW_NONE; return; }
    if (new_st == NEW_ASK) {
        if (++new_n >= 10) { new_n = 0; new_draw(2000); }
    } else if (!fw_playing()) {
        new_st = NEW_NONE;
        prj_menu_key(0, KEY_ENTER);                 /* obj is only used by EXIT (0x6006_5474) */
    } else if (++new_n > 40) new_st = NEW_NONE;     /* 2 s: the stop did not work */
}

static int rot_wheel(int d);                     /* rotation of one pad, below */
int te_wheel(void *obj, int id, int d)
{
    if (boot_st != BOOT_NONE) {
        if (d) { boot_left = -1; boot_empty = d > 0; boot_draw(2000); }
        return 1;
    }
    if (d) kb_arm = 0;                              /* NOTE + wheel = PAD Velo */
    if (new_st != NEW_NONE && off_st == OFF_NONE) {
        if (d && new_st == NEW_ASK) { new_yes = d > 0; new_draw(2000); }
        return 1;
    }
    if (off_st != OFF_ASK && off_st != OFF_OVER) return rot_wheel(d) ? 1 : fw_wheel(obj, id, d);
    if (d) { off_left = -1; off_yes = d > 0; off_draw(); }
    return 1;
}

static void ms_tick(void);
void te_ui_tick(void *obj, int ms)
{
    fw_ui_tick(obj, ms);
    boot_tick();
    panic_tick();
    new_tick();
    kb_tick();
    ms_tick();
    mutes_read();
    /* reads one track per step, so the whole project in 0.4 s. Otherwise, the
     * settings of a loaded project (especially at power-on) would only apply
     * at the 32nd refresh of the pads or when a page is opened. */
    if (quiet_ui) quiet_ui--;
    else if (te_shared.magic == TE_MAGIC) { reload_one(reload_t); reload_t = (reload_t + 1) % TE_NTRK; }
    switch (off_st) {
    case OFF_REQ:
        off_yes = 0; off_left = OFF_TICKS; off_redraw = 0; off_st = OFF_ASK;
        /* fall through */
    case OFF_ASK: case OFF_OVER:
        off_wd = 0;
        if (off_on >= SW_ON) { off_fast = OFF_FAST; off_cancel("Canceled", 700); return; }
        if (off_left == 0) { off_now(); return; }
        if (off_redraw++ % 10 == 0) off_draw();
        if (off_left > 0) off_left--;
        break;
    case OFF_SAVE:                                  /* left screen 80 without "Complete" */
        if (fw_cur_scr() == SCR_WRITE) off_seen = 1;
        else if (off_seen || off_age > 40) off_st = OFF_NONE;
        break;
    case OFF_DONE:
        if (off_on >= SW_ON) { off_fast = OFF_FAST; off_st = OFF_NONE; }   /* back on ON: stays powered */
        else if (--off_left <= 0) off_now();             /* 1 s to read "Complete" */
        break;
    }
}

void te_saved(void *lcd, int n)
{
    fw_lcd_msg(lcd, n);
    if (off_st == OFF_SAVE) { off_left = 20; off_st = OFF_DONE; }
}

/* Hook: "bl 0x6009_CB2C" (param 3/0 = selected track) at
 * 0x6009_7A9A, at the start of the pad colour update 0x6009_7A88,
 * in the interface task (track change, loading, playback...).
 * Sets the vtable, follows the selected track, reads the settings again from time
 * to time (project loaded), keeps the native ARP off. */
int te_poll(int g, int id, int a, int b)
{
    int cur = fw_get_param(g, id, a, b);
    install();
    /* asynchronous write: a few refreshes are let through after
     * a change before reading back (otherwise the mirror would briefly
     * take the old value again) */
    if (quiet) quiet--;
    else if (te_shared.magic != TE_MAGIC || (++poll_n & 31) == 0) reload_all();
    if (cur >= 0 && cur < TE_NTRK && cur != items_trk && sp_of(cur) < 0) {
        /* writes the defaults only if a page is open:
         * right after power-on, the project (and the track types) is not read yet. */
        if (fw_cur_scr() == SCR_NOTESET) init_track(cur);
        items_fill(cur);
    }
    if (fw_get_param(3, 0xCA, -1, 0)) {             /* native ARP ("Arp" param) */
        fw_set_param(3, 0xCA, 0, -1, 0);
        fw_arp_sw(PADS, 0);
    }
    return cur;
}

/* Hooks: "bl 0x6003_5364" at 0x6003_8F22 and 0x6006_95D4 (pad mode
 * restored from a saved state): CHORD mode (4) becomes NOTE (3). */
void te_padmode(void *obj, int m)
{
    fw_padmode(obj, m == 4 ? 3 : m);
}

/* ---- STEP EDIT: LEN applied to all the notes of the step ----------
 * Roland sets the length note by note (manual, STEP EDIT: the VALUE wheel
 * chooses the note, LEN changes its own). Here, LEN gives
 * the same length to all the notes of the step (ARP: all the notes of the step
 * are held together).
 * Hook: "bl 0x6003_1244" at 0x6009_BADE, in the LEN setting of
 * STEP EDIT (0x6009_BA9A..BAE2: current length 0x6003_10E8 + wheel
 * step, at least 1, then 0x6003_1244(obj, a1, a2, a3, [sp] note,
 * [sp+4] length)). 0x6003_1244 looks for the slot of the note among the 16 of the
 * step (parameter group 0xA1 + a1, id 0x65A + slot, (a3, a2); seen at
 * 0x6003_1270..1286 and 0x6003_1106..1118), then sets its length (id 0x67A
 * + slot) and extends the note over the following steps. It is called for
 * each note present in the step, with the same length.
 * on the MC-101, LEN is set with the FX knob, which goes through another
 * call, "bl 0x6003_1244" at 0x6006_BE50 (value 0..255 of the knob × 498,
 * scaled at 0x6006_BE26..BE44, same arguments). Checked in
 * the emulator (emu/test_mods.py, len_du_pas): this is the path taken,
 * never 0x6009_BADE. */
typedef void (*setlen_t)(void *, int, int, int, int, int);
#define fw_setlen ((setlen_t)0x60031245)

void te_len(void *obj, int a1, int a2, int a3, int note, int len)
{
    int8_t notes[16];
    int n = 0;
    for (int i = 0; i < 16; i++) {
        int v = (int8_t)fw_get_param(0xA1 + a1, 0x65A + i, (int16_t)a3, (int16_t)a2);
        if (v < 0) continue;
        int dup = 0;
        for (int k = 0; k < n; k++) if (notes[k] == v) dup = 1;
        if (!dup) notes[n++] = (int8_t)v;
    }
    /* Roland erases the note then writes it again: its pitch is kept */
    hp_force = (int8_t)hp_cell_code(a1, a2, a3, note);
    fw_setlen(obj, a1, a2, a3, note, len);          /* the chosen note first */
    for (int k = 0; k < n; k++) {
        if ((notes[k] & 0xFF) == (note & 0xFF)) continue;
        hp_force = (int8_t)hp_cell_code(a1, a2, a3, notes[k]);
        fw_setlen(obj, a1, a2, a3, notes[k], len);
    }
    hp_force = -1;
}

/* LEN with the FX knob, from 0.25 to 64 steps in steps of 0.25.
 * Roland turns the position v (0..255) into v × 498 / 255 + 1 hundredths of a step
 * (0x6006_BE26..BE44), hence the maximum of 4.99; neither 0x6003_1244 nor playback
 * has this limit (checked in the emulator up to 78 steps). v is recovered
 * (Roland's formula is increasing, without duplicates): 256 positions × 25
 * hundredths = 64 steps. Hook: "bl 0x6003_1244" at 0x6006_BE50. */
void te_len_knob(void *obj, int a1, int a2, int a3, int note, int len)
{
    int v = ((len - 1) * 255 + 497) / 498;
    te_len(obj, a1, a2, a3, note, (v + 1) * 25);
}

/* ---- note chain: sound engine entry -------------------
 * Hook: "b.w 0x0100_FFE6" (dest 2 -> sound queue, queue = literal
 * 0x0101_2F40) at 0x0101_2E5C, in the bus dispatch 0x0101_2E18 (through the
 * ITCM veneer v_dest2). Every note played (pads, keyboard: cable 1) or read
 * by the sequencer (cable 8) goes through here before the sound; the recorder (dest
 * 4) does not see it here: only the notes played are recorded.
 * Order: CHORD (expansion, if CHORD.PAT) then ARP (if ARP.PAT), otherwise sound.
 * Bus functions (checked for ARP.PAT, see mods/arp/arp.c):
 * build 0x0101_26BC(msg, packet), free 0x0101_297A, extract the
 * packet 0x0101_26D4; USB-MIDI message if (msg[7] >> 1) == 3. */
typedef void (*msg_build_t)(void *msg, const uint8_t *pkt);
typedef void (*msg_free_t)(void *msg);
typedef void (*msg_get_t)(void *msg, uint8_t *out);
typedef int  (*q_post_t)(void *q, void *msg);
#define msg_build ((msg_build_t)0x010126BD)
#define msg_free  ((msg_free_t) 0x0101297B)
#define msg_get   ((msg_get_t)  0x010126D5)
#define snd_post  ((q_post_t)   0x0100FFE7)

static int deliver(void *q, void *msg)
{
    const te_arp_hdr_t *a = (const te_arp_hdr_t *)TE_ARP_HDR;
    if (a->magic == TE_ARP_MAGIC) return a->in(q, msg);
    return te_out(q, msg);
}

/* ---- SIDECHAIN  -----------------------------------
 * A note from a source pad lowers the volume of the tone tracks set to ON,
 * then lets it come back up. No sound detection: the DSP is not touched.
 *
 * Volume: CC 11 (Expression), which Roland sets to 127 on the 16 channels at
 * startup and never touches again (observed in the emulator, 1Bh Bch 0Bh
 * 7Fh). Level and Mix Level are therefore never changed. The message goes out on
 * the channel of the track through the sound queue, like the notes of ARP.PAT; the
 * consumer of the queue doubles it for the 2nd voice (channel + 8).
 * Queue: 0x2001_5930, literal 0x0101_2F40.
 * Clock: "bl 0x0103_00C0(obj, 10)" at 0x0102_6FF0, sequencer task,
 * every 10 ms even when stopped (measured: 9.9994 to 10.0006 ms), through the
 * ITCM veneer v_tick10.
 * Caution (freeze described at the emergency stop): nothing is sent if the value does not change, and
 * at most SC_MAX tracks per 10 ms step.
 * Sources: pads chosen in PAD EDIT (pad_src), on all drum tracks. */
#define SND_Q      (*(void *const *)0x01012F40)
#define fw_tick10  ((void (*)(void *, int))0x010300C1)
#define SC_MAX     4
#define SC_FULL    (127 << 8)
enum { SC_IDLE, SC_ATT, SC_REL };
static volatile uint8_t sc_st[TE_NTRK];
static volatile int32_t sc_lvl[TE_NTRK] = { SC_FULL, SC_FULL, SC_FULL, SC_FULL,
                                            SC_FULL, SC_FULL, SC_FULL, SC_FULL };
static volatile uint8_t sc_sent[TE_NTRK] = { 127, 127, 127, 127, 127, 127, 127, 127 };
static uint8_t sc_next;

static int sc_on(int t) { return val[t][K_SC] == SC_OFF + 1 && fw_trk_type(t) == 0; }
static int sc_floor(int t) { return SC_FULL * (20 - val[t][K_SCDEPTH]) / 20; }

static void sc_send(void *q, int t)
{
    uint32_t m[4];
    uint8_t v = (uint8_t)((sc_lvl[t] + 128) >> 8);
    if (v == sc_sent[t]) return;
    sc_sent[t] = v;
    const uint8_t k[4] = { 0x8B, (uint8_t)(0xB0 | t), 11, v };
    msg_build(m, k);
    snd_post(q, m);
    msg_free(m);
}

/* Note of each pad of a drum track: table 0x6022_77C0, read by
 * 0x6003_744C(obj, pad) (literal 0x6003_7454); the 16 notes were also observed
 * in the emulator by hitting the pads. */
#define PAD_NOTE ((const int8_t *)0x602277C0)
static int sc_source(int t, int note)
{
    uint16_t m = pad_src[t] & (uint16_t)~pad_mute[t];
    if (!m || !is_drum(t)) return 0;
    for (int p = 0; p < NSLOT; p++) if ((m >> p & 1) && PAD_NOTE[p] == note) return 1;
    return 0;
}

static void sc_fire(void *q)
{
    for (int t = 0; t < TE_NTRK; t++) {
        if (!sc_on(t)) continue;
        if (val[t][K_SCATT]) { sc_st[t] = SC_ATT; continue; }
        sc_st[t] = SC_IDLE;                         /* the 10 ms step leaves it alone */
        sc_lvl[t] = sc_floor(t);
        sc_send(q, t);
        sc_st[t] = SC_REL;
    }
}

static void ms_follow(void);
void te_tick10(void *obj, int ms)
{
    fw_tick10(obj, ms);
    for (int t = 0; t < TE_NTRK; t++) {
        int fl = sc_floor(t), d = SC_FULL - fl, l0 = sc_lvl[t], l = l0;
        uint8_t st0 = sc_st[t], st = st0;
        if (!sc_on(t)) { st = SC_IDLE; l = SC_FULL; }   /* off: full volume */
        else if (st == SC_ATT) {
            l -= d / (val[t][K_SCATT] ? val[t][K_SCATT] : 1) + 1;
            if (l <= fl) { l = fl; st = SC_REL; }
        } else if (st == SC_REL) {
            l += d / val[t][K_SCREL] + 1;
            if (l >= SC_FULL) { l = SC_FULL; st = SC_IDLE; }
        }
        /* a pad hit in the meantime (another task) keeps priority */
        if (sc_st[t] == st0 && sc_lvl[t] == l0) { sc_lvl[t] = l; sc_st[t] = st; }
    }
    if (panic_n) return;                            /* emergency stop: no mixing of CCs */
    ms_follow();
    for (int i = 0, n = 0; i < TE_NTRK && n < SC_MAX; i++) {
        int t = sc_next = (uint8_t)((sc_next + 1) % TE_NTRK);
        if ((uint8_t)((sc_lvl[t] + 128) >> 8) != sc_sent[t]) { sc_send(SND_Q, t); n++; }
    }
}

/* ---- Chromatic keyboard of a kit pad ------------
 * Drum track, pads displayed (screen state 55 = 3), pressing
 * NOTE = yellow keyboard that plays the last pad hit (state 99, written by
 * 0x6003_7D3E; PAD 1 if no pad has been hit); NOTE again = back to the 16 pads.
 * Keys like the keyboard of a tone track (table 0x6022_7570, also observed by
 * listening to the notes): pads 9 to 16 = white keys, 2 3 5 6 7 = black keys,
 * pads 1 and 8 = octave, pad 4 unused.
 *
 * Pitch: the pad always plays ITS note; just before, the wanted Key Offset
 * (-24..24) is sent to the sound engine. Frame observed in the emulator by turning
 * Key Offset in PAD EDIT (pads 1, 2, 9, 16, tracks 1 and 3), 4 words:
 *   91 9F D3 03 | A4 AB track i | A7 09 00 value | 91 AB (i << 6 | track)
 * track = voice of the sound engine: + 8 if 0x6073_AAE0[track] is not zero (Roland's
 * test at 0x0101_8824; it is the case after switching to Sound Src = CLIP).
 * i = note of the pad - 0x15; 9 = place of Key Offset. Sent like Roland does:
 * lock 0x0101_6334 / 0x0101_634A (taken by 0x0101_8A28 around its frame),
 * build 0x0101_270C, send 0x0101_100A(0x2000_0450, msg) (literal
 * 0x0102_1858), free 0x0101_297A. The kit setting is never changed: the
 * original value is read in the database and sent back on closing. Read
 * like 0x6007_864E: block 0xA9 + 5 x track, bank (16, or the clip), i, id 0x8C0. */
#define KB_PADSTATE  55
#define KB_LASTPAD   99
#define KB_BOOTPAD   8                          /* PAD 9, chosen by Roland at power-on */
#define KB_IDX(note) ((note) - 0x15)
#define kb_lock      ((void (*)(void))0x01016335)
#define kb_unlock    ((void (*)(void))0x0101634B)
#define kb_mbuild    ((void (*)(void *, const uint8_t *))0x0101270D)
#define kb_mfree     ((void (*)(void *))0x0101297B)
#define kb_ring      ((void (*)(void *, void *))0x0101100B)
#define KB_RINGOBJ   ((void *)0x20000450)
#define fw_led       ((void (*)(int, int, uint32_t))0x6001E6B9)     /* (32 + pad, lit, 0xRRGGBB) */
#define fw_bright    ((uint32_t (*)(uint32_t))0x60027351)           /* pad brightness set by the user */
#define fw_leds      ((void (*)(void *))0x60097A89)
#define LED_REDRAW   (*(volatile uint16_t *)0x605C4E10)             /* bit 0x40: pad colours */
#define KB_VOICE     ((const volatile uint32_t *)0x6073AAE0)        /* literal 0x0101_8994 */
#define KEY_NOTE     20
enum { KB_NONE = -1, KB_DOWN = -2, KB_UP = -3 };
static const int8_t kb_keys[16] = { KB_DOWN, 1, 3, KB_NONE, 6, 8, 10, KB_UP, 0, 2, 4, 5, 7, 9, 11, 12 };
static volatile int8_t kb_on, kb_trk, kb_pad, kb_oct, kb_base, kb_want, kb_held, kb_played;

static int kb_live(void) { return kb_on && cur_track() == kb_trk && fw_state(KB_PADSTATE) == 3; }

/* Key Offset of the kit, track t, pad p. The lock taken by knb_open is the one of
 * kb_send (0x0101_6334, read at KNB_DB + 20): so the sequencer can read it too. */
static int kb_read_base(int t, int p)
{
    uint32_t ctx[8];
    int bank = knb_bank(KNB, t), v;
    if (bank < 0) return 0;
    knb_open(ctx, KNB_DB, 0xA9 + 5 * t, bank, KB_IDX(PAD_NOTE[p]));
    v = (int8_t)knb_read(ctx, 0x8C0);
    knb_close(ctx);
    return v < -24 || v > 24 ? 0 : v;
}

/* pad left away from the pitch of the kit, for each of the 2 voices of a track */
static uint8_t hp_moved[2][TE_NTRK][NSLOT];
#define HP_MOVED(t, p) hp_moved[KB_VOICE[t] != 0][t][p]

static void kb_send(int t, int p, int base, int rel)
{
    int i = KB_IDX(PAD_NOTE[p]), part = t + (KB_VOICE[t] ? 8 : 0), end = i << 6 | part, off = base + rel;
    if (off < -24) off = -24;
    if (off > 24) off = 24;
    HP_MOVED(t, p) = rel != 0;
    const uint8_t w[4][4] = { { 0x91, 0x9F, 0xD3, 0x03 }, { 0xA4, 0xAB, (uint8_t)part, (uint8_t)i },
                              { 0xA7, 0x09, 0x00, (uint8_t)off },
                              { 0x91, 0xAB, (uint8_t)end, (uint8_t)(end >> 8) } };
    uint32_t m[4];
    kb_lock();
    for (int j = 0; j < 4; j++) { kb_mbuild(m, w[j]); kb_ring(KB_RINGOBJ, m); kb_mfree(m); }
    kb_unlock();
}

/* Pitch of pad p on the keyboard, outside -24..24 if the key plays nothing. */
static int kb_offset(int p)
{
    int k = kb_keys[p & 15];
    return k < 0 ? 127 : kb_base + 12 * kb_oct + k;
}
static int kb_ok(int off) { return off >= -24 && off <= 24; }

/* Last yellow key played, for the steps placed afterwards in SEQ: pitch
 * code (0 = the one of the kit). Forgotten as soon as a pad is chosen among the 16,
 * or when NOTE closes the keyboard. */
static volatile int8_t sq_trk, sq_pad, sq_code;
#define HP_CODE(rel) ((rel) ? (rel) + 25 : 0)

static void kb_close(void)
{
    kb_on = 0;
    kb_send(kb_trk, kb_pad, kb_base, 0);
    LED_REDRAW |= 0x40;
}

/* Last pad played or chosen; none since power-on: PAD 1. */
static int kb_target(void)
{
    int p = fw_state(KB_LASTPAD);
    return (p == KB_BOOTPAD && !kb_played) || p < 0 || p > 15 ? 0 : p;
}
static void pad_chosen(void) { kb_played = 1; }
static int kb_part(int pad) { return KB_IDX(PAD_NOTE[pad]); }

static void kb_toggle(void)
{
    char l[17];
    sq_code = 0;
    if (kb_on) { kb_close(); fw_popup(LCD, "PADS", "", 700, 0); return; }
    kb_pad = (int8_t)kb_target();
    kb_trk = (int8_t)cur_track();
    kb_oct = 0; kb_held = 0;
    kb_base = (int8_t)kb_read_base(kb_trk, kb_pad);
    kb_on = 1;
    LED_REDRAW |= 0x40;
    scpy(l, "PAD "); sint(l + 4, kb_pad + 1, 0);
    fw_popup(LCD, "CHROMATIC:", l, 700, 0);
}

static void kb_key(int key, int down)           /* buttons, screen task */
{
    if (down) kb_arm = key == KEY_NOTE && fw_state(KB_PADSTATE) == 3 && is_drum(cur_track()) && !fw_key(0);
    else if (key == KEY_NOTE && kb_arm) { kb_arm = 0; kb_toggle(); }
}

static void kb_tick(void)                       /* 50 ms, screen task */
{
    if (!kb_on) return;
    if (!kb_live() || !is_drum(kb_trk)) { kb_close(); return; }
    kb_base = (int8_t)kb_read_base(kb_trk, kb_pad);           /* Key Offset changed in PAD EDIT */
}

/* Hook: "bl 0x6003_744C(obj, pad)" at 0x6009_9B88, note of a pad hit
 * (drum track); < 0 = nothing is played (0x6009_9B3A). */
int te_pad_note(void *obj, int pad)
{
    (void)obj;
    if (!kb_live()) return PAD_NOTE[pad & 15];
    int off = kb_offset(pad);
    if (!kb_ok(off)) return -1;
    kb_want = (int8_t)off;
    sq_trk = kb_trk; sq_pad = kb_pad; sq_code = (int8_t)HP_CODE(off - kb_base);
    return PAD_NOTE[kb_pad];
}

/* Hook: "bl 0x6009_BFDC(state, value)" at 0x6003_7D3E, pad hit on a
 * drum track: remembers the last pad (state 99). Keyboard open: the pad played
 * stays the same, and pads 1 and 8 change the octave. */
#define fw_set_state ((void (*)(int, int))0x6009BFDD)
void te_pad_sel(int id, int v)
{
    if (id == KB_LASTPAD) kb_played = 1;
    if (id != KB_LASTPAD || !kb_live()) {
        if (id == KB_LASTPAD) sq_code = 0;      /* pad chosen among the 16 */
        fw_set_state(id, v);
        return;
    }
    int k = kb_keys[v & 15], o = kb_oct + (k == KB_UP) - (k == KB_DOWN);
    if (k >= KB_NONE) return;
    if (o < -2) o = -2;
    if (o > 1) o = 1;                           /* +1: up to +24 semitones */
    kb_oct = (int8_t)o;
    char l[24];
    scpy(l, "OCT SHIFT: "); sint(l + 11, o, 1);
    fw_popup(LCD, l, "", 700, 0);
}

/* Hook: "bl 0x6009_7A88(obj)" at 0x6009_79B2, the only call that draws the
 * pads. Track or NOTE held: Roland's display (mutes) stays. Keyboard open,
 * Roland's drawing is NOT called: redrawing its colours before the
 * yellow, on every hit, made the whole keyboard blink. */
void te_leds(void *obj)
{
    int kb = kb_live() && !fw_key(KEY_NOTE);
    for (int i = 6; i < 10; i++) if (fw_key(i)) kb = 0;
    if (!kb) { fw_leds(obj); return; }
    for (int i = 0; i < 16; i++) {
        int k = kb_keys[i];
        uint32_t c = k < KB_NONE ? 0x40FFFF : 0xFFFF00;             /* octave cyan, keys yellow */
        if (fw_state(68 + i) == 1) c = 0xFFFFFF;                    /* pad pressed (state 68 + pad) */
        /* octave: lit only after going down (pad 1) or up (pad 8) */
        int lit = k == KB_DOWN ? kb_oct < 0 : k == KB_UP ? kb_oct > 0 : kb_ok(kb_offset(i));
        fw_led(32 + i, lit, fw_bright(c));
    }
}

/* Rest of the chain for a note p[4]: CHORD (expansion) then ARP, then the sound. */
static int note_out(void *q, void *msg, const uint8_t *p)
{
    const te_chd_hdr_t *c = (const te_chd_hdr_t *)TE_CHD_HDR;
    uint8_t out[TE_NCH];
    int t = p[1] & 0x0F, on = (p[0] & 0x0F) == 9 && (p[1] & 0xF0) == 0x90 && p[3] != 0;
    /* Drum track: CHORD does nothing there, but its table of held notes swallowed a pad
     * hit while the sequencer is playing that same pad. */
    if (c->magic != TE_CHD_MAGIC || is_drum(t)) return deliver(q, msg);
    int n = c->expand(t, p[2] & 0x7F, on, out), r = 1;
    if (n > TE_NCH) n = TE_NCH;
    for (int i = 0; i < n; i++) {
        if (out[i] == (p[2] & 0x7F)) { r = deliver(q, msg); continue; }
        uint32_t m[4];
        uint8_t k[4] = { p[0], p[1], out[i], p[3] };
        msg_build(m, k);
        deliver(q, m);
        msg_free(m);
    }
    return r;
}

/* ---- Pitch in the steps ----------------------------------------------
 * REC and SEQ keep the pitch
 * played on the yellow keyboard, one per pad and per step, relative to the Key Offset
 * of the kit (changing that setting moves the whole melody).
 *
 * Storage: in the SUB byte of the slot (clip = [0x2000_0318 + 4 x track] +
 * clip x 0x5C40 + 0x3C0 + step x 0x60, SUB at +0x50 + slot; formula of
 * 0x0102_D188). SUB goes from 0 to 4; byte = SUB + 5 x code, code 0 = pitch of the kit,
 * 1..49 = -24..+24 semitones. Steps written without the mod therefore have code 0, and
 * step copies, clip copies and saving, which copy the byte, keep the
 * pitch (checked in the emulator). Drum tracks only.
 *
 * Writing: everything goes through 0x0102_C4FC(track, clip, step, note, [sp] velocity,
 * START, LEN, SUB, MUTE), called by REC (0x0102_EF58) and by the screen (veneer
 * 0x6001_A31E, 3 calls from 0x6003_1EF4). */
#define HP_CLIPS     ((uint8_t *const volatile *)0x20000318)         /* literal 0x0102_C6B0 */
#define HP_CURCLIP   ((const volatile int8_t *)0x6180020C)           /* literal 0x0102_C6AC, + 12 */
typedef void (*hp_ins_t)(int, int, int, int, int, int, int, int, int);
#define fw_ins       ((hp_ins_t)0x0102C4FD)
#define fw_step_read ((void (*)(int, int, int, int8_t *))0x0102D189)
#define fw_step_prob ((int (*)(int, int, int))0x0102D729)
#define fw_rec_on    ((void (*)(uint8_t *, int, int, int, int))0x0102EC5D)
#define fw_rec_step  ((void (*)(uint8_t *, int))0x0102EED9)

static int hp_pad(int note)
{
    for (int p = 0; p < NSLOT; p++) if (PAD_NOTE[p] == note) return p;
    return -1;
}

/* Slot 0 of the step: notes at +0x10, SUB at +0x50. */
static uint8_t *hp_step(int t, int clip, int step)
{
    if (t < 0 || t >= TE_NTRK || step < 0 || step > 127) return 0;
    if (clip < 0) clip = HP_CURCLIP[t];
    if (clip < 0 || clip > 15 || !HP_CLIPS[t]) return 0;
    return HP_CLIPS[t] + clip * 0x5C40 + 0x3C0 + step * 0x60;
}

/* Pitch code of the note in this step; -1 if it is not there. */
static int hp_cell_code(int t, int clip, int step, int note)
{
    const uint8_t *c = hp_step(t, (int16_t)clip, (uint16_t)step);
    if (!c || !is_drum(t)) return -1;
    for (int i = 0; i < NSLOT; i++) if (c[0x10 + i] == (uint8_t)note) return c[0x50 + i] / 5;
    return -1;
}

static int hp_sub(int t, int sub, int code) { return code > 0 && is_drum(t) ? (sub & 0xFF) % 5 + 5 * code : sub; }

/* Step written by the screen. In order: forced pitch (LEN), the one
 * the note already had in this step, the last yellow key. */
void te_ins_ui(int t, int clip, int step, int note, int vel, int start, int len, int sub, int mute)
{
    int c = hp_force;
    if (c < 0) c = hp_cell_code(t, clip, step, note);
    if (c < 0) c = t == sq_trk && sq_code && PAD_NOTE[sq_pad] == (int8_t)note ? sq_code : 0;
    fw_ins(t, clip, step, note, vel, start, len, hp_sub(t, sub, c), mute);
}

/* REC. Roland notes a hit in the list of the current step (obj + 156 x track:
 * 16 x {note, velocity, START, end} at +0x1C, flags at +0x0C) or, after the
 * middle of the step, of the next step (+0x5C), and ignores a 2nd hit of the same pad in
 * the same step. Steps are written when moving on to the next step. So we follow its
 * lists: the pitch is kept only if the hit was. */
static uint8_t rec_code[TE_NTRK][2][NSLOT];

static uint32_t rec_find(const uint8_t *e, int list, int note)
{
    for (int i = 0; i < 16; i++) {
        const uint8_t *c = e + (list ? 0x5C : 0x1C) + 4 * i;
        if (c[0] == (uint8_t)note)
            return 1u << 31 | (uint32_t)(list ? 0 : e[0x0C + i] != 0) << 24 | (uint32_t)c[2] << 16 | (uint32_t)c[1] << 8 | c[3];
    }
    return 0;
}

void te_rec_on(uint8_t *obj, int t, int note, int vel, int x)
{
    int p = t >= 0 && t < TE_NTRK && vel && is_drum(t) ? hp_pad(note) : -1;
    const uint8_t *e = obj + 156 * t;
    uint32_t a = 0, b = 0;
    if (p >= 0) { a = rec_find(e, 0, note); b = rec_find(e, 1, note); }
    fw_rec_on(obj, t, note, vel, x);
    if (p < 0) return;
    uint8_t c = kb_on && t == kb_trk && p == kb_pad ? (uint8_t)HP_CODE(kb_want - kb_base) : 0;
    if (rec_find(e, 0, note) != a) rec_code[t][0][p] = c;
    if (rec_find(e, 1, note) != b) rec_code[t][1][p] = c;
}

void te_rec_step(uint8_t *obj, int t)
{
    uint16_t next = 0;
    if (t >= 0 && t < TE_NTRK)
        for (int p = 0; p < NSLOT; p++) if (rec_find(obj + 156 * t, 1, PAD_NOTE[p])) next |= (uint16_t)(1u << p);
    fw_rec_step(obj, t);
    for (int p = 0; next; p++, next >>= 1) if (next & 1) rec_code[t][0][p] = rec_code[t][1][p];
}

void te_ins_live(int t, int clip, int step, int note, int vel, int start, int len, int sub, int mute)
{
    int p = t >= 0 && t < TE_NTRK ? hp_pad((int8_t)note) : -1;
    fw_ins(t, clip, step, note, vel, start, len, p < 0 ? sub : hp_sub(t, sub, rec_code[t][0][p]), mute);
}

/* STEP EDIT and step colours: SUB without the pitch. Hooks in the 2 functions
 * specific to SUB (0x6003_14EE, 0x6003_1552) and in the one of the 4 knobs
 * (0x6005_1580: reads, scales, writes any parameter), which STEP EDIT
 * goes through when SUB is turned (observed in the emulator). There, -4 means "the chosen step":
 * translated by 0x6009_C7FC, as in 0x6009_CB2C. */
#define fw_set_param5 ((void (*)(int, int, int, int, int))0x6009CB9D)
#define fw_where      ((int (*)(int))0x6009C7FD)
static int is_sub(int grp, int id) { return grp >= 0xA1 && grp < 0xA1 + TE_NTRK && id >= 0x69A && id < 0x69A + NSLOT; }

static uint8_t *sub_at(int grp, int id, int step, int clip)
{
    uint8_t *c = is_sub(grp, id) ? hp_step(grp - 0xA1, (int16_t)fw_where(clip), (int16_t)fw_where(step)) : 0;
    return c ? c + 0x50 + (id - 0x69A) : 0;
}

/* Read in the clip itself: 0x6009_CB2C returns 0 for a value outside 0..4. */
int te_get_sub(int grp, int id, int step, int clip)
{
    const uint8_t *c = sub_at(grp, id, step, clip);
    return c ? *c % 5 : fw_get_param(grp, id, step, clip);
}

/* Text of a setting on the screen (0x6009_BD90): Roland reads the value a 1st time
 * (0x6009_BDEE), then reads it again through 0x6003_839C (0x6009_BE78) to make the text.
 * The 1st read tells if it is a SUB, the 2nd then returns the value without the pitch. */
static int shown_sub = -1;
int te_shown(int grp, int id, int step, int clip)
{
    int v = te_get_sub(grp, id, step, clip);
    shown_sub = is_sub(grp, id) ? v : -1;
    return v;
}

int te_shown_again(void *db, void *desc)
{
    int v = ((int (*)(void *, void *))0x6003839D)(db, desc);
    return shown_sub < 0 ? v : shown_sub;
}

void te_set_sub(int grp, int id, int v, int step, int clip)
{
    uint8_t *c = sub_at(grp, id, step, clip);
    int k = c ? *c / 5 : 0;
    fw_set_param5(grp, id, v, step, clip);
    if (k && v >= 0 && v < 5) *c = (uint8_t)(v + 5 * k);
}

/* ---- Rotating the steps of a single pad ------------------------------------
 * NOTE UTILITY, drum track, line ShiftNote
 * Left or Right: SHIFT + wheel rotates the steps of the chosen pad only, one step per
 * detent, in the direction of the wheel. Clicking keeps the rotation of the whole clip.
 * Screen 96 (observed in the emulator); its buttons are at 0x6009_0FE0, the chosen
 * line at 0x602D_7CEC (literal 0x6009_10E4: 0 Left, 1 Right, 2 Quantize). A
 * tone track has another screen (0x6007_DE90). There, SHIFT + wheel used to jump 10 lines.
 * Chosen clip = state 29 (0x6005_51B4); length = param 0xC5 + track, id 0x59D,
 * like Roland's rotation (0x6005_5168 -> 0x6003_1558). Pad = state 99, the one of the
 * steps placed in SEQ. Written with Roland's functions: 0x0102_C4FC (replaces the
 * note of the step) and 0x0102_C7D4(track, clip, step, note) (erases); the whole slot follows
 * (probability, velocity, START, LEN, SUB and pitch). */
#define SCR_NOTEUTIL 96
#define NU_LINE      (*(const volatile int32_t *)0x602D7CEC)
#define fw_erase     ((void (*)(int, int, int, int))0x0102C7D5)

static int rot_pad(int t, int clip, int len, int note, int right)
{
    static struct { uint8_t on, c[6]; } old[128];
    int n = 0;
    for (int s = 0; s < len; s++) {
        const uint8_t *c = hp_step(t, clip, s);
        if (!c) return 0;
        old[s].on = 0;
        for (int i = 0; i < NSLOT && !old[s].on; i++)
            if (c[0x10 + i] == (uint8_t)note) {
                for (int k = 0; k < 6; k++) old[s].c[k] = c[16 * k + i];
                old[s].on = 1; n++;
            }
    }
    for (int s = 0; n && s < len; s++) {
        int from = right ? (s ? s - 1 : len - 1) : (s + 1 < len ? s + 1 : 0);
        const uint8_t *c = old[from].c;             /* MUTE, note, velocity, START, LEN, SUB */
        if (old[from].on) fw_ins(t, clip, s, note, c[2], (int8_t)c[3], c[4], c[5], c[0]);
        else if (old[s].on) fw_erase(t, clip, s, note);
    }
    return n;
}

static int rot_wheel(int d)
{
    int t = cur_track(), clip = fw_state(29), p = fw_state(KB_LASTPAD), line = NU_LINE, n = 0;
    if (!d || !fw_key(0) || fw_cur_scr() != SCR_NOTEUTIL || !is_drum(t) || line < 0 || line > 1) return 0;
    if (p < 0 || p >= NSLOT) return 1;
    int len = fw_get_param(0xC5 + t, 0x59D, -1, clip);
    if (len < 1 || len > 128) return 1;
    for (int k = d < 0 ? -d : d; k > 0; k--) n = rot_pad(t, clip, len, PAD_NOTE[p], d > 0);
    char l[20];
    scpy(l, "PAD "); sint(l + 4, p + 1, 0);
    fw_popup(LCD, l, !n ? "(Note Empty)" : d > 0 ? "Shift Right" : "Shift Left", 700, 0);
    LED_REDRAW |= 0x40;
    return 1;
}

/* Roland's COPY NOTE / PASTE NOTE (0x6005_4CA8) create the note again without SUB, but
 * are called by a button of the MC-707 (id 54) that the MC-101 does not have. */

/* ---- Euclidean engine per kit pad -----------------------------------
 * Like the EUCLIDEAN mode
 * of the Digitone II (manual, p. 46): two generators, one rotation each, a
 * common rotation, an operator; plus the length of the cycle and the velocity.
 *
 * Storage: in the clip (0x5C40 bytes, saved and copied as a whole by Roland),
 * the last 112 bytes, 7 per pad, at +0x5BD0. This 128-byte block (+0x5BC0)
 * is group 0x14 + 7 x track: only its first 9 bytes have a parameter
 * (ids 0x720..0x728). Surveyed for the 279 groups: address function of each
 * group (table 0x0103_0894, 16 bytes per group) run in the emulator;
 * no other group ends in this block.
 *   +0 Pulse 1 ^ 4, bit 7 = ON   +1 Pulse 2         +2 Rotate 1, bit 7 = operator bit 0
 *   +3 Rotate 2, bit 7 = operator bit 1   +4 Rotate All   +5 Length (0 = CLIP)
 *   +6 Velocity ^ 100
 * A new clip (all 0) therefore has: OFF, 4 pulses, OR, CLIP, velocity 100.
 *
 * Playback: Roland reads the 16 slots of each step (probability then contents). For
 * a pad in EUCL, its slots are returned empty, and its computed hits take the
 * free slots: everything else (mute, sidechain, gate, swing) follows the normal path
 * of a step. Nothing is written to the steps. */
#define EC_OFF       0x5BD0
#define EC_SIZE      7
#define EC_LENB      0x301                      /* clip length: id 0x59D, group 0x10 = clip + 0x300 */
#define EC_NMUTE     0x310                      /* note muted in the clip, read by 0x0102_D1DE..D1F0 */
#define EC_TRK(t)    ((const volatile uint8_t *)0x61991810 + 256 * (t))         /* literal 0x0102_D328 */
#define EC_TRK_ON    0x218                      /* 0: the track plays nothing (0x0102_D72E) */
#define EC_TRK_MUTE  0x22C                      /* + pad: muted pad (0x0102_D21A..D31A; pad 9 = +0x234) */
#define EC_GATE      80                         /* length of a step placed in SEQ */
#define fw_clip_mark ((void (*)(int, int))0x01016303)                   /* (track, clip): clip modified, like 0x0102_C22A */

static uint8_t *ec_clip(int t, int clip) { uint8_t *c = hp_step(t, clip, 0); return c ? c - 0x3C0 : 0; }

static int s7(int b) { b &= 0x7F; return b > 63 ? b - 128 : b; }

static int ec_get(const uint8_t *e, int k)
{
    switch (k) {
    case EC_ON:   return e[0] >> 7;
    case EC_P1:   return (e[0] & 0x7F) ^ 4;
    case EC_R1:   return s7(e[2]);
    case EC_P2:   return e[1] & 0x7F;
    case EC_R2:   return s7(e[3]);
    case EC_RALL: return s7(e[4]);
    case EC_OP:   return e[2] >> 7 | (e[3] >> 7) << 1;
    case EC_LEN:  return e[5] & 0x7F;
    default:      return (e[6] & 0x7F) ^ 100;
    }
}

static void ec_put(uint8_t *e, int k, int v)
{
    switch (k) {
    case EC_ON:   e[0] = (uint8_t)((e[0] & 0x7F) | (v ? 0x80 : 0)); break;
    case EC_P1:   e[0] = (uint8_t)((e[0] & 0x80) | (v ^ 4)); break;
    case EC_R1:   e[2] = (uint8_t)((e[2] & 0x80) | (v & 0x7F)); break;
    case EC_P2:   e[1] = (uint8_t)v; break;
    case EC_R2:   e[3] = (uint8_t)((e[3] & 0x80) | (v & 0x7F)); break;
    case EC_RALL: e[4] = (uint8_t)(v & 0x7F); break;
    case EC_OP:   e[2] = (uint8_t)((e[2] & 0x7F) | (v & 1) << 7); e[3] = (uint8_t)((e[3] & 0x7F) | (v >> 1 & 1) << 7); break;
    case EC_LEN:  e[5] = (uint8_t)v; break;
    default:      e[6] = (uint8_t)(v ^ 100); break;
    }
}

/* k hits spread over n steps, the first on step 0, shifted by r steps. */
static int ec_gen(int i, int n, int k, int r)
{
    i = (i - r) % n;
    if (i < 0) i += n;
    return i * k % n < k;                       /* k >= n: every step */
}

static int ec_hit(const uint8_t *clip, int p, int step)
{
    const uint8_t *e = clip + EC_OFF + EC_SIZE * p;
    int n = ec_get(e, EC_LEN);
    if (!n) n = clip[EC_LENB];
    if (n < 1 || n > 128) n = 16;
    int i = step % n - ec_get(e, EC_RALL);
    int a = ec_gen(i, n, ec_get(e, EC_P1), ec_get(e, EC_R1));
    int b = ec_gen(i, n, ec_get(e, EC_P2), ec_get(e, EC_R2));
    switch (ec_get(e, EC_OP)) {
    case 0:  return a | b;
    case 1:  return a ^ b;
    case 2:  return a & b;
    default: return a & !b;
    }
}

/* What Roland must read in each of the 16 slots of the step: -1 = its real slot,
 * -2 = empty, 0..15 = computed hit of this pad. Rebuilt at slot 0 of each step (the
 * current step, then the next one), so a setting being turned is heard on the next step. */
static int8_t ec_map[NSLOT];
static uint8_t ec_vel[NSLOT];

static void ec_plan(int t, int step)
{
    const uint8_t *clip = ec_clip(t, -1), *c;
    uint32_t on = 0, hit = 0;
    for (int i = 0; i < NSLOT; i++) ec_map[i] = -1;
    if (!clip || !(c = hp_step(t, -1, step))) return;
    for (int p = 0; p < NSLOT; p++)
        if (clip[EC_OFF + EC_SIZE * p] & 0x80) on |= 1u << p;
    if (!on || !is_drum(t)) return;
    for (int p = 0; p < NSLOT; p++)
        if ((on >> p & 1) && !EC_TRK(t)[EC_TRK_MUTE + p] && !clip[EC_NMUTE + (uint8_t)PAD_NOTE[p]] && ec_hit(clip, p, step)) {
            hit |= 1u << p;
            ec_vel[p] = (uint8_t)ec_get(clip + EC_OFF + EC_SIZE * p, EC_VEL);
        }
    for (int i = 0, g = 0; i < NSLOT; i++) {
        int note = (int8_t)c[0x10 + i], p = note < 0 ? -1 : hp_pad(note);
        if (note >= 0 && (p < 0 || !(on >> p & 1))) continue;
        while (g < NSLOT && !(hit >> g & 1)) g++;
        ec_map[i] = g < NSLOT ? (int8_t)g++ : -2;
    }
}

/* Probability (0x0102_D728): 0 = always plays, 100 = does not play. */
static int ec_prob(int t, int step, int slot)
{
    if (t < 0 || t >= TE_NTRK || slot < 0 || slot >= NSLOT) return fw_step_prob(t, step, slot);
    if (!slot) ec_plan(t, step);
    if (ec_map[slot] == -1) return fw_step_prob(t, step, slot);
    return ec_map[slot] >= 0 && EC_TRK(t)[EC_TRK_ON] ? 0 : 100;
}

/* Hook of the 2nd probability read (next step, 0x0102_BAC8). */
int te_read_prob2(int t, int step, int slot) { return ec_prob(t, step, slot); }

/* Contents of a slot (0x0102_D188): note, velocity, START, length, SUB. */
static void ec_step_read(int t, int step, int slot, int8_t *out)
{
    int g = t >= 0 && t < TE_NTRK && slot >= 0 && slot < NSLOT ? ec_map[slot] : -1;
    if (g == -1) { fw_step_read(t, step, slot, out); return; }
    out[0] = g < 0 ? -1 : (int8_t)PAD_NOTE[g];
    out[1] = g < 0 ? 0 : (int8_t)ec_vel[g];
    out[2] = 0; out[3] = EC_GATE; out[4] = 0;
}

/* Clip created, deleted, or new project: the official firmware resets its own bytes to
 * their initial values, not ours. Its 4 paths (0x0101_9A90, 0x0101_A4EE, 0x0101_A55A
 * = 0x0101_A53C "clip created or deleted", 0x0101_A99A) end with 0x0101_98E2(obj,
 * track, clip), which starts with "bl 0x0101_6302(track, clip)" at 0x0101_98EC. */
void te_clip_init(int t, int clip)
{
    fw_clip_mark(t, clip);
    uint8_t *c = clip < 0 ? 0 : ec_clip(t, clip);
    for (int i = 0; c && i < EC_SIZE * NSLOT; i++) c[EC_OFF + i] = 0;
}

/* EUCL EDIT page: chosen clip (state 29) of the chosen track, chosen pad (state 99). */
static uint8_t *ec_sel(int *t, int *clip)
{
    int p = fw_state(KB_LASTPAD);
    *t = cur_track(); *clip = fw_state(29);
    uint8_t *c = is_drum(*t) && p >= 0 && p < NSLOT ? ec_clip(*t, *clip) : 0;
    return c ? c + EC_OFF + EC_SIZE * p : 0;
}

static int ec_ui_get(int k)
{
    static const uint8_t zero[EC_SIZE];
    int t, clip;
    const uint8_t *e = ec_sel(&t, &clip);
    return ec_get(e ? e : zero, k);
}

static void ec_ui_set(int k, int v)
{
    int t, clip;
    uint8_t *e = ec_sel(&t, &clip);
    if (!e || v < ec_min[k] || v > ec_max[k]) return;
    ec_put(e, k, v);
    fw_clip_mark(t, clip < 0 ? HP_CURCLIP[t] : clip);
    LED_REDRAW |= 0x40;
}

/* Colours of the 16 steps in SEQ: "bl 0x6001_E6B8(32 + i, mode, colour)" at
 * 0x6009_8996 (mode 1) and 0x6009_89B2 (mode 3: step being played). First step
 * displayed = 0x6003_7038(0x60A9_4430), like the official firmware at 0x6009_88FA. Pad in EUCL:
 * computed hits in blue, its hidden steps (red) off, the rest unchanged. */
#define fw_seq_first ((int (*)(void *))0x60037039)
#define SEQ_VIEW     ((void *)0x60A94430)
void te_led_step(int id, int mode, uint32_t c)
{
    int t, clip;
    const uint8_t *e = ec_sel(&t, &clip);
    if (e && (e[0] & 0x80)) {
        const uint8_t *base = ec_clip(t, clip);
        int step = fw_seq_first(SEQ_VIEW) + id - 32, p = fw_state(KB_LASTPAD);
        if (step >= 0 && step < base[EC_LENB] && ec_hit(base, p, step)) c = fw_bright(mode == 3 ? 0x90D0FF : 0x0030FF);
        else if (mode == 3) c = fw_bright(0xFFFFFF);
        else if ((c >> 16 & 0xFF) > (c & 0xFF)) c = 0;
    }
    fw_led(id, mode, c);
}

/* Playback. At the start of each step, Roland reads its 16 slots (0x0102_B932) then
 * those of the next step (0x0102_BAFE) for the early notes (negative START, SUB
 * at 0), played during the current step. We return SUB alone, and keep for
 * each pad the pitch of the current step, the number of notes it still has to
 * play (SUB repeats it), and the pitch of the early note. The probability
 * draw, called before each slot of the current step (0x0102_B8FC), marks the
 * start of a step: everything the previous step did not play (muted pad, note played by
 * hand over it in REC) is forgotten. */
static struct { uint8_t cur, left, next, wait, early, was; } hp[TE_NTRK][NSLOT];

static void ms_step(int step);
static void ms_step_note(int n);
static void hz_step_note(int n);
static uint8_t hz_first;                            /* 1st note of the HARMONIZER step */
int te_read_prob(int t, int step, int slot)
{
    if (!slot && t >= 0 && t < TE_NTRK)
        for (int p = 0; p < NSLOT; p++) {
            hp[t][p].left = hp[t][p].wait = 0;
            hp[t][p].was = hp[t][p].early;
            hp[t][p].early = 0;
        }
    if (t == master && !slot) ms_step(step);
    if (t == harm && !slot) hz_first = 1;
    return ec_prob(t, step, slot);
}

void te_read_cur(int t, int step, int slot, int8_t *out)
{
    ec_step_read(t, step, slot, out);
    if (t == master && out[0] >= 0) ms_step_note(out[0]);
    if (t == harm && out[0] >= 0) hz_step_note(out[0]);
    int c = (uint8_t)out[4], sub = c % 5, p;
    out[4] = (int8_t)sub;
    if (out[0] < 0 || t < 0 || t >= TE_NTRK || (p = hp_pad(out[0])) < 0) return;
    hp[t][p].cur = (uint8_t)(c / 5);
    /* early and already played during the previous step: nothing left to play */
    hp[t][p].left = sub ? (sub == 4 ? 2 : (uint8_t)(sub + 1)) : !(out[2] < 0 && hp[t][p].was);
}

void te_read_next(int t, int step, int slot, int8_t *out)
{
    ec_step_read(t, step, slot, out);
    int c = (uint8_t)out[4], sub = c % 5, p;
    out[4] = (int8_t)sub;
    if (out[0] < 0 || sub || out[2] >= 0 || t < 0 || t >= TE_NTRK || (p = hp_pad(out[0])) < 0) return;
    hp[t][p].next = (uint8_t)(c / 5);
    hp[t][p].wait = 1;
}

/* Pitch of the note the sequencer is playing now, in semitones. */
static int hp_play(int t, int p)
{
    int c = hp[t][p].cur;
    if (hp[t][p].left) hp[t][p].left--;
    else if (hp[t][p].wait) { c = hp[t][p].next; hp[t][p].wait = 0; hp[t][p].early = 1; }
    return c ? c - 25 : 0;
}

/* ---- MASTER track ---------------------------------------------------------
 * A track like MASTER on the OP-Z,
 * without sound, whose note transposes the chosen tracks. C4 (60) = nothing.
 *
 * It is a tone track whose slot 0 is M_MAGIC; its notes stop in
 * te_dest2. The other tracks are transposed AFTER CHORD and ARP (te_out, also called
 * by ARP.PAT): a held arpeggio follows. The recorder is upstream: it keeps
 * the note played. A note already sounding follows too, without a new attack (ms_sync). Drum track: the
 * note chooses the pad, so its Key Offset is moved instead (kb_send).
 *
 * Order: on each tick 0x0102_F374 advances the tracks from 0 to 7 ("bl 0x0102_AE78" at
 * 0x0102_F3DA, objects of 0x730 bytes, track number at +0x20). The MASTER track
 * is advanced first, so that a step acts on the notes of the same step.
 *
 * Speed: duration of a step in ticks (u16, +6), computed by 0x0102_D988(track, obj),
 * "bl" at 0x0102_B62C; it is multiplied by 2, 4, 8 or 16. The official firmware can already
 * change this duration during playback (Scale of the clip), keeping the current step. */
#define MS_CENTER    60
#define TRK_OBJ      0x730
#define fw_seq_trk   ((void (*)(uint8_t *))0x0102AE79)
#define fw_step_prm  ((void (*)(int, uint16_t *))0x0102D989)
static volatile int8_t ms_seq = -1, ms_live = -1;   /* note of the sequence, of the keyboard */
static volatile uint32_t ms_down[2][4];             /* held keys: sequence, keyboard */
static uint8_t ms_first;                            /* 1st note of the step */
static uint8_t ms_cur[TE_NTRK][128] __attribute__((aligned(4))), ms_cnt[TE_NTRK][128];     /* pitch played + 1; notes per pitch */
static volatile int8_t ms_bend[TE_NTRK];            /* Pitch Bend sent, in semitones */
static uint8_t ms_wide[TE_NTRK];                    /* Bend Range set to 24 by us */
static uint8_t ms_voice[TE_NTRK];                   /* voice of the track (KB_VOICE) that received this Pitch Bend */
static uint16_t ms_idle[TE_NTRK];                   /* 10 ms passes without a held note */

static int ms_lowest(int w)
{
    for (int n = 0; n < 128; n++) if (ms_down[w][n >> 5] >> (n & 31) & 1) return n;
    return -1;
}

/* MASTER note, keyboard (live) or sequence. Released or finished: the transposition
 * is cancelled, or goes back to the lowest of the keys still held.
 * LATCH only applies to the sequence, read at the start of the step (ms_step_note). */
static void ms_note(int n, int on, int live)
{
    volatile uint32_t *d = &ms_down[live][n >> 5];
    volatile int8_t *cur = live ? &ms_live : &ms_seq;
    if (!live && !mval[M_STYLE]) return;
    if (on) { *d |= 1u << (n & 31); *cur = (int8_t)n; return; }
    *d &= ~(1u << (n & 31));
    if (*cur == n) *cur = (int8_t)ms_lowest(live);
}

/* LATCH: note locked to the start of the step (the lowest if there are several),
 * held until the next one or the end of the bar, 16 steps of this track. */
static void ms_step(int step)
{
    ms_first = 1;
    if (!mval[M_STYLE] && !(step & 15)) ms_seq = -1;
}
static void ms_step_note(int n)
{
    if (mval[M_STYLE]) return;
    if (ms_first || n < ms_seq) ms_seq = (int8_t)n;
    ms_first = 0;
}

/* ---- HARMONIZER track -----------------------------------------------------
 * After the Harmonizer of the OXI One: a
 * track without sound where chords are written or played; the chosen tone tracks keep
 * their rhythm and take their notes from the chord. Applied in ms_map, before MASTER.
 *
 * Keyboard (has priority): the chord is the set of held keys. It does not shrink
 * when fingers are lifted one by one; once everything is released, it is cancelled. Sequence: chord read at the start of the step, before the other tracks; an empty
 * step keeps the last chord, stopping forgets it. */
static volatile uint32_t hz_down[4], hz_key[4], hz_seq[4];     /* held keys, chord of the keyboard, of the sequence */

static void hz_zero(volatile uint32_t *b) { for (int i = 0; i < 4; i++) b[i] = 0; }

static void hz_note(int n, int on)
{
    uint32_t any = 0;
    if (on) hz_down[n >> 5] |= 1u << (n & 31);
    else    hz_down[n >> 5] &= ~(1u << (n & 31));
    for (int i = 0; i < 4; i++) any |= hz_down[i];
    if (on || !any) for (int i = 0; i < 4; i++) hz_key[i] = hz_down[i];
}

static void hz_step_note(int n)
{
    if (hz_first) { hz_zero(hz_seq); hz_first = 0; }
    hz_seq[n >> 5] |= 1u << (n & 31);
}

/* Chord note for a note of track t.
 * NEAR: the closest note of the chord, all octaves included (distance <= 6).
 * DEGREE: C = 1st note of the chord from the bottom, D = 2nd, E = 3rd... (a black
 * key counts as the white one below), then the chord starts again an octave up; C4
 * gives the 1st note exactly as played. Distance limited to Max Octave (0: the closest). */
static int hz_map(int t, int note)
{
    static const uint8_t deg[12] = { 0, 0, 1, 1, 2, 3, 3, 4, 4, 5, 5, 6 };
    uint8_t c[16];
    int n = 0, h = harm, x = note;
    if (h < 0 || t == h || !hval[H_T1 + t] || !EC_TRK(h)[EC_TRK_ON]) return note;
    const volatile uint32_t *b = hz_key[0] | hz_key[1] | hz_key[2] | hz_key[3] ? hz_key : hz_seq;
    for (int i = 0; i < 128 && n < 16; i++) if (b[i >> 5] >> (i & 31) & 1) c[n++] = (uint8_t)i;
    if (!n) return note;
    if (!hval[H_MODE]) {
        int best = 12;
        for (int i = 0; i < n; i++) {
            int d = (c[i] - note + 132) % 12;
            if (d > 6) d -= 12;
            if ((d < 0 ? -d : d) < (best < 0 ? -best : best)) best = d;
        }
        x += best;
    } else {
        int i = deg[note % 12], lim = hval[H_OCT] ? 12 * hval[H_OCT] : 6;
        x = c[i % n] + 12 * (i / n + note / 12 - 5);
        while (x - note > lim) x -= 12;
        while (note - x > lim) x += 12;
    }
    while (x < 0) x += 12;
    while (x > 127) x -= 12;
    return x;
}

static void ms_seq_off(void) { ms_seq = -1; for (int i = 0; i < 4; i++) ms_down[0][i] = 0; }

static void ms_forget(void)
{
    ms_seq_off(); ms_live = -1;
    for (int i = 0; i < 4; i++) ms_down[1][i] = 0;
    hz_zero(hz_down); hz_zero(hz_key); hz_zero(hz_seq);
    for (int t = 0; t < TE_NTRK; t++) for (int n = 0; n < 128; n++) ms_cur[t][n] = ms_cnt[t][n] = 0;
}

/* 50 ms: playback stopped = back to 0; MASTER track deleted = forget everything. */
static void ms_tick(void)
{
    static uint8_t was;
    uint8_t run = fw_playing() != 0;
    if (was && !run) { ms_seq_off(); hz_zero(hz_seq); }
    was = run;
    if (harm < 0) { hz_zero(hz_down); hz_zero(hz_key); hz_zero(hz_seq); }
    if (fw_cur_scr() == SCR_TEMENU && sp_of(cur_track()) >= 0) ms_open();     /* its page, without the menu */
    if (master < 0 && (ms_seq >= 0 || ms_live >= 0)) { ms_seq_off(); ms_live = -1; ms_down[1][0] = ms_down[1][1] = ms_down[1][2] = ms_down[1][3] = 0; }
}

/* Interval in semitones of the current note; MASTER track muted: 0. */
static int ms_semi(int t)
{
    int m = master, n = ms_live >= 0 ? ms_live : ms_seq;
    if (m < 0 || t == m || !mval[M_T1 + t] || n < 0 || !EC_TRK(m)[EC_TRK_ON]) return 0;
    return n - MS_CENTER;
}
static int ms_drum(int t) { return ms_semi(t); }

/* Degree number i of the scale (0 = tonic) <-> semitones from the tonic. */
static int ms_degree(uint16_t g, int s, int *rest)
{
    int o = (s + 1200) / 12 - 100, pc = s - 12 * o, i = -1, n = 0, at = 0;
    for (int k = 0; k < 12; k++) if (g >> k & 1) { n++; if (k <= pc) { i++; at = k; } }
    *rest = pc - at;
    return o * n + i;
}
static int ms_pitch(uint16_t g, int d)
{
    int n = 0, k = -1;
    for (int j = 0; j < 12; j++) n += g >> j & 1;
    int o = (d + 100 * n) / n - 100;
    for (d -= o * n; d >= 0; d--) do k++; while (!(g >> k & 1));
    return 12 * o + k;
}

/* Chromatic scale: + interval. Otherwise the MASTER note counts degrees (in Major, D4 =
 * +1, E4 = +2) and each note goes up by that many degrees in KEY + SCALE; a note
 * outside the scale keeps its distance to the degree below. */
static int ms_map(int t, int note)
{
    int s = ms_semi(t), x, r, r0;
    note = hz_map(t, note);                         /* HARMONIZER first */
    x = note + s;
    if (!s) return note;
    if (mval[M_SCALE] > 0) {
        uint16_t g = scale_m[mval[M_SCALE]];
        int d = ms_degree(g, s, &r0), i = ms_degree(g, note - mval[M_KEY], &r);
        x = mval[M_KEY] + ms_pitch(g, i + d) + r;
    }
    while (x < 0) x += 12;
    while (x > 127) x -= 12;
    return x;
}

static int ms_post(void *q, const uint8_t *p, int note)
{
    uint32_t m[4];
    uint8_t k[4] = { p[0], p[1], (uint8_t)note, p[3] };
    msg_build(m, k);
    int r = snd_post(q, m);
    msg_free(m);
    return r;
}

/* End of a transposed note: only if no other note is playing this pitch any more. */
static int ms_end(void *q, int t, int note, const uint8_t *p)
{
    int x = ms_cur[t][note] - 1;
    ms_cur[t][note] = 0;
    if (ms_cnt[t][x] && --ms_cnt[t][x]) return 1;
    return ms_post(q, p, x);
}

/* Notes already sounding.
 * The pitch is moved with the Pitch Bend of the track, with Bend Range at 24 semitones.
 * ms_cur keeps the note SENT: pitch heard = note sent + ms_bend.
 *
 * Frames observed in the emulator by turning these 2 settings in TONE SETTING
 * (track 2, then its 2nd voice):
 *   Pitch Bend: 1E E0|channel low high (centre 0x2000)
 *   Bend Range: 21 9F CD 01 | 34 88 voice 00 | 37 0A 00 value | 21 88 voice 20
 * Value 25 = TONE. Same path and same lock as kb_send. The saved setting
 * (id 0x4FC, read like the SHIFT knobs) is never changed, and it is sent back
 * once the track is silent. When a clip is loaded, Roland resets on the new voice
 * the Pitch Bend to the centre and its Bend Range (observed), hence ms_voice. */
#define MS_RANGE     24
#define MS_DRIFT     7                              /* semitones */
#define MS_QUIET     300                            /* x 10 ms */
#define SK_BRANGE    0x4FC

static void ms_range(int t, int v)
{
    int part = t + (KB_VOICE[t] ? 8 : 0);
    const uint8_t w[4][4] = { { 0x91, 0x9F, 0xCD, 0x01 }, { 0xA4, 0x88, (uint8_t)part, 0 },
                              { 0xA7, 0x0A, 0x00, (uint8_t)v }, { 0x91, 0x88, (uint8_t)part, 0x20 } };
    uint32_t m[4];
    kb_lock();
    for (int j = 0; j < 4; j++) { kb_mbuild(m, w[j]); kb_ring(KB_RINGOBJ, m); kb_mfree(m); }
    kb_unlock();
    ms_wide[t] = v == MS_RANGE;
}

static void ms_range_back(int t)
{
    uint32_t ctx[8];
    int bank = knb_bank(KNB, t), v = 25;
    if (bank >= 0) {
        knb_open(ctx, KNB_DB, KNB_GRP[t * 2], bank, 0);
        v = knb_read(ctx, SK_BRANGE);
        knb_close(ctx);
    }
    ms_range(t, v < 0 || v > 25 ? 25 : v);
    ms_wide[t] = 0;
}

static void ms_bend_to(void *q, int t, int b)
{
    uint32_t m[4];
    int v = 0x2000 + b * 0x2000 / MS_RANGE;
    if (b == ms_bend[t]) return;
    if (v > 0x3FFF) v = 0x3FFF;
    if (b && !ms_wide[t]) ms_range(t, MS_RANGE);
    ms_bend[t] = (int8_t)b;
    const uint8_t k[4] = { 0x8E, (uint8_t)(0xE0 | t), (uint8_t)(v & 0x7F), (uint8_t)(v >> 7) };
    msg_build(m, k);
    snd_post(q, m);
    msg_free(m);
}

/* Brings the held notes to the wanted pitch; returns 0 if the track holds none.
 * Pitch Bend applies to the whole track: if the held notes must move by different
 * intervals (chord in a scale), they stay where they are. */
static int ms_sync(void *q, int t)
{
    int held = 0, same = 1, d = 0;
    uint8_t vo = KB_VOICE[t] != 0;
    if (vo != ms_voice[t]) {
        ms_voice[t] = vo; ms_wide[t] = 0;
        ms_bend_to(q, t, 0);
    }
    for (int n = 0; n < 128; n++) {
        if (!(n & 3) && !*(const uint32_t *)&ms_cur[t][n]) { n += 3; continue; }
        if (!ms_cur[t][n]) continue;
        int e = ms_map(t, n) - (ms_cur[t][n] - 1 + ms_bend[t]);
        if (held++ && e != d) same = 0;
        d = e;
    }
    if (held && same && d && !te_shared.arp_on[t]) {    /* ARP: short notes, the next one follows */
        d += ms_bend[t];
        while (d > MS_RANGE) d -= 12;
        while (d < -MS_RANGE) d += 12;
        ms_bend_to(q, t, d);
    }
    return held;
}

/* Every 10 ms, from the sequencer task, so after the whole tick. Track without
 * a held note for 3 s: Pitch Bend to the centre, then original Bend Range 100 ms later. */
static void ms_follow(void)
{
    for (int t = 0; t < TE_NTRK; t++) {
        if (sp_of(t) >= 0 || (master < 0 && harm < 0 && !ms_bend[t] && !ms_wide[t])) continue;
        if (ms_sync(SND_Q, t)) { ms_idle[t] = 0; continue; }
        if (!ms_bend[t] && !ms_wide[t]) continue;
        if (++ms_idle[t] == MS_QUIET) ms_bend_to(SND_Q, t, 0);
        else if (ms_idle[t] >= MS_QUIET + 10) { ms_idle[t] = 0; if (!ms_bend[t]) ms_range_back(t); }
    }
}

/* Last step before the sound, for all the notes of the tracks. Without transposition,
 * the message goes through as is. */
static int te_out(void *q, void *msg)
{
    uint8_t p[4];
    if ((((uint8_t *)msg)[7] >> 1) != 3) return snd_post(q, msg);
    msg_get(msg, p);
    int cin = p[0] & 0x0F, cable = p[0] >> 4, t = p[1] & 0x0F, note = p[2] & 0x7F;
    if ((cable != 8 && cable != 1) || (cin != 8 && cin != 9) || t >= TE_NTRK) return snd_post(q, msg);
    int on = cin == 9 && (p[1] & 0xF0) == 0x90 && p[3];
    if (!on) return ms_cur[t][note] ? ms_end(q, t, note, p) : snd_post(q, msg);
    if (is_drum(t)) return snd_post(q, msg);
    if (ms_cur[t][note]) {                          /* played again without having been released */
        const uint8_t off[4] = { (uint8_t)(cable << 4 | 8), (uint8_t)(0x80 | t), 0, 0x40 };
        ms_end(q, t, note, off);
    }
    if (master < 0 && harm < 0 && !ms_bend[t]) return snd_post(q, msg);
    /* held notes first; none: a Pitch Bend that has grown large is reset to 0. It
     * adds up with every gesture during a note; when small, it is left alone, so as not
     * to make the tail of already released notes jump. */
    if (!ms_sync(q, t) && (ms_bend[t] > MS_DRIFT || ms_bend[t] < -MS_DRIFT)) ms_bend_to(q, t, 0);
    int x = ms_map(t, note) - ms_bend[t];           /* the Pitch Bend does the rest */
    while (x < 0) x += 12;
    while (x > 127) x -= 12;
    ms_cur[t][note] = (uint8_t)(x + 1);
    if (ms_cnt[t][x]++) return 1;                   /* already played by another note */
    return x == note ? snd_post(q, msg) : ms_post(q, p, x);
}

/* Advances MASTER or HARMONIZER by one tick. +0x22 (read at 0x0102_AE7C): its clip is playing. */
static void sp_advance(int sp, uint8_t *obj)
{
    static uint8_t was[SP_NB];
    uint8_t run = obj[0x22];
    if (was[sp] && !run) { if (sp == SP_M) ms_seq_off(); else hz_zero(hz_seq); }    /* its clip is stopped */
    was[sp] = run;
    fw_seq_trk(obj);
}

/* The 2 special tracks go before all the others in the tick. */
void te_seq_trk(uint8_t *obj)
{
    static uint8_t done;                            /* bit sp: already advanced in this tick */
    int t = *(const uint16_t *)(obj + 0x20), me = sp_of(t);
    if (me >= 0 && done >> me & 1) { done &= (uint8_t)~(1u << me); return; }
    for (int i = 0; i < SP_NB; i++) {
        int m = sp_trk[i];
        if (m <= t || m >= TE_NTRK || done >> i & 1 || fw_trk_type(m) != 0) continue;
        done |= (uint8_t)(1u << i);
        sp_advance(i, obj + (m - t) * TRK_OBJ);
    }
    if (me >= 0) sp_advance(me, obj);
    else fw_seq_trk(obj);
}

void te_step_prm(int t, uint16_t *obj)
{
    fw_step_prm(t, obj);
    if (t == master && mval[M_SPEED] > 0 && mval[M_SPEED] < 5) obj[3] = (uint16_t)(obj[3] << mval[M_SPEED]);
}

/* CREATE. Screen 0x6006_595C (drawing), 0x6006_5A24 (wheel), 0x6006_5A84 (buttons),
 * pointers of the screen vtable at 0x6029_97B8, _978C, _9784; chosen line at
 * 0x602C_DE08, 4 hard-coded types. The wheel and button pointers are replaced, and the
 * "bl 0x6001_71F8(out, "%-16s", text)" of the drawing (0x6006_59B8): 5th line MASTER, 6th HARMONIZER. */
#define CR_IDX       (*(volatile int32_t *)0x602CDE08)
#define CR_MASTER    4
#define cr_wheel     ((int (*)(void *, int, int))0x60065A25)
#define cr_key       ((int (*)(void *, int))0x60065A85)
#define fw_sprintf   ((int (*)(char *, const char *, const char *))0x600171F9)
#define fw_redraw    ((void (*)(void))0x6001D885)       /* bl at 0x6006_5A74 */

int te_cr_text(char *out, const char *fmt, const char *txt)
{
    int i = CR_IDX - CR_MASTER;
    return fw_sprintf(out, fmt, i == SP_M ? ">MASTER" : i == SP_H ? ">HARMONIZER" : txt);
}

int te_cr_wheel(void *o, int id, int d)
{
    int i = CR_IDX;
    if (id || !d || (i < CR_MASTER && !(i == CR_MASTER - 1 && d > 0))) return cr_wheel(o, id, d);
    i += d > 0 ? 1 : -1;
    if (i < CR_MASTER + SP_NB) { CR_IDX = i; fw_redraw(); }
    return 1;
}

int te_cr_key(void *o, int key)
{
    int i = CR_IDX, t = cur_track(), sp = i - CR_MASTER;
    if (key != KEY_ENTER) return cr_key(o, key);
    if (sp >= 0 && sp_trk[sp] >= 0 && raw_sp(sp_trk[sp]) == sp) { fw_popup(LCD, "Already Used!", "", 2000, 0); return 1; }
    if (sp >= 0) CR_IDX = 0;                        /* a tone track, with our mark */
    int r = cr_key(o, key);
    for (int j = 0; j < SP_NB; j++) if (sp_trk[j] == t) sp_trk[j] = -1;     /* it was one before being deleted */
    if (sp >= 0) {
        sp_trk[sp] = (int8_t)t;                     /* first: v_range bounds the writes */
        fw_set_param(GRP, PID(t, K_MAGIC), sp_magic[sp], -1, 0);
        for (int k = 1; k < sp_n[sp]; k++) {
            /* all tracks except drums; MASTER: FREE; HARMONIZER: NEAR, 1 octave */
            int v = k >= sp_t1[sp] ? fw_trk_type(k - sp_t1[sp]) != 1 : sp == SP_M ? k == M_STYLE : k == H_OCT;
            fw_set_param(GRP, PID(t, k), v, -1, 0);
            sp_val[sp][k] = (int8_t)v;
        }
        ms_forget();
    } else {
        fw_set_param(GRP, PID(t, K_MAGIC), 0, -1, 0);
        for (int j = 0; j < SP_NB && i >= 0; j++) { /* new track: follows them, unless drum */
            if (sp_trk[j] < 0) continue;
            fw_set_param(GRP, PID(sp_trk[j], sp_t1[j] + t), i == 0, -1, 0);
            sp_val[j][sp_t1[j] + t] = i == 0;
        }
    }
    quiet = 4; quiet_ui = 10;
    return r;
}

/* Before the sound, for each note of the track; returns 1 if the message must be silenced. */
static int kb_note(void *q, int t, int note, int cable, int on)
{
    int p = is_drum(t) ? hp_pad(note) : -1, kb = kb_on && t == kb_trk && p == kb_pad && cable == 1;
    if (p < 0) return 0;
    if (on) {
        /* A key still held: CHORD.PAT ignores a 2nd note-on of the same note
         * (observed in the emulator), so the first one is released before. */
        if (kb && kb_held > 0) {
            uint32_t m[4];
            const uint8_t k[4] = { 0x18, (uint8_t)(0x80 | t), (uint8_t)note, 64 };
            msg_build(m, k); note_out(q, m, k); msg_free(m);
        }
        /* keyboard: the key; sequencer: the step; the rest: the kit. Nothing is
         * sent for a pad left at the pitch of the kit. */
        int rel = (kb ? kb_want - kb_base : cable == 8 ? hp_play(t, p) : 0) + ms_drum(t);
        if (kb) kb_send(t, p, kb_base, rel);
        else if (rel || HP_MOVED(t, p)) kb_send(t, p, kb_read_base(t, p), rel);
        if (kb) kb_held++;
        return 0;
    }
    /* same note for all keys: only the last one released cuts it */
    if (kb && kb_held > 0) return --kb_held > 0;
    return 0;
}

int te_dest2(void *q, void *msg)
{
    uint8_t p[4];
    if ((((uint8_t *)msg)[7] >> 1) != 3) return deliver(q, msg);
    msg_get(msg, p);
    int cin = p[0] & 0x0F, cable = p[0] >> 4, t = p[1] & 0x0F;
    int on = (cin == 9 && (p[1] & 0xF0) == 0x90 && p[3] != 0);
    if (t == master && (cin == 8 || cin == 9) && (cable == 8 || cable == 1)) {
        ms_note(p[2] & 0x7F, on, cable == 1);
        return 1;                                   /* the MASTER track makes no sound */
    }
    if (t == harm && (cin == 8 || cin == 9) && (cable == 8 || cable == 1)) {
        if (cable == 1) hz_note(p[2] & 0x7F, on);   /* sequence: read at the start of the step */
        return 1;                                   /* neither does HARMONIZER */
    }
    if (t < TE_NTRK && (cin == 8 || cin == 9) && kb_note(q, t, p[2], cable, on)) return 1;
    if ((cable != 8 && cable != 1) || (cin != 8 && cin != 9) || t >= TE_NTRK)
        return deliver(q, msg);
    if (on && sc_source(t, p[2])) sc_fire(q);       /* before the note itself */
    return note_out(q, msg, p);
}
