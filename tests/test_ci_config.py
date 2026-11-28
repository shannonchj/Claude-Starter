"""root CI 設定的字串檢查（不引入 YAML 依賴）。"""

from conftest import REPO

CI = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def test_triggers():
    on = CI.split("\non:\n", 1)[1].split("\n\n", 1)[0]
    assert "  pull_request:" in on
    assert "  push:\n    branches: [main]" in on


def test_runs_verify():
    assert "run: uv sync --group dev" in CI
    assert "run: uv run python scripts/verify.py verify" in CI
    assert "pytest" not in CI


def test_matrix():
    assert "os: [ubuntu-latest, windows-latest]" in CI
    assert 'python: ["3.9", "3.13"]' in CI
    assert "fail-fast: false" in CI


def test_least_privilege():
    assert "permissions:\n  contents: read" in CI
