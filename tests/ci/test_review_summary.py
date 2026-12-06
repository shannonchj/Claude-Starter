from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "core" / ".github" / "scripts"


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


rs = load("review_summary")
rp = load("review_plan")


def make_plan(
    *shards: list[str], mode: str = "full", excluded: list[dict[str, str]] | None = None
) -> dict:
    return {
        "mode": mode,
        "count": sum(len(s) for s in shards),
        "to_review": [p for s in shards for p in s],
        "excluded": excluded or [],
        "shards": [
            {
                "id": f"s{i}",
                "max_turns": 30,
                "files": [{"path": p, "tier": 1, "lines": 1} for p in s],
            }
            for i, s in enumerate(shards, start=1)
        ],
    }


def result(
    reviewed: list[str],
    partial: list[dict] | None = None,
    findings: list[dict] | None = None,
    notes: str = "",
) -> dict:
    return {
        "reviewed": reviewed,
        "partial": partial or [],
        "findings": findings or [],
        "notes": notes,
    }


def finding(severity: str, path: str = "app/a.py", line: int = 1, body: str = "問題") -> dict:
    return {"severity": severity, "path": path, "line": line, "body": body}


def render(plan: dict, merged: object, **kwargs: object) -> str:
    args = {
        "unposted": [],
        "round_no": 1,
        "trigger": "auto",
        "max_auto_rounds": 3,
        "label": "claude-review",
        "head_sha": "abc123",
    }
    args.update(kwargs)
    return rs.render_summary(plan, merged, **args)


def test_merge_all_reviewed_has_no_pending() -> None:
    plan = make_plan(["app/a.py", "app/b.py"], ["docs/c.md"])
    merged = rs.merge(
        plan,
        {
            "s1": (result(["app/a.py", "app/b.py"]), {}),
            "s2": (result(["docs/c.md"]), {}),
        },
    )
    assert merged.reviewed == ["app/a.py", "app/b.py", "docs/c.md"]
    assert merged.pending == {}


def test_merge_failed_shard_marks_all_its_files_pending() -> None:
    plan = make_plan(["app/a.py"], ["app/b.py", "app/c.py"])
    merged = rs.merge(plan, {"s1": (result(["app/a.py"]), {}), "s2": (None, {})})
    assert merged.reviewed == ["app/a.py"]
    assert set(merged.pending) == {"app/b.py", "app/c.py"}
    assert "分片失敗" in merged.pending["app/b.py"]


def test_merge_missing_shard_result_counts_as_failed() -> None:
    merged = rs.merge(make_plan(["app/a.py"]), {})
    assert set(merged.pending) == {"app/a.py"}


def test_merge_partial_and_unreported_files_are_pending() -> None:
    plan = make_plan(["app/a.py", "app/b.py", "app/c.py"])
    structured = result(
        ["app/a.py", "app/b.py"],
        partial=[{"path": "app/b.py", "reason": "只讀到第 120 行"}],
    )
    merged = rs.merge(plan, {"s1": (structured, {})})
    assert merged.reviewed == ["app/a.py"]
    assert merged.pending["app/b.py"] == "只審了一部分：只讀到第 120 行"
    assert merged.pending["app/c.py"] == "分片沒有回報這個檔案"


def test_merge_ignores_paths_outside_the_shard() -> None:
    plan = make_plan(["app/a.py"], ["app/b.py"])
    structured = result(["app/a.py", "app/b.py"], findings=[finding("important", path="app/b.py")])
    merged = rs.merge(plan, {"s1": (structured, {}), "s2": (None, {})})
    assert "app/b.py" in merged.pending
    assert merged.findings == []


def test_merge_ignores_unknown_severity() -> None:
    plan = make_plan(["app/a.py"])
    merged = rs.merge(plan, {"s1": (result(["app/a.py"], findings=[finding("critical")]), {})})
    assert merged.findings == []


