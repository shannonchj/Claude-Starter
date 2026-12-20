# M41：專案層的 Bash PreToolUse hook 讓 `/steward` 拒絕啟動

- 日期：2026-12-21
- Claude Code 版本：2.1.347
- 影響：M41（以及依賴 watch 的 M37、M38、M42、M43）

## 現象

在產生的 tmp 專案（PR 已開）輸入 `/steward +github-actions`：

```text
/steward didn't start. I can't watch pull request #1 here: this checkout's .claude/settings.json sets a PreToolUse or PermissionRequest hook on shell commands, skills, the watch's timer, or messages and questions to you (its matcher names Bash). If that hook answers "allow" or changes the call, the call can run with nothing else asking, and a merge could change the file. To watch, take the hook out of .claude/settings.json, in the folder that Claude Code runs in, or set its matcher to other tools. ... Copy the hook to your own settings, where it runs in every project, only if you have read what it runs, and keep its script outside any checkout.
```

## 原因

模板在專案 `.claude/settings.json` 註冊了 `block_dangerous_bash.py`（PreToolUse / `Bash`）。watch 不接受專案層有 Bash 的 PreToolUse hook：腳本在 checkout 裡，合併 PR 就可能改掉它。`protect_files.py`（檔案工具）、`stop_check.py`（Stop）、`ruff_format.py`（PostToolUse）不受影響。

## 修正

- `block_dangerous_bash.py` 移到 `user/hooks/`，由 `install_user.py` 部署並註冊在 `~/.claude/settings.json`（絕對路徑 Python，腳本在 checkout 外）
- core settings 移除 Bash 的 PreToolUse 項目；新增 `test_project_settings_have_no_bash_pre_tool_hook`
- 產生器對既有專案：全域已部署時移除專案層的舊註冊，否則保留並警告（不確定時多擋）
- 本 repo 的 `pre_commit_gate.py` 也是專案層 Bash hook，本 repo 不用 watch，審查意見由使用者在 session 中要求處理

## 重新驗證

`install_user.py install` 部署全域 guard → 重新產生 tmp 專案 → 重跑 M41，接著 M42、M43、M37、M38。
