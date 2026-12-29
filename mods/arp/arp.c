/*
 * arpège non destructif par piste (MC-101 v1.82 + MC-107).
 * Adresses de l'officiel tirées du
 * désassemblage de la copie privée (CRC Roland 513FC2D9), voir
 * docs/CARTE_SEQUENCEUR.md. Les crochets sont posés par build.py (Write
 * vérifiés par CRC) ; ce fichier ne contient aucun octet Roland.
 *
 * Principe :
 *  - entrée du moteur de son (aiguillage dest 2, 0x0101_2E5C) : sur une piste
 *    ARP ON, les note-on/off du séquenceur (câble 8) ne vont plus au son, ils
 *    remplissent la liste des notes « tenues » de la piste. CHORD.PAT a
 *    déjà déplié l'accord à ce stade, donc ses notes y entrent aussi ;
 *  - les notes jouées en direct (pads, clavier, câble 1) entrent aussi
 *    dans la liste : l'arpège marche TOUT LE TEMPS, séquenceur arrêté
 *    compris. Elles vont toujours telles quelles à l'enregistreur (dest 4) :
 *    on enregistre les notes tenues, pas l'arpège (non destructif) ;
 *  - horloge du lecteur (0x0102_B2F0, un appel par tick et par piste, 96
 *    ticks par noire) pendant la lecture ; sinon horloge interne de la
 *    machine (0x0102_6F60, un appel par 96e de noire, toujours active : c'est
 *    elle qui fait avancer l'arpégiateur Roland) ;
 *  - HOLD : les notes relâchées restent dans l'arpège ; la note suivante,
 *    jouée quand tout est relâché, remplace l'ensemble ;
 *  - réglages par piste : ARP ON/OFF, MOTIF, VARIATION, OCTAVE,
 *    HOLD, GATE sont réglés dans TONE EDIT > ARP et tenus à jour par le socle
 *    TONEEDIT.PAT dans le miroir partagé 0x60FF_0000 (te_shared.h). Sans le
 *    socle (miroir invalide), toutes les pistes restent ARP OFF.
 */
#include <stdint.h>
#include "../toneedit/te_shared.h"

#define NTRK   8
#define NHELD  24          /* notes tenues par piste */
#define NSND   24          /* notes de l'arpège qui sonnent en même temps (CHORD) */

/* ---- fonctions de l'officiel (adresses Thumb, |1) ---------------------- */
/* Bus de messages (CARTE_SEQUENCEUR.md) : construire / libérer un message
 * depuis un paquet USB-MIDI de 4 o. ITCM 0x0101_26BC / 0x0101_297A. */
typedef void (*msg_build_t)(void *msg, const uint8_t *pkt);
typedef void (*msg_free_t)(void *msg);
#define msg_build ((msg_build_t)0x010126BD)
#define msg_free  ((msg_free_t) 0x0101297B)
/* File du moteur de son : 0x0100_FFE6(file, msg). L'aiguillage 0x0101_2E18
 * y saute pour dest 2 (« b.w 0x0100_FFE6 » en 0x0101_2E5C, file = littéral
 * 0x0101_2F40) ; même appel pour dest 0 en 0x0101_2E38. */
typedef int (*q_post_t)(void *q, void *msg);
/* par le socle s'il le propose, qui transpose ce que joue
 * l'arpège selon la piste MASTER. */
static int snd_post(void *q, void *msg)
{
    te_shared_t *s = TE_SHARED;
    if (s->magic == TE_MAGIC && s->out) return s->out(q, msg);
    return ((q_post_t)0x0100FFE7)(q, msg);
}
/* Type de piste : 0x0102_CAFC(piste) -> int8, 0 = tone, 1 = drum, -1 = vide (lu en 0x6199_1810 +
 * 256 × piste + 0x204) ; c'est le test du choix tone / drum de l'horloge des
 * pistes 0x0102_F3C8..F3CE. Pas d'arpège sur les pistes drum. */
typedef int (*trk_type_t)(int);
#define trk_type ((trk_type_t)0x0102CAFD)
/* Extraire le paquet de 4 o d'un message : 0x0101_26D4(msg, out), utilisé
 * par l'aiguillage lui-même (dest 5, 0x0101_2E8C / 0x0101_2EBE). Le message
 * est de type USB-MIDI si (msg[7] >> 1) == 3 (test 0x0101_2E7C..2E80). */
