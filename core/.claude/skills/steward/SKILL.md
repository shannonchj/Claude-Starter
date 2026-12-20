---
name: steward
description: House rules for the /steward watch and PR Steward in this repository
user-invocable: false
disable-model-invocation: true
---

- Pass or fail is decided only by `scripts/check.sh`, the same script CI runs. After a fix, run `sh scripts/check.sh` locally and push only when it passes.
- Never edit `tests/acceptance/**`, `.claude/hooks/**`, `.claude/settings*.json`, `scripts/check.sh`, `.github/workflows/**`, `.github/CODEOWNERS`, `REVIEW.md` or `CLAUDE.md`. If a fix needs any of them, stop and leave a PR comment that explains why.
- Don't add or upgrade dependencies, and don't edit lockfiles by hand.
- The formal review is the GitHub workflow `claude-code-review.yml`; its findings are comments by `github-actions`. Judge them by the severity rules in `REVIEW.md`. Fix Important findings; don't fix Nits, reply with a short explanation instead.
- Batch all fixes for one review round into a single push. Every push triggers a new review round, and only 3 rounds run automatically.
- Never add or remove the `claude-review` label. People use it to ask for another review round by hand.
- Write fix commit messages in English, following Conventional Commits.
