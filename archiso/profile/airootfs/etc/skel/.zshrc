# Night OS zshrc
export PATH="$HOME/.local/bin:$PATH"
HISTFILE=~/.zsh_history
HISTSIZE=10000
SAVEHIST=10000
setopt autocd interactive_comments share_history hist_ignore_dups
autoload -Uz compinit && compinit
zstyle ':completion:*' menu select

alias ls='ls --color=auto'
alias ll='ls -lah'
alias grep='grep --color=auto'
alias ip='ip -color=auto'
alias please='sudo'
alias nstore='night-store'
alias nsettings='night-settings'

# Night OS logo on interactive shell
if command -v fastfetch >/dev/null 2>&1; then
  fastfetchch
else
  /usr/share/night-os/logo-color.sh 2>/dev/null || true
fi

eval "$(starship init zsh 2>/dev/null)" || true
