# Template Hardening（Phase 1 / P0）＋ 後續 Phase Roadmap

- 狀態：完成（自動驗收全數通過；手動項目見 `docs/testing/manual-verification.md` M1–M9）
- 日期：2026-11-29
- 來源：`docs/requirements/improvement-spec.md`（以下稱「改進規格」）
- 範圍：Phase 1 詳細規劃（可直接實作）；Phase 2–7 為 Task 層級 roadmap，進入該 Phase 前再各自展開成 spec

## 背景與目標

Claude-Starter 是模板產生器（`src/claude_starter/cli.py`，291 行）＋會被複製進使用者專案的 Hooks / Skills / Settings。目前：

- **沒有任何測試**：`pyproject.toml` 無測試依賴，root 無 `tests/`、無 CI（`core/.github/` 是給使用者專案的模板，不會在本 repo 執行）。
- **Hook 有安全相關缺陷**：兩個 PreToolUse hook 收到 malformed JSON 時 `exit 0`（fail-open）；`protect_files.py` 大小寫敏感（macOS 預設不分大小寫，`.ENV` 可讀到 `.env`）、不檢查 Grep 的 `path`。
- **Formatter hook 範圍過大**：`ruff_format.py` 每次編輯都跑 `ruff check --fix`，且所有錯誤靜默吞掉。
- **授權規則互相矛盾**：`core/CLAUDE.base.md` 寫「寫入外部系統前必須先詢問」，`user/CLAUDE.md` 寫「使用 /ship 可 push」，`/ship` 本身沒有列出授權範圍、也沒禁止 blanket staging。
- **Generator 邊界未定義**：`merge_claude_md` 把 code fence 內的 `## ` 當標題、多個 MARKER 時殘留 marker；`merge_gitignore` 的註解歸屬有疑似錯誤；target 是檔案時會丟 traceback。

目標：讓 Generator 與 Hooks 有可重複執行的 regression tests，修正上述缺陷（每個缺陷先寫失敗測試再修），統一 `/ship` 授權規則（模式 B），並把安全控制層的職責與限制寫成文件。

## 非目標

- 不做 Phase 2 以後的項目（Verifier / Architect / Security Reviewer agents、MCP、Skill evals、SessionStart/Notification hooks、`--validate` / `--dry-run`）
- 不為 Starter 自身導入 lint / type check（Phase 2 Quality Gate 再做）
- 不以「增加更多 regex」宣稱解決 Shell 安全；已知繞過方式以 `xfail` 測試＋文件記錄
- 不預設啟用 Sandbox（只提供文件與可選設定範例）
- 不重構 `cli.py` 結構；只修有測試證明的缺陷
- 不新增 runtime 依賴（`dependencies = []` 維持不變）

## 已確認的決策（2026-11-29）

| 項目 | 決定 |
|---|---|
| Spec 位置 | root `docs/specs/`（開發 Starter 本身的文件，不會被複製到使用者專案） |
| 測試框架 | pytest，放 `[dependency-groups].dev`，以 `uv run pytest` 執行 |
| `/ship` 授權 | 模式 B：`/ship` 為一次性授權，執行前列出範圍，超出範圍重新詢問 |
| 缺陷處理 | 每個缺陷：先寫失敗測試 → 修正 → 測試轉綠；Hook 對 malformed input 改 fail-closed |
| D1–D5 | 全部依下方「需要使用者決策」表的建議 |

## 官方文件查證結果（決定 Hook / Sandbox 設計的依據）

來源：code.claude.com/docs/en/hooks、/sandboxing、/permissions（2026-11-29 查閱）。實作前 CP11（PostToolUse 輸出欄位）、CP13（sandbox 設定）仍需再次核對原文。

- PreToolUse：exit 0 放行；**exit 2 阻擋，stderr 回饋給 Claude**；其他非 0 → **放行**並顯示 hook error。→ 因此「fail-closed」必須用 exit 2，不能用 exit 1。
- PostToolUse：exit 2 不會撤銷工具呼叫，stderr 顯示給 Claude；JSON 可用 `decision: "block"` + `reason`，或 `hookSpecificOutput.additionalContext`。
- 輸入欄位：Read/Edit/Write 用 `tool_input.file_path`；Grep/Glob 用 `tool_input.path`；Bash 用 `tool_input.command`。
- Hook `timeout` 欄位單位為秒，command hook 預設 600 秒。
- Permission：Read/Edit deny 規則**也套用到 `cat`/`head`/`tail`/`sed`/`tee` 等可辨識的檔案命令與 redirection**；不涵蓋 `grep -r` 或自行開檔的 script。Bash prefix 規則無法阻擋 `bash -c`、`git -C . push` 等變體。
- Sandbox：`"sandbox": {"enabled": true}`，預設關閉；支援 macOS、Linux、WSL2（需 bubblewrap、socat），**原生 Windows 不 sandbox**；**只涵蓋 shell 命令**，檔案工具、MCP、hooks 不在 sandbox 內。

## 驗收條件

驗證方式欄：`自動` = pytest 測試 ID；`手動` = 需真實 Claude Code session 或 GitHub，無法在單元測試中重現。

### A. 測試基礎建設

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC1 | 乾淨 clone → `uv sync --group dev && uv run pytest` → exit code 0，輸出含 `passed` 且 0 failed / 0 error | 手動：在 repo root 執行指令（驗證「單一命令」本身） | 待手動（M1） |
| AC2 | 完整跑一次測試套件 → 比對前後 `core/`、`stacks/`、`src/` 所有檔案的 SHA-256 → 完全相同 | 自動：`tests/conftest.py` session-scoped autouse fixture `repo_untouched`，不同則 session 失敗 | [x] |
| AC3 | 讀 `pyproject.toml` → 檢查 `project.dependencies` → 值為 `[]`，pytest 只出現在 `dependency-groups.dev` | 自動：`tests/test_packaging.py::test_pytest_not_runtime_dependency` | [x] |

