ARCH        := x86_64
CC          := gcc
LD          := ld
OBJCOPY     := objcopy

EFIINC      := /usr/include/efi
EFIINCS     := -I$(EFIINC) -I$(EFIINC)/$(ARCH) -I$(EFIINC)/protocol
CFLAGS      := -O2 -Wall -Wextra -fno-stack-protector -fpic -fshort-wchar -mno-red-zone -maccumulate-outgoing-args -ffreestanding -fno-builtin -fno-builtin-strlen -fno-builtin-strcmp -fno-builtin-memcpy -fno-builtin-memset -fno-tree-loop-distribute-patterns -DEFI_FUNCTION_WRAPPER -DGNU_EFI_USE_MS_ABI $(EFIINCS)
               -DEFI_FUNCTION_WRAPPER -DGNU_EFI_USE_MS_ABI $(EFIINCS) -ffreestanding

# gnu-efi lib locations (Arch vs Debian)
LIBDIRS     := /usr/lib /usr/lib64 /usr/lib/gnuefi /usr/lib/gnuefi/$(ARCH)
CRTPATH     := $(firstword $(foreach d,$(LIBDIRS),$(wildcard $(d)/crt0-efi-$(ARCH).o)))
LIBPATH     := $(dir $(CRTPATH))
LDS         := $(firstword $(wildcard $(LIBPATH)/elf_$(ARCH)_efi.lds /usr/lib/elf_$(ARCH)_efi.lds /usr/lib/gnuefi/elf_$(ARCH)_efi.lds))

LDFLAGS     := -nostdlib -znocombreloc -T $(LDS) -shared -Bsymbolic -L$(LIBPATH) $(CRTPATH)
LIBS        := -lefi -lgnuefi

TARGET      := nightbootx64.efi
SO          := nightboot.so
OBJ         := main.o

all: $(TARGET)

%.o: %.c
	$(CC) $(CFLAGS) -c $< -o $@

$(SO): $(OBJ)
	$(LD) $(LDFLAGS) $< -o $@ $(LIBS)

$(TARGET): $(SO)
	$(OBJCOPY) -j .text -j .sdata -j .data -j .rodata -j .dynamic \
		-j .dynsym -j .rel -j .rela -j .reloc \
		--target=efi-app-$(ARCH) --subsystem=10 $< $@
	@echo "Built $(TARGET)"

clean:
	rm -f $(OBJ) $(SO) $(TARGET)

.PHONY: all clean
