/*
 * Socle TONEEDIT.PAT : ARP et CHORD par piste dans le menu TONE EDIT
 * (MC-101 v1.82 + MC-107).
 * Adresses de l'officiel tirées du désassemblage de la copie privée (CRC Roland
 * 513FC2D9), voir docs/CARTE_SEQUENCEUR.md § Interface. Les crochets et les
 * Write sont posés par build.py (vérifiés par CRC) ; aucun octet Roland ici.
 *
 * Principe :
 *  - menu TONE EDIT (écran 47) : sa table de 4 entrées {nom, écran} est
 *    remplacée par la nôtre (7 entrées, + ARP, CHORD et SIDECHAIN) ;
 *  - ARP et CHORD ouvrent l'écran à liste générique de NOTE SETTING (écran
 *    40) avec UNE seule page, la nôtre ; NOTE SETTING ouvert normalement ne
 *    garde que sa page PAD EDIT (l'ARP natif est retiré) ;
 *  - les réglages sont rangés dans les 128 paramètres des 16 accords de pads
 *    (groupe 6, n° publics 0x343..0x3C2, sauvés avec le projet par Roland,
 *    inutiles une fois le mode CHORD retiré) : 16 cases par piste. Leur nom,
 *    leur plage et leur texte affiché sont servis par une copie de la table
 *    de fonctions (vtable) de l'objet du groupe 6, où l'on remplace 4 entrées ;
 *  - une copie « miroir » des réglages, à l'adresse fixe 0x60FF_0000
 *    (te_shared.h), est lue par ARP.PAT et CHORD.PAT ;
 *  - retraits : mode CHORD du bouton NOTE, ARP au maintien de NOTE.
 */
#include <stdint.h>
#include "te_shared.h"

__attribute__((section(".shared"))) te_shared_t te_shared;

/* ---- fonctions de l'officiel (adresses Thumb, |1) ---------------------- */
/* Moteur de paramètres : lecture 0x6009_CB2C(groupe, id, -1, 0), écriture
 * 0x6009_CB9C(groupe, id, valeur, -1, [sp] 0) (appels vérifiés dans ARP.PAT
 * et ACCORD.PAT ; param (3, 0) = piste sélectionnée). */
typedef int  (*get_param_t)(int, int, int, int);
typedef void (*set_param_t)(int, int, int, int, int);
#define fw_get_param ((get_param_t)0x6009CB2D)
#define fw_set_param ((set_param_t)0x6009CB9D)
/* Demande d'écran 0x6001_D7F8(id) (écrit l'id en 0x602C_AD64). */
typedef void (*screen_t)(int);
#define fw_screen ((screen_t)0x6001D7F9)
/* Liste générique à onglets : 0x6006_DB94(widget, pages, nombre de pages)
 * (pages en +0x74, nombre en +0x78 du widget, total des lignes en +0xD0). */
typedef void (*pages_t)(void *, const void *, int);
#define fw_set_pages ((pages_t)0x6006DB95)
/* Mode des pads 0x6003_5364(obj, mode) : 3 = NOTE, 4 = CHORD (état écran 55). */
typedef void (*padmode_t)(void *, int);
#define fw_padmode ((padmode_t)0x60035365)
/* ARP natif ON/OFF : 0x6009_9ED8(pads, on), objet pads 0x6039_38F0
 * (littéral 0x6003_64E0, appel de l'écran ARP en 0x6003_6326). */
typedef void (*arp_sw_t)(void *, int);
#define fw_arp_sw ((arp_sw_t)0x60099ED9)
#define PADS      ((void *)0x603938F0)
/* Index courant du menu TONE EDIT (lu par le dessin 0x6006_BFEC et ENTER
 * 0x6006_C104). */
#define MENU_IDX  (*(volatile int32_t *)0x602D15AC)
/* Table des objets de paramètres par groupe : 0x602C_ADC8[groupe] (288
 * groupes ; dispatch vérifié dans 0x6003_8040..0x6003_8564). Chaque objet
 * commence par un pointeur de vtable. */
#define GROUPS    ((void ***)0x602CADC8)

/* Entrées de la vtable d'un objet de paramètres (vérifiées sur la vtable du
 * groupe 3, 0x6029_8C2C, et du groupe 6, 0x6029_C564 : écrire 0x6007_7034,
 * plage 0x6007_70D0, nom 0x6007_6E50, texte 0x6007_6EA8 ; et les appels du
 * gestionnaire 0x602C_ADC4) :
 *  +0x18 écrire(obj, id, valeur, part)
 *  +0x1C plage(obj, id, int *min, int *max, part)
 *  +0x20 nom(obj, char *out, id)                     (0x6003_804C)
 *  +0x2C texte de la valeur(obj, char *out, id, valeur, [sp] part)
 *        (0x6003_80D0 ; +0x30, +0x34, +0x90, +0x94 y aboutissent) */
#define VT_SET   (0x18 / 4)
#define VT_RANGE (0x1C / 4)
#define VT_NAME  (0x20 / 4)
#define VT_TEXT  (0x2C / 4)
#define VT_GET   (0x08 / 4)            /* +0x08 lire(obj, id, part) (0x6003_839C) */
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

/* ---- cases de rangement ---------------------------------------------------- */
/* Les 128 notes des 16 accords de pads sont dans le GROUPE 6 (objet
 * 0x60A8_FA04 = 0x602C_ADC8[6], vtable 0x6029_C564), pas dans le groupe 3 (qui
 * ne sert que les n° 0..0xCF : base +0x88 = 0, nombre +0x6C = 208). Vérifié :
 *  - lecture 0x6007_6FA4 / écriture 0x6007_7034 du groupe 6 : n° interne
 *    0..130 (nombre +0x6C = 0x83), case de stockage = n° + 0x343 dans le bloc
 *    4 (+0x24 de l'objet), le même que lit le jeu des pads d'accord 0x6009_9F04
 *    (0x343 + 8 × accord + i, bloc 4) ;
 *  - n° public -> interne : vtable +0xA8 = 0x6007_6F9C (id - 0x343), appliqué
 *    par le moteur 0x6009_CB2C / CB9C (0x6003_8374) ; les listes de l'écran
 *    et le gestionnaire 0x602C_ADC4 travaillent, eux, en n° INTERNE.
 * Donc : moteur = (6, PID), lignes de l'écran et vtable = (6, IID). */
#define GRP      6
#define PID0     0x343            /* « CHORDSET1 Note1 » (table des noms 0x601E_5FE0) */
#define NSLOT    16               /* 16 accords × 8 notes = 128 = 8 pistes × 16 */
#define IID(t, k) (NSLOT * (t) + (k))
#define PID(t, k) (PID0 + IID(t, k))
enum { K_MAGIC, K_ARP, K_MOTIF, K_VAR, K_OCT, K_HOLD, K_GATE,
       K_CHORD, K_KEY, K_SCALE, K_TYPE, K_SPREAD,
       K_SC, K_SCDEPTH, K_SCATT, K_SCREL, K_N };       /* sidechain */
/* Case K_SC : SC_OFF ou SC_OFF + 1 (ON). Toute autre valeur : les 4 réglages du sidechain y prennent leurs valeurs par défaut, sans
 * toucher à ceux d'ARP et de CHORD (SLOT_MAGIC inchangé). */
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
/* Gammes du Chord Designer, dans l'ordre de la liste du supplément Roland
 * (« List of scales (when KEY is C) », MC-101_update_eng09 p. 19) : masque des
 * 12 demi-tons à partir de C (bit 0 = C). */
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
/* SPREAD : degrés après la fondamentale, codés 0xabc (0 = pas de
 * note). D'abord 8 formes simples à 2 ou 3 notes (1-3-5, 1-2-5... : le manuel du
 * Digitone II, p. 26, montre ces deux-là), puis les 45 formes à 4 notes du
 * Chord Designer (table 0x6021_EC0C, 32 o par entrée). */
#define N_SPREAD 53
static const uint16_t spread_d[N_SPREAD] = {
    0x500, 0x350, 0x250, 0x450, 0x360, 0x370, 0x580, 0x590,
    0x234, 0x235, 0x236, 0x237, 0x238, 0x245, 0x246, 0x247, 0x248, 0x256,
    0x257, 0x258, 0x267, 0x268, 0x278, 0x345, 0x346, 0x347, 0x348, 0x349,
    0x356, 0x357, 0x358, 0x359, 0x367, 0x368, 0x369, 0x378, 0x379, 0x456,
    0x457, 0x458, 0x459, 0x467, 0x468, 0x469, 0x478, 0x479, 0x567, 0x568,
    0x569, 0x578, 0x579, 0x678, 0x679 };
/* TYPE, quand SCALE = Chromatic : demi-tons, codés 0xabc comme ci-dessus. */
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

/* ---- miroir ------------------------------------------------------------------ */
/* Accord d'une note : écarts en demi-tons depuis la note jouée, qui est
 * toujours la fondamentale ; rend le nombre de notes. pc = hauteur 0..11 de la
 * note (0 = C). SCALE = Chromatic : l'accord TYPE, le même partout. Sinon degré
 * n = n-ième note en montant dans la gamme KEY + SCALE depuis la note jouée ;
 * une note hors de la gamme compte comme degré 1, les autres restent dedans. */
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
        else while (deg < x)                      /* degrés croissants : on continue de monter */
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

static int8_t val[TE_NTRK][K_N];       /* valeurs connues (pour l'accord) */

static int8_t items_trk = -1;          /* piste montrée par les pages ARP, CHORD, SIDECHAIN */
static void chord_line(int t);

/* Table des 12 accords de la piste (un par hauteur). Refaite seulement si un de
 * ses réglages a changé : reload_one passe ici sans arrêt. */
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
        te_shared.ch_n[t] = (int8_t)n;            /* même nombre pour les 12 */
    }
    if (t == items_trk) chord_line(t);
}

/* Piste MASTER : ses 16 cases ont un autre sens, dit par la case 0. */
#define M_MAGIC  0x4D
enum { M_SCALE = 1, M_KEY, M_STYLE, M_SPEED, M_T1, M_N = M_T1 + TE_NTRK };
static const int8_t m_max[M_N] = { 127, 33, 11, 1, 4, 1, 1, 1, 1, 1, 1, 1, 1 };
static const char *const m_name[M_T1] = { "Init", "Scale", "Key", "Note Style", "Speed" };
static const char *const m_speed_s[5] = { "1", "1/2", "1/4", "1/8", "1/16" };

/* Piste HARMONIZER : même principe, autre marque. */
#define H_MAGIC  0x48
enum { H_MODE = 1, H_OCT, H_T1, H_N = H_T1 + TE_NTRK };
static const int8_t h_max[H_N] = { 127, 1, 2, 1, 1, 1, 1, 1, 1, 1, 1 };
static const char *const h_name[H_T1] = { "Init", "Mode", "Max Octave" };

/* Les 2 pistes spéciales : SP_M = MASTER, SP_H = HARMONIZER. */
enum { SP_M, SP_H, SP_NB };
static volatile int8_t sp_trk[SP_NB] = { -1, -1 };          /* leur piste, -1 = aucune */
static volatile int8_t sp_val[SP_NB][M_N];                  /* leurs réglages */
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

#define fw_trk_type  ((int8_t (*)(int))0x0102CAFD)      /* 0 = tone, 1 = drum, -1 = vide */

/* Piste drum : elle ne se sert ni d'ARP, ni de CHORD, ni de SIDECHAIN ;
 * ses 16 cases disent quels pads déclenchent le sidechain (case n = pad n + 1).
 * PS_OFF et PS_ON sont hors des plages d'une piste tone et différents de
 * SLOT_MAGIC : une piste qui change de type reprend ses valeurs par défaut. */
#define PS_OFF   110
#define PS_ON    111
static volatile uint16_t pad_src[TE_NTRK];              /* bit n = pad n + 1 */

