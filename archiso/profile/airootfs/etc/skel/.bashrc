# Night OS bashrc
[[ $- != *i* ]] && return
alias ls='ls --color=auto'
alias ll='ls -lah'
alias grep='grep --color=auto'
PS1='\[\e[38;2;124;92;255m\]\u\[\e[0m\]@\[\e[38;2;200;180;255m\]\h\[\e[0m\] \w \$ '

# Night OS logo on interactive terminal (once per shell)
if [ -t 1 ] && [ -z "${NIGHT_LOGO_SHOWN:-}" ]; then
  export NIGHT_LOGO_SHOWN=1
  if [ -x /usr/share/night-os/logo.sh ]; then
    /usr/share/night-os/logo.sh
  fi
fi
