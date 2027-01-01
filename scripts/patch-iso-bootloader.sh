#!/usr/bin/env bash
set -euo pipefail
ISO="${1:?usage: patch-iso-bootloader.sh <iso>}"
BOOTEFI="${2:?usage: patch-iso-bootloader.sh <iso> <BOOTX64.EFI>}"
CFG="${3:?usage: patch-iso-bootloader.sh <iso> <boot.cfg>}"
WORK="$(mktemp -d)"
cleanup(){ rm -rf "$WORK"; }
trap cleanup EXIT

echo "[nightboot] Patching $ISO with custom BOOTX64.EFI"
# Extract efiboot.img from ISO
xorriso -osirrox on -indev "$ISO" -extract /EFI/archiso/efiboot.img "$WORK/efiboot.img"
# Patch the FAT image
mmd -i "$WORK/efiboot.img" ::/EFI/nightos 2>/dev/null || true
mcopy -o -i "$WORK/efiboot.img" "$BOOTEFI" ::/EFI/BOOT/BOOTX64.EFI
mcopy -o -i "$WORK/efiboot.img" "$BOOTEFI" ::/EFI/nightos/nightbootx64.efi
mcopy -o -i "$WORK/efiboot.img" "$CFG" ::/EFI/nightos/boot.cfg
# Also place boot.cfg at root of ESP for convenience
mcopy -o -i "$WORK/efiboot.img" "$CFG" ::/boot.cfg || true
echo "[nightboot] ESP contents:"
mdir -i "$WORK/efiboot.img" ::/EFI/BOOT/ || true
mdir -i "$WORK/efiboot.img" ::/EFI/nightos/ || true

# Replace efiboot.img inside ISO (repack)
# xorriso can update a non-boot-critical file; but safer to rebuild ISO image.
# Use xorriso -dev to alter in place where possible.
xorriso -indev "$ISO" -outdev "$WORK/patched.iso" \
  -map "$WORK/efiboot.img" /EFI/archiso/efiboot.img \
  -boot_image any replay
mv "$WORK/patched.iso" "$ISO"
echo "[nightboot] Patched ISO ready: $ISO"
