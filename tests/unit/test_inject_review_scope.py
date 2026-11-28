import pytest

from conftest import cli, write

REVIEW = "# Review\n\n```review-scope\nplaceholder/**\n```\n\nend\n"


def test_comments_and_blanks_removed(tmp_path):
    scope = write(tmp_path / "scope.txt", "# 註解\n\n  app/**  \n# x\ntests/**\n")
    out = cli.inject_review_scope(REVIEW, scope)
    assert "```review-scope\napp/**\ntests/**\n```" in out
    assert "placeholder" not in out
    assert out.endswith("\n\nend\n")


@pytest.mark.parametrize("content", [None, "# only comments\n\n"])
def test_missing_or_empty_scope(tmp_path, content):
    scope = tmp_path / "scope.txt"
    if content is not None:
        write(scope, content)
    assert cli.inject_review_scope(REVIEW, scope) == REVIEW


def test_no_block(tmp_path):
    scope = write(tmp_path / "scope.txt", "app/**\n")
    text = "# Review\n\n```text\nx\n```\n"
    assert cli.inject_review_scope(text, scope) == text


def test_only_first_block(tmp_path):
    scope = write(tmp_path / "scope.txt", "app/**\n")
    text = "```review-scope\na/**\n```\n\n```review-scope\nb/**\n```\n"
    out = cli.inject_review_scope(text, scope)
    assert out == "```review-scope\napp/**\n```\n\n```review-scope\nb/**\n```\n"


def test_crlf_block(tmp_path):
    scope = write(tmp_path / "scope.txt", "app/**\n")
    out = cli.inject_review_scope("```review-scope\r\nold/**\r\n```\r\n", scope)
    assert "app/**" in out and "old/**" not in out