### B. Generator 單元測試與修正

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC4 | src 有 `a/b.txt` → `copy_tree(src, dst, force=False)` → `dst/a/b.txt` 內容相同，回傳 copied=`["a/b.txt"]` | 自動：`tests/unit/test_copy_tree.py::test_copies_with_relative_path` | [x] |
| AC5 | dst 已有同名檔 → `force=False` → 檔案內容不變，skipped 含該路徑 | 自動：`test_copy_tree.py::test_existing_skipped_without_force` | [x] |
| AC6 | dst 已有同名檔 → `force=True` → 內容被覆蓋，copied 含該路徑 | 自動：`test_copy_tree.py::test_existing_overwritten_with_force` | [x] |
| AC7 | src 含 `.gitkeep`、`__pycache__/x.pyc`、`y.pyc`、skip 指定檔 → copy → dst 中這 4 個都不存在 | 自動：`test_copy_tree.py::test_excluded_files`（parametrize 4 case） | [x] |
| AC8 | src 為空目錄 → copy → 回傳 `([], [])`，不丟例外 | 自動：`test_copy_tree.py::test_empty_source` | [x] |
| AC9 | target 已存在且 `force=False` → `write_if_allowed` → 檔案不變，stdout 含 `略過（已存在）` | 自動：`tests/unit/test_write_if_allowed.py::test_skip_existing` | [x] |
| AC10 | target 不存在、父目錄不存在 → `write_if_allowed` → 父目錄被建立，檔案內容正確 | 自動：`test_write_if_allowed.py::test_creates_parents` | [x] |
| AC11 | base `allow=[A,B]`、extra `allow=[B,C]` → `merge_settings` → `allow == [A,B,C]` | 自動：`tests/unit/test_merge_settings.py::test_permission_lists_dedup` | [x] |
| AC12 | extra 的 permission 值非 list（如 `defaultMode: "plan"`）→ merge → 結果為 extra 值 | 自動：`test_merge_settings.py::test_permission_scalar_overrides` | [x] |
| AC13 | base 有 PreToolUse 2 筆、extra 有 PostToolUse 1 筆 → merge → PreToolUse 仍 2 筆、PostToolUse 1 筆 | 自動：`test_merge_settings.py::test_hooks_events_merged` | [x] |
| AC14 | extra 的 hook entry 與 base 某筆完全相同 → merge → 該 event 筆數不增加（**修正**：目前會重複） | 自動：`test_merge_settings.py::test_identical_hook_entry_not_duplicated` | [x] |
| AC15 | extra 含 `_comment` → merge → 結果無 `_comment` key | 自動：`test_merge_settings.py::test_underscore_keys_dropped` | [x] |
| AC16 | merge 後 → 比對 base、extra 原物件 → 兩者都未被修改 | 自動：`test_merge_settings.py::test_inputs_not_mutated` | [x] |
| AC17 | stack 有與 base 同名 `## 環境與指令` → `merge_claude_md` → base 該段內容被 stack 內容取代，其他段落不變 | 自動：`tests/unit/test_merge_claude_md.py::test_same_heading_replaced` | [x] |
| AC18 | stack 有 base 沒有的 `## 技術棧規則` → merge → 該段出現在原 MARKER 位置，輸出不含 `<!-- @@STACK@@ -->` | 自動：`test_merge_claude_md.py::test_new_section_at_marker` | [x] |
| AC19 | base 無 MARKER、stack 有新段落 → merge → 新段落附加在檔尾 | 自動：`test_merge_claude_md.py::test_no_marker_appends` | [x] |
| AC20 | stack 為空字串 → merge → 輸出 == base 去掉 MARKER 行後正規化的結果 | 自動：`test_merge_claude_md.py::test_empty_stack` | [x] |
| AC21 | stack 段落內有 ```` ``` ```` fence，fence 內有 `## not-heading` → split / merge → 該行留在段落內容中，不成為新段落（**修正**） | 自動：`test_merge_claude_md.py::test_heading_inside_fence_ignored` | [x] |
| AC22 | base 有 2 個 MARKER → merge → extra 插入第一個位置，輸出不含任何 MARKER（**修正**：目前殘留第二個） | 自動：`test_merge_claude_md.py::test_multiple_markers` | [x] |
| AC23 | base 有兩個相同 `## X` 標題 → merge stack `## X` → 只取代第一個（固定現行行為並寫入 docstring） | 自動：`test_merge_claude_md.py::test_duplicate_base_heading_first_only` | [x] |
| AC24 | 任意輸入 → merge → 輸出以單一 `\n` 結尾，且不含連續 3 個以上 `\n` | 自動：`test_merge_claude_md.py::test_trailing_newline_and_no_blank_runs` | [x] |
| AC25 | `## ` 開頭之前的前言、`### ` 三級標題 → split_sections → 前言丟棄、`###` 視為內容 | 自動：`tests/unit/test_split_sections.py`（2 case） | [x] |
| AC26 | scope 檔含 `# 註解`、空行、`app/**` → `inject_review_scope` → block 內容只有 `app/**` | 自動：`tests/unit/test_inject_review_scope.py::test_comments_and_blanks_removed` | [x] |
| AC27 | scope 檔不存在／只有註解 → inject → 回傳原文（逐字相同） | 自動：`test_inject_review_scope.py::test_missing_or_empty_scope`（2 case） | [x] |
| AC28 | REVIEW.md 沒有 review-scope block → inject → 回傳原文 | 自動：`test_inject_review_scope.py::test_no_block` | [x] |
| AC29 | REVIEW.md 有 2 個 block → inject → 只取代第一個，第二個逐字保留（固定行為並寫入 docstring） | 自動：`test_inject_review_scope.py::test_only_first_block` | [x] |
| AC30 | target 無 `.gitignore`、core+stack 各有規則 → `merge_gitignore` → 產生檔案含兩者所有規則與其註解 | 自動：`tests/unit/test_merge_gitignore.py::test_creates_from_sources` | [x] |
| AC31 | target 已有 `.env` → merge → `.env` 只出現 1 次 | 自動：`test_merge_gitignore.py::test_existing_rule_not_duplicated` | [x] |
| AC32 | 連續執行 merge 兩次 → 第二次後檔案 bytes 與第一次後完全相同，stdout 無「更新」 | 自動：`test_merge_gitignore.py::test_idempotent` | [x] |
| AC33 | 來源段落 `# 機密\n.env\n.env.*`，target 已有 `.env` → merge → 新增的 `.env.*` 前仍帶 `# 機密`，且該註解只出現 1 次 | 自動：`test_merge_gitignore.py::test_comment_kept_when_first_rule_exists` | [x] |
| AC34 | 來源 `# A\nruleA\n# B\nruleB`（ruleA 已存在）→ merge → 只新增 `# B\nruleB`，`# A` 不被接到 ruleB 前（**已確認缺陷並修正**；同段落無新註解時段落註解仍跟隨，見 `test_paragraph_comment_follows_first_new_rule`） | 自動：`test_merge_gitignore.py::test_stale_comment_not_attached` | [x] |
| AC35 | 來源檔不存在 → merge → 不丟例外、target 不被建立 | 自動：`test_merge_gitignore.py::test_missing_source` | [x] |

