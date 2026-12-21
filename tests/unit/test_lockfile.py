"""lockfile：hash 正規化、讀寫、分類、Recorder、來源 commit。"""

import json
import shutil
import subprocess

import pytest
from conftest import cli, write

from claude_starter import lockfile


def test_crlf_and_lf_hash_equal(tmp_path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.write_bytes(b"x\r\ny\r\n")
    b.write_bytes(b"x\ny\n")
    assert lockfile.hash_file(a) == lockfile.hash_file(b)
    assert lockfile.hash_text("x\ny\n") == lockfile.hash_file(a)


def test_load_missing_returns_none(tmp_path):
    assert lockfile.load(tmp_path) is None


@pytest.mark.parametrize("content", ["{not json", "[]", json.dumps({"files": []})])
def test_load_invalid_raises(tmp_path, content):
    write(tmp_path / lockfile.LOCK_PATH, content)
    with pytest.raises(ValueError):
        lockfile.load(tmp_path)


def test_save_lf_and_idempotent(tmp_path):
    data = {"schema": 1, "files": {"b": {}, "a": {}}}
    assert lockfile.save(tmp_path, data) is True
    raw = (tmp_path / lockfile.LOCK_PATH).read_bytes()
    assert b"\r\n" not in raw
    assert raw.index(b'"a"') < raw.index(b'"b"')  # key 排序，diff 穩定
    assert lockfile.save(tmp_path, data) is False
    assert lockfile.load(tmp_path) == data


def test_save_treats_crlf_copy_as_same(tmp_path):
    data = {"files": {}}
    path = tmp_path / lockfile.LOCK_PATH
    write(path, "")
    path.write_bytes(lockfile.dumps(data).replace("\n", "\r\n").encode("utf-8"))
    assert lockfile.save(tmp_path, data) is False


def test_classify(tmp_path):
    write(tmp_path / "same.md", "a\n")
    write(tmp_path / "changed.md", "b\n")
    write(tmp_path / "pre.md", "c\n")
    write(tmp_path / "x.local.md", "d\n")
    lock = {
        "files": {
            "same.md": {"origin": "template", "sha256": lockfile.hash_text("a\r\n")},
            "changed.md": {"origin": "template", "sha256": lockfile.hash_text("old\n")},
            "gone.md": {"origin": "template", "sha256": lockfile.hash_text("z\n")},
            "pre.md": {"origin": "preexisting"},
            "x.local.md": {"origin": "template", "sha256": lockfile.hash_text("d\n")},
        }
    }
    assert lockfile.classify(lock, tmp_path, "same.md") == lockfile.UNMODIFIED
    assert lockfile.classify(lock, tmp_path, "changed.md") == lockfile.MODIFIED
    assert lockfile.classify(lock, tmp_path, "gone.md") == lockfile.MISSING
    assert lockfile.classify(lock, tmp_path, "pre.md") == lockfile.UNMANAGED
    assert lockfile.classify(lock, tmp_path, "x.local.md") == lockfile.UNMANAGED
    assert lockfile.classify(lock, tmp_path, "other.md") == lockfile.UNMANAGED
    assert lockfile.classify(None, tmp_path, "same.md") == lockfile.UNMANAGED


def test_recorder_written_and_skipped(tmp_path):
    written = write(tmp_path / "w.md", "w\n")
    same = tmp_path / "same.md"
    same.write_bytes(b"t\r\n")
    custom = write(tmp_path / "custom.md", "mine\n")
    rec = lockfile.Recorder()
    rec.written("w.md", written, sections={"": "h"})
    rec.skipped("same.md", same, b"t\n")
    rec.skipped("custom.md", custom, b"t\n")
    files = rec.build("0.1.0", {}, "s", [], {})["files"]
    assert files["w.md"] == {
        "origin": "template",
        "sha256": lockfile.hash_text("w\n"),
        "merge": "sections",
        "sections": {"": "h"},
    }
    assert files["same.md"] == {"origin": "template", "sha256": lockfile.hash_text("t\n")}
    assert files["custom.md"] == {"origin": "preexisting"}


def test_recorder_legacy_marks_unknown(tmp_path):
    custom = write(tmp_path / "custom.md", "mine\n")
    rec = lockfile.Recorder(legacy=True)
    rec.skipped("custom.md", custom, b"t\n")
    assert rec.build("0.1.0", {}, "s", [], {})["files"]["custom.md"] == {"origin": "unknown"}


def test_recorder_keeps_previous_entries(tmp_path):
    """重跑時被略過的檔案保留原本的 hash；這次沒碰到的檔案（例如新版模板已移除）也保留。"""
    path = write(tmp_path / "a.md", "changed by user\n")
    previous = {
        "a.md": {"origin": "template", "sha256": "orig"},
        "removed.md": {"origin": "template", "sha256": "r"},
    }
    rec = lockfile.Recorder(previous)
    rec.skipped("a.md", path, b"template\n")
    files = rec.build("0.1.0", {}, "s", ["with-notify", "with-notify"], {})
    assert files["files"] == previous
    assert files["options"] == ["with-notify"]


def test_source_override(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_STARTER_SOURCE_COMMIT", "abc")
    assert lockfile.source_info(tmp_path, False) == {"url": None, "commit": "abc", "dirty": False}
    monkeypatch.setenv("CLAUDE_STARTER_SOURCE_COMMIT", "")
    assert lockfile.source_info(tmp_path, False)["commit"] is None


def test_source_not_git(monkeypatch, tmp_path):
    monkeypatch.delenv("CLAUDE_STARTER_SOURCE_COMMIT", raising=False)
    assert lockfile.source_info(tmp_path / "plain", False)["commit"] is None


def test_source_ignores_enclosing_repo(monkeypatch, tmp_path):
    """模板根目錄本身不是 repo（例如安裝在某專案的 .venv）時，不能抓到外層 repo 的 commit。"""
    if shutil.which("git") is None:
        pytest.skip("需要 git")
    monkeypatch.delenv("CLAUDE_STARTER_SOURCE_COMMIT", raising=False)
    outer = tmp_path / "outer"
    outer.mkdir()
    subprocess.run(["git", "init", "-q", str(outer)], check=True)
    inner = outer / "venv" / "templates"
    inner.mkdir(parents=True)
    assert lockfile.source_info(inner, False)["commit"] is None


def _git(repo, *args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


@pytest.mark.skipif(shutil.which("git") is None, reason="需要 git")
def test_source_git_clone(monkeypatch, tmp_path):
    monkeypatch.delenv("CLAUDE_STARTER_SOURCE_COMMIT", raising=False)
    clean = tmp_path / "clean"
    write(clean / "core" / "a.md", "a\n")
    _git(clean, "init", "-q")
    _git(clean, "add", ".")
    _git(clean, "commit", "-q", "-m", "init")
    write(clean / "notes.txt", "不影響產生結果\n")
    info = lockfile.source_info(clean, False)
    assert len(info["commit"]) == 40
    assert info["dirty"] is False

    dirty = tmp_path / "dirty"
    shutil.copytree(clean, dirty)
    write(dirty / "core" / "new.md", "x\n")  # 模板目錄有未追蹤檔
    assert lockfile.source_info(dirty, False)["dirty"] is True


class FakeDist:
    def __init__(self, text):
        self.text = text

    def read_text(self, name):
        assert name == "direct_url.json"
        return self.text


@pytest.mark.parametrize(
    "text,expected",
    [
        (
            json.dumps(
                {
                    "url": "https://github.com/o/r",
                    "vcs_info": {"vcs": "git", "commit_id": "c" * 40},
                }
            ),
            {"url": "https://github.com/o/r", "commit": "c" * 40, "dirty": False},
        ),
        (json.dumps({"url": "file:///x", "dir_info": {}}), None),
        (None, None),
        ("{bad", None),
    ],
)
def test_direct_url(monkeypatch, text, expected):
    import importlib.metadata

    monkeypatch.setattr(importlib.metadata, "distribution", lambda name: FakeDist(text))
    assert lockfile._direct_url() == expected


def test_claude_md_sections():
    text = "# 標題\n前言\n\n## A\na\n```\n## 不是標題\n```\n\n## B\nb\n## A\nagain\n"
    sections = cli.claude_md_sections(text)
    assert list(sections) == ["", "## A", "## B", "## A (2)"]
    assert sections[""] == lockfile.hash_text("# 標題\n前言")
    assert sections["## A"] == lockfile.hash_text("a\n```\n## 不是標題\n```")
    assert cli.claude_md_sections(text.replace("\n", "\r\n")) == sections
