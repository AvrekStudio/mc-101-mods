/*
 * Non-destructive per-track arpeggio (MC-101 v1.82 + MC-107).
 * Addresses in the official firmware come from the disassembly of the
 * private copy (Roland CRC 513FC2D9), see
 * docs/SEQUENCER_MAP.md. The hooks are placed by build.py (Writes
 * checked by CRC); this file contains no Roland bytes.
 *
 * Principle:
 *  - sound engine entry (dispatch dest 2, 0x0101_2E5C): on an ARP ON
 *    track, note-on/off messages from the sequencer (cable 8) no longer go to
 *    the sound, they fill the track's list of "held" notes. CHORD.PAT has
 *    already expanded the chord at this point, so its notes go in too;
 *  - notes played live (pads, keyboard, cable 1) also go into the list:
 *    the arpeggio ALWAYS runs, even with the sequencer stopped.
 *    They still go unchanged to the recorder (dest 4):
 *    held notes are recorded, not the arpeggio (non-destructive);
 *  - player clock (0x0102_B2F0, one call per tick and per track, 96
 *    ticks per quarter note) during playback; otherwise the machine's internal
 *    clock (0x0102_6F60, one call per 96th of a quarter note, always active:
 *    it is the one that drives the Roland arpeggiator);
 *  - HOLD: released notes stay in the arpeggio; the next note,
 *    played once everything is released, replaces the whole set;
 *  - per-track settings: ARP ON/OFF, MOTIF, VARIATION, OCTAVE,
 *    HOLD, GATE are set in TONE EDIT > ARP and kept up to date by the
 *    TONEEDIT.PAT base in the shared mirror 0x60FF_0000 (te_shared.h). Without
 *    the base (invalid mirror), every track stays ARP OFF.
 */
#include <stdint.h>
#include "../toneedit/te_shared.h"

#define NTRK   8
#define NHELD  24          /* held notes per track */
#define NSND   24          /* arpeggio notes sounding at the same time (CHORD) */

/* ---- official functions (Thumb addresses, |1) -------------------------- */
/* Message bus (SEQUENCER_MAP.md): build / free a message
 * from a 4-byte USB-MIDI packet. ITCM 0x0101_26BC / 0x0101_297A. */
typedef void (*msg_build_t)(void *msg, const uint8_t *pkt);
typedef void (*msg_free_t)(void *msg);
#define msg_build ((msg_build_t)0x010126BD)
#define msg_free  ((msg_free_t) 0x0101297B)
/* Sound engine queue: 0x0100_FFE6(queue, msg). The dispatch 0x0101_2E18
 * jumps to it for dest 2 ("b.w 0x0100_FFE6" at 0x0101_2E5C, queue = literal
 * 0x0101_2F40); same call for dest 0 at 0x0101_2E38. */
typedef int (*q_post_t)(void *q, void *msg);
/* through the base if it offers it, which transposes what the arpeggio
 * plays according to the MASTER track. */
static int snd_post(void *q, void *msg)
{
    te_shared_t *s = TE_SHARED;
    if (s->magic == TE_MAGIC && s->out) return s->out(q, msg);
    return ((q_post_t)0x0100FFE7)(q, msg);
}
/* Track type: 0x0102_CAFC(track) -> int8, 0 = tone, 1 = drum, -1 = empty (read at 0x6199_1810 +
 * 256 × track + 0x204); this is the test used to choose tone / drum in the track
 * clock 0x0102_F3C8..F3CE. No arpeggio on drum tracks. */
typedef int (*trk_type_t)(int);
#define trk_type ((trk_type_t)0x0102CAFD)
/* Extract the 4-byte packet of a message: 0x0101_26D4(msg, out), used
 * by the dispatch itself (dest 5, 0x0101_2E8C / 0x0101_2EBE). The message
 * is of USB-MIDI type if (msg[7] >> 1) == 3 (test 0x0101_2E7C..2E80). */
typedef void (*msg_get_t)(void *msg, uint8_t *out);
#define msg_get ((msg_get_t)0x010126D5)

/* Motifs (order of the official MOTIF list, limit 0x6009_5F22) and VARIATION
 * steps in ticks: see te_shared.h and docs/SEQUENCER_MAP.md
 * (style 0, table 0x6022_7ED0: 480, 240, 160, 120, 80, 60 in 480ths of a quarter
 * note, then the same "x2", two notes at once). */

enum { M_UP, M_DOWN, M_UPDOWN, M_RANDOM, M_ORDER, M_GLISS, M_CHORD,
       M_AUTO1, M_AUTO2, M_PHRASE };

