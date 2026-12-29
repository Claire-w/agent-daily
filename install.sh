#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
here="$PWD"
distro=${WSL_DISTRO_NAME:?请在日常使用的 WSL 中安装}
[[ "$here" =~ ^/[a-zA-Z0-9_./-]+$ && "$distro" =~ ^[a-zA-Z0-9_.-]+$ ]] || { echo "请使用无空格的英文路径和 WSL 名称"; exit 1; }
tasks=/mnt/c/Windows/System32/schtasks.exe
ps=/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe
prefix="AgentDaily-$USER"
if [[ ${1:-} == remove ]]; then
    for kind in prepare send; do
        "$tasks" /Delete /TN "$prefix-$kind" /F
    done
    exit 0
fi
python3 daily.py check
export PATH="$HOME/.local/bin:$PATH"
command -v codex >/dev/null
if ! "$ps" -NoProfile -NonInteractive -Command 'if ([TimeZoneInfo]::Local.GetUtcOffset([DateTime]::Now).TotalHours -ne 8 -or [TimeZoneInfo]::Local.SupportsDaylightSavingTime -and [TimeZoneInfo]::Local.Id -ne "China Standard Time") {exit 2}'; then
    echo '无法确认 Windows 时区为北京时间，请从正常 WSL 终端执行并核对 Windows 时区。'
    exit 1
fi
codex login status
python3 -m unittest -q
for pair in prepare=08:35 send=09:00; do
    kind=${pair%=*}
    "$tasks" /Create /SC DAILY /ST "${pair#*=}" /TN "$prefix-$kind" /IT /TR "wsl.exe -d $distro -u $USER --exec /bin/bash $here/run.sh $kind" /F
    "$tasks" /Query /TN "$prefix-$kind"
done
echo '已安装每日调研与飞书发送任务。请保证 Windows 用户登录，机器处于唤醒且联网状态。'
