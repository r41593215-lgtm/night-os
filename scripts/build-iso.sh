#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PROFILE="$ROOT/archiso/profile"
WORK="$ROOT/work"
OUT="$ROOT/out"
PAYLOAD="$PROFILE/airootfs/opt/night-os"

[ "$(id -u)" -eq 0 ] || { echo "run as root (mkarchiso needs it)"; exit 1; }
command -v mkarchiso >/dev/null || { echo "install archiso: pacman -S archiso"; exit 1; }

echo "[nightos] building NightBoot UEFI bootloader..."
if command -v x86_64-w64-mingw32-gcc >/dev/null; then
  make -C "$ROOT/bootloader/nightboot-uefi" clean all
  mkdir -p "$PROFILE/efiboot/EFI/BOOT"
  cp "$ROOT/bootloader/nightboot-uefi/nightbootx64.efi" "$PROFILE/efiboot/EFI/BOOT/BOOTX64.EFI"
  echo "[nightos] NightBoot baked into profile efiboot"
else
  echo "[nightos] mingw-w64-gcc not found, skipping NightBoot compile (using systemd-boot fallback)"
fi

echo "[nightos] syncing payload into profile airootfs/opt/night-os..."
rm -rf "$PAYLOAD"
mkdir -p "$PAYLOAD"
rsync -a --delete \
  --exclude '.git' --exclude 'out' --exclude 'work' --exclude 'archiso/work' --exclude 'archiso/out' \
  "$ROOT/" "$PAYLOAD/"

mkdir -p "$PROFILE/airootfs/usr/share/backgrounds"
cp "$ROOT/branding/wallpapers/nightos-default.svg" "$PROFILE/airootfs/usr/share/backgrounds/nightos-default.svg"
cp "$ROOT/branding/wallpapers/nightos-default.png" "$PROFILE/airootfs/usr/share/backgrounds/nightos-default.png"

rm -rf "$WORK"
mkdir -p "$OUT"
mkarchiso -v -w "$WORK" -o "$OUT" "$PROFILE"

# patch the produced ISO so our NightBoot is the actual BOOTX64.EFI
ISO=$(ls -1t "$OUT"/nightos-*.iso 2>/dev/null | head -1 || true)
EFI_BIN="$ROOT/bootloader/nightboot-uefi/nightbootx64.efi"
if [ -n "$ISO" ] && [ -f "$EFI_BIN" ] && command -v mcopy >/dev/null && command -v xorriso >/dev/null; then
  echo "[nightos] patching ISO EFI image with NightBoot..."
  bash "$ROOT/scripts/patch-iso-bootloader.sh" "$ISO" "$EFI_BIN" || echo "[nightos] WARN: ISO patch failed, ISO still bootable via systemd-boot"
fi

echo "[nightos] ISO ready in $OUT"