/* Pads mutés : piste tenue + pad (« Mute Pad:9 »). Relevé dans
 * l'émulateur : 0x6009_CB9C(7, 0x3E6 + pad, 0/1, piste, 0), appel 0x6009_C78C. En
 * lecture, l'officiel n'envoie déjà plus les notes d'un pad muté ; ce masque sert
 * au pad frappé à la main. Relu toutes les 50 ms (te_ui_tick), là seulement où
 * une source est choisie. */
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

static int slot(int t, int k)          /* réglage relu, ou défaut s'il est hors plage */
{
    int v = fw_get_param(GRP, PID(t, k), -1, 0);
    return (v < k_min[k] || v > k_max[k]) ? k_def[k] : v;
}

static int sc_known(int t)             /* sidechain déjà réglé dans ce projet ? */
{
    int v = fw_get_param(GRP, PID(t, K_SC), -1, 0);
    return v == SC_OFF || v == SC_OFF + 1;
}

/* Relit les 8 pistes. Une piste dont la case 0 n'est pas SLOT_MAGIC (projet
 * neuf, ou fait sans le mod) prend les valeurs par défaut dans le miroir, sans
 * rien écrire : on n'écrit ses cases qu'à l'ouverture de la page (init_track),
 * pour ne pas envoyer d'un coup ~100 écritures au moteur de paramètres. */
static int raw_sp(int t)               /* SP_M, SP_H ou -1, lu dans le projet */
{
    int v = fw_trk_type(t) == 0 ? fw_get_param(GRP, PID(t, K_MAGIC), -1, 0) : -1;
    return v == M_MAGIC ? SP_M : v == H_MAGIC ? SP_H : -1;
}

