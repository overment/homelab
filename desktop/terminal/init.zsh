# Sourced last, after any host-specific PATH, runtime managers and completions.
[[ -o interactive && $TERM != dumb && -z ${_homelab_root-} ]] || return 0
[[ ${HOMELAB_TERMINAL-} != 0 ]] || return 0

_homelab_root=${${(%):-%x}:A:h}
path=("$_homelab_root/bin" ${path:#$_homelab_root/bin})
if [[ ! -x ${commands[rex]-} ]]; then
  if [[ -x /run/current-system/sw/bin/rex ]]; then
    path+=(/run/current-system/sw/bin)
  elif [[ -x $HOME/.local/bin/rex ]]; then
    path+=("$HOME/.local/bin")
  fi
fi
export STARSHIP_CONFIG="$_homelab_root/starship.toml"

# Don't run compinit a second time on Macs that already load it via Oh My Zsh.
if (( ! $+functions[compdef] )); then
  autoload -Uz compinit
  compinit -i
fi
zstyle ':completion:*' menu select
zstyle ':completion:*' matcher-list 'm:{a-zA-Z}={A-Za-z}'
setopt no_beep hist_ignore_space hist_ignore_dups share_history
HISTFILE=${HISTFILE:-$HOME/.zsh_history}
HISTSIZE=100000
SAVEHIST=50000

# Regular-weight blue directories, plain executables, distinct links. Keep ls native.
export CLICOLOR=1
export LSCOLORS='exgxcxdxxxegedabagacad'
export LS_COLORS='di=34:ln=36:so=32:pi=33:ex=0:bd=34;46:cd=34;43:su=30;41:sg=30;46:tw=30;42:ow=30;43'

# The short Git names match Oh My Zsh.
alias l='eza --group-directories-first'
alias ll='eza -lah --group-directories-first --git --no-user'
alias lt='eza --tree --level=2 --git-ignore'
alias g='git' gst='git status' ga='git add' gd='git diff' gco='git checkout'
alias lg='lazygit --use-config-file="$_homelab_root/lazygit.yml"'
export BAT_THEME=ansi
export GIT_PAGER="delta --dark --syntax-theme=ansi --paging=auto --file-style='bold @blue@' --minus-style='syntax #321F29' --plus-style='syntax #172E29'"

export FZF_DEFAULT_OPTS="--height=45% --layout=reverse --border=rounded --info=inline-right --prompt='❯ ' --pointer='›' --marker='•' --color=fg:@secondary@,fg+:@text@,bg+:@selection@,hl:@cyan@,hl+:@mint@,border:@muted@,info:@muted@,prompt:@lavender@,pointer:@mint@,marker:@gold@"
export FZF_CTRL_T_COMMAND='fd --hidden --exclude .git --type f'
export FZF_CTRL_T_OPTS="--preview 'bat --style=plain --color=always --line-range=:200 -- {}' --preview-window='right,50%,border-left,<100(hidden)' --bind='ctrl-/:toggle-preview'"
export FZF_ALT_C_COMMAND='fd --hidden --exclude .git --type d'
# fzf's ZLE setup needs a terminal (not e.g. zsh -ic with redirected input).
[[ ! -t 0 ]] || source "$_homelab_root/fzf.zsh"
source "$_homelab_root/zoxide.zsh"

# Esc-prefixed and CSI variants of Option-Left/Right; leave Ctrl-R and Ctrl-T to fzf.
bindkey '^[b' backward-word
bindkey '^[f' forward-word
bindkey '^[[1;3D' backward-word
bindkey '^[[1;3C' forward-word
bindkey '^[^?' backward-kill-word

source "$_homelab_root/starship.zsh"
# ZLE clears the context on Enter and hides it when input needs the space.
setopt transient_rprompt

if [[ -t 1 && ${TERM_PROGRAM-} == rex && -z ${SSH_TTY-} ]]; then
  DISABLE_AUTO_TITLE=true
  _homelab_title() {
    local label=${PWD:t}
    [[ $PWD != $HOME ]] || label='~'
    # A directory name can contain terminal control characters.
    printf '\e]0;%s\a' "${label//[[:cntrl:]]/}"
  }
  add-zsh-hook precmd _homelab_title
fi

ZSH_AUTOSUGGEST_HIGHLIGHT_STYLE='fg=8'
source "$_homelab_root/autosuggestions.zsh"
# A hand-configured Mac may already have registered these ZLE hooks.
(( $+functions[_zsh_highlight] )) || source "$_homelab_root/highlighting/zsh-syntax-highlighting.zsh"
# Keep valid commands, builtins and flags ivory; reserve color for useful cues.
ZSH_HIGHLIGHT_STYLES[arg0]='none'
ZSH_HIGHLIGHT_STYLES[unknown-token]='fg=red'
ZSH_HIGHLIGHT_STYLES[path]='none'
ZSH_HIGHLIGHT_STYLES[comment]='fg=8'