def test_merge_caps_nits_across_shards_and_sorts_by_severity() -> None:
    plan = make_plan(["app/a.py"], ["app/b.py"])
    s1 = result(
        ["app/a.py"],
        findings=[finding("nit", line=i) for i in range(4)] + [finding("pre_existing")],
    )
    s2 = result(
        ["app/b.py"],
        findings=[finding("nit", "app/b.py", i) for i in range(3)]
        + [finding("important", "app/b.py")],
    )
    merged = rs.merge(plan, {"s1": (s1, {}), "s2": (s2, {})})
    assert [f.severity for f in merged.findings][:2] == ["important", "pre_existing"]
    assert sum(f.severity == "nit" for f in merged.findings) == rs.NIT_CAP
    assert merged.dropped_nits == 2


def test_render_summary_full_coverage() -> None:
    plan = make_plan(["app/a.py"], excluded=[{"path": "uv.lock", "reason": "review-scope exclude"}])
    merged = rs.merge(
        plan,
        {
            "s1": (
                result(
                    ["app/a.py"],
                    findings=[finding("important", body="缺欄位輸出 0\n第二行")],
                ),
                {},
            )
        },
    )
    body = render(plan, merged)
    assert body.startswith(rs.SUMMARY_MARKER + "\n## Claude review 第 1 輪\n")
    assert "Important：1／Nit：0／Pre-existing：0" in body
    assert "- Important：`app/a.py:1` 缺欄位輸出 0\n" in body
    assert "覆蓋：1 / 1 個檔案" in body
    assert "依規則排除：1 個（`uv.lock`）" in body
    assert "未審：無" in body
    assert "已達自動 review 上限" not in body


def test_render_summary_without_findings() -> None:
    plan = make_plan(["app/a.py"])
    body = render(plan, rs.merge(plan, {"s1": (result(["app/a.py"]), {})}))
    assert "本輪沒有發現問題。" in body


def test_render_summary_lists_pending_and_state_round_trips() -> None:
    plan = make_plan(["app/a.py"], ["app/b.py"], mode="incremental")
    merged = rs.merge(plan, {"s1": (result(["app/a.py"]), {}), "s2": (None, {})})
    body = render(plan, merged, head_sha="def456")
    assert "範圍：增量" in body
    assert "覆蓋：1 / 2 個檔案" in body
    assert "- `app/b.py`：分片失敗或沒有回傳結果" in body
    assert rp.parse_state(body) == ("def456", ["app/b.py"])


def test_render_summary_round_limit_note_only_on_last_auto_round() -> None:
    plan = make_plan(["app/a.py"])
    merged = rs.merge(plan, {"s1": (result(["app/a.py"]), {})})
    assert "已達自動 review 上限（3 輪）" in render(plan, merged, round_no=3)
    assert "已達自動 review 上限" not in render(plan, merged, round_no=3, trigger="manual")
    assert "已達自動 review 上限" not in render(plan, merged, round_no=2)


def test_render_summary_shows_unposted_findings_notes_and_usage() -> None:
    plan = make_plan(["app/a.py"], ["app/b.py"])
    s1 = result(["app/a.py"], findings=[finding("nit", body="命名")], notes="多處重複同一類問題")
    usage1 = {
        "turns": 12,
        "subtype": "success",
        "input_tokens": 850,
        "output_tokens": 4500,
        "cache_read_input_tokens": 230_000,
        "cache_creation_input_tokens": 1_250_000,
    }
    usage2 = {
        "turns": 40,
        "subtype": "error_max_turns",
        "input_tokens": 150,
        "output_tokens": 500,
        "cache_read_input_tokens": 20_000,
        "cache_creation_input_tokens": 0,
    }
    merged = rs.merge(plan, {"s1": (s1, usage1), "s2": (None, usage2)})
    body = render(plan, merged, unposted=merged.findings)
    assert "- `app/a.py:1` **Nit**：命名" in body
    assert "- 多處重複同一類問題" in body
    assert (
        "- s1：1 檔，12 turns，輸入 850／輸出 4.5k／cache 讀 230.0k／cache 寫 1.25M token\n" in body
    )
    assert (
        "- s2：1 檔，40 turns，輸入 150／輸出 500／cache 讀 20.0k／cache 寫 0 token"
        "（error_max_turns）" in body
    )
    assert "- 合計：輸入 1.0k／輸出 5.0k／cache 讀 250.0k／cache 寫 1.25M token\n" in body
    assert "$" not in body


