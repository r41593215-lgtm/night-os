#!/usr/bin/env bash
# shellcheck disable=SC2034

iso_name="nightos"
iso_label="NIGHT_OS_$(date --date="@${SOURCE_DATE_EPOCH:-$(date +%s)}" +%Y%m)"
iso_publisher="Night OS <https://nightos.local>"
iso_application="Night OS Live / Installer"
iso_version="$(date --date="@${SOURCE_DATE_EPOCH:-$(date +%s)}" +%Y.%m.%d)"
install_dir="arch"
buildmodes=('iso')
bootmodes=('bios.syslinux.mbr' 'bios.syslinux.eltorito'
           'uefi-x64.systemd-boot.esp' 'uefi-x64.systemd-boot.eltorito')
arch="x86_64"
pacman_conf="pacman.conf"
airootfs_image_type="squashfs"
airootfs_image_tool_options=('-comp' 'xz' '-Xbcj' 'x86' '-b' '1M' '-Xdict-size' '1M')
bootstrap_tarball_compression=('zstd' '-c' '-T0' '--auto-threads=logical' '--long' '-19')
file_permissions=(
  ["/etc/shadow"]="0:0:400"
  ["/root"]="0:0:750"
  ["/root/.automated_script.sh"]="0:0:755"
  ["/usr/local/bin/nightos-live-session"]="0:0:755"
  ["/usr/local/bin/nightos-installer"]="0:0:755"
  ["/usr/local/bin/night-welcome"]="0:0:755"
  ["/usr/local/bin/night-store"]="0:0:755"
  ["/usr/local/bin/night-settings"]="0:0:755"
  ["/usr/local/bin/night-pets"]="0:0:755"
  ["/usr/local/bin/night-boot-pets"]="0:0:755"
  ["/root/customize_airootfs.sh"]="0:0:755"
)
