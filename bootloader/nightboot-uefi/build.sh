#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

echo "==> Night Boot (UEFI) build"

# Try mingw-w64 first (cleanest PE output), then gnu-efi
if command -v x86_64-w64-mingw32-gcc >/dev/null 2>&1; then
  echo "toolchain: mingw-w64"
  x86_64-w64-mingw32-gcc \
    -ffreestanding -fno-stack-protector -fshort-wchar -mno-red-zone -maccumulate-outgoing-args \
    -Wall -Wextra -Os -I/usr/include/efi -I/usr/include/efi/x86_64 -I/usr/include/efi/protocol \
    -c main.c -o main.o
  x86_64-w64-mingw32-gcc \
    -nostdlib -Wl,-dll -shared -Wl,--subsystem,10 -e efi_main \
    -o nightbootx64.efi main.o
  rm -f main.o
elif [ -f /usr/lib/crt0-efi-x86_64.o ] && command -v gcc >/dev/null 2>&1; then
  echo "toolchain: gnu-efi"
  gcc -I/usr/include/efi -I/usr/include/efi/x86_64 -fno-stack-protector -fpic \
      -fshort-wchar -mno-red-zone -DEFI_FUNCTION_WRAPPER -Os -Wall -Wextra \
      -c main.c -o main.o
  ld -nostdlib -znocombreloc -T /usr/lib/elf_x86_64_efi.lds \
     /usr/lib/crt0-efi-x86_64.o main.o -o main.so \
     -L /usr/lib -lgnuefi -lefi
  objcopy -j .text -j .sdata -j .data -j .dynamic -j .dynsym -j .rel -j .rela -j .reloc \
          --target=efi-app-x86_64 main.so nightbootx64.efi
  rm -f main.o main.so
else
  echo "ERROR: install mingw-w64-gcc or gnu-efi (gnu-efi + gcc + binutils)" >&2
  exit 1
fi

echo "==> OK: $(pwd)/nightbootx64.efi"
file nightbootx64.efi || true
