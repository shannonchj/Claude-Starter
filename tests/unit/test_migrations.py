"""migrations：版本解析、依版本排序、範圍選取、檔名與 version 一致。"""

import json

import pytest

from claude_starter import migrations


def _write(folder, version, **fields):
    data = {"version": version, "renamed": [], "removed": [], "notes": "", **fields}
    (folder / f"{version}.json").write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(migrations, "HERE", tmp_path)
    return tmp_path


@pytest.mark.parametrize(
    ("text", "expected"),
    [("0.2.0", (0, 2, 0)), ("v0.10.1", (0, 10, 1)), ("abc123", None), (None, None), ("1.x", None)],
)
def test_parse_version(text, expected):
    assert migrations.parse_version(text) == expected


def test_between_sorted_by_version_not_name(folder):
    for version in ("0.10.0", "0.2.0", "0.9.0", "0.1.0"):
        _write(folder, version)
    assert [m["version"] for m in migrations.between("0.1.0", "0.10.0")] == [
        "0.2.0",
        "0.9.0",
        "0.10.0",
    ]
    assert [m["version"] for m in migrations.between("0.2.0", "0.9.0")] == ["0.9.0"]
    assert migrations.between("0.10.0", "0.10.0") == []


def test_between_unknown_range(folder):
    _write(folder, "0.2.0")
    assert migrations.between(None, "0.2.0") == []
    assert migrations.between("a" * 40, "0.2.0") == []


def test_version_must_match_file_name(folder):
    (folder / "0.3.0.json").write_text(json.dumps({"version": "0.2.0"}), encoding="utf-8")
    with pytest.raises(ValueError, match=r"0\.3\.0\.json"):
        migrations.load_all()
