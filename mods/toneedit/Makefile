CC = arm-none-eabi-gcc
CFLAGS = -mcpu=cortex-m4 -mthumb -mfloat-abi=soft -Os -fno-move-loop-invariants -fno-schedule-insns2 -fno-tree-loop-optimize -fipa-pta -ffreestanding -fno-builtin \
         -fno-common -ffunction-sections -fdata-sections -Wall -Wextra -std=gnu11
REF ?=
# mc107-0.pat (carte SD MC-107), pour les tests de cohabitation
MC107 ?=
ARP ?= ../arp/ARP.PAT
CHORD ?= ../chord/CHORD.PAT

all: TONEEDIT.PAT

%.o: %.c
	$(CC) $(CFLAGS) -c $< -o $@
%.o: %.S
	$(CC) $(CFLAGS) -c $< -o $@

toneedit.elf: toneedit.o veneers.o link.ld
	$(CC) $(CFLAGS) -nostdlib -T link.ld -Wl,--gc-sections -Wl,--undefined=te_startup,--undefined=te_menu_open,--undefined=te_pages,--undefined=te_poll,--undefined=te_padmode,--undefined=te_menu,--undefined=te_shared,--undefined=te_chord_calc,--undefined=te_len,--undefined=te_len_knob,--undefined=te_shift_knob,--undefined=te_key_up,--undefined=te_key_down,--undefined=te_power_off,--undefined=te_power_tick,--undefined=te_ui_tick,--undefined=te_wheel,--undefined=te_saved,--undefined=v_dest2,--undefined=v_tick10,--undefined=te_pad_pages,--undefined=te_new_ask,--undefined=te_pad_note,--undefined=te_pad_sel,--undefined=te_leds,--undefined=v_read_prob,--undefined=v_read_prob2,--undefined=v_clip_init,--undefined=te_led_step,--undefined=v_read_cur,--undefined=v_read_next,--undefined=v_ins_live,--undefined=v_rec_on,--undefined=v_rec_step,--undefined=te_ins_ui,--undefined=te_get_sub,--undefined=te_shown,--undefined=te_shown_again,--undefined=te_set_sub,--undefined=v_seq_trk,--undefined=v_step_prm,--undefined=te_cr_text,--undefined=te_cr_wheel,--undefined=te_cr_key -o $@ toneedit.o veneers.o -lgcc

TONEEDIT.PAT: toneedit.elf build.py
	python3 build.py toneedit.elf $@ $(if $(REF),--ref $(REF))

.PHONY: test clean
clean:
	rm -f *.o *.elf TONEEDIT.PAT

# Tests émulateur (copie privée de l'application requise)
test: TONEEDIT.PAT
	python3 emu_test.py $(REF) TONEEDIT.PAT $(MC107) $(ARP)
	cd ../chord && $(MAKE) test REF=$(REF) MC107=$(MC107)