typedef void (*msg_get_t)(void *msg, uint8_t *out);
#define msg_get ((msg_get_t)0x010126D5)

/* Motifs (ordre de la liste MOTIF de l'officiel, borne 0x6009_5F22) et pas
 * de VARIATION en ticks : voir te_shared.h et docs/CARTE_SEQUENCEUR.md
 * (style 0, table 0x6022_7ED0 : 480, 240, 160, 120, 80, 60 en 480e de noire,
 * puis les mêmes « x2 », deux notes à la fois). */

enum { M_UP, M_DOWN, M_UPDOWN, M_RANDOM, M_ORDER, M_GLISS, M_CHORD,
       M_AUTO1, M_AUTO2, M_PHRASE };

/* pas de l'arpège en ticks du séquenceur (96 par noire, table des échelles
 * 0x2000_0006 : 1/16 = 24 ticks par pas, calcul 0x0102_D9EE..DA02) */
static const uint8_t rate_ticks[6] = { 96, 48, 64, 24, 32, 12 };

/* ---- réglages par piste (miroir du socle) ------------------------------ */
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

/* ---- état du moteur, par piste ------------------------------------------- */
typedef struct {
    uint8_t n;                    /* notes tenues */
    uint8_t note[NHELD], vel[NHELD], cnt[NHELD];   /* ordre d'arrivée */
    uint8_t up[NHELD];            /* relâchée, gardée par HOLD */
    uint8_t snd_n;                /* notes de l'arpège qui sonnent */
    uint8_t snd[NSND];
    int32_t off_tick;             /* tick de leur note-off */
    int32_t phase0;               /* tick du départ du motif */
    int32_t pos;                  /* position dans le motif */
    uint8_t running;              /* motif en cours */
    uint8_t src;                  /* horloge qui mène : 1 lecteur, 2 interne */
    int32_t last_tick;
    int32_t seq_clk;              /* dernier tick du lecteur (en horloge interne) */
} eng_t;

volatile eng_t eng[NTRK];
static void *snd_q;               /* file du moteur de son (vue à la 1re note) */
static uint32_t rnd = 0x1234567u;

static void send(int ch, int on, int note, int vel)
{
    uint32_t msg[4];
    uint8_t pkt[4];
    pkt[0] = on ? 0x89 : 0x88;                 /* câble 8 = séquenceur */
    pkt[1] = (uint8_t)((on ? 0x90 : 0x80) | ch);
    pkt[2] = (uint8_t)note;
    pkt[3] = (uint8_t)(on ? vel : 0x40);       /* vél. de note-off du lecteur */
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

/* ---- 1. entrée du moteur de son ------------------------------------------
 * Appelée par le socle TONEEDIT.PAT (son crochet « b.w 0x0100_FFE6 », dest
 * 2, en 0x0101_2E5C), après le dépliage CHORD, par l'en-tête ci-dessous. Renvoie ce que
 * renvoie la vraie fonction (ou 1 pour un message absorbé). Câble 8 = notes
 * du séquenceur, câble 1 = jeu en direct (pads, clavier). */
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
        /* « All Sound Off » (CC 120), envoyé pour chaque piste par
         * SHIFT+PROJECT+PLAY (TONEEDIT). On oublie les notes tenues, HOLD
         * compris. message absorbé, TONEEDIT envoie lui-même le CC
         * au moteur de son, une seule fois. */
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
            /* ARP OFF (ou piste drum) : note normale. Si elle était encore
             * tenue par l'arpège (ARP coupé pendant qu'elle était tenue),
             * elle ne l'est plus : sa note-off devra passer. */
            if (i < e->n) remove_held(e, i);
            return snd_post(q, msg);
        }
        if (st.hold && e->n && all_up(e)) {     /* HOLD : nouvel ensemble */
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
    /* note-off : absorbé seulement si la note est tenue par l'arpège */
    if (i >= e->n) return snd_post(q, msg);
    if (e->up[i]) return 1;
    if (--e->cnt[i]) return 1;
    if (get_set(t).hold) { e->up[i] = 1; return 1; }
    remove_held(e, i);
    if (!e->n) { release(t); e->running = 0; }
    return 1;
}

