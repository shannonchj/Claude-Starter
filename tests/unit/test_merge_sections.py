"""update.merge_sections / merge3：CLAUDE.md 依段落合併、一般檔案三方合併。"""

import shutil

import pytest
from conftest import cli

from claude_starter import update

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="需要 git")

BASE = "# T\n前言\n\n## A\na1\n\n## B\nb1\nb2\nb3\n\n## C\nc1\n"


def locked(text=BASE):
    return cli.claude_md_sections(text)


def sections(text):
    return {k: body for k, _, body in cli.claude_md_section_list(text)}


def test_untouched_section_takes_new():
    current = BASE.replace("c1", "c-mine")
    new = BASE.replace("a1", "a-new")
    result, conflicts, _ = update.merge_sections(current, new, locked())
    assert conflicts == []
    assert sections(result)["## A"] == "a-new"
    assert sections(result)["## C"] == "c-mine"


def test_new_section_inserted_after_predecessor():
    new = BASE.replace("\n## B\n", "\n## A2\nnew\n\n## B\n")
    result, _, _ = update.merge_sections(BASE, new, locked())
    assert [k for k, _, _ in cli.claude_md_section_list(result)] == [
        "",
        "## A",
        "## A2",
        "## B",
        "## C",
    ]


def test_user_deleted_section_not_restored_and_removed_section_dropped():
    current = BASE.replace("## A\na1\n\n", "")  # 使用者刪掉 A
    new = BASE.replace("\n## C\nc1\n", "\n").replace("a1", "a-new")  # 模板移除 C、改 A
    result, conflicts, _ = update.merge_sections(current, new, locked())
    assert conflicts == []
    assert [k for k, _, _ in cli.claude_md_section_list(result)] == ["", "## B"]


def test_user_added_section_kept():
    current = BASE + "\n## Mine\nm\n"
    new = BASE.replace("\n## C\nc1\n", "\n")
    result, _, _ = update.merge_sections(current, new, locked())
    assert sections(result)["## Mine"] == "m"
    assert "## C" not in sections(result)


def test_both_changed_needs_base():
    current = BASE.replace("b1", "b-mine")
    new = BASE.replace("b3", "b-new")
    result, conflicts, needs_base = update.merge_sections(current, new, locked())
    assert conflicts == ["## B"] and needs_base
    assert sections(result)["## B"] == "b-mine\nb2\nb3"
    merged, conflicts, _ = update.merge_sections(current, new, locked(), BASE)
    assert conflicts == []
    assert sections(merged)["## B"] == "b-mine\nb2\nb-new"


def test_both_changed_same_line_conflicts_even_with_base():
    current = BASE.replace("b2", "mine")
    new = BASE.replace("b2", "theirs")
    _, conflicts, _ = update.merge_sections(current, new, locked(), BASE)
    assert conflicts == ["## B"]


def test_merge3():
    assert update.merge3("x\nb\nc\n", "a\nb\nc\n", "a\nb\nz\n") == "x\nb\nz\n"
    assert update.merge3("x\n", "a\n", "z\n") is None
