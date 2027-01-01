# Night OS terminal logo (interactive shells only)
case $- in
  *i*) ;;
  *) return 0 2>/dev/null || exit 0 ;;
esac
if [ -t 1 ] && command -v bash >/dev/null 2>&1; then
  if [ -x /usr/share/night-os/logo-color.sh ]; then
    bash /usr/share/night-os/logo-color.sh
  elif [ -f /usr/share/night-os/logo.txt ]; then
    cat /usr/share/night-os/logo.txt
  fi
fi
