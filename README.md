# Night OS

Arch-based Linux distro with a liquid-glass GUI installer, Niri + KDE Plasma sessions, Night Store, Night Settings, desktop pets, and a branded boot/theme.

## What's inside
- **GUI installer** (`installer/nightos-installer.py`) - GTK4/libadwaita, auto/manual/GParted partitioning, Windows detection (os-prober), Niri/KDE/both, app & component selection, Roblox (Sober/Flatpak) option.
- **Night Store** (`night-store/`) - pacman + Flatpak (Flathub) + AUR (yay/paru) + local package install.
- **Night Settings** (`night-settings/`) - appearance, niri layout/input/display, pets, bootloader (liquid-glass), autostart.
- **Night Pets** (`night-pets/`) - Luna (moon with limbs), Cat (custom skin/eyes), Goose; walk/idle/sleep/sit, right-click commands.
- **Night Welcome** (`night-welcome/`) - first-boot greeter (theme, pets, quick links).
- **Bootloader** - GRUB liquid-glass theme + boot-pet injection (`scripts/night-boot-pets`).
- **Branding** - terminal logo (bash/zsh) + fastfetch config.

## Build locally (Arch Linux)
```bash
sudo pacman -S archiso
cd night-os
sudo ./scripts/build-iso.sh
# ISO -> out/nightos-YYYY.MM.DD-x86_64.iso
```

## Build on GitHub Actions
1. Push this repo to GitHub.
2. Open **Actions** -> **Build Night OS ISO** -> **Run workflow**.
3. Download the ISO from the workflow artifacts.

## Layout
```
archiso/profile/      # mkarchiso profile (airootfs + packages + efiboot/grub)
installer/            # GUI installer
night-store/          # package manager GUI
night-settings/       # control center
night-pets/           # desktop pets (layer-shell)
night-welcome/        # first boot wizard
bootloader/           # GRUB theme
branding/             # logo, wallpapers
configs/              # niri, waybar, alacritty, gtk
scripts/              # build-iso.sh, night-boot-pets
```

## License
MIT (project glue). Component licenses follow upstream.
