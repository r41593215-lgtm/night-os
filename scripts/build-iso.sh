#!/usr/bin/env bash
set -euo pipefail
# Build Night OS ISO (run on Arch Linux with archiso installed)
# Usage: sudo ./scripts/build-iso.sh

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PROFILE="$ROOT/archiso/profile"
WORK="$ROOT/out/work"
OUT="$ROOT/out/iso"

if [[ ${EUID:-$(id -u)} -ne 0 ]]; then
  echo "Run as root (sudo). archiso needs it." >&2
  exit 1
fi

command -v mkarchiso >/dev/null || { echo "archiso not installed. pacman -S archiso" >&2; exit 1; }

echo "[nightos] syncing payload into airootfs..."
mkdir -p "$PROFILE/airootfs/opt/night-os"
rsync -a --delete \
  --exclude 'archiso' --exclude 'out' --exclude '.git' \
  "$ROOT/branding" "$ROOT/configs" "$ROOT/installer" \
  "$ROOT/night-pets" "$ROOT/night-settings" "$ROOT/night-store" "$ROOT/night-welcome" \
  "$ROOT/scripts" \
  "$PROFILE/airootfs/opt/night-os/"

# ensure permissions
chmod +x "$PROFILE/airootfs/usr/share/night-os/logo.sh" 2>/dev/null || true
chmod +x "$PROFILE/airootfs/usr/share/night-os/logo-color.sh" 2>/dev/null || true
chmod +x "$PROFILE/airootfs/usr/local/bin/"night-* "$PROFILE/airootfs/usr/local/bin/nightos-installer" 2>/dev/null || true

echo "[nightos] building ISO..."
rm -rf "$WORK"
mkdir -p "$OUT"
mkarchiso -v -w "$WORK" -o "$OUT" "$PROFILE"
echo "[nightos] done. ISO in $OUT"