/* arpeggio step in sequencer ticks (96 per quarter note, scale table
 * 0x2000_0006: 1/16 = 24 ticks per step, computed at 0x0102_D9EE..DA02) */
static const uint8_t rate_ticks[6] = { 96, 48, 64, 24, 32, 12 };

/* ---- per-track settings (mirror of the base) --------------------------- */
typedef struct { int8_t on, motif, var, oct, hold, gate; } setting_t;

static setting_t get_set(int t)
{
    setting_t r = { 0, 0, 3, 0, 0, 50 };
    te_shared_t *s = TE_SHARED;
    if (s->magic != TE_MAGIC || t < 0 || t >= TE_NTRK) return r;
    r.on = s->arp_on[t]; r.motif = s->motif[t]; r.var = s->var[t];
    r.oct = s->oct[t]; r.hold = s->hold[t]; r.gate = s->gate[t];
    if (r.motif < 0 || r.motif > 9) r.motif = 0;
    if (r.var < 0 || r.var > 11) r.var = 3;
    if (r.oct < -3 || r.oct > 3) r.oct = 0;
    return r;
}

/* ---- engine state, per track --------------------------------------------- */
typedef struct {
    uint8_t n;                    /* held notes */
    uint8_t note[NHELD], vel[NHELD], cnt[NHELD];   /* order of arrival */
    uint8_t up[NHELD];            /* released, kept by HOLD */
    uint8_t snd_n;                /* arpeggio notes sounding */
    uint8_t snd[NSND];
    int32_t off_tick;             /* tick of their note-off */
    int32_t phase0;               /* tick of the motif start */
    int32_t pos;                  /* position in the motif */
    uint8_t running;              /* current motif */
    uint8_t src;                  /* driving clock: 1 player, 2 internal */
    int32_t last_tick;
    int32_t seq_clk;              /* last player tick (in internal clock) */
} eng_t;

volatile eng_t eng[NTRK];
static void *snd_q;               /* sound engine queue (seen at the 1st note) */
static uint32_t rnd = 0x1234567u;

static void send(int ch, int on, int note, int vel)
{
    uint32_t msg[4];
    uint8_t pkt[4];
    pkt[0] = on ? 0x89 : 0x88;                 /* cable 8 = sequencer */
    pkt[1] = (uint8_t)((on ? 0x90 : 0x80) | ch);
    pkt[2] = (uint8_t)note;
    pkt[3] = (uint8_t)(on ? vel : 0x40);       /* note-off velocity of the player */
    if (!snd_q) return;
    msg_build(msg, pkt);
    snd_post(snd_q, msg);
    msg_free(msg);
}

static void release(int t)
{
    volatile eng_t *e = &eng[t];
    for (int i = 0; i < e->snd_n; i++) send(t, 0, e->snd[i], 0);
    e->snd_n = 0;
}


static void remove_held(volatile eng_t *e, int i)
{
    for (int k = i; k + 1 < e->n; k++) {
        e->note[k] = e->note[k + 1]; e->vel[k] = e->vel[k + 1]; e->cnt[k] = e->cnt[k + 1];
        e->up[k] = e->up[k + 1];
    }
    e->n--;
}

/* ---- 1. sound engine entry ------------------------------------------------
 * Called by the TONEEDIT.PAT base (its hook "b.w 0x0100_FFE6", dest
 * 2, at 0x0101_2E5C), after CHORD expansion, through the header below. Returns
 * what the real function returns (or 1 for an absorbed message). Cable 8 = notes
 * from the sequencer, cable 1 = live playing (pads, keyboard). */
static int all_up(volatile eng_t *e)
{
    for (int i = 0; i < e->n; i++) if (!e->up[i]) return 0;
    return 1;
}

