# 待手動驗證項目

自動執行期間無法手動驗證的項目記錄在這裡，使用者回來後依序執行並勾選。
每項都附來源（spec 與 AC 編號）、步驟、預期結果。

| # | 來源 | 項目 | 步驟 | 預期結果 | 狀態 |
|---|---|---|---|---|---|
| M1 | template-hardening AC1 | 乾淨 clone 單一命令跑測試 | `git clone <repo> /tmp/cs && cd /tmp/cs && uv sync --group dev && uv run pytest` | exit 0，0 failed / 0 error | [ ] |
