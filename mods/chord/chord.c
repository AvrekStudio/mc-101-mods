/*
 * CHORD.PAT, accord par piste en temps réel (MC-101 v1.82 +
 * MC-107).
 *
 * Aucun crochet, aucune adresse de l'officiel modifiée : le socle
 * TONEEDIT.PAT tient l'entrée du moteur de son (dest 2) et appelle
 * chd_expand par l'en-tête posé à l'adresse fixe 0x60FD_0000 (te_shared.h).
 *
 * Fonctionnement :
 *  - piste CHORD ON : chaque note jouée (pads, clavier) ou lue dans un pas
 *    est la fondamentale ; on y ajoute les autres notes de SON accord, prises
 *    dans la gamme (table ch_iv par hauteur, tenue par le socle) ;
 *  - l'ARP (s'il est là) reçoit ensuite l'accord entier et l'arpège ;
 *  - CHORD OFF : la note passe seule ; rien n'est jamais écrit dans les pas
 *    (l'enregistreur ne reçoit que les notes jouées) ;
 *  - une note-off éteint exactement les notes de SA note-on (même si le
 *    réglage a changé entre-temps) ; deux accords qui partagent une note : elle
 *    ne s'éteint qu'avec le dernier (compteur par hauteur) ;
 *  - pas d'accord sur les pistes drum.
 */
#include <stdint.h>
#include "../toneedit/te_shared.h"

#define NTRK TE_NTRK

/* Type de piste : 0x0102_CAFC(piste) -> int8, 0 = tone, 1 = drum (voir mods/arp/arp.c). */
typedef int (*trk_type_t)(int);
#define trk_type ((trk_type_t)0x0102CAFD)

static uint8_t rc[NTRK][128];          /* note-on en cours par fondamentale */
static uint8_t pl[NTRK][128][TE_NCH];  /* notes envoyées pour cette fondamentale */
static uint8_t pn[NTRK][128];          /* leur nombre */
static uint8_t cnt[NTRK][128];         /* note-on en cours par hauteur envoyée */

int chd_expand(int t, int note, int on, uint8_t *out)
{
    if (on < 0 && t >= 0 && t < NTRK) {       /* arrêt d'urgence, on oublie tout */
        for (int i = 0; i < 128; i++) rc[t][i] = pn[t][i] = cnt[t][i] = 0;
        return 0;
    }
    if (t < 0 || t >= NTRK || note < 0 || note > 127) { out[0] = (uint8_t)note; return 1; }
    int n = 0;
    if (on) {
        if (rc[t][note]++) {                  /* déjà tenue : rien de neuf */
            for (int i = 0; i < pn[t][note]; i++) cnt[t][pl[t][note][i]]++;
            return 0;
        }
        uint8_t nt[TE_NCH]; int m = 0;
        te_shared_t *s = TE_SHARED;
        if (s->magic == TE_MAGIC && s->ch_on[t] && trk_type(t) == 0) {
            int k = s->ch_n[t]; if (k < 1 || k > TE_NCH) k = TE_NCH;
            for (int j = 0; j < k; j++) {
                int x = note + s->ch_iv[t][note % 12][j];
                if (j == 0) x = note;         /* la fondamentale, toujours */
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
    if (!rc[t][note]) { out[0] = (uint8_t)note; return 1; }   /* inconnue : telle quelle */
    rc[t][note]--;
    for (int i = 0; i < pn[t][note]; i++) {
        uint8_t x = pl[t][note][i];
        if (cnt[t][x] && --cnt[t][x] == 0) out[n++] = x;
    }
    if (!rc[t][note]) pn[t][note] = 0;
    return n;
}

/* En-tête à l'adresse fixe 0x60FD_0000 (te_shared.h, section .hdr). */
__attribute__((section(".hdr"), used))
const te_chd_hdr_t chd_hdr = { TE_CHD_MAGIC, chd_expand };
