# Night OS live ISO: auto-start GUI installer on tty1
if [[ -z "$WAYLAND_DISPLAY" && -z "$DISPLAY" && "$(tty)" == "/dev/tty1" ]]; then
  export XDG_RUNTIME_DIR=/run/user/0
  mkdir -p "$XDG_RUNTIME_DIR"
  chmod 700 "$XDG_RUNTIME_DIR"
  # start the installer in a minimal Wayland kiosk (cage) for clean look
  exec cage -s -- /usr/local/bin/nightos-installer
fi
