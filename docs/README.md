# claude-starter 開發文件

開發 Starter 本身用的文件（不會複製到使用者專案；使用者專案的文件模板在 `core/docs/`）。

## 改進規格進度

來源：[requirements/improvement-spec.md](requirements/improvement-spec.md)

| Phase | 規格 | 狀態 | 待手動驗證 |
|---|---|---|---|
| 1 Template Hardening | [specs/2026-11-29-template-hardening.md](specs/2026-11-29-template-hardening.md) | 完成 | M1–M9 |
| 2 Verification System | [specs/2026-11-29-verification-system.md](specs/2026-11-29-verification-system.md) | 完成 | M10–M11 |
| 3 Agent Specialization | [specs/2026-11-29-agent-specialization.md](specs/2026-11-29-agent-specialization.md) | 完成 | M12–M15 |
| 4 MCP Integrations | [specs/2026-11-29-mcp-integrations.md](specs/2026-11-29-mcp-integrations.md) | 完成 | M16–M17 |
| 5 Skill Evaluation | [specs/2026-11-29-skill-evals.md](specs/2026-11-29-skill-evals.md) | 完成 | M18 |
| 6 Session / Notification Hooks | [specs/2026-11-29-session-notification-hooks.md](specs/2026-11-29-session-notification-hooks.md) | 完成 | M19–M20 |
| PR 自動 review 升級（逐檔增量、合併小分片、跨檔檢查、失敗輪） | [specs/2026-12-06-review-workflow-upgrade.md](specs/2026-12-06-review-workflow-upgrade.md) | 完成 | M24 |
| Starter 自身 PR review（根目錄 workflow 副本與 `REVIEW.md`） | [specs/2026-12-06-dogfood-pr-review.md](specs/2026-12-06-dogfood-pr-review.md) | 完成 | M26 |
| Hook 跨平台 Python 啟動器（run_hook.sh） | [specs/2026-12-06-hook-python-launcher.md](specs/2026-12-06-hook-python-launcher.md) | 完成 | M25 |
| Hook 的 git commit 判斷改用 shlex tokenize | [specs/2026-12-12-hook-git-tokenize.md](specs/2026-12-12-hook-git-tokenize.md) | 完成 | M27–M28 |
| 產生器合併既有專案的 settings.json、雜物過濾、`--stack` 驗證 | [specs/2026-12-13-generator-merge-settings.md](specs/2026-12-13-generator-merge-settings.md) | 完成 | M29 |
| 對齊最佳實踐（Stop hook、強制層保護、CI、驗收測試、autoMode、沙箱、雲端範本） | [specs/2026-12-20-align-best-practices.md](specs/2026-12-20-align-best-practices.md) | 完成（Meta 層自我保護待使用者手動處理） | M30–M35 |
| 交付流程改用內建 `/ship`：`/pre-ship` 把關 commit、steward 規則、check.sh 機密掃描、watch 的 hooksPath 例外 | [specs/2026-12-20-ship-integration.md](specs/2026-12-20-ship-integration.md) | 完成（D1、D2 由 review-split 取代） | M36–M38 |
| 審查分工：GitHub workflow 正式審查、本地 `/code-review` 選用；`/pre-ship` 改名 `/ship-pr` 延伸到開 PR、watch 用 `/steward +github-actions`、移除 `/review-changes`、`block_dangerous_bash.py` 移到全域層 | [specs/2026-12-20-review-split.md](specs/2026-12-20-review-split.md) | 完成（實測待使用者） | M39–M43 |
| 安全部署與更新：專案層 permission deny 補底、lock 檔、`claude-starter update`（三方合併）、`claude-starter user`（不必 clone）、遷移檔與 `doctor`（0.2.0） | [specs/2026-12-21-safe-deploy.md](specs/2026-12-21-safe-deploy.md) | 完成（實測待使用者） | M44–M49 |
| 7 Generator `--validate` / `--dry-run` | 尚未規劃（見 template-hardening spec 的 roadmap） | — | — |

## 其他

| 文件 | 用途 |
|---|---|
| [testing/manual-verification.md](testing/manual-verification.md) | 需要真實 Claude Code session、GitHub 或 OS 環境的手動驗證項目 |
| [testing/manual-verification-guide.md](testing/manual-verification-guide.md) | 手動驗證的前置作業、操作流程、預期結果與進度 |
| [testing/error_log/](testing/error_log/) | 驗證失敗的紀錄與修正說明 |
| [testing/skill-evals/](testing/skill-evals/README.md) | skill 回歸評估 scenarios 與結果紀錄 |
