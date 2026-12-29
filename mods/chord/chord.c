/*
 * CHORD.PAT, real-time per-track chords (MC-101 v1.82 +
 * MC-107).
 *
 * No hook, no official address changed: the TONEEDIT.PAT base
 * owns the sound engine entry (dest 2) and calls
 * chd_expand through the header at the fixed address 0x60FD_0000 (te_shared.h).
 *
 * How it works:
 *  - CHORD ON track: each note played (pads, keyboard) or read from a step
 *    is the root; the other notes of ITS chord are added, taken
 *    from the scale (table ch_iv per pitch, kept by the base);
 *  - the ARP (if present) then receives the whole chord and arpeggiates it;
 *  - CHORD OFF: the note passes alone; nothing is ever written to the steps
 *    (the recorder only receives the notes played);
 *  - a note-off ends exactly the notes of ITS note-on (even if the
 *    setting changed in between); two chords sharing a note: it
 *    only ends with the last one (counter per pitch);
 *  - no chords on drum tracks.
 */
#include <stdint.h>
#include "../toneedit/te_shared.h"

#define NTRK TE_NTRK

/* Track type: 0x0102_CAFC(track) -> int8, 0 = tone, 1 = drum (see mods/arp/arp.c). */
typedef int (*trk_type_t)(int);
#define trk_type ((trk_type_t)0x0102CAFD)

static uint8_t rc[NTRK][128];          /* current note-ons per root */
static uint8_t pl[NTRK][128][TE_NCH];  /* notes sent for this root */
static uint8_t pn[NTRK][128];          /* how many */
static uint8_t cnt[NTRK][128];         /* current note-ons per pitch sent */

int chd_expand(int t, int note, int on, uint8_t *out)
{
    if (on < 0 && t >= 0 && t < NTRK) {       /* panic: forget everything */
        for (int i = 0; i < 128; i++) rc[t][i] = pn[t][i] = cnt[t][i] = 0;
        return 0;
    }
    if (t < 0 || t >= NTRK || note < 0 || note > 127) { out[0] = (uint8_t)note; return 1; }
    int n = 0;
    if (on) {
        if (rc[t][note]++) {                  /* already held: nothing new */
            for (int i = 0; i < pn[t][note]; i++) cnt[t][pl[t][note][i]]++;
            return 0;
        }
        uint8_t nt[TE_NCH]; int m = 0;
        te_shared_t *s = TE_SHARED;
        if (s->magic == TE_MAGIC && s->ch_on[t] && trk_type(t) == 0) {
            int k = s->ch_n[t]; if (k < 1 || k > TE_NCH) k = TE_NCH;
            for (int j = 0; j < k; j++) {
                int x = note + s->ch_iv[t][note % 12][j];
                if (j == 0) x = note;         /* the root, always */
                if (x < 0 || x > 127) continue;
                int dup = 0;
                for (int q = 0; q < m; q++) if (nt[q] == x) dup = 1;
                if (!dup) nt[m++] = (uint8_t)x;
            }
        } else nt[m++] = (uint8_t)note;
        for (int i = 0; i < m; i++) {
            pl[t][note][i] = nt[i];
            if (cnt[t][nt[i]]++ == 0) out[n++] = nt[i];
        }
        pn[t][note] = (uint8_t)m;
        return n;
    }
    if (!rc[t][note]) { out[0] = (uint8_t)note; return 1; }   /* unknown: unchanged */
    rc[t][note]--;
    for (int i = 0; i < pn[t][note]; i++) {
        uint8_t x = pl[t][note][i];
        if (cnt[t][x] && --cnt[t][x] == 0) out[n++] = x;
    }
    if (!rc[t][note]) pn[t][note] = 0;
    return n;
}

/* Header at the fixed address 0x60FD_0000 (te_shared.h, section .hdr). */
__attribute__((section(".hdr"), used))
const te_chd_hdr_t chd_hdr = { TE_CHD_MAGIC, chd_expand };