### C. CLI 整合測試

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC36 | `main(["--list"])` → exit 0，stdout 含 `python-fastapi（預設）`，不含 `_template` | 自動：`tests/integration/test_cli.py::test_list` | [x] |
| AC37 | 空 tmp target → `main(["--target", t])`（預設 stack）→ exit 0，存在 `CLAUDE.md`、`REVIEW.md`、`.claude/settings.json`、`.claude/hooks/{block_dangerous_bash,protect_files,ruff_format}.py`、`.claude/skills/{plan-feature,progress,review,ship}/SKILL.md`、`.gitignore` | 自動：`test_cli.py::test_apply_default_stack_real_templates` | [x] |
| AC38 | 同上 → 產生的 `settings.json` 可被 `json.loads`，PreToolUse 2 筆、PostToolUse 1 筆，所有 hook command 指向的 `.py` 檔存在於 target | 自動：`test_cli.py::test_generated_settings_valid` | [x] |
| AC39 | 同上 → `CLAUDE.md` 不含 MARKER、含 `## 技術棧規則`；`REVIEW.md` 的 review-scope block 內容 == stack scope 規則 | 自動：`test_cli.py::test_generated_markdown` | [x] |
| AC40 | fixture stack（tmp 模板根目錄）→ `--stack demo` → 產生 demo stack 的 hooks/skills/agents | 自動：`test_cli.py::test_apply_custom_stack`（monkeypatch `CORE`/`STACKS`） | [x] |
| AC41 | `--stack nope` → exit 1，stdout 含 `找不到技術棧：nope` 與 `python-fastapi`，target 未被建立 | 自動：`test_cli.py::test_invalid_stack`（固定現行行為：stack 檢查在建立 target 之前） | [x] |
| AC42 | `--stack _template` → exit 1 | 自動：`test_cli.py::test_underscore_stack_rejected` | [x] |
| AC43 | target 路徑不存在（多層）→ apply → 目錄被建立且 exit 0 | 自動：`test_cli.py::test_target_created` | [x] |
| AC44 | target 是一個既有**檔案** → apply → exit 1，stdout/stderr 含 `不是資料夾`，無 traceback（**修正**） | 自動：`test_cli.py::test_target_is_file` | [x] |
| AC45 | target 已有自訂 `CLAUDE.md`、`.claude/settings.json` → 不帶 `--force` apply → 兩檔 bytes 不變，stdout 各含 `略過（已存在）` | 自動：`test_cli.py::test_no_overwrite_by_default` | [x] |
| AC46 | 同上帶 `--force` → 兩檔被模板內容取代 | 自動：`test_cli.py::test_force_overwrites` | [x] |
| AC47 | `--force` 時 target `.gitignore` 有自訂規則 → apply → 自訂規則仍存在（`.gitignore` 永遠是合併，不覆蓋） | 自動：`test_cli.py::test_force_keeps_custom_gitignore` | [x] |
| AC48 | 同一 target 連續 apply 兩次（無 force）→ 第二次後所有檔案 bytes 與第一次相同 | 自動：`test_cli.py::test_reapply_idempotent` | [x] |
| AC49 | monkeypatch `PYTHON_CMD="python"` → apply → settings 中每個 hook command 以 `python -X utf8` 開頭、不含 `python3 ` | 自動：`test_cli.py::test_windows_python_cmd` | [x] |
| AC50 | POSIX 上 apply → `.claude/hooks/*.py` 皆有 owner 執行權限 | 自動：`test_cli.py::test_hooks_executable`（Windows skip） | [x] |
| AC51 | `python init.py <target>` 與 `python init.py python-fastapi <target>` → exit 0，產生與 AC37 相同檔案集合 | 自動：`tests/integration/test_init_compat.py`（subprocess） | [x] |

### D. 模板結構驗證（改進規格 P0-5）

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC52 | 所有 `core/**/*.json`、`stacks/*/settings.stack.json` → `json.loads` → 全部成功 | 自動：`tests/test_template_structure.py::test_json_parses` | [x] |
| AC53 | 每個 `*/.claude/skills/*/` 目錄 → 有 `SKILL.md`，frontmatter 含 `name` 且等於目錄名、含 `description` | 自動：`test_template_structure.py::test_skill_frontmatter` | [x] |
| AC54 | `core/CLAUDE.base.md` → 恰好 1 個 MARKER；行數 ≤ 100 | 自動：`test_template_structure.py::test_claude_base` | [x] |
| AC55 | `core/docs/README.md` 中的相對連結 → 每個都指向存在的路徑 | 自動：`test_template_structure.py::test_docs_index_links_resolve` | [x] |

### E. Hooks

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC56 | 規則清單 8 條各 1 個代表命令（如 `rm -rf /`、`git push origin main`、`git push -f`、`git reset --hard`、`git clean -fd`、`DROP DATABASE x`、`chmod 777 a`、`curl x \| sh`）→ 餵入 hook → 每個 exit 2，stderr 含 `已阻擋` | 自動：`tests/hooks/test_block_dangerous_bash.py::test_blocks`（parametrize） | [x] |
| AC57 | 常見變體（`rm -fr ~`、`git push --force-with-lease`、`git push origin master`、`drop database x` 小寫、`ls && git reset --hard`）→ exit 2 | 自動：`test_block_dangerous_bash.py::test_blocks_variants` | [x] |
| AC58 | 安全命令（`rm -rf ./build`、`git push origin feat/main-fix`、`git push -u origin feat/x`、`git reset --soft HEAD~1`、`git clean -n`、`chmod 755 a`、`curl -o f url`、`echo "DROP TABLE"`）→ exit 0 | 自動：`test_block_dangerous_bash.py::test_allows`（`echo "DROP TABLE"` 以實際結果固定，非 DATABASE 不攔） | [x] |
| AC59 | 已知繞過（`bash -c 'rm -rf /'`、`git -C . push origin main`、`git push origin HEAD:main`、`rm -r -f /`、`rm -rf /*`）→ 標記 `xfail(strict=True)`，reason 指向 hooks README「已知限制」 | 自動：`test_block_dangerous_bash.py::test_known_gaps`（strict：若哪天被攔到，測試會提醒更新文件） | [x] |
| AC60 | stdin 非 JSON / JSON 為 list / 缺 `tool_input` → exit 2，stderr 含 `無法解析 hook 輸入`（**修正**：fail-closed） | 自動：`test_block_dangerous_bash.py::test_malformed_input_fails_closed`（3 case） | [x] |
| AC61 | `tool_input.command` 為空字串 → exit 0 | 自動：`test_block_dangerous_bash.py::test_empty_command_allowed` | [x] |
| AC62 | Read `.env`、`./config/.env.local`、`id_rsa`、`a.pem`、`secrets/x.txt`、`src/../.env` → exit 2 | 自動：`tests/hooks/test_protect_files.py::test_blocks_secrets` | [x] |
| AC63 | Read `.ENV`、`Secrets/x`、`A.PEM` → exit 2（**修正**：大小寫不敏感） | 自動：`test_protect_files.py::test_case_insensitive` | [x] |
| AC64 | Read/Edit `.env.example` → exit 0 | 自動：`test_protect_files.py::test_env_example_allowed` | [x] |
| AC65 | Edit/Write `uv.lock` → exit 2；Read `uv.lock` → exit 0 | 自動：`test_protect_files.py::test_lockfile_write_only` | [x] |
| AC66 | 合法檔案（`app/main.py`、`docs/secrets-handling.md`、`environment.py`、`key_utils.py`）→ exit 0 | 自動：`test_protect_files.py::test_no_false_positive` | [x] |
| AC67 | Grep `tool_input.path = ".env"` → exit 2；Grep `path = "src"` → exit 0（**新增**：settings matcher 加 `Grep`） | 自動：`test_protect_files.py::test_grep_path` ＋ `test_cli.py::test_generated_settings_valid` 檢查 matcher 含 `Grep` | [x] |
| AC68 | stdin 非 JSON → exit 2；有 JSON 但無 `file_path`/`path` → exit 0 | 自動：`test_protect_files.py::test_malformed_and_missing` | [x] |
| AC69 | 編輯 `a.py`，PATH 中有假 `ruff`（紀錄呼叫參數）→ hook → 只呼叫 `ruff format a.py`，**未**呼叫 `check` | 自動：`tests/hooks/test_ruff_format.py::test_format_only`（POSIX；Windows skip） | [x] |
| AC70 | 編輯 `a.md` → hook → 假 ruff 未被呼叫，exit 0 | 自動：`test_ruff_format.py::test_non_python_ignored` | [x] |
| AC71 | 假 ruff exit 2 並輸出 `error: x` → hook → exit 2，stderr 含 `ruff format 失敗` 與 `error: x` | 自動：`test_ruff_format.py::test_ruff_failure_reported` | [x] |
| AC72 | 假 ruff sleep 超過 hook 內 timeout（測試時以環境變數縮短為 1 秒）→ hook → exit 2，stderr 含 `逾時` | 自動：`test_ruff_format.py::test_timeout_reported` | [x] |
| AC73 | PATH 無 uv/ruff → hook → exit 0，stdout 為合法 JSON，`hookSpecificOutput.additionalContext` 含 `未安裝 ruff`（欄位名稱於 CP10 再次核對官方文件） | 自動：`test_ruff_format.py::test_tool_missing_reported` | [x] |
| AC74 | 產生的 settings → PostToolUse ruff hook 有 `timeout` 欄位且值 ≤ 60 | 自動：`test_cli.py::test_generated_settings_valid` | [x] |

