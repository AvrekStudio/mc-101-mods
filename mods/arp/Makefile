CC = arm-none-eabi-gcc
CFLAGS = -mcpu=cortex-m4 -mthumb -mfloat-abi=soft -Os -ffreestanding -fno-builtin \
         -fno-common -ffunction-sections -fdata-sections -Wall -Wextra -std=gnu11
REF ?=
# mc107-0.pat (carte SD MC-107) et ACCORD.PAT, pour les tests de cohabitation
MC107 ?=
ACCORD ?= ../accord/ACCORD.PAT
TE ?= ../toneedit/TONEEDIT.PAT
CHORD ?= ../chord/CHORD.PAT

all: ARP.PAT

%.o: %.c
	$(CC) $(CFLAGS) -c $< -o $@
%.o: %.S
	$(CC) $(CFLAGS) -c $< -o $@

arp.elf: arp.o stubs.o veneers.o link.ld
	$(CC) $(CFLAGS) -nostdlib -T link.ld -Wl,--gc-sections -Wl,--undefined=arp_hdr,--undefined=v_tick,--undefined=v_clk -o $@ arp.o stubs.o veneers.o -lgcc

ARP.PAT: arp.elf build.py
	python3 build.py arp.elf $@ $(if $(REF),--ref $(REF))

.PHONY: test clean
clean:
	rm -f *.o *.elf ARP.PAT

# Tests émulateur (copie privée de l'application requise)
test: ARP.PAT
	python3 emu_test.py $(REF) ARP.PAT "" "$(MC107)" "$(TE)" "$(CHORD)"