def write_shard(
    results_dir: Path, shard_id: str, structured: str | None, usage: str | None = None
) -> None:
    d = results_dir / shard_id
    d.mkdir(parents=True)
    if structured is not None:
        (d / "structured.json").write_text(structured, encoding="utf-8")
    if usage is not None:
        (d / "usage.json").write_text(usage, encoding="utf-8")


def test_load_shard_result_tolerates_missing_and_invalid_files(tmp_path: Path) -> None:
    write_shard(tmp_path, "s1", "not json", "{bad")
    write_shard(tmp_path, "s2", "")
    write_shard(tmp_path, "s3", json.dumps(result(["a"])), json.dumps({"turns": 3}))
    assert rs.load_shard_result(tmp_path / "s1") == (None, {})
    assert rs.load_shard_result(tmp_path / "s2") == (None, {})
    assert rs.load_shard_result(tmp_path / "s3") == (result(["a"]), {"turns": 3})
    assert rs.load_shard_result(tmp_path / "missing") == (None, {})


def run_main(tmp_path: Path, plan: dict) -> tuple[int, str]:
    plan_file = tmp_path / "plan.json"
    plan_file.write_text(json.dumps(plan), encoding="utf-8")
    out = tmp_path / "summary.md"
    code = rs.main(
        [
            "--plan", str(plan_file),
            "--results-dir", str(tmp_path / "results"),
            "--round", "1",
            "--trigger", "auto",
            "--max-auto-rounds", "3",
            "--label", "claude-review",
            "--repo", "o/r",
            "--pr", "1",
            "--head-sha", "abc",
            "--out", str(out),
            "--dry-run",
        ]
    )  # fmt: skip
    return code, out.read_text(encoding="utf-8")


def test_main_passes_gate_when_everything_is_reviewed(tmp_path: Path) -> None:
    write_shard(tmp_path / "results", "s1", json.dumps(result(["app/a.py"])))
    code, body = run_main(tmp_path, make_plan(["app/a.py"]))
    assert code == 0
    assert "未審：無" in body


def test_main_fails_gate_but_still_writes_summary(tmp_path: Path) -> None:
    write_shard(tmp_path / "results", "s1", json.dumps(result([])))
    code, body = run_main(tmp_path, make_plan(["app/a.py"]))
    assert code == 1
    assert "- `app/a.py`：分片沒有回報這個檔案" in body


def test_main_with_no_files_to_review(tmp_path: Path) -> None:
    (tmp_path / "results").mkdir()
    code, body = run_main(tmp_path, make_plan())
    assert code == 0
    assert "覆蓋：0 / 0 個檔案" in body


def test_gh_post_inline_reports_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    class Done:
        def __init__(self, code: int) -> None:
            self.returncode = code
            self.stderr = "422 line not in diff"

    def fake_run(cmd: list[str], **_: object) -> Done:
        calls.append(cmd)
        return Done(0 if len(calls) == 1 else 1)

    monkeypatch.setattr(rs.subprocess, "run", fake_run)
    post = rs.gh_post_inline("o/r", 7, "sha1")
    f = rs.Finding("important", "app/a.py", 3, "問題")
    assert post(f) is True
    assert post(f) is False
    assert "repos/o/r/pulls/7/comments" in calls[0]
    assert "commit_id=sha1" in calls[0]
    assert "line=3" in calls[0]


