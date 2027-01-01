#!/usr/bin/env bash
# Build Night OS ISO (run on Arch Linux with archiso installed).
# Usage: sudo ./build.sh
set -euo pipefail
cd "$(dirname "$0")"

if [ "$(id -u)" -ne 0 ]; then
  echo "Run as root (sudo ./build.sh)"; exit 1
fi

pacman -Sy --needed --noconfirm archiso python python-gobject gtk4 libadwaita

WORK=/tmp/nightos-build
OUT="$(pwd)/out"
rm -rf "$WORK"
mkdir -p "$OUT"

# Prepare profile copy (mkarchiso mutates it)
PROFILE="$WORK/profile"
cp -a archiso/profile "$PROFILE"

# Ensure payload is fresh
mkdir -p "$PROFILE/airootfs/opt/night-os"
rsync -a --delete \
  --exclude 'archiso' --exclude 'out' --exclude '.git' \
  branding configs installer night-pets night-settings night-store night-welcome scripts build.sh \
  "$PROFILE/airootfs/opt/night-os/"

# Copy bootloader theme into airootfs share
mkdir -p "$PROFILE/airootfs/usr/share/night-os"
cp -a bootloader/theme/night-glass "$PROFILE/airootfs/usr/share/night-os/grub-theme-night-glass"
cp branding/logo/nightos-logo.txt "$PROFILE/airootfs/usr/share/night-os/logo.txt"
cp branding/logo/nightos-logo-color.sh "$PROFILE/airootfs/usr/share/night-os/logo-color.sh"
chmod +x "$PROFILE/airootfs/usr/share/night-os/logo-color.sh"

mkarchiso -v -w "$WORK/work" -o "$OUT" "$PROFILE"
echo
echo "ISO built in: $OUT"
ls -lh "$OUT"/*.iso
