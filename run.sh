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
    prepare)
        if timeout 23m python3 daily.py prepare; then
            exit 0
        else
            rc=$?
        fi
        # Reuse the remaining preparation window before the scheduled send.
        remaining=$((23 * 60 - SECONDS))
        if [[ -f state/$(date +%F).pending && $remaining -ge 120 ]]; then
            echo '热点项目或编排与底座动态不足，在剩余准备时间内补采'
            timeout "${remaining}s" python3 daily.py prepare
        else
            exit "$rc"
        fi
        ;;
    send)
        if [[ ! -f state/$(date +%F).json ]]; then
            echo '今日无有效预生成稿，尝试补采'
            timeout 23m python3 daily.py prepare
        fi
        python3 daily.py send ;;
    *) exit 2 ;;
esac
