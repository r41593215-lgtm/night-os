CC      ?= x86_64-w64-mingw32-gcc
LD      ?= x86_64-w64-mingw32-ld
OBJCOPY ?= x86_64-w64-mingw32-objcopy

CFLAGS  := -ffreestanding -fno-stack-protector -fshort-wchar -mno-red-zone -maccumulate-outgoing-args \
           -Wall -Wextra -Werror -Os -I/usr/include/efi -I/usr/include/efi/x86_64 -I/usr/include/efi/protocol
LDFLAGS := -nostdlib -Wl,-dll -shared -Wl,--subsystem,10 -e efi_main

# fallback: gnu-efi style with objcopy
GNUEFI_CFLAGS := -I/usr/include/efi -I/usr/include/efi/x86_64 -fno-stack-protector -fpic -fshort-wchar -mno-red-zone -DEFI_FUNCTION_WRAPPER -Os -Wall -Wextra
GNUEFI_LDS    := /usr/lib/elf_x86_64_efi.lds
GNUEFI_CRT    := /usr/lib/crt0-efi-x86_64.o
GNUEFI_LIB    := /usr/lib

OUT := nightbootx64.efi
SRC := main.c

all: $(OUT)

# preferred: mingw-w64 produces PE directly (works on arch linux CI with mingw-w64-gcc)
$(OUT): $(SRC)
	@if command -v $(CC) >/dev/null 2>&1; then \
		echo "==> building with $(CC)"; \
		$(CC) $(CFLAGS) -c $(SRC) -o main.o; \
		$(CC) $(LDFLAGS) -o $@ main.o; \
	elif [ -f $(GNUEFI_CRT) ]; then \
		echo "==> building with gnu-efi"; \
		gcc $(GNUEFI_CFLAGS) -c $(SRC) -o main.o; \
		ld -nostdlib -znocombreloc -T $(GNUEFI_LDS) $(GNUEFI_CRT) main.o -o main.so -L $(GNUEFI_LIB) -lgnuefi -lefi; \
		objcopy -j .text -j .sdata -j .data -j .dynamic -j .dynsym -j .rel -j .rela -j .reloc --target=efi-app-x86_64 main.so $@; \
	else \
		echo "ERROR: need mingw-w64-gcc or gnu-efi toolchain"; exit 1; \
	fi
	@echo "==> built $(OUT)"

clean:
	rm -f main.o main.so $(OUT)

.PHONY: all clean
