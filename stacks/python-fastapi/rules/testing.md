---
paths:
  - "tests/**"
---

# 測試規則

- 結構對應 `app/`；共用 fixture 放 `tests/conftest.py`
- 使用獨立 test DB（見 `tests/conftest.py`），不連開發或 production DB
- API 測試使用 `httpx.AsyncClient` + `pytest-asyncio`
- 單元測試不可依賴外部服務；需要 DB 的測試歸類為整合測試（先 `docker compose up -d db`）