/* En-tête à l'adresse fixe 0x60FE_0000 (te_shared.h, section .hdr). */
__attribute__((section(".hdr"), used))
const te_arp_hdr_t arp_hdr = { TE_ARP_MAGIC, arp_dest2 };

/* ---- 2. motif ------------------------------------------------------------- */
/* Liste des notes jouables : tenues (ordre d'arrivée ou triées), étendues
 * sur les octaves OCT. Renvoie le nombre de notes. */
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

/* Joue le pas suivant du motif (k notes à la fois : 1, ou 2 pour « x2 »). */
static void step(int t, int32_t tick)
{
    volatile eng_t *e = &eng[t];
    setting_t st = get_set(t), *s = &st;
    uint8_t nt[128], vl[128];
    int motif = s->motif, n;
    if (motif >= M_AUTO1) motif = M_UP;             /* AUTO1/2, PHRASE : UP */
    release(t);
    if (motif == M_GLISS) {
        /* chaque demi-ton entre la plus grave et la plus aigüe, aller-retour */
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

/* Appelé avant la vraie 0x0102_BCEC (gardé pour le relais ; le test tone /
 * drum se fait maintenant par le type de piste). */
void arp_pre(const uint8_t *ply)
{
    (void)ply;
}

/* ---- 3. horloge ------------------------------------------------------------
 * Une piste avance son arpège au tick « tick » de l'horloge « src ». Changer
 * d'horloge (lecture lancée ou arrêtée) repart du début du motif. */
static int32_t clk;               /* horloge interne, en 96e de noire */

static void drive(int t, int32_t tick, int src)
{
    volatile eng_t *e = &eng[t];
    setting_t st = get_set(t);
    if (e->src != src) {
        if (e->running || e->snd_n) release(t);
        e->running = 0; e->src = (uint8_t)src; e->last_tick = tick;
    }
    if (tick < e->last_tick && e->running) {
        /* compteur remis à zéro (relance, changement de clip) : on repart */
        release(t); e->running = 0;
    }
    e->last_tick = tick;
    if (!st.on) {
        /* ARP coupé : on éteint l'arpège ; les notes encore tenues restent
         * listées pour que leurs note-off soient absorbées (elles n'ont
         * jamais été jouées au son). Les notes gardées par HOLD partent. */
        if (e->running || e->snd_n) { release(t); e->running = 0; }
        for (int i = e->n - 1; i >= 0; i--) if (e->up[i]) remove_held(e, i);
        return;
    }
    if (!st.hold)                    /* HOLD coupé : on lâche les notes gardées */
        for (int i = e->n - 1; i >= 0; i--) if (e->up[i]) remove_held(e, i);
    if (e->snd_n && tick >= e->off_tick) release(t);
    if (!e->n) { if (e->running) { release(t); e->running = 0; } return; }
    if (!e->running) {               /* 1re note tenue (ou ARP rallumé) */
        e->running = 1; e->phase0 = tick; e->pos = 0;
        step(t, tick);
        return;
    }
    int r = rate_ticks[st.var % 6];
    int32_t d = tick - e->phase0;
    if (d > 0 && d % r == 0) step(t, tick);
}

/* Appelé par arp_tick_stub après la vraie 0x0102_BCEC, donc après les
 * note-off / note-on du séquenceur pour ce tick (pistes tone seulement : les
 * pistes drum passent par 0x0102_E3E6). ply = lecteur (octet 0 = canal),
 * trk = objet piste (+0x34 = tick courant). */
void arp_tick(uint8_t *ply, uint8_t *trk)
{
    int t = ply[0];
    if (t >= NTRK) return;
    eng[t].seq_clk = clk;
    drive(t, *(volatile int32_t *)(trk + 0x34), 1);
}

/* Appelé par arp_clk_stub, un appel par 96e de noire (boucle de la tâche du
 * séquenceur, 0x0102_6F5E..6F6E, juste après l'avance de 5/480e de
 * l'ordonnanceur 0x6001_AA5C). Mène les pistes que le lecteur ne mène pas
 * (séquenceur arrêté, ou piste sans tick depuis 2 horloges). */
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
