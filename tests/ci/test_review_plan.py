from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "core" / ".github" / "scripts" / "review_plan.py"
_spec = importlib.util.spec_from_file_location("review_plan", SCRIPT)
assert _spec is not None and _spec.loader is not None
rp = importlib.util.module_from_spec(_spec)
sys.modules["review_plan"] = rp
_spec.loader.exec_module(rp)

SCOPE_MD = """# Review instructions

```review-scope
# comment lines are ignored
exclude: vendor/*
exclude: uv.lock
1: app/*
3: tests/*
4: docs/*
4: *.md
2: *
```
"""


def numstat(*entries: tuple[str, str, str]) -> str:
    return "".join(f"{a}\t{d}\t{p}\0" for a, d, p in entries)


def test_parse_scope_reads_rules_in_order() -> None:
    rules = rp.parse_scope(SCOPE_MD)
    assert rules[0] == ("exclude", "vendor/*")
    assert rules[-1] == ("2", "*")
    assert len(rules) == 7


def test_parse_scope_without_block_uses_default(
    caplog: pytest.LogCaptureFixture,
) -> None:
    assert rp.parse_scope("# no block here\n") == rp.DEFAULT_SCOPE
    assert "no review-scope block" in caplog.text


@pytest.mark.parametrize(
    "body",
    ["5: app/*", "1 app/*", "1:", "exclude:   "],
)
def test_parse_scope_rejects_invalid_rule(body: str) -> None:
    with pytest.raises(ValueError, match="invalid review-scope rule"):
        rp.parse_scope(f"```review-scope\n{body}\n```\n")


def test_parse_scope_rejects_empty_block() -> None:
    with pytest.raises(ValueError, match="empty"):
        rp.parse_scope("```review-scope\n# only a comment\n```\n")


def test_classify_first_match_wins() -> None:
    rules = rp.parse_scope(SCOPE_MD)
    assert rp.classify("app/hardware/adapter.py", rules) == "1"
    assert rp.classify("docs/README.md", rules) == "4"
    assert rp.classify("viz/frontend/js/app.js", rules) == "2"
    assert rp.classify("viz/README.md", rules) == "4"
    assert rp.classify("vendor/sdk/a.md", rules) == "exclude"


def test_classify_returns_none_without_catch_all() -> None:
    assert rp.classify("build.py", [("1", "app/*")]) is None


def test_parse_numstat_marks_binary_files() -> None:
    files = rp.parse_numstat(numstat(("3", "1", "app/a.py"), ("-", "-", "img/logo.png")))
    assert files == [
        rp.ChangedFile("app/a.py", 4),
        rp.ChangedFile("img/logo.png", None),
    ]


def test_parse_numstat_keeps_tabs_and_spaces_in_path() -> None:
    files = rp.parse_numstat(numstat(("1", "0", "docs/a b\tc.md")))
    assert files == [rp.ChangedFile("docs/a b\tc.md", 1)]


def test_parse_state() -> None:
    summary = (
        "<!-- claude-review-summary -->\n"
        '<!-- claude-review-state: {"reviewed_sha": "abc", "pending": ["app/a.py"]} -->\n'
    )
    assert rp.parse_state(summary) == ("abc", ["app/a.py"])
    assert rp.parse_state("no state") == (None, [])


def test_shard_orders_by_tier_and_respects_file_limit() -> None:
    files = [rp.ReviewFile(f"viz/{i}.js", 2, 1) for i in range(2)]
    files += [rp.ReviewFile(f"app/{i}.py", 1, 1) for i in range(rp.DEEP.max_files)]
    shards = rp.shard(files)
    assert [len(s) for s in shards] == [rp.DEEP.max_files, 2]
    assert all(f.tier == 1 for f in shards[0])


def test_shard_never_mixes_deep_and_light_tiers() -> None:
    files = [
        rp.ReviewFile("app/a.py", 1, 1),
        rp.ReviewFile("viz/b.js", 2, 1),
        rp.ReviewFile("tests/test_a.py", 3, 1),
        rp.ReviewFile("docs/a.md", 4, 1),
    ]
    shards = rp.shard(files)
    assert [[f.tier for f in s] for s in shards] == [[1, 2], [3, 4]]


def test_shard_light_tiers_use_wider_limits() -> None:
    files = [rp.ReviewFile(f"docs/{i:02}.md", 4, 10) for i in range(rp.LIGHT.max_files + 1)]
    shards = rp.shard(files)
    assert [len(s) for s in shards] == [rp.LIGHT.max_files, 1]


