#!/bin/sh
# claude-starter hook 啟動器：跨平台尋找 Python 3，並統一 exit code。
#
# 用法：sh run_hook.sh <guard|soft> <script.py>
#   guard：安全 hook。找不到可用的 Python 3，或腳本異常結束（exit 不是 0 或 2）時 exit 2 阻擋。
#          Claude Code 只有 exit 2 會阻擋，其他非 0 等同放行，所以這裡要 fail-closed。
#   soft ：輔助 hook（格式化、通知）。同樣情況 exit 0 放行，原因寫到 stderr。
#
# 直譯器順序：環境變數 CLAUDE_STARTER_PYTHON（路徑不可含空白）→
#   macOS / Linux：python3、python；Windows（Git Bash）：py -3、python、python3。
# 除了 macOS / Linux 的 python3 與 CLAUDE_STARTER_PYTHON，其他候選會先確認是 Python 3.9 以上
# （排除 Python 2 與 Windows Microsoft Store 的 python 假指令）。

mode=$1
script=$2

case "$mode" in
guard | soft) ;;
*)
    echo "run_hook.sh：第一個參數必須是 guard 或 soft（收到：$mode）" >&2
    exit 2
    ;;
esac

fail() {
    if [ "$mode" = guard ]; then
        echo "已阻擋：$1" >&2
        exit 2
    fi
    echo "略過 hook：$1" >&2
    exit 0
}

[ -n "$script" ] || fail "run_hook.sh 缺少要執行的腳本名稱"
hook_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
[ -f "$hook_dir/$script" ] || fail "找不到 hook 腳本 $hook_dir/$script"

# 先讀完 stdin，換下一個直譯器重試時還能再送一次
input=$(cat)

case "$(uname -s 2>/dev/null)" in
MINGW* | MSYS* | CYGWIN*)
    candidates='py@-3 python python3'
    trusted=''
    ;;
*)
    candidates='python3 python'
    trusted=python3
    ;;
esac
if [ -n "${CLAUDE_STARTER_PYTHON:-}" ]; then
    candidates="override $candidates"
fi

for cand in $candidates; do
    probe=yes
    case "$cand" in
    override)
        py=$CLAUDE_STARTER_PYTHON
        probe=no
        ;;
    py@-3) py='py -3' ;;
    *) py=$cand ;;
    esac
    [ "$cand" = "$trusted" ] && probe=no
    tried="${tried:+$tried、}$py"
    # shellcheck disable=SC2086 # py 可能是 "py -3"，需要分詞
    set -- $py
    command -v "$1" >/dev/null 2>&1 || continue
    if [ "$probe" = yes ]; then
        # shellcheck disable=SC2086
        $py -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' \
            >/dev/null 2>&1 </dev/null || continue
    fi
    # shellcheck disable=SC2086
    printf '%s\n' "$input" | $py -X utf8 "$hook_dir/$script"
    rc=$?
    case $rc in
    0 | 2) exit "$rc" ;;
    126 | 127) continue ;;
    *) fail "hook $script 異常結束（exit $rc，直譯器：$py）。請檢查腳本，或用 /hooks 暫時停用" ;;
    esac
done

fail "找不到 Python 3.9 以上的直譯器（嘗試：${tried:-無}）。請安裝 Python 3，或設定環境變數 CLAUDE_STARTER_PYTHON 指向 python 執行檔"
