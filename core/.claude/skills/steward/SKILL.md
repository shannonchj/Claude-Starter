---
name: steward
description: House rules for /ship watch and PR Steward in this repository
user-invocable: false
disable-model-invocation: true
---

- Pass or fail is decided only by `scripts/check.sh`, the same script CI runs. After a fix, run `sh scripts/check.sh` locally and push only when it passes.
- Never edit `tests/acceptance/**`, `.claude/hooks/**`, `.claude/settings*.json`, `scripts/check.sh`, `.github/workflows/**`, `.github/CODEOWNERS`, `REVIEW.md` or `CLAUDE.md`. If a fix needs any of them, stop and leave a PR comment that explains why.
- Don't add or upgrade dependencies, and don't edit lockfiles by hand.
- Judge review findings by the severity rules in `REVIEW.md`. Fix Important findings; don't fix Nits, reply with a short explanation instead.
- Write fix commit messages in English, following Conventional Commits.