int arp_dest2(void *q, void *msg)
{
    uint8_t p[4];
    if ((((uint8_t *)msg)[7] >> 1) != 3) return snd_post(q, msg);
    msg_get(msg, p);
    int cin = p[0] & 0x0F, cable = p[0] >> 4, t = p[1] & 0x0F;
    if (cable == 8 && cin == 0x0B && p[2] == 120) {
        /* "All Sound Off" (CC 120), sent for each track by
         * SHIFT+PROJECT+PLAY (TONEEDIT). Held notes are forgotten, HOLD
         * included. The message is absorbed: TONEEDIT itself sends the CC
         * to the sound engine, only once. */
        volatile eng_t *a = &eng[t & 7];
        snd_q = q;
        a->n = 0; a->running = 0;
        release(t & 7);
        return 1;
    }
    if ((cable != 8 && cable != 1) || (cin != 8 && cin != 9) || t >= NTRK)
        return snd_post(q, msg);
    snd_q = q;
    volatile eng_t *e = &eng[t];
    int note = p[2] & 0x7F, vel = p[3];
    int is_on = (cin == 9 && (p[1] & 0xF0) == 0x90 && vel != 0);
    int i;
    for (i = 0; i < e->n; i++) if (e->note[i] == note) break;
    if (is_on) {
        setting_t st = get_set(t);
        if (!st.on || trk_type(t) != 0) {
            /* ARP OFF (or drum track): normal note. If it was still
             * held by the arpeggio (ARP turned off while it was held),
             * it no longer is: its note-off must go through. */
            if (i < e->n) remove_held(e, i);
            return snd_post(q, msg);
        }
        if (st.hold && e->n && all_up(e)) {     /* HOLD: new set */
            e->n = 0; i = 0;
        }
        if (i < e->n) {
            if (e->up[i]) { e->up[i] = 0; e->cnt[i] = 0; }
            e->cnt[i]++; e->vel[i] = (uint8_t)vel; return 1;
        }
        if (e->n >= NHELD) return 1;
        e->note[e->n] = (uint8_t)note; e->vel[e->n] = (uint8_t)vel;
        e->cnt[e->n] = 1; e->up[e->n] = 0; e->n++;
        return 1;
    }
    /* note-off: absorbed only if the note is held by the arpeggio */
    if (i >= e->n) return snd_post(q, msg);
    if (e->up[i]) return 1;
    if (--e->cnt[i]) return 1;
    if (get_set(t).hold) { e->up[i] = 1; return 1; }
    remove_held(e, i);
    if (!e->n) { release(t); e->running = 0; }
    return 1;
}

/* Header at the fixed address 0x60FE_0000 (te_shared.h, section .hdr). */
__attribute__((section(".hdr"), used))
const te_arp_hdr_t arp_hdr = { TE_ARP_MAGIC, arp_dest2 };

/* ---- 2. motif ------------------------------------------------------------- */
/* List of playable notes: held ones (in order of arrival or sorted), extended
 * over the OCT octaves. Returns the number of notes. */
static int build(int t, int sorted, uint8_t *nt, uint8_t *vl)
{
    volatile eng_t *e = &eng[t];
    uint8_t bn[NHELD], bv[NHELD];
    int n = e->n;
    for (int i = 0; i < n; i++) { bn[i] = e->note[i]; bv[i] = e->vel[i]; }
    if (sorted)
        for (int i = 1; i < n; i++)
            for (int k = i; k > 0 && bn[k - 1] > bn[k]; k--) {
                uint8_t a = bn[k]; bn[k] = bn[k - 1]; bn[k - 1] = a;
                a = bv[k]; bv[k] = bv[k - 1]; bv[k - 1] = a;
            }
    int oct = get_set(t).oct, lo = oct < 0 ? oct : 0, hi = oct > 0 ? oct : 0, m = 0;
    for (int o = lo; o <= hi; o++)
        for (int i = 0; i < n && m < 64; i++) {
            int x = bn[i] + 12 * o;
            if (x < 0 || x > 127) continue;
            nt[m] = (uint8_t)x; vl[m] = bv[i]; m++;
        }
    return m;
}

