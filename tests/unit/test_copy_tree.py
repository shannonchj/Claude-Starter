import pytest
from conftest import cli, write


def test_copies_with_relative_path(tmp_path):
    src, dst = tmp_path / "src", tmp_path / "dst"
    write(src / "a" / "b.txt", "hello")
    copied, skipped = cli.copy_tree(src, dst, force=False)
    assert (dst / "a" / "b.txt").read_text(encoding="utf-8") == "hello"
    assert copied == ["a/b.txt"]
    assert skipped == []


def test_existing_skipped_without_force(tmp_path):
    src, dst = tmp_path / "src", tmp_path / "dst"
    write(src / "f.txt", "new")
    write(dst / "f.txt", "old")
    copied, skipped = cli.copy_tree(src, dst, force=False)
    assert (dst / "f.txt").read_text(encoding="utf-8") == "old"
    assert (copied, skipped) == ([], ["f.txt"])


def test_existing_overwritten_with_force(tmp_path):
    src, dst = tmp_path / "src", tmp_path / "dst"
    write(src / "f.txt", "new")
    write(dst / "f.txt", "old")
    copied, skipped = cli.copy_tree(src, dst, force=True)
    assert (dst / "f.txt").read_text(encoding="utf-8") == "new"
    assert (copied, skipped) == (["f.txt"], [])


@pytest.mark.parametrize(
    "rel, skip",
    [
        (".gitkeep", ()),
        ("pkg/__pycache__/x.cpython-312.pyc", ()),
        ("y.pyc", ()),
        (".DS_Store", ()),
        ("sub/.DS_Store", ()),
        ("Thumbs.db", ()),
        ("sub/desktop.ini", ()),
        ("sub/skipped.txt", {"sub/skipped.txt"}),
    ],
)
def test_excluded_files(tmp_path, rel, skip):
    src, dst = tmp_path / "src", tmp_path / "dst"
    write(src / rel, "x")
    write(src / "keep.txt", "k")
    copied, _ = cli.copy_tree(src, dst, force=False, skip=skip)
    assert not (dst / rel).exists()
    assert copied == ["keep.txt"]


def test_empty_source(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    assert cli.copy_tree(src, tmp_path / "dst", force=False) == ([], [])
