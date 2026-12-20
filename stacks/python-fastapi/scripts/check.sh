#!/bin/sh
# Quality Gate 唯一入口：Stop hook、verifier、CI 共用。任一步失敗即以非 0 結束。
# 順序：機密內容掃描 → format check → lint → 型別 → 測試。
# 只檢查不修改；要自動修正請用 CLAUDE.md「Quality Gate」的「Lint 自動修正」。
set -eu
cd "$(dirname "$0")/.."
# 機密內容掃描：掃描工作區已追蹤與未追蹤（未被 .gitignore 忽略）的檔案，只印檔名（不把機密印進 log）。
# 內建 /ship 自己的 commit 與 push 不經任何 hook，所以要在 /ship 之前跑（/pre-ship 會跑）才擋得住；
# CI 也跑這支，但那時已經 push，只能偵測、機密要立即撤銷。
# 模式與 claude-starter 的 pre_commit_gate.py SECRET_CONTENT 一致（\b 改寫成前後字元類別），不可放寬。
# 測試資料需要假 token 時，把路徑加進 SECRET_SCAN_EXCLUDE（以空白分隔的 pathspec），不要改模式。
SECRET_SCAN_EXCLUDE=""
if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "BLOCKED: 機密內容掃描需要在 git repo 中執行" >&2
  exit 1
fi
set +e -f  # -f：exclude 清單不做路徑展開
# shellcheck disable=SC2086
git grep -lIE --untracked \
  -e '-----BEGIN [A-Z ]*PRIVATE KEY-----' \
  -e '(^|[^A-Za-z0-9_])AKIA[0-9A-Z]{16}($|[^A-Za-z0-9_])' \
  -e '(^|[^A-Za-z0-9_])ghp_[A-Za-z0-9]{36}($|[^A-Za-z0-9_])' \
  -e '(^|[^A-Za-z0-9_])github_pat_[A-Za-z0-9_]{22,}' \
  -e '(^|[^A-Za-z0-9_])xox[bp]-[A-Za-z0-9-]{10,}' \
  -- . ':(exclude)*.example' ':(exclude)*.sample' ':(exclude)*.template' \
  $(for p in $SECRET_SCAN_EXCLUDE; do printf ' :(exclude)%s' "$p"; done)
status=$?
set -e +f
if [ "$status" -eq 0 ]; then
  echo "FAIL: 上面的檔案含疑似機密（私鑰、AWS key、GitHub / Slack token），移除後再 commit；已 push 的機密要立即撤銷" >&2
  exit 1
elif [ "$status" -ne 1 ]; then
  echo "FAIL: 機密內容掃描無法執行（git grep exit $status）" >&2
  exit 1
fi
uv run ruff format --check app tests
uv run ruff check app tests --extend-select T20
uv run mypy app
if [ "${CLAUDE_STARTER_SKIP_ACCEPTANCE:-}" = "1" ]; then
  # Stop hook：tests/acceptance/ 尚未 commit（等待使用者審閱），先不跑驗收測試；CI 與 verifier 一律全跑
  uv run pytest -q -m "not acceptance"
else
  uv run pytest -q
fi