/* Plays the next step of the motif (k notes at once: 1, or 2 for "x2"). */
static void step(int t, int32_t tick)
{
    volatile eng_t *e = &eng[t];
    setting_t st = get_set(t), *s = &st;
    uint8_t nt[128], vl[128];
    int motif = s->motif, n;
    if (motif >= M_AUTO1) motif = M_UP;             /* AUTO1/2, PHRASE: UP */
    release(t);
    if (motif == M_GLISS) {
        /* every semitone between the lowest and the highest, back and forth */
        n = build(t, 1, nt, vl);
        if (!n) return;
        int lo = nt[0], hi = nt[n - 1], span = hi - lo, v = vl[0];
        int per = span ? 2 * span : 1, p = e->pos % per;
        int x = p <= span ? lo + p : hi - (p - span);
        e->snd[0] = (uint8_t)x; e->snd_n = 1;
        send(t, 1, x, v);
    } else {
        n = build(t, motif != M_ORDER, nt, vl);
        if (!n) return;
        int k = (s->var >= 6) ? 2 : 1;
        if (motif == M_CHORD) k = n;
        for (int j = 0; j < k && e->snd_n < NSND; j++) {
            int p = e->pos + j, idx;
            switch (motif) {
            case M_DOWN:   idx = n - 1 - p % n; break;
            case M_UPDOWN: {
                int per = n > 1 ? 2 * n - 2 : 1; p %= per;
                idx = p < n ? p : per - p; break; }
            case M_RANDOM:
                rnd = rnd * 1103515245u + 12345u;
                idx = (int)((rnd >> 16) % (uint32_t)n); break;
            case M_CHORD:  idx = j; break;
            default:       idx = p % n; break;       /* UP, NOTE ORDER */
            }
            int dup = 0;
            for (int q = 0; q < e->snd_n; q++) if (e->snd[q] == nt[idx]) dup = 1;
            if (dup) continue;
            e->snd[e->snd_n++] = nt[idx];
            send(t, 1, nt[idx], vl[idx]);
        }
        if (motif == M_CHORD) k = 1;
        e->pos += k;
        goto timing;
    }
    e->pos++;
timing:;
    int r = rate_ticks[(s->var >= 0 && s->var < 12) ? s->var % 6 : 3];
    int g = s->gate; if (g < 10) g = 10; if (g > 100) g = 100;
    int len = r * g / 100; if (len < 1) len = 1;
    e->off_tick = tick + len;
}

/* Called before the real 0x0102_BCEC (kept for the relay; the tone /
 * drum test now uses the track type). */
void arp_pre(const uint8_t *ply)
{
    (void)ply;
}

/* ---- 3. clock --------------------------------------------------------------
 * A track advances its arpeggio at tick "tick" of clock "src". Changing
 * clock (playback started or stopped) restarts the motif. */
static int32_t clk;               /* internal clock, in 96ths of a quarter note */

static void drive(int t, int32_t tick, int src)
{
    volatile eng_t *e = &eng[t];
    setting_t st = get_set(t);
    if (e->src != src) {
        if (e->running || e->snd_n) release(t);
        e->running = 0; e->src = (uint8_t)src; e->last_tick = tick;
    }
    if (tick < e->last_tick && e->running) {
        /* counter reset (restart, clip change): start again */
        release(t); e->running = 0;
    }
    e->last_tick = tick;
    if (!st.on) {
        /* ARP turned off: the arpeggio is silenced; notes still held stay
         * listed so that their note-offs are absorbed (they were never
         * played to the sound). Notes kept by HOLD are dropped. */
        if (e->running || e->snd_n) { release(t); e->running = 0; }
        for (int i = e->n - 1; i >= 0; i--) if (e->up[i]) remove_held(e, i);
        return;
    }
    if (!st.hold)                    /* HOLD turned off: the kept notes are released */
        for (int i = e->n - 1; i >= 0; i--) if (e->up[i]) remove_held(e, i);
    if (e->snd_n && tick >= e->off_tick) release(t);
    if (!e->n) { if (e->running) { release(t); e->running = 0; } return; }
    if (!e->running) {               /* 1st held note (or ARP turned back on) */
        e->running = 1; e->phase0 = tick; e->pos = 0;
        step(t, tick);
        return;
    }
    int r = rate_ticks[st.var % 6];
    int32_t d = tick - e->phase0;
    if (d > 0 && d % r == 0) step(t, tick);
}

/* Called by arp_tick_stub after the real 0x0102_BCEC, so after the
 * sequencer's note-off / note-on for this tick (tone tracks only: drum
 * tracks go through 0x0102_E3E6). ply = player (byte 0 = channel),
 * trk = track object (+0x34 = current tick). */
void arp_tick(uint8_t *ply, uint8_t *trk)
{
    int t = ply[0];
    if (t >= NTRK) return;
    eng[t].seq_clk = clk;
    drive(t, *(volatile int32_t *)(trk + 0x34), 1);
}

/* Called by arp_clk_stub, one call per 96th of a quarter note (loop of the
 * sequencer task, 0x0102_6F5E..6F6E, right after the 5/480 advance of
 * the scheduler 0x6001_AA5C). Drives the tracks the player does not drive
 * (sequencer stopped, or track without a tick for 2 clocks). */
void arp_clk(void)
{
    clk++;
    for (int t = 0; t < NTRK; t++) {
        volatile eng_t *e = &eng[t];
        if (e->src == 1 && clk - e->seq_clk <= 2) continue;
        if (!e->n && !e->running && !e->snd_n) { e->src = 2; continue; }
        drive(t, clk, 2);
    }
}
