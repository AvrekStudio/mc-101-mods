CC = arm-none-eabi-gcc
CFLAGS = -mcpu=cortex-m4 -mthumb -mfloat-abi=soft -Os -ffreestanding -fno-builtin \
         -fno-common -ffunction-sections -fdata-sections -Wall -Wextra -std=gnu11
REF ?=
MC107 ?=
TE ?= ../toneedit/TONEEDIT.PAT
ARP ?= ../arp/ARP.PAT

all: CHORD.PAT

chord.o: chord.c ../toneedit/te_shared.h
	$(CC) $(CFLAGS) -c $< -o $@

chord.elf: chord.o link.ld
	$(CC) $(CFLAGS) -nostdlib -T link.ld -Wl,--gc-sections -Wl,--undefined=chd_hdr -o $@ chord.o -lgcc

CHORD.PAT: chord.elf build.py
	python3 build.py chord.elf $@

.PHONY: test clean
clean:
	rm -f *.o *.elf CHORD.PAT

# Emulator tests (private copy of the application required)
test: CHORD.PAT
	python3 emu_test.py $(REF) CHORD.PAT "$(TE)" "$(ARP)" "$(MC107)"
