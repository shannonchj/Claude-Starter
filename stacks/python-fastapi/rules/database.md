---
paths:
  - "app/models/**"
  - "app/repositories/**"
  - "alembic/**"
---

# 資料庫與 migration 規則

- SQLAlchemy 2.0 async 寫法（`select()` + `AsyncSession`），不使用 `session.query()`
- 金額用 `Numeric`；時間一律 `TIMESTAMP WITH TIME ZONE`（UTC）
- 修改 model 後必須產生 migration（`uv run alembic revision --autogenerate -m "<描述>"`），並人工檢查 autogenerate 結果
- 不要修改已存在的 migration 檔，只能新增；`alembic downgrade` 由使用者手動執行
- 新增或修改 `alembic/versions/` 的檔案後，交給 migration-reviewer subagent 審查，結果併入回報
