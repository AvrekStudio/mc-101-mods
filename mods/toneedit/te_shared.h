/*
 * Per-track settings shared between TONEEDIT.PAT (which keeps them up to date)
 * and the ARP.PAT / CHORD.PAT engines (which read them). Fixed address
 * 0x60FF_0000 (section .shared of TONEEDIT.PAT, see mods/toneedit/link.ld).
 * If magic != TE_MAGIC, the base is not installed: the engines stay OFF.
 */
#ifndef TE_SHARED_H
#define TE_SHARED_H
#include <stdint.h>

#define TE_SHARED_ADDR 0x60FF0000u
#define TE_MAGIC       0x54454431u    /* "TED1" */
#define TE_NTRK        8
#define TE_NCH         4              /* notes of a chord (at most) */

typedef struct {
    volatile uint32_t magic;
    volatile uint32_t gen;            /* +1 on every change */
    /* ARP */
    volatile int8_t arp_on[TE_NTRK];
    volatile int8_t motif[TE_NTRK];   /* 0..9: UP..PHRASE (Roland order) */
    volatile int8_t var[TE_NTRK];     /* 0..11: 1/4, 1/8, 1/4T, 1/16, 1/8T, 1/32, then x2 */
    volatile int8_t oct[TE_NTRK];     /* -3..+3 */
    volatile int8_t hold[TE_NTRK];    /* 0/1 */
    volatile int8_t gate[TE_NTRK];    /* 10..100 % */
    /* CHORD: for each pitch played (0 = C), intervals in semitones (iv[0] = 0) */
    volatile int8_t ch_on[TE_NTRK];
    volatile int8_t ch_n[TE_NTRK];    /* number of notes, 2..TE_NCH */
    volatile int8_t ch_iv[TE_NTRK][12][TE_NCH];
    /* output to the sound, transposed by the MASTER track; same contract as
     * 0x0100_FFE6(queue, message). ARP.PAT sends its notes there. */
    int (*volatile out)(void *q, void *msg);
} te_shared_t;

#define TE_SHARED ((te_shared_t *)TE_SHARED_ADDR)

/* Note chain: the base owns the sound engine entry (dest 2,
 * 0x0101_2E5C) and passes each note through it: CHORD (if CHORD.PAT is there)
 * expands the note into a chord, then each note goes to the ARP (if ARP.PAT is
 * there), otherwise to the sound. Each engine puts a header at the start of its
 * area (fixed address, section .hdr of its link.ld). */
#define TE_ARP_HDR   0x60FE0000u
#define TE_ARP_MAGIC 0x33505241u      /* "ARP3" */
#define TE_CHD_HDR   0x60FD0000u
#define TE_CHD_MAGIC 0x32444843u      /* "CHD2": table per pitch */
/* in(queue, message): same contract as the sound queue 0x0100_FFE6 */
typedef struct { uint32_t magic; int (*in)(void *q, void *msg); } te_arp_hdr_t;
/* expand(track, note, on, out): notes to send (0..TE_NCH) for this
 * note-on / note-off; the note-off returns the notes of ITS note-on. on = -1:
 * forget the held notes of the track, nothing to send. */
typedef struct { uint32_t magic; int (*expand)(int t, int note, int on, uint8_t *out); } te_chd_hdr_t;
#endif
