# M43：watch 以 refspec push 修正時被全域 guard 擋下

- 日期：2026-12-21
- Claude Code 版本：2.1.347
- 影響：M43（以及 M37、M42 的「推送修正」部分）

## 現象

`/steward +github-actions` 的 watch 修好第 3 輪的 Important finding（commit 7477f7d）後推送失敗。watch 回報：

```text
watch 規定的 push 指令是 git -c core.hooksPath=/dev/null push origin feat/test:feat/test。
你的 hook 只要看到 core.hooksPath 就會擋。我不會換別的寫法繞過它。
同一個 hook 卻放行了前面的 add 和 commit。
```

同一個測試專案（沒有 git hook）重現：`push origin feat/test` 放行，`push origin feat/test:feat/test` 阻擋。

## 原因

`watch_push_is_safe()` 的允許清單只有 `push`、`push <remote>`、`push <remote> <目前分支>`、`push <remote> refs/heads/<目前分支>`，是依官方文件的寫法列舉的。watch 實際用的是 refspec `<分支>:<分支>`，依「只列舉安全的一方」被擋。commit 不經過 push 的檢查，所以放行。

## 修正

- 允許清單加入 refspec：冒號兩邊都必須是目前分支（`<分支>` 或 `refs/heads/<分支>`）；`+` 開頭、`HEAD:`、兩邊不同名、目標為 main / master、tag 都仍阻擋
- `tests/hooks/test_block_dangerous_bash.py` 的 `WATCH_ALLOWED` 與 `test_watch_blocked_variants` 各加入對應案例
- 重新部署全域層（`install_user.py install --no-sandbox`）

## 重新驗證

在 watch 的 session 請它重試推送 7477f7d，確認 PR 上出現該 commit、watch 回覆並 resolve `is_adult` 的 thread。