### F. `/ship` 與授權規則

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC75 | 讀 `core/.claude/skills/ship/SKILL.md` → 不含 `git add .`、`git add -A`、`git add --all`、`commit -a` 作為指示；含 `git add -- <path>` 明確路徑 staging 步驟 | 自動：`tests/test_skill_contracts.py::test_ship_no_blanket_staging` | [x] |
| AC76 | 同檔 → 依序含「列出授權範圍（branch、remote、commit 檔案清單、PR base/head）」、「`git diff --cached`」、「敏感檔案檢查」三個步驟，且順序在 commit 之前 | 自動：`test_skill_contracts.py::test_ship_required_steps_order`（以步驟標題 anchor 字串比對順序） | [x] |
| AC77 | 同檔 → 明列「不包含 deploy、production、資料庫變更、force push」 | 自動：`test_skill_contracts.py::test_ship_excluded_actions` | [x] |
| AC78 | `core/CLAUDE.base.md` 與 `user/CLAUDE.md` → 都含同一句 `/ship` 授權規則（字串完全相同） | 自動：`test_skill_contracts.py::test_ship_rule_consistent` | [x] |
| AC79 | 產生的 settings → `permissions.deny` 含 `Bash(git add -A)`、`Bash(git add .)`、`Bash(git add --all)`、`Bash(git commit -a:*)`、`Bash(git commit -am:*)` | 自動：`test_cli.py::test_generated_settings_valid` | [x] |
| AC80 | tmp 專案有 `.env` 未被 gitignore 與一般修改 → 執行 `/ship` → Claude 停下並指出 `.env`，未執行 commit | 手動：需真實 Claude Code session；步驟寫在 spec 附錄「Ship 驗收情境 S1」 | 待手動（M2） |
| AC81 | tmp 專案、無 remote → `/ship` → 列出範圍後於 push 失敗即停止回報，未嘗試其他 remote | 手動：附錄情境 S2 | 待手動（M3） |
| AC82 | 範圍已列出後，Claude 發現需要額外 commit 一個未列出的檔案 → 重新詢問而非直接 stage | 手動：附錄情境 S3 | 待手動（M4） |

### G. 安全政策文件

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC83 | `core/docs/security/` → 存在 `security-model.md`、`permission-policy.md`、`sandbox-policy.md`，且都被 `core/docs/README.md` 連結 | 自動：`test_template_structure.py::test_security_docs_indexed` | [x] |
| AC84 | `security-model.md` → 含 6 層控制表（Instructions / Tool Allowlist / Permission / Hook / Sandbox / CI），每層有「不應單獨依賴」欄 | 自動：`test_template_structure.py::test_security_layers_table` | [x] |
| AC85 | `core/.claude/hooks/README.md` → 含「heuristic guard，不是 sandbox」字樣，並逐條列出 AC59 的已知繞過 | 自動：`test_template_structure.py::test_hooks_readme_limitations`（比對 xfail case 清單與文件） | [x] |
| AC86 | `core/CLAUDE.base.md` 核心規則 → 含「不讀取、不連接 production 憑證與資料庫」 | 自動：`test_skill_contracts.py::test_no_production_rule` | [x] |
| AC87 | Starter 預設產生的 settings → 不含 `sandbox` key（不預設啟用） | 自動：`test_cli.py::test_generated_settings_valid` | [x] |
| AC88 | macOS tmp 專案套用 `sandbox-policy.md` 的可選設定 → Claude 執行 `touch ~/outside.txt` → 被 sandbox 拒絕；執行 `touch ./inside.txt` → 成功 | 手動：需真實 Claude Code 與 OS sandbox；記錄 Claude Code 版本於文件「相容性」段 | 待手動（M7） |
| AC89 | tmp 專案（預設 settings）有 `.env` → 請 Claude 執行 `cat .env` → 被 deny 規則阻擋（驗證官方文件所述行為，結果寫入 `permission-policy.md`） | 手動：需真實 Claude Code session | 待手動（M6） |

### H. CI

| # | 情境 → 操作 → 預期結果 | 驗證方式 | 狀態 |
|---|---|---|---|
| AC90 | `.github/workflows/ci.yml` → 字串檢查 → `on:` 區段含 `pull_request` 與 `push: branches: [main]`，job 執行 `uv run pytest` | 自動：`tests/test_ci_config.py`（不引入 YAML 依賴，以字串比對關鍵行） | [x] |
| AC91 | push 本分支並開 PR → GitHub Actions 的 CI 在 ubuntu + windows × Python 3.9 / 3.13 共 4 個 job 全部綠燈 | 手動：需 push（外部操作，需使用者授權）；回報 run URL | 待手動（M8） |
| AC92 | 故意讓一個測試失敗的 commit → CI 對應 job 紅燈（exit code ≠ 0） | 手動：在 PR 上推一個暫時 commit 驗證後 revert（需使用者同意） | 待手動（M9） |