static void reload_one(int t)
{
    if (is_drum(t)) {
        for (int i = 0; i < SP_NB; i++) if (sp_trk[i] == t) sp_trk[i] = -1;
        uint16_t m = 0;                             /* écrit d'un coup : lu par d'autres tâches */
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

/* Écrit les valeurs par défaut d'une piste jamais réglée (16 écritures, ou). */
static void init_track(int t)
{
    if (fw_trk_type(t) != 0 || raw_sp(t) >= 0) return;   /* les cases d'une drum sont ses pads */
    int old = fw_get_param(GRP, PID(t, K_MAGIC), -1, 0) == SLOT_MAGIC;
    if (old && sc_known(t)) return;
    for (int k = old ? K_SC : 1; k < K_N; k++) {
        fw_set_param(GRP, PID(t, k), k_def[k], -1, 0);
        store(t, k, k_def[k]);
    }
    if (!old) fw_set_param(GRP, PID(t, K_MAGIC), SLOT_MAGIC, -1, 0);
}

/* Piste drum, à l'ouverture de PAD EDIT : cases encore jamais réglées à OFF. */
static void init_pads(int t)
{
    for (int p = 0; p < NSLOT; p++) {
        int v = fw_get_param(GRP, PID(t, p), -1, 0);
        if (v != PS_OFF && v != PS_ON) fw_set_param(GRP, PID(t, p), PS_OFF, -1, 0);
    }
}

static uint8_t quiet;                  /* passages sans relecture après une écriture */
static uint8_t quiet_ui, reload_t;     /* idem pour te_ui_tick (pas de 50 ms) ; piste à relire */

/* ---- vtable du groupe 6 (n° internes) --------------------------------------------------- */
static int ours(int id, int *t, int *k)
{
    int r = id;
    if (r < 0 || r >= NSLOT * TE_NTRK) return 0;
    *t = r / NSLOT; *k = r % NSLOT;
    return *k < K_N && (*k > K_MAGIC || is_drum(*t));
}

/* EUCL EDIT : lignes n° EC_ID0 + réglage, au-delà des 131 n° de Roland ;
 * lues et écrites dans le clip (voir « Moteur euclidien » plus bas). */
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

/* Remplace la vtable de l'objet du groupe 6 par notre copie (une fois, et de
 * nouveau si un projet rechargé avait reconstruit l'objet). */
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

/* ---- menu et pages ------------------------------------------------------------ */
typedef struct { const char *name; int32_t screen; } menu_t;
/* 4 entrées d'origine (noms de l'officiel par leur adresse : 0x602B_8F20
 * « SETTING », 0x602C_4470 « PARTIAL », 0x602C_4084 « MULTI FX »,
 * 0x602C_3FB4 « SAMPLE EDIT » ; écrans 0x32, 0x62, 0x3B, 0x5D, lus dans la
 * table d'origine 0x6021_E344), puis les nôtres vers l'écran 40 (0x28). */
#define SCR_NOTESET 0x28
#define SCR_TEMENU  0x2D               /* menu TONE EDIT (relevé dans l'émulateur, SHIFT+SOUND) */
const menu_t te_menu[7] = {
    { (const char *)0x602B8F20, 0x32 }, { (const char *)0x602C4470, 0x62 },
    { (const char *)0x602C4084, 0x3B }, { (const char *)0x602C3FB4, 0x5D },
    { "ARP", SCR_NOTESET }, { "CHORD", SCR_NOTESET },
    { "SIDECHAIN", SCR_NOTESET } };

typedef struct {                       /* ligne de la liste générique, 28 o */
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

static item_t ms_items[M_N - 2];        /* MASTER : 4 réglages + les 7 autres pistes ; HARMONIZER */
static page_t ms_page    = { ms_items, M_N - 2, "MASTER:" };

static int8_t own_page;                /* l'écran 40 montre une de nos pages (posé par te_pages) */
static int8_t mode;                    /* 1 = ARP, 2 = CHORD, 3 = SIDECHAIN, 4 = MASTER ou HARMONIZER, à l'ouverture */
static uint8_t poll_n;

static int cur_track(void)
{
    int t = fw_get_param(3, 0, -1, 0);
    return (t >= 0 && t < TE_NTRK) ? t : 0;
}

/* 4e ligne de CHORD : Spread, ou Type quand la gamme est Chromatic. */
static void chord_line(int t)
{
    chord_items[3].id = IID(t, val[t][K_SCALE] ? K_SPREAD : K_TYPE);
}

/* Les lignes visent les cases de la piste sélectionnée ; relu à l'ouverture et
 * à chaque rafraîchissement (changement de piste). */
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

/* Piste MASTER ou HARMONIZER : le menu TONE EDIT est remplacé par sa page (ms_tick, 50 ms).
 * HARMONIZER n'agit pas sur les pistes drum : elles ne sont pas dans sa liste. */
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

/* Crochet : « bl 0x6001_D7F8 » en 0x6006_C0F4 (ENTER du menu TONE EDIT,
 * id = écran de l'entrée choisie, lu dans la table en 0x6006_C0C0). */
void te_menu_open(int id)
{
    int i = MENU_IDX;
    install();
    if (ms_open()) return;
    mode = (i == 4) ? 1 : (i == 5) ? 2 : (i == 6) ? 3 : 0;
    if (mode) { int t = cur_track(); reload_all(); init_track(t); items_fill(t); }
    fw_screen(id);
}

/* Crochet : « bl 0x6006_DB94 » en 0x6004_E706 (création de l'écran NOTE
 * SETTING, 0x6004_E668 : pages 0x6021_BDE8, 2 pages PAD EDIT et ARP EDIT). */
void te_pages(void *w, const void *pages, int n)
{
    (void)n;
    own_page = mode;
    if (mode == 1)      fw_set_pages(w, &arp_page, 1);
    else if (mode == 2) fw_set_pages(w, &chord_page, 1);
    else if (mode == 3) fw_set_pages(w, &sc_page, 1);
    else if (mode == 4) fw_set_pages(w, &ms_page, 1);
    else                fw_set_pages(w, pages, 1);      /* PAD EDIT seul */
    mode = 0;
}

/* ---- PAD EDIT : ligne SidechainSrc ----------------------------------
 * PAD EDIT (création 0x6004_E068..E168) donne ses pages à la même liste
 * générique : « bl 0x6006_DB94(liste, pages, n) » en 0x6004_E132, table de
 * MC-107 (0x60FC_1000, 11 pages). Page 0 = 13 lignes (0x602D_1118), groupe
 * 0xF1, n° 3 Level, 4 Pan, puis 5 Delay Send. On donne des copies, avec notre
 * ligne après Pan ; si la page n'a pas cette forme, on ne change rien.
 * Le champ +0x10 d'une ligne, s'il n'est pas nul, est une fonction qui rend la
 * vraie ligne (0x6006_DE04..DE12, « blx r1 ») : src_item vise ainsi toujours le
 * pad affiché. Pad affiché : 0x6003_31E0(0x60A8_F46C, 99, 0), comme l'écran en
 * 0x6004_E08A. */
#define fw_ui_state  ((int (*)(void *, int, int))0x600331E1)
#define UI_STATE     ((void *)0x60A8F46C)               /* littéral 0x6004_E174 */
#define PE_PAGES     16
#define PE_ITEMS     13
static page_t pe_pages[PE_PAGES];
static item_t pe_items[PE_ITEMS + 1], src_line;
static item_t ec_items[EC_N];                           /* page EUCL EDIT */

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
    for (int i = 0; i < EC_N; i++) {                /* 2e page : EUCL EDIT */
        ec_items[i] = it[1]; ec_items[i].cb = 0;
        ec_items[i].group = GRP; ec_items[i].id = EC_ID0 + i;
        ec_items[i].str = ec_name[i];
    }
    pe_pages[1].items = ec_items; pe_pages[1].n = EC_N; pe_pages[1].title = "EUCL EDIT:";
    for (int i = 0; i < PE_ITEMS; i++) pe_items[i < 2 ? i : i + 1] = it[i];
    pe_items[2] = it[1];                            /* mêmes champs d'affichage que Pan */
    pe_items[2].group = GRP;
    pe_items[2].id = src_item()->id;
    pe_items[2].str = "SidechainSrc";               /* ici le nom vient de la ligne, pas de v_name */
    pe_items[2].cb = (void *)src_item;
    src_line = pe_items[2]; src_line.cb = 0;
    pe_pages[0].items = pe_items;
    pe_pages[0].n = PE_ITEMS + 1;
    fw_set_pages(w, pe_pages, n + 1);
}

/* ---- SHIFT + 4 boutons : réglages de la piste sélectionnée ---------
 * SHIFT tenu, piste tone sélectionnée, les boutons
 * SOUND, FILTER, MOD, FX règlent Cutoff, Resonance, Delay Send, Rev Send de
 * CETTE piste ; rien ne bouge tant que la position du bouton n'a pas rejoint
 * la valeur en place (même règle que le Knob Mode CATCH de Roland).
 *
 * Chemin de Roland (relevé dans l'émulateur, bouton par bouton) :
 *  - son : 0x0102_4F0C (ITCM) range la nouvelle position ; SHIFT tenu, il
 *    n'écrit rien et remet à 0 l'état CATCH du bouton (0x0102_50D4) : au
 *    relâchement, CATCH attend donc à nouveau d'avoir rejoint la valeur ;
 *  - écran : 0x6003_6940(obj, bouton 7..10, position 0..255). SHIFT tenu
 *    (0x6001_CBD8(0), en 0x6003_6B90), il ne fait qu'afficher la valeur :
 *    texte par « bl 0x6009_CF48 » en 0x6003_6BA4, puis titre « TRACK r5+1 »
 *    et affichage 500 ms (0x6009_6298). r9 = position, r5 = piste.
 * Crochet : ce « bl » en 0x6003_6BA4, via te_shift_knob ci-dessous. STEP EDIT a
 * son propre gestionnaire (0x6006_BDD4..) et n'est pas concerné.
 *
 * Réglage : même appel que Roland pour un bouton affecté (0x6009_D2EC) :
 *  0x6009_CC14(obj, piste) -> banque en cours (piste ou clip), < 0 si aucune
 *  0x6009_D61C(obj, piste, banque, n°, [sp] valeur, [sp+4] 1 = mémoriser)
 * Lecture comme en 0x6009_CEDC..CF06 : ouvrir 0x6001_9F5E(ctx, 0x6039_4A08,
 *  groupe de la piste, banque, [sp] 0), lire 0x6001_9F68(ctx, n°), fermer
 *  0x6001_9F72(ctx). Groupe = table u16 0x600B_10CC[piste * 2].
 * Numéros : 0x4FF Cutoff, 0x500 Resonance (-64..63), 0x509 Delay Send, 0x50A
 *  Rev Send (0..127), lus dans les tables de noms 0x601E_A0E4 et de plages
 *  0x601D_1ACC (20 octets : min en +4, max en +8).
 * Texte : nom 0x6009_EDE0(out, n°), valeur 0x6009_EDF0(out, n°, valeur) ;
 * mise à l'échelle 0x6002_F624(position 0..127, min, max). */
#define KNB       ((void *)0x6039370C)          /* littéral 0x6003_6BF8 */
#define KNB_DB    ((void *)0x60394A08)          /* littéral 0x6009_CF34 */
#define KNB_GRP   ((const uint16_t *)0x600B10CC) /* littéral 0x6009_CF44 */
#define KNB_RANGE ((const int32_t *)0x601D1ACC) /* littéral 0x6009_EE74 */
#define knb_bank     ((int (*)(void *, int))0x6009CC15)
#define knb_apply    ((void (*)(void *, int, int, int, int, int))0x6009D61D)
#define knb_open     ((void (*)(void *, void *, int, int, int))0x60019F5F)
#define knb_read     ((int (*)(void *, int))0x60019F69)
#define knb_close    ((void (*)(void *))0x60019F73)
#define knb_name     ((void (*)(char *, int))0x6009EDE1)
#define knb_text     ((void (*)(char *, int, int))0x6009EDF1)
#define knb_scale    ((int (*)(int, int, int))0x6002F625)

/* 4 réglages par fonction en cours (SOUND, FILTER, MOD,
 * FX), celle choisie avant de tenir SHIFT : état 132 (0x6009_BFCC(132), lu par
 * Roland au même endroit, 0x6003_6B64) : 0 FILTER (à l'allumage), 1 MOD, 2 FX,
 *    3 SOUND (relevé dans l'émulateur, Knob Trk MULTI et SINGLE).
 *  - n° >= 0x4F6 et < 0x600 : réglages du son de la piste, chemin ci-dessus ;
 *  - les autres : réglages de partiel, ceux de la page PARTIAL (13 et 16), écrits
 *    comme elle par 0x6009_CB9C(groupe, n°, valeur, partiel 0..3, banque), appel en
 *    0x6005_1618, la même valeur sur les 4 partiels. Banque = celle du son de la
 *    piste (16, ou le clip si Sound Src = CLIP ; vérifié contre la page PARTIAL). Groupe = base + piste,
 *    relevé dans l'émulateur sur les pistes 2, 3 et 6. Filtre en mode VCF
 *    (0x47 + piste, 0x97A = 1) : le type est 0x97E, groupe 0x47 + piste. */
#define fw_state     ((int (*)(int))0x6009BFCD)
#define SK_FTYPE     0x868
#define SK_VCF_SW    0x97A
#define SK_VCF_TYPE  0x97E
typedef struct { uint16_t id, grp; const char *name; } sk_t;     /* grp 0 = son de la piste */
static const sk_t sk_param[4][4] = {
    { { 0x4FF, 0, 0 }, { 0x500, 0, 0 }, { SK_FTYPE, 0x3E, "Filter Type" }, { 0x7E1, 0x59, "Env Depth" } },
    { { 0x4F8, 0, 0 }, { 0x507, 0, 0 }, { 0x504, 0, 0 }, { 0x505, 0, 0 } },
    { { 0x509, 0, 0 }, { 0x50A, 0, 0 }, { 0x4F7, 0, 0 }, { 0x4F6, 0, 0 } },
    { { 0x7F1, 0x62, "Attack" }, { 0x7F3, 0x62, "Decay" }, { 0x7F7, 0x62, "Sustain" }, { 0x7F4, 0x62, "Release" } },
};
/* les mêmes pour un pad de kit. Ce sont les paramètres des
 * pages PAD EDIT de MC-107 (table 0x60FC_1000), dont les groupes 0xF1, 0xFA, 0x103,
 * 0x10C et 0x115 visent la piste ouverte ; ceux d'une piste donnée suivent : + 1 +
 * piste. N° publics = n° de la page + base, lue dans la conversion de chaque groupe
 * (vtable +0xA8 : 0x8B7, 0x8C7, 0x7D3, 0x7E1, 0x7EF). « part » = note du pad - 0x15,
 * comme la page. Le Vibrato n'existe pas pour un pad : Fine Tune et Pitch Env. */
#define SK_KEYOFS    0x8C0
#define SK_OCT       1                          /* Key Offset, par 12 demi-tons */
static const sk_t sk_pad[4][4] = {
    { { 0x93E, 0xFB, "Cutoff" }, { 0x941, 0xFB, "Resonance" }, { 0x93D, 0xFB, "Filter Type" }, { 0x7E1, 0x10D, "Env Depth" } },
    { { SK_KEYOFS, 0xF2, "Coarse Tune" }, { SK_OCT, 0xF2, "Oct Shift" }, { 0x8C1, 0xF2, "Fine Tune" }, { 0x7D3, 0x104, "PitchEnvDep" } },
    { { 0x8BC, 0xF2, "Delay Send" }, { 0x8BD, 0xF2, "Rev Send" }, { 0x8BB, 0xF2, "Pan" }, { 0x8BA, 0xF2, "Level" } },
    { { 0x7F1, 0x116, "Attack" }, { 0x7F3, 0x116, "Decay" }, { 0x7F7, 0x116, "Sustain" }, { 0x7F4, 0x116, "Release" } },
};
static int kb_target(void);                     /* pad choisi, plus bas */
static int kb_part(int pad);
enum { SK_NEW, SK_BELOW, SK_ABOVE, SK_ON };     /* position vue du réglage */
static uint8_t sk_state[4];
static int sk_key = -1;                         /* piste et banque suivies */
int te_sk_track;                                /* piste affichée (r5) */

/* SHIFT relâché : le prochain appui devra rejoindre les valeurs. Crochet :
 * « bl 0x6003_04D6(obj, touche) » en 0x6001_D1C2, début du traitement d'une
 * touche relâchée par la tâche de l'écran (0x6001_D1B8, qui efface ensuite le
 * bit lu par 0x6001_CBD8) ; même tâche que le bouton, touche 0 = SHIFT. */
static void kb_key(int key, int down);          /* clavier d'un pad de kit, plus bas */
static void kb_tick(void);
static int hp_cell_code(int t, int clip, int step, int note);
static int8_t hp_force = -1;                    /* hauteur imposée au prochain pas écrit */
static int8_t kb_arm;                           /* NOTE enfoncée, pads déjà affichés */
#define fw_key_up ((int (*)(void *, int))0x600304D7)
int te_key_up(void *obj, int key)
{
    if (key == 0) sk_key = -1;
    int r = fw_key_up(obj, key);
    kb_key(key, 0);
    return r;
}

/* pos = 0..255, knob = 7..10. Rend le texte à afficher, 0 = laisser Roland,
 * SK_SHOWN = déjà affiché (pad de kit, titre « PAD n »). */
#define fw_popup     ((void (*)(void *, const char *, const char *, int, int))0x60096299)
#define LCD          ((void *)0x602CBB58)                /* littéral 0x6003_5DF0 */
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
    if (id == SK_OCT) { rest = cur % 12; cur /= 12; mn = -2; mx = 2; }   /* le reste du Key Offset est gardé */
    else { mn = KNB_RANGE[id * 5 + 1]; mx = KNB_RANGE[id * 5 + 2]; }
    int v = mx - mn > 127 ? mn + (pos & 0xFF) * (mx - mn) / 255     /* 0..1023 : toute la finesse du bouton */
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
    /* 16 caractères : nom à gauche, valeur à droite (comme Roland) */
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

/* Remplace « bl 0x6009_CF48 » : r9 = position, r4 = bouton (registres gardés
 * par 0x6003_6940), r5 = piste du titre. Rendre 0 = rien à afficher (cbz en
 * 0x6003_6BB8) : pour un pad, c'est fait. Piste vide ou sans son : saut à
 * 0x6009_CF48 avec les registres et la pile d'origine. */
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

/* ---- SHIFT+PROJECT+PLAY : arrêt d'urgence ------------------
 * Couper tous les sons des 8 pistes (dont les
 * notes gardées par ARP HOLD) et arrêter la lecture.
 * Crochet : « bl 0x6003_0530(obj, touche) » en 0x6001_D086, début du
 * traitement d'une touche enfoncée par la tâche de l'écran (0x6001_D07C) ; une
 * valeur non nulle fait ignorer la touche : PLAY ne relance pas la lecture.
 *
 * On reprend ce que fait Roland pour PLAY (0x6003_5B3C..0x6003_5C9A) :
 *  - lecture en cours : 0x6003_2426(SEQ) ou décompte [0x2000_8328] >= 0 ;
 *    arrêt : si [0x6180_0205] == 1, 0x6005_0AE4(1), puis 0x6003_1EE8(SEQ) ;
 *  - à l'arrêt, SHIFT+PLAY envoie déjà un « All Sound Off » (CC 120) sur les 16
 *    canaux (0x6003_5C20..5C64), paquet 8B Bc 78 00 vers la sortie 0x2000_0450
 *    (anneau du cœur du son, 0x0102_401A, sans passer par la file dest 2) :
 *    0x6001_9FD6(msg, paquet), 0x6001_9EF0(sortie, msg), 0x6001_9EFA(msg).
 *    on fait de même ; avant cela, le même message vers dest 2
 *    (0x6001_9FE0(2, msg)) : ARP.PAT y vide l'arpège et envoie ses note-off ;
 *  - CHORD.PAT oublie ses notes tenues : expand(piste, -1, -1, out) ;
 *  - voyant de PLAY à refaire : bit 2 de [0x605C_4E10].
 * Affichage : 0x6009_6298(0x602C_BB58, titre, texte, ms, [sp] 0). */
#define fw_key       ((int (*)(int))0x6001CBD9)
#define fw_key_down  ((int (*)(void *, int))0x60030531)
#define SEQ          ((void *)0x602F22EC)                /* littéral 0x6003_5DE4 */
#define seq_playing  ((int (*)(void *))0x60032427)
#define seq_stop     ((void (*)(void *))0x60031EE9)
#define seq_stop_ext ((void (*)(int))0x60050AE5)
#define SEQ_COUNT    (*(volatile int16_t *)(0x20008310 + 24)) /* littéral 0x6003_5DFC */
#define SEQ_EXT      (*(volatile uint8_t *)(0x61800200 + 5))  /* littéral 0x6003_5E08 */
#define UI_LEDS      (*(volatile uint16_t *)0x605C4E10)  /* littéral 0x6003_5DF8 */
#define bus_build    ((void (*)(void *, const uint8_t *))0x60019FD7)
#define bus_send     ((void (*)(void *, void *))0x60019EF1)
#define bus_post     ((void (*)(int, void *))0x60019FE1)
#define BUS_OUT      ((void *)0x20000450)                /* littéral 0x6003_5E04 */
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

/* envoyer d'un coup gelait la vraie machine (pas reproduit dans
 * l'émulateur, qui n'exécute pas le cœur du son) : l'arrêt, les note-off de l'arpège et deux fois les 16 « All Sound Off »
 * (dest 2 puis 0x2000_0450). HYPOTHÈSE : le cœur du son ne le supporte pas.
 * On ne fait donc que ce que Roland fait lui-même, une chose à la fois,
 * depuis le pas de 50 ms de l'écran (te_ui_tick) :
 *  1/3 arrêt de la lecture, comme PLAY, puis 300 ms ;
 *  2/3 ARP.PAT rend ses notes (note-off ordinaires) et absorbe le CC 120
 *      reçu par dest 2 ; CHORD.PAT oublie les siennes ;
 *  3/3 les 16 « All Sound Off » de SHIFT+PLAY (0x6003_5C20), une seule fois.
 * Le numéro s'affiche 100 ms AVANT l'action : en cas de gel, l'écran dit où. */
static uint8_t panic_n;                             /* 0 = rien, sinon pas en cours */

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
    panic_n = run ? 1 : 9;                          /* à l'arrêt : dès l'étape 2 */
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
    if (boot_key(key)) return 1;                    /* question de l'allumage */
    if (off_key(key)) return 1;                     /* question d'extinction */
    if (new_key(key)) return 1;                     /* question NEW en lecture */
    if (key >= KEY_PAD1 && key < KEY_PAD1 + 16 && fw_key(KEY_SHIFT)) pad_chosen();   /* SHIFT + pad */
    if (panic_n && key == KEY_PLAY) return 1;       /* arrêt d'urgence en cours */
    if (page_key(key)) return 1;                    /* EXIT d'une de nos pages */
    kb_key(key, 1);
    int r = fw_key_down(obj, key);
    if (r || key != KEY_PLAY || !fw_key(KEY_SHIFT) || !fw_key(KEY_PROJECT)) return r;
    panic_start();
    return 1;
}

/* ---- OFF : proposer d'enregistrer le projet -----------------
 *
 * POWER est un interrupteur à glissière, qui RESTE sur OFF ; GPIO 25 donne sa position : 1 = ON, 0 = OFF. Revenir sur ON annule
 * la question, et la machine n'est jamais coupée après un enregistrement si
 * l'interrupteur est revenu sur ON. OFF de nouveau dans les 3 s : coupe.
 *
 * Extinction de Roland : la tâche 0x6009_1FB4 lit l'interrupteur toutes les 50 ms
 * (GPIO 25, 0x6001_AB34) ; OFF 10 fois de suite, elle appelle 0x6009_73C4(
 * 0x6039_281C, 0) (surveillance pile / extinction automatique) puis
 * « bl 0x6001_9C34(sémaphore, 1) » en 0x6009_2044, qui réveille la tâche
 * d'extinction (0x6009_1F4C : fin des accès à la carte, puis coupure).
 *  - Crochet 1, ce « bl » en 0x6009_2044 (te_power_off) : seul l'interrupteur passe
 *    par là ; pile vide et extinction automatique ont leur propre appel
 *    (0x6009_2098) et restent celles de Roland.
 *  - Crochet 2, « bl 0x6009_7344 » en 0x6009_2012, même tâche, toutes les 50 ms
 *    (te_power_tick) : suit la position ; secours, on éteint si l'écran ne répond plus.
 *  - Crochet 3, « bl 0x6003_7554 » en 0x6001_E070, tâche de l'écran, toutes les
 *    50 ms (te_ui_tick) : affichage et compte à rebours.
 *  - Crochet 4, « bl 0x6003_04EC(obj, 0, crans) » en 0x6001_CF4A, molette ;
 *    non nul = cran absorbé (te_wheel). Touches : te_key_down ci-dessus.
 *  - Crochet 5, « bl 0x6009_6444(LCD, 4) » en 0x6007_FBCC : « Complete » de
 *    l'écran 80 après un enregistrement réussi (te_saved).
 *
 * Enregistrer = ce que fait PROJECT, WRITE, OK (0x6004_7A90) : 0x6003_6F94(ui),
 * carte 0x6001_A4C2() (0 absente, 2 protégée ; messages 25 et 27 par
 * 0x6003_06BC), nom du projet 0x6005_4934() rangé en 0x6073_AB00 par
 * 0x6005_66B4, fichier déjà là ? 0x6005_6684, puis écran 80. Roland demande
 * « Overwrite? » dès que le fichier existe. Ici on ne le demande que si le
 * projet en cours n'est pas le dernier chargé ou enregistré (nom différent de
 * celui rangé en 0x6073_AB00), pour ne jamais écraser un AUTRE projet. */
#define PWR_SEM      (*(void *volatile *)(0x602C9D4C + 24))   /* littéral 0x6009_20A8 */
#define PWR_WATCH    ((void *)0x6039281C)                     /* littéral 0x6009_20A4 */
#define fw_give      ((void (*)(void *, int))0x60019C35)
#define pwr_watch    ((void (*)(void *, int))0x600973C5)
#define pwr_tick     ((int (*)(void *, int))0x60097345)
#define pwr_sw       ((int (*)(void))0x6001AB35)      /* « bl » en 0x6009_2004 ; 1 = ON */
#define fw_ui_tick   ((void (*)(void *, int))0x60037555)
#define fw_wheel     ((int (*)(void *, int, int))0x600304ED)
#define fw_lcd_msg   ((void (*)(void *, int))0x60096445)
#define ui_wait      ((void (*)(void *))0x60036F95)
#define UI_OBJ       ((void *)0x60A94430)                     /* littéral 0x6004_7B30 */
#define card_state   ((int (*)(void))0x6001A4C3)
#define fw_dialog    ((void (*)(void *, int, int, int, int, int, int, int))0x600306BD)
#define DIALOG       ((void *)0x605C4C70)                     /* littéral 0x6004_7B34 */
#define prj_name     ((const char *(*)(void))0x60054935)
#define prj_target   ((int (*)(void *, const char *))0x600566B5)
#define prj_exists   ((int (*)(void *))0x60056685)
#define PRJ_LAST     ((const char *)0x6073AB00)               /* littéral 0x6005_66C0 */
#define LCD_ON       (*(volatile uint8_t *)((uint8_t *)LCD + 4)) /* 0 = messages coupés */
#define SCR_WRITE    80
#define SW_ON        3                              /* 150 ms sur ON : anti-rebond */
#define OFF_FAST     60                             /* 3 s */
#define OFF_TICKS    300                            /* 15 s en pas de 50 ms */
enum { KEY_EXIT = 16, KEY_ENTER = 17 };
enum { OFF_NONE, OFF_REQ, OFF_ASK, OFF_OVER, OFF_SAVE, OFF_DONE };
static volatile uint8_t off_st, off_wd;             /* état ; pas sans l'écran */
static uint8_t off_yes, off_seen, off_redraw;
static int16_t off_left;                            /* compte à rebours, -1 = annulé */
static volatile uint8_t off_on, off_fast;           /* pas passés sur ON ; reste des 3 s */
static volatile int16_t off_age;                    /* pas depuis le début de l'écriture */

enum { BOOT_NONE, BOOT_ASK };
static uint8_t boot_st;                             /* question de l'allumage, plus bas */

static void off_now(void)
{
    off_st = OFF_NONE;
    pwr_watch(PWR_WATCH, 0);
    fw_give(PWR_SEM, 1);
}

/* Crochet 1, tâche de l'interrupteur, une seule fois par passage sur OFF. Pendant l'écriture on n'éteint pas (la carte
 * serait abîmée), sauf si elle dure plus de 30 s ou a échoué. */
void te_power_off(void *sem, int v)
{
    (void)sem; (void)v;
    int st = off_st, scr = fw_cur_scr();
    if (boot_st != BOOT_NONE) { off_now(); return; }  /* rien à enregistrer */
    if (st == OFF_NONE && scr != SCR_WRITE && !off_fast) {
        off_wd = 0;
        off_st = OFF_REQ;
        pwr_watch(PWR_WATCH, 1);                    /* la surveillance continue */
        return;
    }
    if (st == OFF_DONE || (st == OFF_SAVE && scr == SCR_WRITE && off_age < 600)) return;
    off_now();                                      /* 2e OFF : tout de suite */
}

/* Crochet 2 : position de l'interrupteur ; l'écran ne fait plus avancer la question depuis 2 s. */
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
    uint8_t on = LCD_ON;                            /* certains écrans les coupent */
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
    if (c == 0 || c == 2) {                         /* « No SD CARD », « Protected » */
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
    if (key == KEY_EXIT) off_cancel("Set switch to ON", 2000);   /* il est encore sur OFF */
    else if (key == KEY_ENTER) {
        if (off_yes) off_save();
        else if (off_st == OFF_ASK) off_now();
        else { off_st = OFF_ASK; off_yes = 1; off_draw(); }   /* ne pas écraser */
    }
    return 1;
}

/* EXIT d'ARP, CHORD ou SIDECHAIN revient au menu TONE EDIT, comme les
 * pages SETTING, PARTIAL et MULTI FX. L'écran 40 est fait pour NOTE SETTING : son
 * retour (0x6001_D7E0, appelé en 0x6004_E824) va à l'écran principal. */
static int page_key(int key)
{
    if (key != KEY_EXIT || !own_page || own_page == 4 || fw_cur_scr() != SCR_NOTESET) return 0;
    fw_screen(SCR_TEMENU);
    return 1;
}

/* ---- allumage : dernier projet ou projet vide -----------------------
 * Fin du démarrage (0x6004_7F6A..8044, tâche de l'écran) : « bl 0x6003_F688(obj,
 * nom) » en 0x6004_7FFA lit le nom du dernier projet dans PROJECT/startup.txt,
 * -1 s'il n'y en a pas. Avec un nom : projet visé (0x6005_66B4), présent sur la
 * carte (0x6005_6684), nom affiché (0x6003_31B8), écran 79 = chargement. Sinon
 * 0x6004_8028..803E : projet vide, 4 appels. Les deux chemins finissent en
 * 0x6004_8042 (« démarré »). Crochet : ce « bl ». S'il y a un dernier projet, on
 * garde son nom et on saute à cette fin sans rien charger ; la question s'affiche,
 * puis la réponse refait les appels de l'officiel, dans la même tâche. Suivi pas
 * à pas dans l'émulateur. */
#define prj_blank    ((void (*)(int))0x600513A5)    /* bl en 0x6004_802A, 1 */
#define ui_ready     ((void (*)(void *))0x600352B5) /* bl en 0x6004_8030 */
#define ui_mode      ((void (*)(void *, int))0x60035365)   /* bl en 0x6004_803E, 3 */
#define SCR_BLANK    32
#define fw_startup   ((int (*)(void *, char *))0x6003F689)
#define fw_title     ((void (*)(void *, const char *))0x600331B9)
#define SCR_LOAD     79
#define BOOT_TICKS   100                            /* 5 s en pas de 50 ms */
static char boot_name[64];
static uint8_t boot_empty, boot_redraw;
static int8_t boot_left;                            /* compte à rebours, -1 = annulé */

/* Rend 2 si la question est posée, sinon ce que rend l'officiel. */
__attribute__((used)) int boot_read(void *obj, char *name)
{
    int r = fw_startup(obj, name), n = 0;
    if (r == -1) return r;
    while (name[n]) if (++n >= (int)sizeof boot_name) return r;   /* nom inattendu : comme Roland */
    prj_target(0, name);
    if (!prj_exists(0)) return r;                   /* effacé : comme Roland, projet vide */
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
    fw_popup(LCD, "                ", "                ", 50, 0);   /* s'efface */
    if (empty) {
        *(char *)PRJ_LAST = 0;                      /* ce projet n'est pas le dernier chargé */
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

/* ---- PROJECT, NEW pendant la lecture : question --------------------
 * Menu PROJECT, touches : 0x6006_544C(obj, touche). ENTER (17) sur NEW (écran
 * 12) : lecture en cours (0x6001_A24C, en 0x6006_54FC) ? « bl 0x6009_6444(LCD, 0) »
 * en 0x6006_5506 = « Now Playing », et c'est tout. Crochet : ce « bl ».
 * YES : on arrête la lecture, on attend qu'elle le soit, puis on redonne ENTER à
 * ce même menu, qui suit son chemin normal (« Prj is not saved, WRITE / NEW »). */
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
        new_draw(50);                               /* s'efface : le menu revient */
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
        prj_menu_key(0, KEY_ENTER);                 /* obj ne sert qu'à EXIT (0x6006_5474) */
    } else if (++new_n > 40) new_st = NEW_NONE;     /* 2 s : l'arrêt n'a pas pris */
}

static int rot_wheel(int d);                     /* rotation d'un pad, plus bas */
int te_wheel(void *obj, int id, int d)
{
    if (boot_st != BOOT_NONE) {
        if (d) { boot_left = -1; boot_empty = d > 0; boot_draw(2000); }
        return 1;
    }
    if (d) kb_arm = 0;                              /* NOTE + molette = PAD Velo */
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
    /* relit une piste par pas, donc tout le projet en 0,4 s. Sinon, les
     * réglages d'un projet chargé (à l'allumage surtout) ne s'appliqueraient
     * qu'au 32e rafraîchissement des pads ou à l'ouverture d'une page. */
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
    case OFF_SAVE:                                  /* sorti de l'écran 80 sans « Complete » */
        if (fw_cur_scr() == SCR_WRITE) off_seen = 1;
        else if (off_seen || off_age > 40) off_st = OFF_NONE;
        break;
    case OFF_DONE:
        if (off_on >= SW_ON) { off_fast = OFF_FAST; off_st = OFF_NONE; }   /* revenu sur ON : reste allumée */
        else if (--off_left <= 0) off_now();             /* 1 s pour lire « Complete » */
        break;
    }
}

