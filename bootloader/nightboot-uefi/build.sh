#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

echo "==> NightBoot UEFI build"
ARCH=x86_64
CC=gcc
LD=ld
OBJCOPY=objcopy

EFIINC=/usr/include/efi
EFIINCS="-I${EFIINC} -I${EFIINC}/${ARCH} -I${EFIINC}/protocol"
CFLAGS="-O2 -Wall -Wextra -fno-stack-protector -fpic -fshort-wchar -mno-red-zone -maccumulate-outgoing-args \
-ffreestanding -fno-builtin -fno-builtin-strlen -fno-builtin-strcmp -fno-builtin-memcpy -fno-builtin-memset \
-fno-tree-loop-distribute-patterns -DEFI_FUNCTION_WRAPPER -DGNU_EFI_USE_MS_ABI ${EFIINCS}"

# locate gnu-efi crt0/lds (Arch: /usr/lib, Debian: /usr/lib/gnuefi or /usr/lib/*/gnuefi)
CRTPATH=""
LDS=""
for d in /usr/lib /usr/lib64 /usr/lib/gnuefi /usr/lib/gnuefi/${ARCH} /usr/lib/${ARCH}-linux-gnu /usr/lib/${ARCH}-linux-gnu/gnuefi; do
  if [ -z "$CRTPATH" ] && [ -f "$d/crt0-efi-${ARCH}.o" ]; then CRTPATH="$d/crt0-efi-${ARCH}.o"; LIBPATH="$d"; fi
  if [ -z "$LDS" ] && [ -f "$d/elf_${ARCH}_efi.lds" ]; then LDS="$d/elf_${ARCH}_efi.lds"; fi
done

if [ -z "$CRTPATH" ] || [ -z "$LDS" ]; then
  echo "ERROR: gnu-efi not found (crt0=$CRTPATH lds=$LDS)" >&2
  echo "searched: /usr/lib /usr/lib/gnuefi /usr/lib/${ARCH}-linux-gnu*" >&2
  find /usr/lib -maxdepth 3 -name 'crt0-efi-*' -o -name 'elf_*_efi.lds' 2>/dev/null || true
  exit 1
fi

echo "toolchain: gnu-efi"
echo " crt0: $CRTPATH"
echo " lds:  $LDS"
echo " lib:  $LIBPATH"

$CC $CFLAGS -c main.c -o main.o
$LD -m elf_${ARCH} -nostdlib -znocombreloc -T "$LDS" -shared -Bsymbolic -L"$LIBPATH" "$CRTPATH" main.o -o main.so -lefi -lgnuefi

echo "==> main.so info:"
file main.so || true
readelf -h main.so | head -10 || true

# Convert ELF -> PE/COFF EFI app. Some binutils/gnu-efi combos need different flags.
if ! $OBJCOPY -j .text -j .sdata -j .data -j .rodata -j .dynamic -j .dynsym -j .rel -j .rela -j .reloc \
    --target=efi-app-${ARCH} --subsystem=10 main.so nightbootx64.efi 2>/tmp/objcopy.err; then
  echo "objcopy (filtered sections) failed, trying plain conversion..."
  cat /tmp/objcopy.err || true
  if ! $OBJCOPY --target=efi-app-${ARCH} --subsystem=10 main.so nightbootx64.efi 2>/tmp/objcopy2.err; then
    echo "objcopy plain failed too:"; cat /tmp/objcopy2.err || true
    echo "==> trying objcopy -O efi-app-${ARCH} ..."
    $OBJCOPY -O efi-app-${ARCH} main.so nightbootx64.efi
  fi
fi

rm -f main.o main.so
echo "==> OK: $(pwd)/nightbootx64.efi"
file nightbootx64.efi || true
ls -lh nightbootx64.efi
