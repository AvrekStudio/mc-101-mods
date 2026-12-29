CC = arm-none-eabi-gcc
CFLAGS = -mcpu=cortex-m4 -mthumb -mfloat-abi=softfp -mfpu=fpv4-sp-d16 -O1 -ffreestanding \
         -fno-builtin -fno-common -Wall -Wextra -std=gnu11

test: test_fw.bin
	python3 test_vm.py

test_fw.bin: test_fw.elf
	arm-none-eabi-objcopy -O binary -j .text $< $@
test_fw.elf: test_fw.c test_fw.ld
	$(CC) $(CFLAGS) -nostdlib -T test_fw.ld -o $@ $< -lgcc

clean:
	rm -f *.elf *.bin
.PHONY: test clean
