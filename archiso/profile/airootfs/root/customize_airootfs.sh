#!/usr/bin/env bash
set -euo pipefail

# Locale / time defaults (live)
sed -i 's/^#en_US.UTF-8/en_US.UTF-8/' /etc/locale.gen || true
locale-gen || true

# Services
systemctl enable NetworkManager.service || true
systemctl enable sddm.service || true
systemctl enable bluetooth.service || true

# Branded niri session entry (overrides package default)
mkdir -p /usr/share/wayland-sessions
cat > /usr/share/wayland-sessions/niri.desktop << 'DESK'
[Desktop Entry]
Name=Night OS (Niri)
Comment=Night OS - Niri compositor session
Exec=niri-session
Type=Application
DesktopNames=niri
DESK

# Permissions
chmod +x /usr/local/bin/nightos-live-session /usr/local/bin/nightos-installer \
  /usr/local/bin/night-welcome /usr/local/bin/night-store \
  /usr/local/bin/night-settings /usr/local/bin/night-pets /usr/local/bin/night-boot-pets || true

# os-release branding (ensure)
if [ -f /etc/os-release ]; then
  sed -i 's/^NAME=.*/NAME="Night OS"/' /etc/os-release || true
fi

# SDDM default session
mkdir -p /etc/sddm.conf.d
cat > /etc/sddm.conf.d/session.conf << 'SDDM'
[Autologin]
User=night
Session=niri

[General]
DisplayServer=wayland
SDDM
