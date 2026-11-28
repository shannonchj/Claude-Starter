from conftest import cli, write


def _merge(tmp_path, *sources):
    target = tmp_path / "proj"
    target.mkdir(exist_ok=True)
    paths = []
    for i, text in enumerate(sources):
        p = tmp_path / f"src{i}"
        if text is not None:
            write(p, text)
        paths.append(p)
    cli.merge_gitignore(target, paths)
    gi = target / ".gitignore"
    return gi.read_text(encoding="utf-8") if gi.exists() else None


def test_creates_from_sources(tmp_path):
    out = _merge(tmp_path, "# 機密\n.env\n", "# Python\n__pycache__/\n")
    assert out == "# 機密\n.env\n\n# Python\n__pycache__/\n"


def test_existing_rule_not_duplicated(tmp_path):
    write(tmp_path / "proj" / ".gitignore", "node_modules/\n.env\n")
    out = _merge(tmp_path, "# 機密\n.env\n.env.*\n")
    assert out.splitlines().count(".env") == 1
    assert ".env.*" in out


def test_idempotent(tmp_path, capsys):
    first = _merge(tmp_path, "# 機密\n.env\n\n# OS\n.DS_Store\n")
    capsys.readouterr()
    second = _merge(tmp_path, "# 機密\n.env\n\n# OS\n.DS_Store\n")
    assert first == second
    assert "更新" not in capsys.readouterr().out


def test_comment_kept_when_first_rule_exists(tmp_path):
    write(tmp_path / "proj" / ".gitignore", ".env\n")
    out = _merge(tmp_path, "# 機密\n.env\n.env.*\n")
    assert out == ".env\n\n# 機密\n.env.*\n"


def test_stale_comment_not_attached(tmp_path):
    write(tmp_path / "proj" / ".gitignore", "ruleA\n# A\n")
    out = _merge(tmp_path, "# A\nruleA\n# B\nruleB\n")
    assert out == "ruleA\n# A\n\n# B\nruleB\n"


def test_paragraph_comment_follows_first_new_rule(tmp_path):
    """同段落（無空行、無新註解）：段落註解跟著第一條新增規則加入。"""
    write(tmp_path / "proj" / ".gitignore", "ruleA\n")
    out = _merge(tmp_path, "# 段落\nruleA\nruleB\n")
    assert out == "ruleA\n\n# 段落\nruleB\n"


def test_missing_source(tmp_path):
    assert _merge(tmp_path, None) is None


def test_empty_target_file(tmp_path):
    write(tmp_path / "proj" / ".gitignore", "")
    assert _merge(tmp_path, ".env\n") == ".env\n"


def test_target_without_trailing_blank_gets_separator(tmp_path):
    write(tmp_path / "proj" / ".gitignore", "dist/")
    assert _merge(tmp_path, ".env\n") == "dist/\n\n.env\n"