void te_saved(void *lcd, int n)
{
    fw_lcd_msg(lcd, n);
    if (off_st == OFF_SAVE) { off_left = 20; off_st = OFF_DONE; }
}

/* Crochet : « bl 0x6009_CB2C » (param 3/0 = piste sélectionnée) en
 * 0x6009_7A9A, au début de la mise à jour des couleurs des pads 0x6009_7A88,
 * dans la tâche de l'interface (changement de piste, chargement, lecture...).
 * Pose la vtable, suit la piste sélectionnée, relit les réglages de temps en
 * temps (projet chargé), garde l'ARP natif éteint. */
int te_poll(int g, int id, int a, int b)
{
    int cur = fw_get_param(g, id, a, b);
    install();
    /* écriture asynchrone : on laisse passer quelques rafraîchissements après
     * une modification avant de relire (sinon le miroir reprendrait un
     * instant l'ancienne valeur) */
    if (quiet) quiet--;
    else if (te_shared.magic != TE_MAGIC || (++poll_n & 31) == 0) reload_all();
    if (cur >= 0 && cur < TE_NTRK && cur != items_trk && sp_of(cur) < 0) {
        /* écrit les défauts seulement si une page est ouverte :
         * dès l'allumage, le projet (et le type des pistes) n'est pas encore lu. */
        if (fw_cur_scr() == SCR_NOTESET) init_track(cur);
        items_fill(cur);
    }
    if (fw_get_param(3, 0xCA, -1, 0)) {             /* ARP natif (param « Arp ») */
        fw_set_param(3, 0xCA, 0, -1, 0);
        fw_arp_sw(PADS, 0);
    }
    return cur;
}

