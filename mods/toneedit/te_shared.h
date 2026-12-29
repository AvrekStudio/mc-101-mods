/*
 * Réglages par piste partagés entre TONEEDIT.PAT (qui les tient à jour) et
 * les moteurs ARP.PAT / CHORD.PAT (qui les lisent). Adresse fixe 0x60FF_0000
 * (section .shared de TONEEDIT.PAT, voir mods/toneedit/link.ld).
 * Si magic != TE_MAGIC, le socle n'est pas installé : les moteurs restent OFF.
 */
#ifndef TE_SHARED_H
#define TE_SHARED_H
#include <stdint.h>

#define TE_SHARED_ADDR 0x60FF0000u
#define TE_MAGIC       0x54454431u    /* « TED1 » */
#define TE_NTRK        8
#define TE_NCH         4              /* notes d'un accord (au plus) */

typedef struct {
    volatile uint32_t magic;
    volatile uint32_t gen;            /* +1 à chaque changement */
    /* ARP */
    volatile int8_t arp_on[TE_NTRK];
    volatile int8_t motif[TE_NTRK];   /* 0..9 : UP..PHRASE (ordre Roland) */
    volatile int8_t var[TE_NTRK];     /* 0..11 : 1/4, 1/8, 1/4T, 1/16, 1/8T, 1/32, puis x2 */
    volatile int8_t oct[TE_NTRK];     /* -3..+3 */
    volatile int8_t hold[TE_NTRK];    /* 0/1 */
    volatile int8_t gate[TE_NTRK];    /* 10..100 % */
    /* CHORD : pour chaque hauteur jouée (0 = C), écarts en demi-tons (iv[0] = 0) */
    volatile int8_t ch_on[TE_NTRK];
    volatile int8_t ch_n[TE_NTRK];    /* nombre de notes, 2..TE_NCH */
    volatile int8_t ch_iv[TE_NTRK][12][TE_NCH];
    /* sortie vers le son, transposée par la piste MASTER ; même contrat que
     * 0x0100_FFE6(file, message). ARP.PAT y envoie ses notes. */
    int (*volatile out)(void *q, void *msg);
} te_shared_t;

#define TE_SHARED ((te_shared_t *)TE_SHARED_ADDR)

/* Chaîne des notes : le socle tient l'entrée du moteur de son (dest 2,
 * 0x0101_2E5C) et y fait passer chaque note : CHORD (si CHORD.PAT est là)
 * déplie la note en accord, puis chaque note va à l'ARP (si ARP.PAT est là),
 * sinon au son. Chaque moteur pose un en-tête au début de sa zone (adresse
 * fixe, section .hdr de son link.ld). */
#define TE_ARP_HDR   0x60FE0000u
#define TE_ARP_MAGIC 0x33505241u      /* « ARP3 » */
#define TE_CHD_HDR   0x60FD0000u
#define TE_CHD_MAGIC 0x32444843u      /* « CHD2 » : table par hauteur */
/* in(file, message) : même contrat que la file du son 0x0100_FFE6 */
typedef struct { uint32_t magic; int (*in)(void *q, void *msg); } te_arp_hdr_t;
/* expand(piste, note, on, out) : notes à envoyer (0..TE_NCH) pour cette
 * note-on / note-off ; la note-off rend les notes de SA note-on. on = -1
 * : oublier les notes tenues de la piste, rien à envoyer. */
typedef struct { uint32_t magic; int (*expand)(int t, int note, int on, uint8_t *out); } te_chd_hdr_t;
#endif
