#!/usr/bin/env bash
set -euo pipefail
# Replace default UEFI bootloader with NightBoot in the archiso profile.
# Usage: patch-iso-bootloader.sh <path-to-BOOTX64.EFI> <profile-dir>
BOOT_EFI="${1:?path to BOOTX64.EFI required}"
PROFILE="${2:?profile dir required}"

mkdir -p "$PROFILE/efiboot/EFI/BOOT"
mkdir -p "$PROFILE/efiboot/nightos"

# Primary fallback path (most firmware uses this)
cp -f "$BOOT_EFI" "$PROFILE/efiboot/EFI/BOOT/BOOTX64.EFI"
# Also overwrite common systemd-boot paths so any firmware entry lands on NightBoot
mkdir -p "$PROFILE/efiboot/EFI/systemd"
cp -f "$BOOT_EFI" "$PROFILE/efiboot/EFI/systemd/systemd-bootx64.efi" || true
cp -f "$BOOT_EFI" "$PROFILE/efiboot/EFI/BOOT/BOOTx64.EFI" || true

# Ensure boot config exists
if [ ! -f "$PROFILE/efiboot/nightos/boot.cfg" ]; then
  cat > "$PROFILE/efiboot/nightos/boot.cfg" <<'CFG'
# NightBoot config
timeout=5
default=nightos
entry=nightos
title=Night OS (Live)
linux=\arch\boot\x86_64\vmlinuz-linux
initrd=\arch\boot\x86_64\initramfs-linux.img
options=archisobasedir=arch archisosearchuuid=%ARCHISO_UUID% quiet splash
CFG
fi

echo "[nightboot] patched profile efiboot with $BOOT_EFI"
ls -la "$PROFILE/efiboot/EFI/BOOT/"
