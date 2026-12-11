---
paths:
  - "app/api/**"
---

# API 路由層規則

- 依賴注入一律用 `Depends`；DB session 從 `app/core/db.py:get_session` 取得
- ORM model 不可直接回傳，必須轉成 `app/schemas/` 的 response model
- 錯誤用自訂例外 + `app/core/exceptions.py` 的 handler，不在 router 寫 try/except
