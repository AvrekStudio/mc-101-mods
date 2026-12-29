/* Petit programme maison (aucun rapport avec Roland) qui sert à valider la
 * machine virtuelle : deux tâches sur PSP qui utilisent le FPU et des blocs
 * IT, changement de tâche par PendSV à chaque SysTick, SVC, IRQ, écran, WFI.
 * Résultats à RES (0x2000_0000), relus par test_vm.py. */
#include <stdint.h>
#define R32(a) (*(volatile uint32_t *)(a))
typedef struct { volatile uint32_t ticks, svc, irq, sum[2], loops[2], fbad, nest; volatile uint32_t stop; } res_t;
#define RES ((res_t *)0x20000000)
static uint32_t *psp[2]; static volatile int cur;
static uint32_t stk[2][256] __attribute__((aligned(8)));

static void lcd(int data, uint8_t b) {
    R32(0x424C4374) = data;
    while ((R32(0x40022C18) & 0xFF) > 0x3C) { }
    R32(0x40022C08) = b;
    while ((R32(0x40022C04) & 0x300) != 0x300) { }
}
static void put(uint8_t cmd, const char *t) { lcd(0, cmd); while (*t) lcd(1, *t++); }

/* Somme de Collatz : beaucoup de branches et de blocs IT, résultat connu. */
static uint32_t work(uint32_t n) {
    uint32_t s = 0;
    for (uint32_t i = 1; i <= n; i++) for (uint32_t x = i; x != 1; s++) x = x & 1 ? 3 * x + 1 : x / 2;
    return s;
}
static void task(int id) {
    for (;;) {
        /* s0 et s16 doivent survivre aux changements de tâche */
        float a = id ? 3.0f : 5.0f, b = id ? 7.0f : 11.0f; uint32_t w;
        __asm__ volatile("vmov.f32 s1, %1\n vmov.f32 s16, %2\n mov r0, %3\n bl work_c\n mov %0, r0\n"
                         "vmov.f32 %1, s16\n" : "=r"(w), "+t"(a) : "t"(b), "r"(300)
                         : "r0", "r1", "r2", "r3", "r12", "lr", "s1", "s16", "cc", "memory");
        if (a != b) RES->fbad++;
        RES->sum[id] = w; RES->loops[id]++;
        __asm__ volatile("mov r0, %0\n svc 5" :: "r"(id) : "r0");
        if (RES->stop) __asm__ volatile("wfi");
    }
}
uint32_t work_c(uint32_t n) { return work(n); }

void systick(void) { RES->ticks++; R32(0xE000ED04) = 1u << 28; }
void svc_c(uint32_t *f) { if (((uint8_t *)f[6])[-2] == 5 && f[0] < 2) RES->svc++; }
void irq3(void) { RES->irq++; R32(0xE000E200) = 1u << 4; __asm__ volatile("dsb");
                  if (RES->nest) RES->nest = 2; }           /* IRQ 4, plus prioritaire : imbriquée */
void irq4(void) { RES->nest = 1; }
uint32_t *sw(uint32_t *sp) { psp[cur] = sp; cur ^= 1; return psp[cur]; }
__attribute__((naked)) void svc(void) { __asm__("mrs r0, psp\n b svc_c"); }
__attribute__((naked)) void pendsv(void) {
    __asm__("mrs r0, psp\n tst lr, #16\n it eq\n vstmdbeq r0!, {s16-s31}\n stmdb r0!, {r4-r11, lr}\n"
            "bl sw\n ldmia r0!, {r4-r11, lr}\n tst lr, #16\n it eq\n vldmiaeq r0!, {s16-s31}\n"
            "msr psp, r0\n isb\n bx lr");
}
void bad(void) { for (;;) { } }

void start(void) {
    R32(0xE000ED88) |= 0xFu << 20; __asm__ volatile("dsb\n isb");   /* FPU */
    for (int i = 0; i < 2; i++) {
        uint32_t *p = stk[i] + 256;
        *--p = 1u << 24; *--p = (uint32_t)task & ~1u; *--p = 0;     /* xPSR, PC, LR */
        for (int k = 0; k < 4; k++) *--p = 0;
        *--p = i;                                                   /* r0 = numéro */
        *--p = 0xFFFFFFFD; for (int k = 0; k < 8; k++) *--p = 0;
        psp[i] = p;
    }
    put(0x80, "MC-101 VIRTUELLE"); put(0xC0, "ECRAN OK");
    R32(0xE000ED20) = 0x40FF0000u;                                  /* PendSV au plus bas */
    ((volatile uint8_t *)0xE000E400)[3] = 0x60; ((volatile uint8_t *)0xE000E400)[4] = 0x20;
    R32(0xE000E100) = 3u << 3;
    R32(0xE000E014) = 9999; R32(0xE000E018) = 0;
    /* démarre la tâche 0 : dépile r4-r11, lr puis saute dans la tâche sur PSP */
    cur = 0; uint32_t *p = psp[0] + 9;
    __asm__ volatile("msr psp, %0\n movs r0, #2\n msr control, r0\n isb\n"
                     "movs r0, #7\n ldr r1, =0xE000E010\n str r0, [r1]\n movs r0, #0\n"
                     "add sp, #32\n b task_c" :: "r"(p) : "r0", "r1", "memory");
}
void task_c(int id) { task(id); }
extern uint32_t _stack;
__attribute__((section(".vec"), used)) void *const vec[16 + 5] = {
    &_stack, start, bad, bad, bad, bad, bad, 0, 0, 0, 0, svc, bad, 0, pendsv, systick, bad, bad, bad, irq3, irq4 };
