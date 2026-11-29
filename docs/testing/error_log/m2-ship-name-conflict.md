# M2 / M3：自訂 `/ship` 因與內建指令同名而不會載入

- 日期：2026-11-29
- Claude Code 版本：2.1.332
- 影響：M2、M3（M4 同樣受影響，尚未執行）；M14、M15 的 `/review` 也有同類風險

## 現象

在套用 starter 的 tmp 專案輸入 `/ship`：

```text
⏺ Nothing started. A custom /ship isn't loaded, because Claude Code has a built-in command of that name. To use the custom one, rename it, then restart Claude Code. The built-in /ship commits and pushes your work and opens a pull request as you, if there is none yet, then reviews it and watches it. To run it, type the same line again.
```

## 原因

官方文件（code.claude.com/docs/en/skills「Resolve skills that share a name」，2026-11-29 查證）：

- 「A skill or command of yours named `ship`, `ship-local`, or `steward`」一律解析為內建的 `/ship` 或 `/steward`，「Claude Code doesn't load yours」
- `/review` 是內建 `/code-review` 的 alias；自訂 skill 會取代內建指令，但「not its aliases」，所以自訂的 `/review` 也不可靠

風險：使用者照文件輸入 `/ship` 時，實際執行的是內建版本，它會直接 commit、push、開 PR，**不會**經過模板設計的授權範圍列出、明確路徑 staging 與敏感檔案檢查。

## 修正

- `core/.claude/skills/ship/` → `ship-pr/`（`/ship-pr`），`review/` → `review-changes/`（`/review-changes`）
- 所有規則、文件、skill-evals scenario 改用新名稱（`docs/specs/`、`docs/requirements/` 為歷史紀錄，不改）
- 新增測試 `tests/test_template_structure.py::test_skill_names_do_not_shadow_builtins`：skill 名稱不可與已知的內建 / bundled 指令同名（修正前會失敗，列出 `review`、`ship`）

## 重新驗證

- 依 `manual-verification-guide.md` 重新建立 tmp 專案（舊專案中的 `.claude/skills/ship/` 不會被刪除，但它本來就不會載入；建議重建以免混淆）
- 重跑 M2、M3、M4（改用 `/ship-pr`），之後 M14、M15 改用 `/review-changes`

## 既有使用者專案的升級

已用舊模板產生的專案：把 `.claude/skills/ship/` 改名為 `ship-pr/`、`review/` 改名為 `review-changes/`（並修改 SKILL.md 的 `name:`），以及 CLAUDE.md 中的 `/ship`、`/review` 字樣。
