from conftest import cli, write


def test_skip_existing(tmp_path, capsys):
    target = write(tmp_path / "f.md", "old")
    cli.write_if_allowed(target, "new", force=False, label="f.md")
    assert target.read_text(encoding="utf-8") == "old"
    assert "略過（已存在）：f.md" in capsys.readouterr().out


def test_force_overwrites(tmp_path, capsys):
    target = write(tmp_path / "f.md", "old")
    cli.write_if_allowed(target, "new", force=True, label="f.md")
    assert target.read_text(encoding="utf-8") == "new"
    assert "產生：f.md" in capsys.readouterr().out


def test_creates_parents(tmp_path):
    target = tmp_path / "a" / "b" / "f.md"
    cli.write_if_allowed(target, "content", force=False, label="f.md")
    assert target.read_text(encoding="utf-8") == "content"