/* Crochets : « bl 0x6003_5364 » en 0x6003_8F22 et 0x6006_95D4 (mode des pads
 * repris d'un état sauvé) : le mode CHORD (4) devient NOTE (3). */
void te_padmode(void *obj, int m)
{
    fw_padmode(obj, m == 4 ? 3 : m);
}

/* ---- STEP EDIT : LEN appliqué à toutes les notes du pas ----------
 * Roland règle la longueur note par note (manuel, STEP EDIT : la molette
 * VALUE choisit la note, LEN change la sienne). Ici, LEN donne
 * la même longueur à toutes les notes du pas (ARP : toutes les notes du pas
 * tiennent ensemble).
 * Crochet : « bl 0x6003_1244 » en 0x6009_BADE, dans le réglage de LEN de
 * STEP EDIT (0x6009_BA9A..BAE2 : longueur actuelle 0x6003_10E8 + pas de
 * molette, bornée à 1, puis 0x6003_1244(obj, a1, a2, a3, [sp] note,
 * [sp+4] longueur)). 0x6003_1244 cherche la case de la note parmi les 16 du
 * pas (paramètre groupe 0xA1 + a1, id 0x65A + case, (a3, a2) ; vu en
 * 0x6003_1270..1286 et 0x6003_1106..1118), puis pose sa longueur (id 0x67A
 * + case) et prolonge la note sur les pas suivants. On l'appelle pour
 * chaque note présente dans le pas, avec la même longueur.
 * sur la MC-101, LEN se règle au bouton FX, qui passe par un autre
 * appel, « bl 0x6003_1244 » en 0x6006_BE50 (valeur 0..255 du bouton × 498,
 * mise à l'échelle en 0x6006_BE26..BE44, mêmes arguments). Vérifié dans
 * l'émulateur (emu/test_mods.py, len_du_pas) : c'est ce chemin qui est pris,
 * jamais 0x6009_BADE. */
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
    /* Roland efface la note puis la réécrit : sa hauteur est gardée */
    hp_force = (int8_t)hp_cell_code(a1, a2, a3, note);
    fw_setlen(obj, a1, a2, a3, note, len);          /* la note choisie d'abord */
    for (int k = 0; k < n; k++) {
        if ((notes[k] & 0xFF) == (note & 0xFF)) continue;
        hp_force = (int8_t)hp_cell_code(a1, a2, a3, notes[k]);
        fw_setlen(obj, a1, a2, a3, notes[k], len);
    }
    hp_force = -1;
}

/* LEN au bouton FX, de 0.25 à 64 pas par pas de 0.25.
 * Roland traduit la position v (0..255) en v × 498 / 255 + 1 centièmes de pas
 * (0x6006_BE26..BE44), d'où le maximum de 4.99 ; ni 0x6003_1244 ni la lecture
 * n'ont cette limite (vérifié dans l'émulateur jusqu'à 78 pas). On retrouve v
 * (la formule de Roland est croissante, sans doublon) : 256 positions × 25
 * centièmes = 64 pas. Crochet : « bl 0x6003_1244 » en 0x6006_BE50. */
void te_len_knob(void *obj, int a1, int a2, int a3, int note, int len)
{
    int v = ((len - 1) * 255 + 497) / 498;
    te_len(obj, a1, a2, a3, note, (v + 1) * 25);
}

/* ---- chaîne des notes : entrée du moteur de son -------------------
 * Crochet : « b.w 0x0100_FFE6 » (dest 2 -> file du son, file = littéral
 * 0x0101_2F40) en 0x0101_2E5C, dans l'aiguillage du bus 0x0101_2E18 (via le
 * veneer ITCM v_dest2). Toute note jouée (pads, clavier : câble 1) ou lue
 * par le séquenceur (câble 8) passe ici avant le son ; l'enregistreur (dest
 * 4) ne la voit pas ici : on n'enregistre que les notes jouées.
 * Ordre : CHORD (dépliage, si CHORD.PAT) puis ARP (si ARP.PAT), sinon son.
 * Fonctions du bus (vérifiées pour ARP.PAT, voir mods/arp/arp.c) :
 * construire 0x0101_26BC(msg, paquet), libérer 0x0101_297A, extraire le
 * paquet 0x0101_26D4 ; message USB-MIDI si (msg[7] >> 1) == 3. */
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
 * Une note d'un pad source baisse le volume des pistes tone réglées sur ON,
 * puis le laisse remonter. Pas de détection du son : le DSP n'est pas touché.
 *
 * Volume : CC 11 (Expression), que Roland met à 127 sur les 16 canaux au
 * démarrage et ne touche plus ensuite (relevé dans l'émulateur, 1Bh Bch 0Bh
 * 7Fh). Level et Mix Level ne sont donc jamais modifiés. Le message part sur
 * le canal de la piste par la file du son, comme les notes d'ARP.PAT ; le
 * consommateur de la file le double pour la 2e voix (canal + 8).
 * File : 0x2001_5930, littéral 0x0101_2F40.
 * Horloge : « bl 0x0103_00C0(obj, 10) » en 0x0102_6FF0, tâche du séquenceur,
 * toutes les 10 ms même à l'arrêt (mesuré : 9,9994 à 10,0006 ms), par le
 * veneer ITCM v_tick10.
 * Prudence (gel décrit à l'arrêt d'urgence) : rien n'est envoyé si la valeur ne change pas, et
 * au plus SC_MAX pistes par pas de 10 ms.
 * Sources : pads choisis dans PAD EDIT (pad_src), sur toutes les pistes drum. */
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

/* Note de chaque pad d'une piste drum : table 0x6022_77C0, lue par
 * 0x6003_744C(obj, pad) (littéral 0x6003_7454) ; les 16 notes relevées aussi
 * dans l'émulateur en frappant les pads. */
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
        sc_st[t] = SC_IDLE;                         /* le pas de 10 ms n'y touche pas */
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
        if (!sc_on(t)) { st = SC_IDLE; l = SC_FULL; }   /* coupé : plein volume */
        else if (st == SC_ATT) {
            l -= d / (val[t][K_SCATT] ? val[t][K_SCATT] : 1) + 1;
            if (l <= fl) { l = fl; st = SC_REL; }
        } else if (st == SC_REL) {
            l += d / val[t][K_SCREL] + 1;
            if (l >= SC_FULL) { l = SC_FULL; st = SC_IDLE; }
        }
        /* un pad frappé entre-temps (autre tâche) garde la priorité */
        if (sc_st[t] == st0 && sc_lvl[t] == l0) { sc_lvl[t] = l; sc_st[t] = st; }
    }
    if (panic_n) return;                            /* arrêt d'urgence : pas de mélange de CC */
    ms_follow();
    for (int i = 0, n = 0; i < TE_NTRK && n < SC_MAX; i++) {
        int t = sc_next = (uint8_t)((sc_next + 1) % TE_NTRK);
        if ((uint8_t)((sc_lvl[t] + 128) >> 8) != sc_sent[t]) { sc_send(SND_Q, t); n++; }
    }
}

/* ---- Clavier chromatique d'un pad de kit ------------
 * Piste drum, pads affichés (état écran 55 = 3), appui
 * sur NOTE = clavier jaune qui joue le dernier pad frappé (état 99, écrit par
 * 0x6003_7D3E ; PAD 1 si aucun pad n'a été frappé) ; NOTE de nouveau = retour aux 16 pads.
 * Touches comme le clavier d'une piste tone (table 0x6022_7570, relevée aussi à
 * l'écoute des notes) : pads 9 à 16 = touches blanches, 2 3 5 6 7 = noires,
 * pads 1 et 8 = octave, pad 4 sans rôle.
 *
 * Hauteur : le pad joue toujours SA note ; juste avant, on envoie au moteur de
 * son le Key Offset (-24..24) voulu. Trame relevée dans l'émulateur en tournant
 * Key Offset dans PAD EDIT (pads 1, 2, 9, 16, pistes 1 et 3), 4 mots :
 *   91 9F D3 03 | A4 AB piste i | A7 09 00 valeur | 91 AB (i << 6 | piste)
 * piste = voix du moteur de son : + 8 si 0x6073_AAE0[piste] n'est pas nul (test de
 * Roland en 0x0101_8824 ; c'est le cas après un passage à Sound Src = CLIP).
 * i = note du pad - 0x15 ; 9 = place de Key Offset. Envoi comme Roland :
 * verrou 0x0101_6334 / 0x0101_634A (pris par 0x0101_8A28 autour de sa trame),
 * construire 0x0101_270C, envoyer 0x0101_100A(0x2000_0450, msg) (littéral
 * 0x0102_1858), libérer 0x0101_297A. Le réglage du kit n'est jamais modifié : la
 * valeur d'origine est lue dans la base et renvoyée à la fermeture. Lecture
 * comme 0x6007_864E : bloc 0xA9 + 5 x piste, banque (16, ou le clip), i, n° 0x8C0. */
