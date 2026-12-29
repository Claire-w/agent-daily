#!/bin/bash
set -eu
cd "$(dirname "$0")"
umask 077
export TZ=Asia/Shanghai
export PATH="$HOME/.local/bin:$PATH"
mkdir -p state
exec >>"state/$(date +%F).log" 2>&1
printf '%s  %s\n' "$(date -Is)" "$1"
# Reuse the host's current WSL networking settings when launched non-interactively.
if [[ -f "$HOME/.config/wsl-proxy.env" ]]; then
    source "$HOME/.config/wsl-proxy.env"
fi
case "$1" in
    prepare) timeout 23m python3 daily.py prepare ;;
    send)
        if [[ ! -f state/$(date +%F).json ]]; then
            echo '今日无有效预生成稿，尝试补采'
            timeout 23m python3 daily.py prepare
        fi
        python3 daily.py send ;;
    *) exit 2 ;;
esac