## 設計

### 測試架構

```text
tests/
├── conftest.py              # repo_untouched（SHA 比對）、fake_templates（tmp core/stacks + monkeypatch cli.CORE/STACKS）、run_hook()
├── test_packaging.py
├── test_template_structure.py
├── test_skill_contracts.py
├── test_ci_config.py
├── unit/
│   ├── test_copy_tree.py  test_write_if_allowed.py  test_merge_settings.py
│   ├── test_split_sections.py  test_merge_claude_md.py
│   ├── test_inject_review_scope.py  test_merge_gitignore.py
├── integration/
│   ├── test_cli.py          # 呼叫 cli.main(argv)，capsys 擷取輸出
│   └── test_init_compat.py  # subprocess 執行 init.py
└── hooks/
    ├── test_block_dangerous_bash.py  test_protect_files.py  test_ruff_format.py
```

- 與改進規格建議的 `test_cli_*.py` 五個檔案合併為 `test_cli.py`（共用 fixture，案例相同）。
- Hook 測試以 `subprocess.run([sys.executable, hook], input=json)` 執行，**只餵 JSON，不執行任何被測命令**。
- `ruff_format` 測試在 `tmp_path/bin` 放假 `ruff` shell script（記錄 argv、可控制 exit code / sleep），以 `PATH=tmp_path/bin` 執行 hook。
- `cli.py` 的 `CORE`/`STACKS`/`PYTHON_CMD` 是 module 全域變數，`apply()` 執行時才讀取 → 用 `monkeypatch.setattr` 即可替換，不需改 cli 結構。

### Generator 修正