def test_shard_splits_on_line_limit_and_isolates_large_file() -> None:
    files = [
        rp.ReviewFile("app/a.py", 1, 1000),
        rp.ReviewFile("app/b.py", 1, 600),
        rp.ReviewFile("app/huge.py", 1, rp.DEEP.max_lines * 3),
        rp.ReviewFile("app/z.py", 1, 10),
    ]
    shards = rp.shard(files)
    assert [[f.path for f in s] for s in shards] == [
        ["app/a.py"],
        ["app/b.py"],
        ["app/huge.py"],
        ["app/z.py"],
    ]


def test_max_turns_is_capped() -> None:
    assert (
        rp.max_turns([rp.ReviewFile("app/a.py", 1, 250)])
        == rp.BASE_TURNS + rp.DEEP.turns_per_file + 2
    )
    assert (
        rp.max_turns([rp.ReviewFile("docs/a.md", 4, 250)])
        == rp.BASE_TURNS + rp.LIGHT.turns_per_file + 2
    )
    assert rp.max_turns([rp.ReviewFile("app/a.py", 1, 10**6)]) == rp.MAX_TURNS


def test_max_turns_counts_each_file_by_its_own_tier() -> None:
    files = [rp.ReviewFile("app/a.py", 1, 0), rp.ReviewFile("docs/a.md", 4, 0)]
    assert rp.max_turns(files) == (rp.BASE_TURNS + rp.DEEP.turns_per_file + rp.LIGHT.turns_per_file)


def test_merge_small_folds_overflow_file_into_previous_shard() -> None:
    files = [rp.ReviewFile(f"docs/{i:02}.md", 4, 10) for i in range(rp.LIGHT.max_files + 1)]
    shards = rp.merge_small(rp.shard(files))
    assert [len(s) for s in shards] == [rp.LIGHT.max_files + 1]


def test_merge_small_folds_light_leftover_into_deep_shard() -> None:
    files = [rp.ReviewFile("app/a.py", 1, 300), rp.ReviewFile("docs/a.md", 4, 20)]
    shards = rp.merge_small(rp.shard(files))
    assert [[f.path for f in s] for s in shards] == [["app/a.py", "docs/a.md"]]
    assert rp.model_for(shards[0]) == ""


def test_merge_small_folds_first_small_shard_into_next() -> None:
    files = [rp.ReviewFile("app/a.py", 1, 20), rp.ReviewFile("tests/t.py", 3, 400)]
    shards = rp.merge_small(rp.shard(files))
    assert [[f.path for f in s] for s in shards] == [["app/a.py", "tests/t.py"]]


def test_merge_small_keeps_shard_when_limits_would_break() -> None:
    files = [rp.ReviewFile("app/big.py", 1, rp.DEEP.max_lines - 50)]
    files.append(rp.ReviewFile("docs/a.md", 4, 100))
    assert len(rp.merge_small(rp.shard(files))) == 2

    files = [rp.ReviewFile(f"app/{i}.py", 1, 1) for i in range(rp.DEEP.max_files)]
    files += [rp.ReviewFile(f"docs/{i}.md", 4, 1) for i in range(rp.SMALL_SHARD_FILES + 1)]
    assert len(rp.merge_small(rp.shard(files))) == 2


def test_merge_small_leaves_large_shards_alone() -> None:
    files = [
        rp.ReviewFile("app/a.py", 1, rp.SMALL_SHARD_LINES),
        rp.ReviewFile("docs/a.md", 4, rp.SMALL_SHARD_LINES),
    ]
    assert len(rp.merge_small(rp.shard(files))) == 2


def test_model_for_uses_light_model_only_for_light_shards() -> None:
    assert rp.model_for([rp.ReviewFile("tests/t.py", 3, 1)]) == rp.LIGHT_MODEL
    assert rp.model_for([rp.ReviewFile("viz/a.js", 2, 1)]) == ""


def test_build_plan_full_covers_every_changed_file() -> None:
    raw = numstat(
        ("10", "2", "app/a.py"),
        ("5", "0", "viz/frontend/x.js"),
        ("1", "1", "docs/a.md"),
        ("100", "0", "vendor/sdk/b.py"),
        ("3", "3", "uv.lock"),
        ("-", "-", "docs/img.png"),
    )
    plan = rp.build_plan(SCOPE_MD, raw, prev_summary=None, head_sha=None, full=False)
    assert plan["mode"] == "full"
    assert plan["to_review"] == ["app/a.py", "viz/frontend/x.js", "docs/a.md"]
    assert plan["excluded"] == [
        {"path": "vendor/sdk/b.py", "reason": "review-scope exclude"},
        {"path": "uv.lock", "reason": "review-scope exclude"},
        {"path": "docs/img.png", "reason": "binary"},
    ]
    shard_paths = [f["path"] for s in plan["shards"] for f in s["files"]]
    assert sorted(shard_paths) == sorted(plan["to_review"])
    assert all("model" in s for s in plan["shards"])
    assert plan["pr_files"][0] == {"path": "app/a.py", "lines": 12}
    assert {"path": "docs/img.png", "lines": None} in plan["pr_files"]
    assert len(plan["pr_files"]) == 6


