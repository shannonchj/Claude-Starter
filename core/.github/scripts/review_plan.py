"""Decide which PR files the Claude review must cover and split them into shards."""

from __future__ import annotations

import argparse
import fnmatch
import json
import logging
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

log = logging.getLogger("review_plan")

SCOPE_BLOCK = re.compile(r"^```review-scope[ \t]*\r?\n(.*?)^```", re.MULTILINE | re.DOTALL)
STATE_MARKER = re.compile(r"<!--\s*claude-review-state:\s*(\{.*?\})\s*-->", re.DOTALL)
DEFAULT_SCOPE = [("exclude", "vendor/*"), ("exclude", "uv.lock"), ("2", "*")]


@dataclass(frozen=True)
class ShardLimits:
    max_files: int
    max_lines: int
    turns_per_file: int


# Tiers 1-2 are read line by line; tiers 3-4 only get coverage / doc-sync checks.
DEEP = ShardLimits(max_files=6, max_lines=1500, turns_per_file=8)
LIGHT = ShardLimits(max_files=15, max_lines=4000, turns_per_file=4)
LIGHT_TIERS = {3, 4}
# Light-only shards just check coverage and doc sync, so a cheaper model is enough.
# Shards with any deep file keep the action's default model.
LIGHT_MODEL = "sonnet"
# Each shard costs about $0.065 even with one file, so a shard under this many changed
# lines is folded into a neighbour, which may then go SMALL_SHARD_FILES over max_files.
SMALL_SHARD_LINES = 200
SMALL_SHARD_FILES = 2
BASE_TURNS = 20
LINES_PER_EXTRA_TURN = 100
MAX_TURNS = 120


@dataclass(frozen=True)
class ChangedFile:
    path: str
    lines: int | None


@dataclass(frozen=True)
class ReviewFile:
    path: str
    tier: int
    lines: int
    # None: diff against the PR base; otherwise only the changes after this commit.
    diff_base: str | None = None


@dataclass(frozen=True)
class Incremental:
    reviewed_sha: str
    since: dict[str, int | None]
    previous: set[str]


def parse_scope(review_md: str) -> list[tuple[str, str]]:
    match = SCOPE_BLOCK.search(review_md)
    if match is None:
        log.warning("REVIEW.md has no review-scope block; using default scope")
        return list(DEFAULT_SCOPE)
    rules: list[tuple[str, str]] = []
    for raw in match.group(1).splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, pattern = line.partition(":")
        key, pattern = key.strip(), pattern.strip()
        if not sep or not pattern or (key != "exclude" and key not in {"1", "2", "3", "4"}):
            raise ValueError(f"invalid review-scope rule: {raw!r}")
        rules.append((key, pattern))
    if not rules:
        raise ValueError("review-scope block is empty")
    return rules


def classify(path: str, rules: list[tuple[str, str]]) -> str | None:
    for key, pattern in rules:
        if fnmatch.fnmatchcase(path, pattern):
            return key
    return None


def parse_numstat(raw: str) -> list[ChangedFile]:
    """Parse `git diff --numstat -z --no-renames` output; binary files get lines=None."""
    files: list[ChangedFile] = []
    for entry in raw.split("\0"):
        if not entry:
            continue
        added, deleted, path = entry.split("\t", 2)
        if added == "-" or deleted == "-":
            files.append(ChangedFile(path, None))
        else:
            files.append(ChangedFile(path, int(added) + int(deleted)))
    return files


def parse_state(summary: str) -> tuple[str | None, list[str]]:
    """Read the state marker of a summary comment; a missing or corrupt marker means no state."""
    match = STATE_MARKER.search(summary)
    if match is None:
        return None, []
    try:
        state = json.loads(match.group(1))
    except json.JSONDecodeError:
        log.warning("summary state marker is not valid JSON; treating it as missing")
        return None, []
    if not isinstance(state, dict) or not isinstance(state.get("pending", []), list):
        log.warning("summary state marker has an unexpected shape; treating it as missing")
        return None, []
    return state.get("reviewed_sha"), list(state.get("pending", []))


