# 雲端版委派：Project instructions 與派工範本

把工作交給雲端 session 或 Project thread 時使用。這些執行位置不一定套用本機的全域設定與專案的 `.claude/` 設定（對照表見技術棧提供的 `docs/guides/cloud-environment.md`），所以完成標準與禁區必須寫在指示裡；真正擋得住的是 CI（`check`）、CODEOWNERS 與 branch ruleset。主對話內委派 subagent 時仍用 [agent-task-contract.md](agent-task-contract.md)。

## Project instructions

建立 Project 時貼進 General，替換 `[...]`：

```
This project is for [範圍] in [repo].

For a new feature, follow .claude/skills/plan-feature/SKILL.md with one change: after I answer your questions, write the spec and the acceptance tests together, push them, then stop and wait for my approval in this thread. Skip this for a small bug fix.

Once I approve, work through every checkpoint without stopping. You may commit, push to your own branch and open a PR without asking. Open a normal PR, not a draft, because the review workflow skips drafts. Use the built-in GitHub tools; `gh pr` doesn't work here. Don't use /ship-pr or /steward, and don't edit docs/progress.md: put status in your report.

You're done when `sh scripts/check.sh` passes and you've followed .claude/skills/verify-app/SKILL.md. Include both outputs when you report back. If check.sh still fails after 3 attempts to fix it, stop and report.

scripts/check.sh, .claude/ and .github/ are off limits, and so is tests/acceptance/ once I've approved it, because they decide what passes. If one looks wrong, or you can't reach something you need, stop and say what's blocking you instead of working around it.

Ask me before anything that leaves the repo, like a deploy, a release or a message. Open a PR when you're done; never merge.
```

技術棧需要先啟動服務才能跑測試時（例如 PostgreSQL），再加一行；指令見 `docs/guides/cloud-environment.md`。

與本機流程不同的地方：

| 本機 | Project thread | 原因 |
|---|---|---|
| 規格、驗收測試分兩次確認 | 一起寫完，確認一次 | 減少來回等待 |
| `/ship-pr` 開 PR、`/steward` 追蹤 | thread 自己開 PR 並追蹤 CI 與審查意見 | 雲端不能用 `gh pr`，Project 已內建追蹤 |
| commit 前更新 `docs/progress.md` | 不更新，寫在回報裡 | 多條 thread 同時改會衝突 |
| `tests/acceptance/` 每次寫入都詢問（`ask` 規則） | 只有文字指示 | thread 不套用 `.claude/settings.json` |

一個功能交給一條 thread，從規劃做到開 PR；不要把同一個功能拆給多條 thread。

## 派工範本

```
Here's what needs to happen:
1. [任務與原因]. It's done when [對應的驗收測試].
2. [任務與原因]. It's done when [檢查]. It needs the first one, so wait until that's merged.
Propose the threads and wait for my go-ahead. Run three at a time at most, and not two that touch the same files. If one reports back without the output of scripts/check.sh, send it back.
```

## 原則

- 每個任務的完成條件對應一個驗收測試（`tests/acceptance/`）或可重跑的檢查，不用主觀描述
- 有依賴的任務等前一個合併後再開始；同時進行的任務不碰相同檔案
- 回報沒有附 `scripts/check.sh` 與 `/verify-app` 的輸出就退回
- PR 只開不合併；合併由使用者在 GitHub 上做，並由 branch ruleset 要求 `check` 通過
- 合併前看 PR 的檔案清單：`.claude/`、`.github/`、`scripts/check.sh` 不該有變動，`tests/acceptance/` 在核准後不該再變動。thread 的禁區只是文字指示，PR 也可能改到檢查本身