def test_build_plan_fails_when_no_rule_matches() -> None:
    md = "```review-scope\n1: app/*\n```\n"
    with pytest.raises(ValueError, match="no review-scope rule matches"):
        rp.build_plan(md, numstat(("1", "0", "build.py")), None, None, False)


def test_build_plan_without_changes_has_no_shards() -> None:
    plan = rp.build_plan(SCOPE_MD, "", None, None, False)
    assert plan["count"] == 0
    assert plan["shards"] == []


STATE = '<!-- claude-review-state: {"reviewed_sha": "old", "pending": ["docs/a.md"]} -->'
RAW = numstat(
    ("5", "0", "app/a.py"),
    ("8", "2", "app/b.py"),
    ("1", "0", "docs/a.md"),
    ("4", "0", "app/new.py"),
)


def incremental(since: dict[str, int | None], previous: set[str]) -> object:
    return rp.Incremental(reviewed_sha="old", since=since, previous=previous)


def files_by_path(plan: dict) -> dict[str, dict]:
    return {f["path"]: f for s in plan["shards"] for f in s["files"]}


def test_build_plan_incremental_only_diffs_after_last_round(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, str, str]] = []

    def fake(reviewed: str, head: str, base: str) -> object:
        calls.append((reviewed, head, base))
        return incremental(
            since={"app/b.py": 3, "app/new.py": 4, "gone.py": 1},
            previous={"app/a.py", "app/b.py", "docs/a.md"},
        )

    monkeypatch.setattr(rp, "load_incremental", fake)
    plan = rp.build_plan(SCOPE_MD, RAW, STATE, "new", full=False, base_sha="base")
    assert calls == [("old", "new", "base")]
    assert plan["mode"] == "incremental"
    assert plan["since_sha"] == "old"
    assert plan["to_review"] == ["app/b.py", "docs/a.md", "app/new.py"]
    files = files_by_path(plan)
    assert files["app/b.py"] == {
        "path": "app/b.py",
        "tier": 1,
        "lines": 3,
        "diff_base": "old",
    }
    assert files["docs/a.md"]["diff_base"] is None
    # The PR overview still lists files reviewed in earlier rounds.
    assert [f["path"] for f in plan["pr_files"]] == [
        "app/a.py",
        "app/b.py",
        "docs/a.md",
        "app/new.py",
    ]
    assert files["docs/a.md"]["lines"] == 1
    assert files["app/new.py"]["diff_base"] is None
    assert files["app/new.py"]["lines"] == 4


def test_build_plan_pending_file_gets_full_diff_even_if_changed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        rp,
        "load_incremental",
        lambda *_: incremental(since={"docs/a.md": 1}, previous={"docs/a.md"}),
    )
    plan = rp.build_plan(SCOPE_MD, RAW, STATE, "new", full=False, base_sha="base")
    assert files_by_path(plan)["docs/a.md"]["diff_base"] is None


def test_build_plan_falls_back_to_full_when_incremental_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(rp, "load_incremental", lambda *_: None)
    plan = rp.build_plan(SCOPE_MD, RAW, STATE, "new", full=False, base_sha="base")
    assert plan["mode"] == "full"
    assert plan["since_sha"] is None
    assert plan["count"] == 4
    assert all(f["diff_base"] is None for f in files_by_path(plan).values())


@pytest.mark.parametrize(
    ("head_sha", "base_sha", "full"),
    [("new", "base", True), ("new", None, False), (None, "base", False)],
)
def test_build_plan_skips_incremental_without_inputs(
    monkeypatch: pytest.MonkeyPatch,
    head_sha: str | None,
    base_sha: str | None,
    full: bool,
) -> None:
    def fail(*_: str) -> None:
        raise AssertionError("must not diff")

    monkeypatch.setattr(rp, "load_incremental", fail)
    plan = rp.build_plan(SCOPE_MD, RAW, STATE, head_sha, full=full, base_sha=base_sha)
    assert plan["mode"] == "full"
    assert plan["count"] == 4


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True)
    return result.stdout.strip()


def commit(repo: Path, message: str, files: dict[str, str]) -> str:
    for name, text in files.items():
        (repo / name).write_text(text)
    git(repo, "add", ".")
    git(repo, "commit", "-qm", message)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "test@example.com")
    git(tmp_path, "config", "user.name", "test")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_load_incremental_uses_real_git(repo: Path) -> None:
    base = commit(repo, "base", {"a.py": "a\n"})
    reviewed = commit(repo, "round 1", {"a.py": "a\nb\n", "c.py": "c\n"})
    head = commit(repo, "round 2", {"a.py": "a\nb\nc\nd\n", "n.py": "n\n"})

    inc = rp.load_incremental(reviewed, head, base)
    assert inc == rp.Incremental(
        reviewed_sha=reviewed,
        since={"a.py": 2, "n.py": 1},
        previous={"a.py", "c.py"},
    )