def test_render_summary_marks_missing_usage_instead_of_zero() -> None:
    plan = make_plan(["app/a.py"], ["app/b.py"])
    usage = {"turns": 5, "input_tokens": 1200, "output_tokens": None}
    merged = rs.merge(plan, {"s1": (result(["app/a.py"]), usage), "s2": (None, {"turns": None})})
    body = render(plan, merged)
    assert "- s1：1 檔，5 turns，輸入 1.2k／輸出 —／cache 讀 —／cache 寫 — token" in body
    assert "- s2：1 檔，沒有用量資料" in body
    assert (
        "- 合計：輸入 1.2k／輸出 —／cache 讀 —／cache 寫 — token"
        "（1 個分片沒有用量資料，未計入）" in body
    )


def test_render_summary_shows_cost_when_available() -> None:
    plan = make_plan(["app/a.py"], ["app/b.py"])
    usage1 = {"turns": 5, "input_tokens": 100, "cost_usd": 0.1234}
    usage2 = {"turns": 7, "input_tokens": 200}
    merged = rs.merge(
        plan, {"s1": (result(["app/a.py"]), usage1), "s2": (result(["app/b.py"]), usage2)}
    )
    body = render(plan, merged)
    assert "- s1：1 檔，5 turns，輸入 100／輸出 —／cache 讀 —／cache 寫 — token，$0.123\n" in body
    assert "- s2：1 檔，7 turns，輸入 200／輸出 —／cache 讀 —／cache 寫 — token\n" in body
    assert (
        "- 合計：輸入 300／輸出 —／cache 讀 —／cache 寫 — token，$0.123"
        "（花費：1 個分片沒有資料，未計入）" in body
    )


def test_render_summary_total_without_any_usage() -> None:
    plan = make_plan(["app/a.py"])
    merged = rs.merge(plan, {"s1": (result(["app/a.py"]), {})})
    assert "- 合計：沒有用量資料" in render(plan, merged)


def test_all_shards_failed_is_a_failed_round() -> None:
    plan = make_plan(["app/a.py"], ["app/b.py"])
    merged = rs.merge(plan, {"s1": (None, {}), "s2": (None, {})})
    assert merged.failed
    body = render(plan, merged, round_no=2)
    assert body.startswith(rs.FAILED_MARKER + "\n")
    assert rs.SUMMARY_MARKER not in body
    assert "不計入輪次" in body
    assert "仍是第 2 輪" in body
    assert "沒有發現問題" not in body
    assert "覆蓋：0 / 2 個檔案" in body
    assert "- `app/b.py`：分片失敗或沒有回傳結果" in body
    assert rp.parse_state(body) == (None, [])


def test_one_failed_shard_is_not_a_failed_round() -> None:
    plan = make_plan(["app/a.py"], ["app/b.py"])
    merged = rs.merge(plan, {"s1": (result(["app/a.py"]), {}), "s2": (None, {})})
    assert not merged.failed
    body = render(plan, merged)
    assert body.startswith(rs.SUMMARY_MARKER + "\n")
    assert "已審的 1 個檔案中沒有發現問題；1 個檔案未審。" in body
    assert "本輪沒有發現問題" not in body


def test_no_shards_is_not_a_failed_round() -> None:
    merged = rs.merge(make_plan(), {})
    assert not merged.failed


def test_render_summary_incremental_scope_names_previous_sha() -> None:
    plan = make_plan(["app/a.py"], mode="incremental")
    plan["since_sha"] = "0123456789abcdef"
    body = render(plan, rs.merge(plan, {"s1": (result(["app/a.py"]), {})}))
    assert "範圍：增量（上一輪 `0123456` 之後的變更，加上先前未審的檔案）" in body


def test_main_failed_round_fails_gate(tmp_path: Path) -> None:
    (tmp_path / "results").mkdir()
    code, body = run_main(tmp_path, make_plan(["app/a.py"]))
    assert code == 1
    assert body.startswith(rs.FAILED_MARKER)
