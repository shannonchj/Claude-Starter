# 雲端 session 環境設定（python-fastapi）

在 claude.ai/code 建立雲端環境時，把下面各欄貼進對應設定。單一 repo 的雲端 session 會在 Claude 停下前執行 `scripts/check.sh`（Stop hook，`CLAUDE_CODE_REMOTE=true` 時自動啟用；Project thread 不執行），所以環境要能直接跑測試。

## 各欄內容

```
# Network access：Limited，勾選 Allow package managers
# Allowed domains：只列測試真正需要的主機

# Setup script（約 5 分鐘內完成才會快取；PostgreSQL 已預先安裝）
pip install uv
service postgresql start
su postgres -c "psql -c \"CREATE USER test WITH PASSWORD 'test' CREATEDB\""
su postgres -c "createdb -O test app_test"

# Environment variables（只放測試值）
DATABASE_URL=postgresql+asyncpg://test:test@localhost:5432/app_test

# Network secrets：不設，除非整合測試需要 staging 金鑰
```

### 每個 session 都要啟動 PostgreSQL

環境快取只保留檔案，不保留執行中的程序：setup script 建立的帳號與資料庫會留著，但之後的 session 不會重跑 setup script，PostgreSQL 是停止的。在 Project instructions 或派工 prompt 加上這行：

```
Run `service postgresql start` before running any tests.
```

資料庫名稱、帳號與連線字串請對照 `app/core/config.py` 與 `tests/conftest.py` 調整；只使用可重建的測試資料。

## 使用前確認

- 先 push 分支再開雲端 session：雲端從 GitHub clone，看不到本機未 push 的 commit
- repo 必須安裝 Claude GitHub App（PR 自動 review 已經需要）；沒裝時 `claude --cloud` 會改為上傳本機 repo，包含未 commit 的變更
- 雲端不會帶入本機 `~/.claude` 的設定（全域 `guard_secrets.py`、`block_dangerous_bash.py`、autoMode、沙箱），也沒有本機的機密檔與 SSH 金鑰；需求要寫進 prompt，專案層的 deny rules、hooks 與 Stop hook 仍會套用
- 終端機使用方式：第一次先執行 `/remote-env` 選擇環境，之後用 `claude --cloud "<任務>"` 派工
- 完成標準與派工範本見 `docs/agents/project-instructions.md`

## 各執行位置的防護

| 防護 | 本機 | 雲端 session | Project thread |
| --- | --- | --- | --- |
| 全域 `guard_secrets.py`、`block_dangerous_bash.py`（危險指令、git 保護）、`~/.claude` 設定（autoMode、沙箱） | 有 | 無 | 無 |
| 專案 deny rules 與 hooks（`protect_files.py`、Stop hook） | 有 | 有 | 無 |
| CI（`check`）、CODEOWNERS、branch ruleset | 有 | 有 | 有 |

Project thread 連專案層設定都不套用，CI 與 branch ruleset 是它唯一的硬性防線。