def test_load_incremental_rejects_rewritten_history(repo: Path) -> None:
    base = commit(repo, "base", {"a.py": "a\n"})
    reviewed = commit(repo, "round 1", {"a.py": "a\nb\n"})
    git(repo, "reset", "-q", "--hard", base)
    head = commit(repo, "rewritten", {"a.py": "x\n"})

    assert rp.load_incremental(reviewed, head, base) is None
    assert rp.load_incremental("0" * 40, head, base) is None


def test_main_writes_plan_json(tmp_path: Path) -> None:
    review_md = tmp_path / "REVIEW.md"
    review_md.write_text(SCOPE_MD, encoding="utf-8")
    raw = tmp_path / "pr.numstat"
    raw.write_text(numstat(("2", "0", "app/a.py")), encoding="utf-8")
    out = tmp_path / "plan.json"

    assert rp.main(["--review-md", str(review_md), "--numstat", str(raw), "--out", str(out)]) == 0
    plan = json.loads(out.read_text(encoding="utf-8"))
    assert plan["to_review"] == ["app/a.py"]
    assert plan["shards"][0]["files"] == [
        {"path": "app/a.py", "tier": 1, "lines": 2, "diff_base": None}
    ]


def test_main_treats_missing_review_md_as_default_scope(tmp_path: Path) -> None:
    raw = tmp_path / "pr.numstat"
    raw.write_text(numstat(("2", "0", "uv.lock"), ("1", "0", "app/a.py")), encoding="utf-8")
    out = tmp_path / "plan.json"

    rp.main(
        [
            "--review-md",
            str(tmp_path / "missing.md"),
            "--numstat",
            str(raw),
            "--out",
            str(out),
        ]
    )
    plan = json.loads(out.read_text(encoding="utf-8"))
    assert plan["to_review"] == ["app/a.py"]
    assert plan["shards"][0]["files"][0]["tier"] == 2


# ---- --gate-state（非 review 事件時重現上一輪結論）----

HEAD = "a" * 40


def state_comment(state: str) -> str:
    return f"<!-- claude-review-summary -->\n<!-- claude-review-state: {state} -->\n"


@pytest.mark.parametrize(
    "summary, expected",
    [
        (state_comment(json.dumps({"reviewed_sha": HEAD, "pending": []})), "pass"),
        (state_comment(json.dumps({"reviewed_sha": "b" * 40, "pending": []})), "fail"),
        (state_comment(json.dumps({"reviewed_sha": HEAD, "pending": ["app/a.py"]})), "fail"),
        ("", "fail"),
        ("<!-- claude-review-summary -->\nno state marker\n", "fail"),
        (state_comment('{"reviewed_sha": "' + HEAD + '", "pending": [}'), "fail"),
        (state_comment('{"reviewed_sha": "' + HEAD + '", "pending": "app/a.py"}'), "fail"),
    ],
    ids=["same-sha", "other-sha", "pending", "no-comment", "no-state", "broken-json", "bad-shape"],
)
def test_gate_state(tmp_path: Path, capsys, summary: str, expected: str) -> None:
    prev = tmp_path / "prev-summary.md"
    prev.write_text(summary, encoding="utf-8")
    out = tmp_path / "plan.json"
    argv = ["--gate-state", "--prev-summary", str(prev), "--head-sha", HEAD]
    assert rp.main(argv) == 0
    assert capsys.readouterr().out.strip() == expected
    assert not out.exists()


def test_gate_state_without_prev_summary_file_fails(tmp_path: Path, capsys) -> None:
    argv = ["--gate-state", "--prev-summary", str(tmp_path / "missing.md"), "--head-sha", HEAD]
    assert rp.main(argv) == 0
    assert capsys.readouterr().out.strip() == "fail"


def test_gate_state_requires_head_sha() -> None:
    with pytest.raises(SystemExit) as exc:
        rp.main(["--gate-state"])
    assert exc.value.code == 2


def test_parse_state_broken_json_means_no_state() -> None:
    assert rp.parse_state(state_comment('{"reviewed_sha": ')) == (None, [])


@pytest.mark.parametrize("drop", ["--review-md", "--numstat", "--out"])
def test_main_requires_plan_arguments(tmp_path: Path, drop: str) -> None:
    raw = tmp_path / "pr.numstat"
    raw.write_text("", encoding="utf-8")
    args = {
        "--review-md": str(tmp_path / "REVIEW.md"),
        "--numstat": str(raw),
        "--out": str(tmp_path / "plan.json"),
    }
    del args[drop]
    with pytest.raises(SystemExit) as exc:
        rp.main([part for pair in args.items() for part in pair])
    assert exc.value.code == 2