#define KB_PADSTATE  55
#define KB_LASTPAD   99
#define KB_BOOTPAD   8                          /* PAD 9, choisi par Roland à l'allumage */
#define KB_IDX(note) ((note) - 0x15)
#define kb_lock      ((void (*)(void))0x01016335)
#define kb_unlock    ((void (*)(void))0x0101634B)
#define kb_mbuild    ((void (*)(void *, const uint8_t *))0x0101270D)
#define kb_mfree     ((void (*)(void *))0x0101297B)
#define kb_ring      ((void (*)(void *, void *))0x0101100B)
#define KB_RINGOBJ   ((void *)0x20000450)
#define fw_led       ((void (*)(int, int, uint32_t))0x6001E6B9)     /* (32 + pad, allumé, 0xRRGGBB) */
#define fw_bright    ((uint32_t (*)(uint32_t))0x60027351)           /* luminosité des pads réglée */
#define fw_leds      ((void (*)(void *))0x60097A89)
#define LED_REDRAW   (*(volatile uint16_t *)0x605C4E10)             /* bit 0x40 : couleurs des pads */
#define KB_VOICE     ((const volatile uint32_t *)0x6073AAE0)        /* littéral 0x0101_8994 */
#define KEY_NOTE     20
enum { KB_NONE = -1, KB_DOWN = -2, KB_UP = -3 };
static const int8_t kb_keys[16] = { KB_DOWN, 1, 3, KB_NONE, 6, 8, 10, KB_UP, 0, 2, 4, 5, 7, 9, 11, 12 };
static volatile int8_t kb_on, kb_trk, kb_pad, kb_oct, kb_base, kb_want, kb_held, kb_played;

static int kb_live(void) { return kb_on && cur_track() == kb_trk && fw_state(KB_PADSTATE) == 3; }

/* Key Offset du kit, piste t, pad p. Le verrou pris par knb_open est celui de
 * kb_send (0x0101_6334, lu en KNB_DB + 20) : lisible aussi par le séquenceur. */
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

/* pad laissé hors de la hauteur du kit, pour chacune des 2 voix d'une piste */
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

/* Hauteur du pad p sur le clavier, hors de -24..24 si la touche ne joue rien. */
static int kb_offset(int p)
{
    int k = kb_keys[p & 15];
    return k < 0 ? 127 : kb_base + 12 * kb_oct + k;
}
static int kb_ok(int off) { return off >= -24 && off <= 24; }

/* Dernière touche jaune jouée, pour les pas posés ensuite en SEQ : code
 * de hauteur (0 = celle du kit). Oubliée dès qu'un pad est choisi parmi les 16,
 * ou que NOTE referme le clavier. */
static volatile int8_t sq_trk, sq_pad, sq_code;
#define HP_CODE(rel) ((rel) ? (rel) + 25 : 0)

static void kb_close(void)
{
    kb_on = 0;
    kb_send(kb_trk, kb_pad, kb_base, 0);
    LED_REDRAW |= 0x40;
}

/* Dernier pad joué ou choisi ; aucun depuis l'allumage : PAD 1. */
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

static void kb_key(int key, int down)           /* touches, tâche de l'écran */
{
    if (down) kb_arm = key == KEY_NOTE && fw_state(KB_PADSTATE) == 3 && is_drum(cur_track()) && !fw_key(0);
    else if (key == KEY_NOTE && kb_arm) { kb_arm = 0; kb_toggle(); }
}

static void kb_tick(void)                       /* 50 ms, tâche de l'écran */
{
    if (!kb_on) return;
    if (!kb_live() || !is_drum(kb_trk)) { kb_close(); return; }
    kb_base = (int8_t)kb_read_base(kb_trk, kb_pad);           /* Key Offset changé dans PAD EDIT */
}

/* Crochet : « bl 0x6003_744C(obj, pad) » en 0x6009_9B88, note d'un pad frappé
 * (piste drum) ; < 0 = rien n'est joué (0x6009_9B3A). */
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

/* Crochet : « bl 0x6009_BFDC(état, valeur) » en 0x6003_7D3E, pad frappé sur une
 * piste drum : retient le dernier pad (état 99). Clavier ouvert : le pad joué
 * reste le même, et les pads 1 et 8 changent l'octave. */
#define fw_set_state ((void (*)(int, int))0x6009BFDD)
void te_pad_sel(int id, int v)
{
    if (id == KB_LASTPAD) kb_played = 1;
    if (id != KB_LASTPAD || !kb_live()) {
        if (id == KB_LASTPAD) sq_code = 0;      /* pad choisi parmi les 16 */
        fw_set_state(id, v);
        return;
    }
    int k = kb_keys[v & 15], o = kb_oct + (k == KB_UP) - (k == KB_DOWN);
    if (k >= KB_NONE) return;
    if (o < -2) o = -2;
    if (o > 1) o = 1;                           /* +1 : jusqu'à +24 demi-tons */
    kb_oct = (int8_t)o;
    char l[24];
    scpy(l, "OCT SHIFT: "); sint(l + 11, o, 1);
    fw_popup(LCD, l, "", 700, 0);
}

/* Crochet : « bl 0x6009_7A88(obj) » en 0x6009_79B2, seul appel du dessin des
 * pads. Piste ou NOTE tenue : l'affichage de Roland (mutes) reste. Clavier ouvert,
 * on n'appelle PAS le dessin de Roland : redessiner ses couleurs avant le
 * jaune, à chaque frappe, faisait clignoter tout le clavier. */
void te_leds(void *obj)
{
    int kb = kb_live() && !fw_key(KEY_NOTE);
    for (int i = 6; i < 10; i++) if (fw_key(i)) kb = 0;
    if (!kb) { fw_leds(obj); return; }
    for (int i = 0; i < 16; i++) {
        int k = kb_keys[i];
        uint32_t c = k < KB_NONE ? 0x40FFFF : 0xFFFF00;             /* octave cyan, touches jaunes */
        if (fw_state(68 + i) == 1) c = 0xFFFFFF;                    /* pad enfoncé (état 68 + pad) */
        /* octave : allumée seulement si on est descendu (pad 1) ou monté (pad 8) */
        int lit = k == KB_DOWN ? kb_oct < 0 : k == KB_UP ? kb_oct > 0 : kb_ok(kb_offset(i));
        fw_led(32 + i, lit, fw_bright(c));
    }
}