def gate_passed(summary: str, head_sha: str | None) -> bool:
    """True only when the latest summary reviewed head_sha and left no file pending."""
    reviewed_sha, pending = parse_state(summary)
    return bool(head_sha) and reviewed_sha == head_sha and not pending


def git_numstat(*revs: str) -> list[ChangedFile] | None:
    result = subprocess.run(
        ["git", "diff", "--numstat", "-z", "--no-renames", *revs],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        log.warning("git diff %s failed: %s", " ".join(revs), result.stderr.strip())
        return None
    return parse_numstat(result.stdout)


def is_ancestor(sha: str, head_sha: str) -> bool:
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", sha, head_sha],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0


def load_incremental(reviewed_sha: str, head_sha: str, base_sha: str) -> Incremental | None:
    """Changes after the last reviewed commit, or None to fall back to a full review."""
    if not is_ancestor(reviewed_sha, head_sha):
        log.warning(
            "%s is not an ancestor of %s (force-push or rebase), falling back to full review",
            reviewed_sha,
            head_sha,
        )
        return None
    since = git_numstat(reviewed_sha, head_sha)
    previous = git_numstat(f"{base_sha}...{reviewed_sha}")
    if since is None or previous is None:
        log.warning("cannot compute incremental diff, falling back to full review")
        return None
    return Incremental(
        reviewed_sha=reviewed_sha,
        since={f.path: f.lines for f in since},
        previous={f.path for f in previous},
    )


def limits_for(tier: int) -> ShardLimits:
    return LIGHT if tier in LIGHT_TIERS else DEEP


def shard(files: list[ReviewFile]) -> list[list[ReviewFile]]:
    """Pack files in tier order; deep and light tiers never share a shard."""
    shards: list[list[ReviewFile]] = []
    current: list[ReviewFile] = []
    current_lines = 0
    for f in sorted(files, key=lambda f: (f.tier, f.path)):
        limits = limits_for(f.tier)
        if current:
            other_kind = limits_for(current[0].tier) is not limits
            too_many = len(current) >= limits.max_files
            too_long = current_lines + f.lines > limits.max_lines
            if other_kind or too_many or too_long:
                shards.append(current)
                current, current_lines = [], 0
        current.append(f)
        current_lines += f.lines
    if current:
        shards.append(current)
    return shards


def shard_limits(files: list[ReviewFile]) -> ShardLimits:
    """A shard holding any deep file is limited and reviewed as a deep shard."""
    return DEEP if any(limits_for(f.tier) is DEEP for f in files) else LIGHT


def can_merge(a: list[ReviewFile], b: list[ReviewFile]) -> bool:
    limits = shard_limits(a + b)
    return (
        len(a) + len(b) <= limits.max_files + SMALL_SHARD_FILES
        and sum(f.lines for f in a + b) <= limits.max_lines
    )


def merge_small(shards: list[list[ReviewFile]]) -> list[list[ReviewFile]]:
    """Fold each small shard into the previous shard, or the next one when it is first."""
    out: list[list[ReviewFile]] = []
    pending = list(shards)
    while pending:
        s = pending.pop(0)
        if sum(f.lines for f in s) < SMALL_SHARD_LINES:
            if out and can_merge(out[-1], s):
                out[-1] = out[-1] + s
                continue
            if not out and pending and can_merge(s, pending[0]):
                pending[0] = s + pending[0]
                continue
        out.append(s)
    return out


def max_turns(files: list[ReviewFile]) -> int:
    lines = sum(f.lines for f in files)
    per_file = sum(limits_for(f.tier).turns_per_file for f in files)
    turns = BASE_TURNS + per_file + lines // LINES_PER_EXTRA_TURN
    return min(turns, MAX_TURNS)


def model_for(files: list[ReviewFile]) -> str:
    """Empty string keeps the action's default model."""
    return LIGHT_MODEL if shard_limits(files) is LIGHT else ""


def build_plan(
    review_md: str,
    numstat: str,
    prev_summary: str | None,
    head_sha: str | None,
    full: bool,
    base_sha: str | None = None,
) -> dict[str, object]:
    rules = parse_scope(review_md)
    changed = parse_numstat(numstat)

    reviewed_sha, pending = parse_state(prev_summary) if prev_summary else (None, [])
    inc: Incremental | None = None
    if not full and reviewed_sha and head_sha and base_sha:
        inc = load_incremental(reviewed_sha, head_sha, base_sha)
    mode = "incremental" if inc is not None else "full"

    excluded: list[dict[str, str]] = []
    to_review: list[ReviewFile] = []
    for f in changed:
        key = classify(f.path, rules)
        if key == "exclude":
            excluded.append({"path": f.path, "reason": "review-scope exclude"})
        elif f.lines is None:
            excluded.append({"path": f.path, "reason": "binary"})
        elif key is None:
            raise ValueError(f"no review-scope rule matches {f.path!r}; add a catch-all rule")
        elif inc is None or f.path in pending or f.path not in inc.previous:
            to_review.append(ReviewFile(f.path, int(key), f.lines))
        elif f.path in inc.since:
            lines = inc.since[f.path]
            to_review.append(
                ReviewFile(
                    f.path,
                    int(key),
                    f.lines if lines is None else lines,
                    diff_base=inc.reviewed_sha,
                )
            )

    shards = merge_small(shard(to_review))
    return {
        "mode": mode,
        "since_sha": inc.reviewed_sha if inc is not None else None,
        "count": len(to_review),
        "to_review": [f.path for f in to_review],
        # Every file the PR changes against base, so each shard can see what lies outside it
        # (callers, docs) even in incremental rounds where to_review is only the new changes.
        "pr_files": [asdict(f) for f in changed],
        "excluded": excluded,
        "shards": [
            {
                "id": f"s{i}",
                "max_turns": max_turns(s),
                "model": model_for(s),
                "files": [asdict(f) for f in s],
            }
            for i, s in enumerate(shards, start=1)
        ],
    }


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s", stream=sys.stderr)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review-md", type=Path, help="base branch REVIEW.md")
    parser.add_argument(
        "--numstat",
        type=Path,
        help="git diff --numstat -z --no-renames of the PR",
    )
    parser.add_argument(
        "--prev-summary",
        type=Path,
        help="body of the latest Claude review summary comment",
    )
    parser.add_argument("--head-sha", help="PR head commit, used for incremental rounds")
    parser.add_argument("--base-sha", help="PR base commit, used for incremental rounds")
    parser.add_argument(
        "--full",
        action="store_true",
        help="ignore previous rounds and review every file",
    )
    parser.add_argument("--out", type=Path, help="where to write the plan JSON")
    parser.add_argument(
        "--gate-state",
        action="store_true",
        help="only print pass/fail: did the latest summary review --head-sha with nothing pending",
    )
    args = parser.parse_args(argv)

    if args.gate_state:
        if not args.head_sha:
            parser.error("--gate-state requires --head-sha")
        summary = (
            args.prev_summary.read_text(encoding="utf-8")
            if args.prev_summary and args.prev_summary.is_file()
            else ""
        )
        print("pass" if gate_passed(summary, args.head_sha) else "fail")
        return 0

    missing = [
        flag
        for flag, value in (
            ("--review-md", args.review_md),
            ("--numstat", args.numstat),
            ("--out", args.out),
        )
        if value is None
    ]
    if missing:
        parser.error(f"the following arguments are required: {', '.join(missing)}")

    review_md = args.review_md.read_text(encoding="utf-8") if args.review_md.is_file() else ""
    prev = (
        args.prev_summary.read_text(encoding="utf-8")
        if args.prev_summary and args.prev_summary.is_file()
        else None
    )
    plan = build_plan(
        review_md=review_md,
        numstat=args.numstat.read_text(encoding="utf-8"),
        prev_summary=prev,
        head_sha=args.head_sha,
        full=args.full,
        base_sha=args.base_sha,
    )
    args.out.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info(
        "mode=%s files=%d shards=%d excluded=%d",
        plan["mode"],
        plan["count"],
        len(plan["shards"]),
        len(plan["excluded"]),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