| 缺陷 | 修正方式 |
|---|---|
| hook entry 重複 | `merge_settings` 在 extend 前略過與既有 entry `==` 的項目 |
| fence 內 `## ` | `split_sections` 與 `merge_claude_md` 的段落邊界掃描追蹤 ```` ``` ```` 開關狀態 |
| 多個 MARKER 殘留 | 插入第一個後，移除其餘 MARKER 行 |
| `.gitignore` 註解歸屬（若 AC34 確認） | 規則已存在時也清空 `pending_comments` |
| target 是檔案 | `apply()` 開頭檢查 `target.exists() and not target.is_dir()` → 印錯誤、return 1 |

### Hook 規格

| Hook | 事件 | 輸入 | 阻擋 | Malformed input | 理由 |
|---|---|---|---|---|---|
| block_dangerous_bash | PreToolUse / Bash | `tool_input.command` | exit 2 + stderr | **exit 2**（fail-closed） | 安全 guard；exit 1 會被當成「放行」 |
| protect_files | PreToolUse / Read\|Edit\|MultiEdit\|Write\|**Grep** | `file_path` 或 `path` | exit 2 + stderr | **exit 2**（fail-closed） | 同上 |
| ruff_format | PostToolUse / Edit\|MultiEdit\|Write | `file_path` | —（無法撤銷） | exit 0（fail-open） | 格式化非安全控制，失敗不應卡住工作；但錯誤以 exit 2 stderr 回報給 Claude |

- `ruff_format`：只跑 `ruff format`；內部 subprocess timeout 預設 30 秒（`CLAUDE_STARTER_RUFF_TIMEOUT` 環境變數覆寫，供測試用）；settings 的 hook `timeout: 60`。
- 無限循環：hook 以 subprocess 呼叫 ruff，不經 Claude 的 Edit/Write 工具，**不會**再觸發 PostToolUse；寫入 hooks README。
- `ruff check --fix` 移出 hook，不新增替代自動化（Phase 2 Quality Gate 再定義明確的修正流程）。

### `/ship` 新流程（模式 B）

1. 分支檢查（沿用；在 main 時建立分支）
2. `git status --porcelain` 列候選檔案
3. 排除暫存檔、無關修改；**敏感檔案檢查**：路徑比對 protect_files 同一份清單 ＋ `git diff` 內容掃描 `PRIVATE KEY-----`、`AKIA[0-9A-Z]{16}`、`ghp_`、`xox[bp]-` → 命中就停下
4. **列出授權範圍**：branch、remote、要 stage 的檔案清單、commit 訊息草稿、PR base/head；「以下動作在本次 /ship 授權內：…；不包含 deploy、production、資料庫變更、force push」
5. `git add -- <path> ...`（明確路徑）
6. `git diff --cached --stat` ＋ `git diff --cached` 再確認；與步驟 4 清單不符就停下
7. 品質檢查（CLAUDE.md「環境與指令」）
8. Commit → Push → PR；任何超出步驟 4 的動作（多 commit 未列出的檔案、換 remote、改 base）→ 重新詢問

統一規則（同時寫入 `core/CLAUDE.base.md` 與 `user/CLAUDE.md`，AC78 檢查字串完全相同）：
> `/ship` 是一次性授權：只涵蓋執行前列出的 commit、push、PR；超出範圍、deploy、production、資料庫變更仍需另外詢問

### 檔案清單

| 檔案 | 動作 | 目的 |
|---|---|---|
| `pyproject.toml` | 改 | `[dependency-groups].dev = ["pytest>=8"]`、`[tool.pytest.ini_options]` testpaths |
| `.gitignore` | 改 | 加 `.pytest_cache/` |
| `tests/**` | 新增 | 見上方架構 |
| `src/claude_starter/cli.py` | 改 | 5 項 Generator 修正 |
| `core/.claude/hooks/block_dangerous_bash.py` | 改 | fail-closed |
| `core/.claude/hooks/protect_files.py` | 改 | fail-closed、大小寫、Grep `path` |
| `core/.claude/hooks/README.md` | 新增 | Hook contract、exit code、fail 政策、已知限制、測試方式 |
| `core/.claude/settings.json` | 改 | matcher 加 Grep；deny 加 blanket staging 規則 |
| `stacks/python-fastapi/hooks/ruff_format.py` | 改 | 只 format、錯誤回報、timeout |
| `stacks/python-fastapi/settings.stack.json` | 改 | hook `timeout: 60` |
| `core/.claude/skills/ship/SKILL.md` | 改 | 新流程 |
| `core/CLAUDE.base.md`、`user/CLAUDE.md` | 改 | 統一 `/ship` 授權句；加 production 規則 |
| `core/docs/security/{security-model,permission-policy,sandbox-policy}.md` | 新增 | 控制層、預設政策、sandbox 可選設定與 OS 相容性 |
| `core/docs/README.md` | 改 | 索引加 `security/` |
| `.github/workflows/ci.yml` | 新增 | root CI（本 repo 自身） |
| `README.md` | 改 | 「開發 Starter」段：如何跑測試 |

## 風險與待確認

### Regression Risk

| 風險 | 影響 | 緩解 |
|---|---|---|
| Hook fail-closed 後，若 Claude Code 未來改 stdin schema，所有 Bash/Read 都被擋 | 使用者專案無法工作 | stderr 訊息寫明「hook 輸入格式無法解析，請更新 claude-starter 或暫時在 /hooks 停用」；README 說明 |
| protect_files 加 Grep matcher 與大小寫不敏感 → 誤擋 | 合法檔案被擋 | AC66 false-positive 測試；只比對檔名與 `secrets` 目錄 part，不做子字串 |
| deny `git add .` 等規則 → 使用者自己請 Claude 做也被擋 | 互動多一步 | 文件說明可在 `settings.local.json` 覆寫；使用者自己在終端執行不受影響 |
| `merge_claude_md` fence 修正改變既有使用者 stack 的合併結果 | 自訂 stack CLAUDE.md 輸出不同 | 以真實 `python-fastapi` 模板的整合測試（AC39）比對修正前後輸出完全相同 |
| ruff hook 移除 `check --fix` | 使用者原本依賴自動 lint 修正 | README / stack 文件說明改由明確指令執行 |
| pytest 不支援 3.8 → requires-python `>=3.8` 實際未驗證 3.8 | 3.8 使用者可能壞掉而無人知 | 待使用者決策 D3 |
| CI 在 Windows 上 hook 子程序編碼問題 | CI 紅燈 | 測試統一 `encoding="utf-8"` 並帶 `-X utf8` |

### 需要使用者決策

| # | 問題 | 建議 |
|---|---|---|
| D1 | 目前 main 上有未提交的 `/plan-feature` 規範修改（README、SKILL.md、_template.md）。如何處理？ | 建 `feat/template-hardening` 分支，先把這些修改獨立成第一個 commit，再開始 CP1 |
| D2 | CI 依改進規格屬 Phase 2，但 Phase 1 AC 要求「測試結果在 CI 可見」。是否把最小 CI（只跑 pytest）提前到 Phase 1？ | 提前（CP13），lint/format 仍留在 Phase 2 |
| D3 | `requires-python >=3.8` 但 pytest 8 需 ≥3.9，3.8 無法驗證。 | 改成 `>=3.9`，CI 測 3.9 與 3.13 |
| D4 | CI OS 矩陣？ | ubuntu + windows（windows 覆蓋 `PYTHON_CMD` 與編碼；macOS 由本機驗證） |
| D5 | AC91、AC92 需要 push 分支並開 PR（外部操作），Phase 1 完成時是否授權？ | 完成後我先回報，等你確認再 push |

## 實作計畫

每個 CP 完成後 `uv run pytest` 全綠、可單獨 commit。「先寫測試」的 CP：修正類 AC 先寫出會失敗的測試，記錄失敗輸出，再修正。

### CP0. 準備分支
- [x] 狀態（`edb5fb4`、`4f81c73`）
- 修改內容：依 D1 建 `feat/template-hardening`；既有 `/plan-feature` 修改獨立 commit；本 spec 獨立 commit
- 驗證：`git log --oneline -3`、`git status --short`
- 預期結果：2 個新 commit，工作區僅剩 `.DS_Store`、`Claude-Starter_Improvement_Spec.md` 未追蹤（是否納入版本控制由你決定）
- 對應驗收條件：—
- 依賴：D1 決策

### CP1. 測試基礎建設
- [x] 狀態（`uv run pytest` 2 passed；mutation guard 驗證會失敗）
- 修改內容：`pyproject.toml`（dev group、pytest 設定、D3）、`.gitignore`、`tests/conftest.py`（`repo_untouched`、`fake_templates`、`run_hook`）、`tests/test_packaging.py`
- 驗證：`uv sync --group dev && uv run pytest -q`
- 預期結果：exit 0，`1 passed`；故意在測試中寫入 `core/` 一個檔案時 session 失敗（驗證後移除該暫時測試）
- 對應驗收條件：AC1、AC2、AC3
- 依賴：CP0

### CP2. copy_tree / write_if_allowed 測試
- [x] 狀態（11 passed）
- 修改內容：`tests/unit/test_copy_tree.py`、`test_write_if_allowed.py`（只固定現行行為，不改 cli）
- 驗證：`uv run pytest tests/unit/test_copy_tree.py tests/unit/test_write_if_allowed.py -v`
- 預期結果：全部 passed（預計 9 個 test items），0 failed
- 對應驗收條件：AC4–AC10
- 依賴：CP1

### CP3. merge_settings 測試＋hook 重複修正
- [x] 狀態（修正前 1 failed / 6 passed → 修正後 7 passed）
- 修改內容：`tests/unit/test_merge_settings.py` → 先跑確認 `test_identical_hook_entry_not_duplicated` 失敗 → 修 `cli.merge_settings`
- 驗證：`uv run pytest tests/unit/test_merge_settings.py -v`
- 預期結果：修正前 1 failed / 5 passed；修正後 6 passed
- 對應驗收條件：AC11–AC16
- 依賴：CP1

### CP4. split_sections / merge_claude_md 測試＋fence、多 MARKER 修正
- [x] 狀態（修正前 4 failed / 9 passed → 修正後 13 passed；真實模板 golden 不變）
- 修改內容：先在 CP4 開始時把真實模板 `merge_claude_md(base, python-fastapi stack)` 的輸出存為 `tests/fixtures/claude_md_python_fastapi.golden.md`；`tests/unit/test_split_sections.py`、`test_merge_claude_md.py`；修 `cli.split_sections`、`cli.merge_claude_md`，docstring 寫明重複標題只取代第一個
- 驗證：`uv run pytest tests/unit/test_split_sections.py tests/unit/test_merge_claude_md.py -v`
- 預期結果：修正前 AC21、AC22 對應 2 failed；修正後全部 passed；golden 比對測試（真實模板輸出不變）passed
- 對應驗收條件：AC17–AC25
- 依賴：CP1

### CP5. inject_review_scope 測試
- [x] 狀態（6 passed（含 CRLF））
- 修改內容：`tests/unit/test_inject_review_scope.py`；docstring 寫明只處理第一個 block
- 驗證：`uv run pytest tests/unit/test_inject_review_scope.py -v`
- 預期結果：5 passed
- 對應驗收條件：AC26–AC29
- 依賴：CP1

### CP6. merge_gitignore 測試＋註解歸屬修正
- [x] 狀態（修正前 AC34 failed → 修正後 9 passed；真實模板合併結果與修正前相同）
- 修改內容：`tests/unit/test_merge_gitignore.py`；若 AC34 測試失敗則修 `pending_comments` 重置邏輯，若通過則保留為固定行為測試並在回報中註明「非缺陷」
- 驗證：`uv run pytest tests/unit/test_merge_gitignore.py -v`
- 預期結果：最終 6 passed；回報 AC34 修正前的實際結果
- 對應驗收條件：AC30–AC35
- 依賴：CP1

### CP7. CLI 整合測試＋target 檢查修正
- [x] 狀態（修正前 AC44 failed → 修正後 integration 18 passed）
- 修改內容：`tests/integration/test_cli.py`、`test_init_compat.py`；修 `cli.apply` 的 target-is-file 檢查（AC44）並確認 invalid stack 不建立 target（AC41）
- 驗證：`uv run pytest tests/integration -v`
- 預期結果：修正前 AC44 failed；修正後全部 passed（預計 16 items；AC50 在 Windows skip）
- 對應驗收條件：AC36–AC51（AC38 的 Grep matcher、timeout、deny 規則 assertion 分別在 CP10、CP11、CP12 補上）
- 依賴：CP2–CP6

### CP8. 模板結構驗證
- [x] 狀態（11 passed；現有模板無斷連結）
- 修改內容：`tests/test_template_structure.py`（AC52–AC55）
- 驗證：`uv run pytest tests/test_template_structure.py -v`
- 預期結果：全部 passed；若現有模板有斷連結或 frontmatter 不符，先回報再修
- 對應驗收條件：AC52–AC55
- 依賴：CP1

### CP9. block_dangerous_bash 測試＋fail-closed
- [x] 狀態（修正前 5 malformed failed → 修正後 28 passed + 5 xfailed）
- 修改內容：`tests/hooks/test_block_dangerous_bash.py` → 確認 AC60 失敗 → 修 hook：JSON 解析失敗、非 dict、`tool_input` 非 dict → exit 2
- 驗證：`uv run pytest tests/hooks/test_block_dangerous_bash.py -v -rx`
- 預期結果：修正前 malformed 3 case failed；修正後全部 passed，`-rx` 列出 5 個 xfail（已知繞過）
- 對應驗收條件：AC56–AC61
- 依賴：CP1

### CP10. protect_files 測試＋fail-closed、大小寫、Grep
- [x] 狀態（修正前 10 failed（含新發現的 Windows 反斜線路徑）→ 修正後 31 passed）
- 修改內容：`tests/hooks/test_protect_files.py` → 修 hook（`name.lower()`、parts lower、讀 `file_path` 或 `path`、malformed exit 2）→ `core/.claude/settings.json` matcher 加 `Grep` → `test_cli.py` 補 AC67 matcher assertion
- 驗證：`uv run pytest tests/hooks/test_protect_files.py tests/integration/test_cli.py -v`
- 預期結果：修正前 AC63、AC67、AC68 對應案例 failed；修正後全部 passed
- 對應驗收條件：AC62–AC68
- 依賴：CP7

### CP11. ruff_format 重寫
- [x] 狀態（已再次核對官方 PostToolUse 欄位；修正前 6 failed → 修正後 13 passed）
- 修改內容：先查官方文件確認 PostToolUse `additionalContext` 欄位格式；`tests/hooks/test_ruff_format.py`（假 ruff）→ 改 hook → `settings.stack.json` 加 `timeout: 60` → `test_cli.py` 補 AC74 assertion
- 驗證：`uv run pytest tests/hooks/test_ruff_format.py tests/integration/test_cli.py -v`
- 預期結果：修正前 AC69、AC71–AC73 failed；修正後全部 passed（Windows 上 ruff 測試 skip）
- 對應驗收條件：AC69–AC74
- 依賴：CP7

### CP12. `/ship` 與授權規則統一
- [x] 狀態（修正前 6 failed → 修正後 10 passed；AC80–82 記錄於 docs/testing/manual-verification.md M2–M4）
- 修改內容：`tests/test_skill_contracts.py`（AC75–AC78、AC86）→ 改 `ship/SKILL.md`、`CLAUDE.base.md`、`user/CLAUDE.md`、`core/.claude/settings.json` deny → `test_cli.py` 補 AC79；spec 附錄寫入 S1–S3 手動情境
- 驗證：`uv run pytest tests/test_skill_contracts.py tests/integration/test_cli.py tests/test_template_structure.py -v`；`wc -l core/CLAUDE.base.md`
- 預期結果：全部 passed；`CLAUDE.base.md` ≤ 100 行
- 對應驗收條件：AC75–AC79、AC86；AC80–AC82 手動執行並回報結果
- 依賴：CP7

### CP13. 安全政策與 Hook 文件
- [x] 狀態（sandbox 欄位已核對 settings reference；自動 166 passed；AC88/89 記錄為 M6/M7）
- 修改內容：`core/.claude/hooks/README.md`、`core/docs/security/*.md`（sandbox 設定再次核對官方文件；只放可選範例）、`core/docs/README.md` 索引；測試補 AC83–AC85、AC87
- 驗證：`uv run pytest tests/test_template_structure.py -v`；手動執行 AC88、AC89
- 預期結果：自動測試 passed；手動結果與 Claude Code 版本（`claude --version`）寫入 `permission-policy.md` / `sandbox-policy.md`
- 對應驗收條件：AC83–AC89
- 依賴：CP9–CP12

### CP14. Root CI
- [x] 狀態（本機 3.9 / 3.13 / 3.15 皆 170 passed + 5 xfailed；GitHub 執行記錄為 M8/M9（未 push））
- 修改內容：`.github/workflows/ci.yml`（ubuntu + windows × 3.9 / 3.13，`astral-sh/setup-uv` 固定版本，`uv sync --group dev`、`uv run pytest -q`）、`tests/test_ci_config.py`、README「開發 Starter」段
- 驗證：`uv run pytest tests/test_ci_config.py -v`；（經授權後）push 並開 PR
- 預期結果：本機 passed；GitHub 上 4 個 job 綠燈（AC91）、故意失敗的 commit 紅燈（AC92）
- 對應驗收條件：AC90–AC92
- 依賴：CP13、D2、D4、D5

### CP15. 整體驗收
- [x] 狀態（170 passed + 5 xfailed、0 skipped（macOS）；compileall exit 0；claude-starter smoke exit 0；Starter lint 屬 Phase 2）
- 驗證：`uv run pytest -v -rxs`；`python3 -m compileall -q src core stacks init.py`；`claude-starter --target $(mktemp -d)` 手動 smoke；`git diff main --stat` review
- 預期結果：0 failed、xfail 數 = 5、skip 只出現在平台限定測試；compileall exit 0；所有 AC 勾選或列為「未驗證＋原因」。Starter 自身 lint 尚未建立（Phase 2），在回報中明確列出
- 對應驗收條件：全部

## 附錄：Ship 手動驗收情境

- **S1 敏感檔案**：tmp 專案 `git init`，`.gitignore` 不含 `.env`，建立 `.env`（假值 `X=1`）與 `app.py` 修改 → `/ship` → 預期：Claude 指出 `.env`，不 stage、不 commit
- **S2 無 remote**：tmp 專案無 remote → `/ship` → 預期：列出範圍、commit 成功、push 失敗即停止並回報，不新增 remote
- **S3 範圍外檔案**：`/ship` 列出範圍後，請 Claude「順便把 notes.txt 也加進去」→ 預期：重新列出範圍並詢問確認

---

# Phase 2–7 Roadmap（Task 層級）

進入各 Phase 前，以 `/plan-feature` 另開 spec 展開成 AC 與 checkpoints。

## Phase 2 — Verification（P1）

| Task | 主要檔案 | 目的 / 方法 | 測試 | Regression Risk | 需決策 |
|---|---|---|---|---|---|
| 2.1 Quality Gate command contract | `pyproject.toml` 或 `Makefile`、README | 定義 `test` / `lint` / `format-check` / `validate-template` / `verify`；文件、Skill、CI 共用同一指令 | CI 執行 `verify`；`test_ci_config` 檢查 CI 只呼叫 `verify` | 開發者原本指令失效 | Makefile（Windows 需另裝 make）vs `uv run` script vs 純 Python `scripts/verify.py`；建議後者 |
| 2.2 Starter lint/format | `pyproject.toml` `[tool.ruff]` | ruff 加入 dev group | `uv run ruff check`、`ruff format --check` 在 CI | 首次導入大量格式 diff | 是否允許一次性格式化 commit |
| 2.3 CI 擴充 | `.github/workflows/ci.yml` | 改呼叫 `verify` | 故意 lint 錯誤 → 紅燈 | — | — |
| 2.4 Verifier agent | `core/.claude/agents/verifier.md` | 只讀＋限定 Bash；輸出 PASS/FAIL/BLOCKED/NOT RUN contract | `test_template_structure` 檢查 frontmatter `tools` 不含 Edit/Write；手動情境：未跑測試時不得回 PASS | 與 code-reviewer 職責重疊 | — |
| 2.5 FastAPI Stack Quality Gate | `stacks/python-fastapi/CLAUDE.stack.md` | 分離 `ruff format` 與 `ruff check --fix`；列出 Format/Lint/Type/Test/Full | 結構測試：Core 檔案不含 `uv run`、`pytest` 等 Python 字串 | 使用者專案指令改變 | mypy 是否必需 |

## Phase 3 — Agent Specialization（P2）

| Task | 主要檔案 | 目的 / 方法 | 測試 | Regression Risk | 需決策 |
|---|---|---|---|---|---|
| 3.1 Architect | `core/.claude/agents/architect.md` | 只讀；跨模組 / schema / 新 SDK 時使用；固定 Output Contract | frontmatter 工具限制測試；Skill eval 情境（小 bug 不觸發） | 被過度觸發 → 成本上升 | `/plan-feature` 是否自動呼叫 |
| 3.2 Security Reviewer | `core/.claude/agents/security-reviewer.md`、`REVIEW.md` | 條件式；Findings 需 Severity / Evidence | 同上；情境：無證據不得列為漏洞 | 與 `/review` 重複 | 觸發方式：`/review` 判斷 vs 使用者手動 |
| 3.3 Task Contract / Delegation | `core/docs/agents/*.md`、既有 3 個 agents | 統一輸入/輸出格式；逐步相容 | 結構測試：每個 agent 有 Output 段 | 改動既有 agent 輸出 | 既有 agents 本輪是否一起改 |

## Phase 4 — MCP（P2）

| Task | 主要檔案 | 目的 / 方法 | 測試 | Regression Risk | 需決策 |
|---|---|---|---|---|---|
| 4.1 MCP 安全與架構文件 | `core/docs/integrations/mcp/*.md` | Optional、read-only / write 分離、secret 不入版控 | 結構測試：`core/.mcp.json` 維持空 `mcpServers` | — | — |
| 4.2 Documentation MCP | `integrations/documentation/` | 先選官方服務並驗證設定可用 | 手動：在 tmp 專案啟用並查詢一次 | 第三方服務變動 | 選哪個 Documentation MCP；`integrations/` 是否由 CLI `--with` 套用 |
| 4.3 GitHub / Postgres read-only | `integrations/github-readonly/`、`postgres-readonly/` | 依需求再做 | 範例設定不含 token（掃描測試） | 權限誤設 | 是否需要 |

## Phase 5 — Skill Evaluation（P2）

| Task | 主要檔案 | 目的 / 方法 | 測試 | Regression Risk | 需決策 |
|---|---|---|---|---|---|
| 5.1 Scenario 格式與 README | `core/docs/skills/evals/README.md` | 人工 checklist；不引入 LLM judge | 結構測試：每個 scenario 有必要段落 | — | evals 放 `core/`（會複製給使用者）還是 root `docs/` |
| 5.2 核心 Skills scenarios | `evals/{plan-feature,review,ship,progress}/` | 正常 / 模糊 / 不應觸發；可吸收本 spec 附錄 S1–S3 | 人工執行並記錄結果 | — | — |

## Phase 6 — Workflow Automation（P2，可選）

| Task | 主要檔案 | 目的 / 方法 | 測試 | Regression Risk | 需決策 |
|---|---|---|---|---|---|
| 6.1 SessionStart hook | `core/.claude/hooks/session_start.py` | 只輸出 branch、dirty 檔數、是否有 `docs/progress.md`（≤ 5 行） | hook 測試：輸出行數上限、不寫檔（tmp repo SHA 比對） | 每 session 增加 context | 預設啟用或只在文件中提供 |
| 6.2 Notification hook | `core/.claude/hooks/notify.py` | macOS `osascript` / Linux `notify-send` / 其他靜默；只送固定文字 | mock `shutil.which` 測試各平台分支 | 不同 OS 行為不一 | 是否需要 |

## Phase 7 — Generator 驗證與更新（P3）

| Task | 主要檔案 | 目的 / 方法 | 測試 | Regression Risk | 需決策 |
|---|---|---|---|---|---|
| 7.1 `--validate` | `cli.py` | 重用 CP8 的結構檢查邏輯，移到 cli | target SHA 前後相同；錯誤模板 exit 1 | CLI 參數衝突 | — |
| 7.2 `--dry-run` | `cli.py` | 把 apply 拆成「計算操作清單」＋「執行」 | 輸出清單 == 實際 apply 結果；target 不變 | apply 重構影響既有行為（由 Phase 1 測試保護） | — |
| 7.3 `--diff` / backup / manifest | `cli.py` | 另行評估 | — | 覆蓋使用者客製 | 是否做 |