/* Suite de la chaîne pour une note p[4] : CHORD (dépliage) puis ARP, puis le son. */
static int note_out(void *q, void *msg, const uint8_t *p)
{
    const te_chd_hdr_t *c = (const te_chd_hdr_t *)TE_CHD_HDR;
    uint8_t out[TE_NCH];
    int t = p[1] & 0x0F, on = (p[0] & 0x0F) == 9 && (p[1] & 0xF0) == 0x90 && p[3] != 0;
    /* Piste drum : CHORD n'y fait rien, mais sa table des notes tenues avalait un pad
     * frappé pendant que le séquenceur joue ce même pad. */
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

/* ---- Hauteur dans les pas ----------------------------------------------
 * REC et SEQ gardent la hauteur
 * jouée au clavier jaune, une par pad et par pas, relative au Key Offset du kit
 * (changer ce réglage déplace toute la mélodie).
 *
 * Rangement : dans l'octet SUB de la case (clip = [0x2000_0318 + 4 x piste] +
 * clip x 0x5C40 + 0x3C0 + pas x 0x60, SUB en +0x50 + case ; formule de
 * 0x0102_D188). SUB va de 0 à 4 ; octet = SUB + 5 x code, code 0 = hauteur du kit,
 * 1..49 = -24..+24 demi-tons. Un projet d'avant a donc le code 0 partout, et les
 * copies de pas, de clip et la sauvegarde, qui recopient l'octet, gardent la
 * hauteur (vérifié dans l'émulateur). Pistes drum seulement.
 *
 * Écriture : tout passe par 0x0102_C4FC(piste, clip, pas, note, [sp] vélocité,
 * START, LEN, SUB, MUTE), appelé par REC (0x0102_EF58) et par l'écran (veneer
 * 0x6001_A31E, 3 appels de 0x6003_1EF4). */
#define HP_CLIPS     ((uint8_t *const volatile *)0x20000318)         /* littéral 0x0102_C6B0 */
#define HP_CURCLIP   ((const volatile int8_t *)0x6180020C)           /* littéral 0x0102_C6AC, + 12 */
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

/* Case 0 du pas : notes en +0x10, SUB en +0x50. */
static uint8_t *hp_step(int t, int clip, int step)
{
    if (t < 0 || t >= TE_NTRK || step < 0 || step > 127) return 0;
    if (clip < 0) clip = HP_CURCLIP[t];
    if (clip < 0 || clip > 15 || !HP_CLIPS[t]) return 0;
    return HP_CLIPS[t] + clip * 0x5C40 + 0x3C0 + step * 0x60;
}

/* Code de hauteur de la note dans ce pas ; -1 si elle n'y est pas. */
static int hp_cell_code(int t, int clip, int step, int note)
{
    const uint8_t *c = hp_step(t, (int16_t)clip, (uint16_t)step);
    if (!c || !is_drum(t)) return -1;
    for (int i = 0; i < NSLOT; i++) if (c[0x10 + i] == (uint8_t)note) return c[0x50 + i] / 5;
    return -1;
}

static int hp_sub(int t, int sub, int code) { return code > 0 && is_drum(t) ? (sub & 0xFF) % 5 + 5 * code : sub; }

/* Pas écrit par l'écran. Dans l'ordre : hauteur imposée (LEN), celle
 * que la note avait déjà dans ce pas, la dernière touche jaune. */
void te_ins_ui(int t, int clip, int step, int note, int vel, int start, int len, int sub, int mute)
{
    int c = hp_force;
    if (c < 0) c = hp_cell_code(t, clip, step, note);
    if (c < 0) c = t == sq_trk && sq_code && PAD_NOTE[sq_pad] == (int8_t)note ? sq_code : 0;
    fw_ins(t, clip, step, note, vel, start, len, hp_sub(t, sub, c), mute);
}

/* REC. Roland note une frappe dans la liste du pas en cours (obj + 156 x piste :
 * 16 x {note, vélocité, START, fin} en +0x1C, drapeaux en +0x0C) ou, après la
 * moitié du pas, du pas suivant (+0x5C), et ignore une 2e frappe du même pad dans
 * le même pas. Les pas sont écrits au passage au pas suivant. On suit donc ses
 * listes : la hauteur n'est retenue que si la frappe l'a été. */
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

/* STEP EDIT et couleurs des pas : SUB sans la hauteur. Crochets dans les 2 fonctions
 * propres à SUB (0x6003_14EE, 0x6003_1552) et dans celle des 4 boutons
 * (0x6005_1580 : lit, met à l'échelle, écrit n'importe quel paramètre), où STEP EDIT
 * passe quand on tourne SUB (relevé dans l'émulateur). -4 y veut dire « le pas choisi » :
 * traduit par 0x6009_C7FC, comme dans 0x6009_CB2C. */
#define fw_set_param5 ((void (*)(int, int, int, int, int))0x6009CB9D)
#define fw_where      ((int (*)(int))0x6009C7FD)
static int is_sub(int grp, int id) { return grp >= 0xA1 && grp < 0xA1 + TE_NTRK && id >= 0x69A && id < 0x69A + NSLOT; }

static uint8_t *sub_at(int grp, int id, int step, int clip)
{
    uint8_t *c = is_sub(grp, id) ? hp_step(grp - 0xA1, (int16_t)fw_where(clip), (int16_t)fw_where(step)) : 0;
    return c ? c + 0x50 + (id - 0x69A) : 0;
}

/* Lu dans le clip même : 0x6009_CB2C rend 0 pour une valeur hors de 0..4. */
int te_get_sub(int grp, int id, int step, int clip)
{
    const uint8_t *c = sub_at(grp, id, step, clip);
    return c ? *c % 5 : fw_get_param(grp, id, step, clip);
}

/* Texte d'un réglage à l'écran (0x6009_BD90) : Roland lit la valeur une 1re fois
 * (0x6009_BDEE), puis la relit par 0x6003_839C (0x6009_BE78) pour en faire le texte.
 * La 1re lecture dit si c'est un SUB, la 2e rend alors la valeur sans hauteur. */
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

/* ---- Rotation des pas d'un seul pad ------------------------------------
 * NOTE UTILITY, piste drum, ligne ShiftNote
 * Left ou Right : SHIFT + molette tourne les pas du seul pad choisi, un cran par
 * pas, dans le sens de la molette. Le clic garde la rotation de tout le clip.
 * Écran 96 (relevé dans l'émulateur) ; ses touches sont en 0x6009_0FE0, la ligne
 * choisie en 0x602D_7CEC (littéral 0x6009_10E4 : 0 Left, 1 Right, 2 Quantize). Une
 * piste tone a un autre écran (0x6007_DE90). SHIFT + molette y sautait de 10 lignes.
 * Clip choisi = état 29 (0x6005_51B4) ; longueur = param 0xC5 + piste, n° 0x59D,
 * comme la rotation de Roland (0x6005_5168 -> 0x6003_1558). Pad = état 99, celui des
 * pas posés en SEQ. Écriture par les fonctions de Roland : 0x0102_C4FC (remplace la
 * note du pas) et 0x0102_C7D4(piste, clip, pas, note) (efface) ; la case entière suit
 * (probabilité, vélocité, START, LEN, SUB et hauteur). */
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
        const uint8_t *c = old[from].c;             /* MUTE, note, vélocité, START, LEN, SUB */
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

/* COPY NOTE / PASTE NOTE de Roland (0x6005_4CA8) recréent la note sans SUB, mais
 * sont appelés par une touche de la MC-707 (n° 54) que la MC-101 n'a pas. */

/* ---- Moteur euclidien par pad de kit -----------------------------------
 * Comme le mode EUCLIDEAN
 * du Digitone II (manuel, p. 46) : deux générateurs, une rotation chacun, une
 * rotation commune, un opérateur ; en plus la longueur du cycle et la vélocité.
 *
 * Rangement : dans le clip (0x5C40 octets, sauvé et copié en entier par Roland),
 * les 112 derniers octets, 7 par pad, à +0x5BD0. Ce bloc de 128 octets (+0x5BC0)
 * est le groupe 0x14 + 7 x piste : seuls ses 9 premiers octets ont un paramètre
 * (n° 0x720..0x728). Relevé pour les 279 groupes : fonction d'adresse de chaque
 * groupe (table 0x0103_0894, 16 octets par groupe) exécutée dans l'émulateur ;
 * aucun autre groupe ne finit dans ce bloc.
 *   +0 Pulse 1 ^ 4, bit 7 = ON   +1 Pulse 2         +2 Rotate 1, bit 7 = opérateur bit 0
 *   +3 Rotate 2, bit 7 = opérateur bit 1   +4 Rotate All   +5 Length (0 = CLIP)
 *   +6 Velocity ^ 100
 * Un clip neuf (que des 0) a donc : OFF, 4 coups, OR, CLIP, vélocité 100.
 *
 * Lecture : Roland lit les 16 cases de chaque pas (probabilité puis contenu). Pour
 * un pad en EUCL, ses cases sont rendues vides, et ses coups calculés prennent les
 * cases libres : tout le reste (mute, sidechain, gate, swing) suit le chemin normal
 * d'un pas. Rien n'est écrit dans les pas. */
#define EC_OFF       0x5BD0
#define EC_SIZE      7
#define EC_LENB      0x301                      /* longueur du clip : n° 0x59D, groupe 0x10 = clip + 0x300 */
#define EC_NMUTE     0x310                      /* note muette dans le clip, lue par 0x0102_D1DE..D1F0 */
#define EC_TRK(t)    ((const volatile uint8_t *)0x61991810 + 256 * (t))         /* littéral 0x0102_D328 */
#define EC_TRK_ON    0x218                      /* 0 : la piste ne joue rien (0x0102_D72E) */
#define EC_TRK_MUTE  0x22C                      /* + pad : pad muté (0x0102_D21A..D31A ; pad 9 = +0x234) */
#define EC_GATE      80                         /* longueur d'un pas posé en SEQ */
#define fw_clip_mark ((void (*)(int, int))0x01016303)                   /* (piste, clip) : clip modifié, comme 0x0102_C22A */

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

/* k coups répartis sur n pas, le premier sur le pas 0, décalés de r pas. */
static int ec_gen(int i, int n, int k, int r)
{
    i = (i - r) % n;
    if (i < 0) i += n;
    return i * k % n < k;                       /* k >= n : tous les pas */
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

/* Ce que Roland doit lire dans chacune des 16 cases du pas : -1 = sa vraie case,
 * -2 = vide, 0..15 = coup calculé de ce pad. Refait à la case 0 de chaque pas (le
 * pas en cours, puis le suivant), donc un réglage tourné s'entend au pas d'après. */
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

/* Probabilité (0x0102_D728) : 0 = joue toujours, 100 = ne joue pas. */
static int ec_prob(int t, int step, int slot)
{
    if (t < 0 || t >= TE_NTRK || slot < 0 || slot >= NSLOT) return fw_step_prob(t, step, slot);
    if (!slot) ec_plan(t, step);
    if (ec_map[slot] == -1) return fw_step_prob(t, step, slot);
    return ec_map[slot] >= 0 && EC_TRK(t)[EC_TRK_ON] ? 0 : 100;
}

/* Crochet de la 2e lecture de probabilité (pas suivant, 0x0102_BAC8). */
int te_read_prob2(int t, int step, int slot) { return ec_prob(t, step, slot); }

/* Contenu d'une case (0x0102_D188) : note, vélocité, START, longueur, SUB. */
static void ec_step_read(int t, int step, int slot, int8_t *out)
{
    int g = t >= 0 && t < TE_NTRK && slot >= 0 && slot < NSLOT ? ec_map[slot] : -1;
    if (g == -1) { fw_step_read(t, step, slot, out); return; }
    out[0] = g < 0 ? -1 : (int8_t)PAD_NOTE[g];
    out[1] = g < 0 ? 0 : (int8_t)ec_vel[g];
    out[2] = 0; out[3] = EC_GATE; out[4] = 0;
}

/* Clip créé, effacé, ou projet neuf : l'officiel remet ses propres octets aux valeurs
 * de départ, pas les nôtres. Ses 4 chemins (0x0101_9A90, 0x0101_A4EE, 0x0101_A55A
 * = 0x0101_A53C « clip créé ou effacé », 0x0101_A99A) finissent par 0x0101_98E2(obj,
 * piste, clip), qui commence par « bl 0x0101_6302(piste, clip) » en 0x0101_98EC. */
void te_clip_init(int t, int clip)
{
    fw_clip_mark(t, clip);
    uint8_t *c = clip < 0 ? 0 : ec_clip(t, clip);
    for (int i = 0; c && i < EC_SIZE * NSLOT; i++) c[EC_OFF + i] = 0;
}

/* Page EUCL EDIT : clip choisi (état 29) de la piste choisie, pad choisi (état 99). */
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

/* Couleurs des 16 pas en SEQ : « bl 0x6001_E6B8(32 + i, mode, couleur) » en
 * 0x6009_8996 (mode 1) et 0x6009_89B2 (mode 3 : pas en train d'être joué). Premier pas
 * affiché = 0x6003_7038(0x60A9_4430), comme l'officiel en 0x6009_88FA. Pad en EUCL :
 * coups calculés en bleu, ses pas masqués (rouges) éteints, le reste inchangé. */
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

/* Lecture. Au début de chaque pas, Roland lit ses 16 cases (0x0102_B932) puis
 * celles du pas suivant (0x0102_BAFE) pour les notes en avance (START négatif, SUB
 * à 0), jouées pendant le pas en cours. On lui rend SUB seul, et on garde pour
 * chaque pad la hauteur du pas en cours, le nombre de notes qu'il doit encore
 * jouer (SUB le répète), et la hauteur de la note en avance. Le tirage de
 * probabilité, appelé avant chaque case du pas en cours (0x0102_B8FC), sert de
 * début de pas : tout ce que le pas d'avant n'a pas joué (pad muté, note jouée à la
 * main par-dessus en REC) est oublié. */
static struct { uint8_t cur, left, next, wait, early, was; } hp[TE_NTRK][NSLOT];

static void ms_step(int step);
static void ms_step_note(int n);
static void hz_step_note(int n);
static uint8_t hz_first;                            /* 1re note du pas de HARMONIZER */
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
    /* en avance et déjà jouée pendant le pas d'avant : plus rien à jouer */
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

/* Hauteur de la note que le séquenceur joue maintenant, en demi-tons. */
static int hp_play(int t, int p)
{
    int c = hp[t][p].cur;
    if (hp[t][p].left) hp[t][p].left--;
    else if (hp[t][p].wait) { c = hp[t][p].next; hp[t][p].wait = 0; hp[t][p].early = 1; }
    return c ? c - 25 : 0;
}

/* ---- Piste MASTER ---------------------------------------------------------
 * Une piste comme MASTER de l'OP-Z,
 * sans son, dont la note transpose les pistes choisies. C4 (60) = rien.
 *
 * C'est une piste tone dont la case 0 vaut M_MAGIC ; ses notes s'arrêtent dans
 * te_dest2. Les autres pistes sont transposées APRÈS CHORD et ARP (te_out, appelé
 * aussi par ARP.PAT) : un arpège tenu suit. L'enregistreur est en amont : il garde
 * la note jouée. Une note déjà en cours suit aussi, sans nouvelle attaque (ms_sync). Piste drum : la
 * note choisit le pad, on déplace donc son Key Offset (kb_send).
 *
 * Ordre : à chaque tick 0x0102_F374 avance les pistes de 0 à 7 (« bl 0x0102_AE78 » en
 * 0x0102_F3DA, objets de 0x730 octets, n° de piste en +0x20). On avance la piste
 * MASTER la première, pour qu'un pas agisse sur les notes du même pas.
 *
 * Vitesse : durée d'un pas en ticks (u16, +6), calculée par 0x0102_D988(piste, obj),
 * « bl » en 0x0102_B62C ; on la multiplie par 2, 4, 8 ou 16. L'officiel sait déjà
 * changer cette durée en lecture (Scale du clip), en gardant le pas en cours. */
#define MS_CENTER    60
#define TRK_OBJ      0x730
#define fw_seq_trk   ((void (*)(uint8_t *))0x0102AE79)
#define fw_step_prm  ((void (*)(int, uint16_t *))0x0102D989)
static volatile int8_t ms_seq = -1, ms_live = -1;   /* note de la séquence, du clavier */
static volatile uint32_t ms_down[2][4];             /* touches tenues : séquence, clavier */
static uint8_t ms_first;                            /* 1re note du pas */
static uint8_t ms_cur[TE_NTRK][128] __attribute__((aligned(4))), ms_cnt[TE_NTRK][128];     /* hauteur jouée + 1 ; notes par hauteur */
static volatile int8_t ms_bend[TE_NTRK];            /* Pitch Bend envoyé, en demi-tons */
static uint8_t ms_wide[TE_NTRK];                    /* Bend Range mis à 24 par nous */
static uint8_t ms_voice[TE_NTRK];                   /* voix de la piste (KB_VOICE) qui a reçu ce Pitch Bend */
static uint16_t ms_idle[TE_NTRK];                   /* passages de 10 ms sans note tenue */

static int ms_lowest(int w)
{
    for (int n = 0; n < 128; n++) if (ms_down[w][n >> 5] >> (n & 31) & 1) return n;
    return -1;
}

/* Note de MASTER, clavier (live) ou séquence. Relâchée ou finie : la transposition
 * s'annule, ou revient à la plus grave des touches encore tenues.
 * LATCH ne vaut que pour la séquence, lue au début du pas (ms_step_note). */
static void ms_note(int n, int on, int live)
{
    volatile uint32_t *d = &ms_down[live][n >> 5];
    volatile int8_t *cur = live ? &ms_live : &ms_seq;
    if (!live && !mval[M_STYLE]) return;
    if (on) { *d |= 1u << (n & 31); *cur = (int8_t)n; return; }
    *d &= ~(1u << (n & 31));
    if (*cur == n) *cur = (int8_t)ms_lowest(live);
}

/* LATCH : note calée sur le début du pas (la plus grave s'il y en a plusieurs),
 * tenue jusqu'à la suivante ou à la fin de la mesure, 16 pas de cette piste. */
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

/* ---- Piste HARMONIZER -----------------------------------------------------
 * D'après l'Harmonizer de l'OXI One : une
 * piste sans son où l'on écrit ou joue des accords ; les pistes tone choisies gardent
 * leur rythme et prennent leurs notes dans l'accord. Appliqué dans ms_map, avant MASTER.
 *
 * Clavier (prioritaire) : l'accord est l'ensemble des touches tenues. Il ne rétrécit pas
 * quand on lâche les doigts un par un ; tout relâché, il s'annule. Séquence : accord lu au début du pas, avant les autres pistes ; un pas
 * vide garde le dernier accord, l'arrêt l'oublie. */
static volatile uint32_t hz_down[4], hz_key[4], hz_seq[4];     /* touches tenues, accord du clavier, de la séquence */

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

/* Note de l'accord pour une note de la piste t.
 * NEAR : la note de l'accord la plus proche, toutes octaves confondues (écart <= 6).
 * DEGREE : do = 1re note de l'accord en partant du bas, ré = 2e, mi = 3e... (une touche
 * noire compte comme la blanche du dessous), puis l'accord recommence à l'octave ; C4
 * donne la 1re note telle qu'elle est jouée. Écart limité à Max Octave (0 : la plus proche). */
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

/* 50 ms : lecture arrêtée = retour à 0 ; piste MASTER effacée = tout oublier. */
static void ms_tick(void)
{
    static uint8_t was;
    uint8_t run = fw_playing() != 0;
    if (was && !run) { ms_seq_off(); hz_zero(hz_seq); }
    was = run;
    if (harm < 0) { hz_zero(hz_down); hz_zero(hz_key); hz_zero(hz_seq); }
    if (fw_cur_scr() == SCR_TEMENU && sp_of(cur_track()) >= 0) ms_open();     /* sa page, sans menu */
    if (master < 0 && (ms_seq >= 0 || ms_live >= 0)) { ms_seq_off(); ms_live = -1; ms_down[1][0] = ms_down[1][1] = ms_down[1][2] = ms_down[1][3] = 0; }
}

/* Écart en demi-tons de la note en cours ; piste MASTER mutée : 0. */
static int ms_semi(int t)
{
    int m = master, n = ms_live >= 0 ? ms_live : ms_seq;
    if (m < 0 || t == m || !mval[M_T1 + t] || n < 0 || !EC_TRK(m)[EC_TRK_ON]) return 0;
    return n - MS_CENTER;
}
static int ms_drum(int t) { return ms_semi(t); }

/* Degré n° i de la gamme (0 = tonique) <-> demi-tons depuis la tonique. */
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

/* Gamme Chromatic : + écart. Sinon la note de MASTER compte des degrés (en Major, D4 =
 * +1, E4 = +2) et chaque note monte d'autant de degrés dans KEY + SCALE ; une note
 * hors de la gamme garde son écart au degré du dessous. */
static int ms_map(int t, int note)
{
    int s = ms_semi(t), x, r, r0;
    note = hz_map(t, note);                         /* HARMONIZER d'abord */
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

/* Fin d'une note transposée : seulement si plus aucune note ne joue cette hauteur. */
static int ms_end(void *q, int t, int note, const uint8_t *p)
{
    int x = ms_cur[t][note] - 1;
    ms_cur[t][note] = 0;
    if (ms_cnt[t][x] && --ms_cnt[t][x]) return 1;
    return ms_post(q, p, x);
}

/* Notes déjà en cours.
 * On déplace la hauteur par le Pitch Bend de la piste, avec Bend Range à 24 demi-tons.
 * ms_cur garde la note ENVOYÉE : hauteur entendue = note envoyée + ms_bend.
 *
 * Trames relevées dans l'émulateur en tournant ces 2 réglages dans TONE SETTING
 * (piste 2, puis sa 2e voix) :
 *   Pitch Bend : 1E E0|canal bas haut (centre 0x2000)
 *   Bend Range : 21 9F CD 01 | 34 88 voix 00 | 37 0A 00 valeur | 21 88 voix 20
 * Valeur 25 = TONE. Même chemin et même verrou que kb_send. Le réglage enregistré
 * (n° 0x4FC, lu comme les boutons de SHIFT) n'est jamais modifié, et il est renvoyé
 * quand la piste s'est tue. Chargement d'un clip : Roland remet sur la nouvelle voix
 * le Pitch Bend au centre et son Bend Range (relevé), d'où ms_voice. */
#define MS_RANGE     24
#define MS_DRIFT     7                              /* demi-tons */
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

/* Met les notes tenues à la hauteur voulue ; rend 0 si la piste n'en tient aucune.
 * Le Pitch Bend vaut pour toute la piste : si les notes tenues doivent bouger d'écarts
 * différents (accord dans une gamme), elles restent où elles sont. */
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
    if (held && same && d && !te_shared.arp_on[t]) {    /* ARP : notes courtes, la suivante suit */
        d += ms_bend[t];
        while (d > MS_RANGE) d -= 12;
        while (d < -MS_RANGE) d += 12;
        ms_bend_to(q, t, d);
    }
    return held;
}

/* Toutes les 10 ms, par la tâche du séquenceur, donc après le tick entier. Piste sans
 * note tenue depuis 3 s : Pitch Bend au centre, puis Bend Range d'origine 100 ms après. */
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

/* Dernière étape avant le son, pour toutes les notes des pistes. Sans transposition,
 * le message passe tel quel. */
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
    if (ms_cur[t][note]) {                          /* rejouée sans avoir été relâchée */
        const uint8_t off[4] = { (uint8_t)(cable << 4 | 8), (uint8_t)(0x80 | t), 0, 0x40 };
        ms_end(q, t, note, off);
    }
    if (master < 0 && harm < 0 && !ms_bend[t]) return snd_post(q, msg);
    /* les notes tenues d'abord ; aucune : un Pitch Bend devenu grand est remis à 0. Il
     * s'additionne à chaque geste pendant une note ; petit, on le laisse, pour ne pas
     * faire sauter la fin des notes déjà relâchées. */
    if (!ms_sync(q, t) && (ms_bend[t] > MS_DRIFT || ms_bend[t] < -MS_DRIFT)) ms_bend_to(q, t, 0);
    int x = ms_map(t, note) - ms_bend[t];           /* le Pitch Bend fait le reste */
    while (x < 0) x += 12;
    while (x > 127) x -= 12;
    ms_cur[t][note] = (uint8_t)(x + 1);
    if (ms_cnt[t][x]++) return 1;                   /* déjà jouée par une autre note */
    return x == note ? snd_post(q, msg) : ms_post(q, p, x);
}

/* Avance MASTER ou HARMONIZER d'un tick. +0x22 (lu en 0x0102_AE7C) : son clip joue. */
static void sp_advance(int sp, uint8_t *obj)
{
    static uint8_t was[SP_NB];
    uint8_t run = obj[0x22];
    if (was[sp] && !run) { if (sp == SP_M) ms_seq_off(); else hz_zero(hz_seq); }    /* son clip est arrêté */
    was[sp] = run;
    fw_seq_trk(obj);
}

/* Les 2 pistes spéciales passent avant toutes les autres dans le tick. */
void te_seq_trk(uint8_t *obj)
{
    static uint8_t done;                            /* bit sp : déjà avancée dans ce tick */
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

/* CREATE. Écran 0x6006_595C (dessin), 0x6006_5A24 (molette), 0x6006_5A84 (touches),
 * pointeurs de la vtable de l'écran en 0x6029_97B8, _978C, _9784 ; ligne choisie en
 * 0x602C_DE08, 4 types en dur. On remplace les pointeurs molette et touches, et le
 * « bl 0x6001_71F8(out, "%-16s", texte) » du dessin (0x6006_59B8) : 5e ligne MASTER, 6e HARMONIZER. */
#define CR_IDX       (*(volatile int32_t *)0x602CDE08)
#define CR_MASTER    4
#define cr_wheel     ((int (*)(void *, int, int))0x60065A25)
#define cr_key       ((int (*)(void *, int))0x60065A85)
#define fw_sprintf   ((int (*)(char *, const char *, const char *))0x600171F9)
#define fw_redraw    ((void (*)(void))0x6001D885)       /* bl en 0x6006_5A74 */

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
    if (sp >= 0) CR_IDX = 0;                        /* une piste tone, avec notre marque */
    int r = cr_key(o, key);
    for (int j = 0; j < SP_NB; j++) if (sp_trk[j] == t) sp_trk[j] = -1;     /* elle l'était avant d'être effacée */
    if (sp >= 0) {
        sp_trk[sp] = (int8_t)t;                     /* d'abord : v_range borne les écritures */
        fw_set_param(GRP, PID(t, K_MAGIC), sp_magic[sp], -1, 0);
        for (int k = 1; k < sp_n[sp]; k++) {
            /* toutes les pistes sauf les drums ; MASTER : FREE ; HARMONIZER : NEAR, 1 octave */
            int v = k >= sp_t1[sp] ? fw_trk_type(k - sp_t1[sp]) != 1 : sp == SP_M ? k == M_STYLE : k == H_OCT;
            fw_set_param(GRP, PID(t, k), v, -1, 0);
            sp_val[sp][k] = (int8_t)v;
        }
        ms_forget();
    } else {
        fw_set_param(GRP, PID(t, K_MAGIC), 0, -1, 0);
        for (int j = 0; j < SP_NB && i >= 0; j++) { /* nouvelle piste : les suit, sauf drum */
            if (sp_trk[j] < 0) continue;
            fw_set_param(GRP, PID(sp_trk[j], sp_t1[j] + t), i == 0, -1, 0);
            sp_val[j][sp_t1[j] + t] = i == 0;
        }
    }
    quiet = 4; quiet_ui = 10;
    return r;
}

/* Avant le son, pour chaque note de la piste ; rend 1 si le message est à taire. */
static int kb_note(void *q, int t, int note, int cable, int on)
{
    int p = is_drum(t) ? hp_pad(note) : -1, kb = kb_on && t == kb_trk && p == kb_pad && cable == 1;
    if (p < 0) return 0;
    if (on) {
        /* Une touche encore tenue : CHORD.PAT ignore un 2e note-on de la même note
         * (relevé dans l'émulateur), donc on relâche d'abord la première. */
        if (kb && kb_held > 0) {
            uint32_t m[4];
            const uint8_t k[4] = { 0x18, (uint8_t)(0x80 | t), (uint8_t)note, 64 };
            msg_build(m, k); note_out(q, m, k); msg_free(m);
        }
        /* clavier : la touche ; séquenceur : le pas ; le reste : le kit. Rien n'est
         * envoyé pour un pad resté à la hauteur du kit. */
        int rel = (kb ? kb_want - kb_base : cable == 8 ? hp_play(t, p) : 0) + ms_drum(t);
        if (kb) kb_send(t, p, kb_base, rel);
        else if (rel || HP_MOVED(t, p)) kb_send(t, p, kb_read_base(t, p), rel);
        if (kb) kb_held++;
        return 0;
    }
    /* même note pour toutes les touches : seule la dernière relâchée la coupe */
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
        return 1;                                   /* la piste MASTER ne fait aucun son */
    }
    if (t == harm && (cin == 8 || cin == 9) && (cable == 8 || cable == 1)) {
        if (cable == 1) hz_note(p[2] & 0x7F, on);   /* séquence : lue au début du pas */
        return 1;                                   /* HARMONIZER non plus */
    }
    if (t < TE_NTRK && (cin == 8 || cin == 9) && kb_note(q, t, p[2], cable, on)) return 1;
    if ((cable != 8 && cable != 1) || (cin != 8 && cin != 9) || t >= TE_NTRK)
        return deliver(q, msg);
    if (on && sc_source(t, p[2])) sc_fire(q);       /* avant la note elle-même */
    return note_out(q, msg, p);
}
