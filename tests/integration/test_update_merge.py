"""update 的三方合併：在 tmp 建假的 Claude-Starter repo（複製真實 core、stacks、src、init.py；
兩個 commit、沒有 tag），只靠 lock 的 source.commit 取得基準。全部不連網路。"""

import json
import shutil
import subprocess

import pytest
from conftest import REPO, cli, write

from claude_starter import lockfile

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="需要 git")

DOC = "docs/security/security-model.md"
BRANCH = f"chore/claude-starter-v{cli.__version__}"


def git(repo, *args):
    result = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8", check=True
    )
    return result.stdout.strip()


def commit_all(repo, message="change"):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def edit(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


@pytest.fixture
def starter(tmp_path, monkeypatch):
    """假 Claude-Starter repo（commit A），產生器指向它；回傳 (repo, 專案, commit A)。"""
    gitconfig = write(tmp_path / "gitconfig", "")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for key in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(key, "t")
    for key in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(key, "t@example.com")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude-home"))
    monkeypatch.setenv("CLAUDE_STARTER_CACHE", str(tmp_path / "cache"))

    repo = tmp_path / "starter"
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    for name in ("core", "stacks", "src"):
        shutil.copytree(REPO / name, repo / name, ignore=ignore)
    shutil.copy2(REPO / "init.py", repo / "init.py")
    (repo / "user" / "hooks").mkdir(parents=True)
    shutil.copy2(REPO / "user/hooks/block_dangerous_bash.py", repo / "user/hooks")
    git(repo, "init", "-q", "-b", "main")
    commit_a = commit_all(repo, "A")
    monkeypatch.setattr(cli, "CORE", repo / "core")
    monkeypatch.setattr(cli, "STACKS", repo / "stacks")
    monkeypatch.setattr(cli, "ROOT", repo)
    monkeypatch.setenv("CLAUDE_STARTER_SOURCE_URL", str(repo))
    monkeypatch.setenv("CLAUDE_STARTER_SOURCE_COMMIT", commit_a)

    project = tmp_path / "proj"
    assert cli.main(["--target", str(project)]) == 0
    git(project, "init", "-q", "-b", "main")
    commit_all(project, "init")
    return repo, project, commit_a


def release(repo, monkeypatch):
    """把模板目前的修改 commit 成新版（commit B），產生器的來源改成 B。"""
    commit_b = commit_all(repo, "B")
    monkeypatch.setenv("CLAUDE_STARTER_SOURCE_COMMIT", commit_b)
    return commit_b


def plan_of(project, capsys):
    capsys.readouterr()
    assert cli.main(["update", "--target", str(project), "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def apply(project):
    return cli.main(["update", "--target", str(project), "--apply", "--no-check"])


def test_clean_merge_from_source_commit(starter, monkeypatch, capsys):
    repo, project, commit_a = starter
    edit(repo / "core" / DOC, "# 安全模型", "# 安全模型\n\n模板新增的一行。")
    edit(project / DOC, "細節：", "專案自己加的一行。\n\n細節：")
    commit_all(project)
    release(repo, monkeypatch)
    plan = plan_of(project, capsys)
    assert plan["actions"]["merged"] == [DOC]
    assert commit_a[:12] in plan["merge_base"]
    assert git(repo, "tag") == ""  # 沒有 tag 也能合併

    assert apply(project) == 0
    text = (project / DOC).read_text(encoding="utf-8")
    assert "模板新增的一行。" in text and "專案自己加的一行。" in text
    assert not (project / (DOC + ".starter-new")).exists()
    assert "<<<<<<<" not in text
    entry = lockfile.load(project)["files"][DOC]
    assert entry["sha256"] == lockfile.hash_file(cli.CORE / DOC)
    assert "base" not in entry
    assert git(project, "status", "--porcelain") == ""


def test_conflict_keeps_original(starter, monkeypatch, capsys):
    repo, project, _ = starter
    edit(repo / "core" / DOC, "# 安全模型", "# 模板的標題")
    edit(project / DOC, "# 安全模型", "# 專案的標題")
    commit_all(project)
    release(repo, monkeypatch)
    plan = plan_of(project, capsys)
    assert plan["actions"]["merge"] == [DOC]
    assert plan["merge_notes"][DOC] == "有衝突"
    assert apply(project) == 0
    assert (project / DOC).read_text(encoding="utf-8").startswith("# 專案的標題")
    starter_new = (project / (DOC + ".starter-new")).read_text(encoding="utf-8")
    assert starter_new.startswith("# 模板的標題")


def test_claude_md_sections(starter, monkeypatch, capsys):
    """使用者改 Quality Gate、模板改「## Git」：各自保留，不需要基準。"""
    repo, project, _ = starter
    edit(repo / "core" / "CLAUDE.base.md", "## Git\n", "## Git\n- 模板新增的 Git 規則\n")
    claude_md = project / "CLAUDE.md"
    edit(claude_md, "## Quality Gate\n", "## Quality Gate\n專案自己的說明\n")
    commit_all(project)
    release(repo, monkeypatch)
    plan = plan_of(project, capsys)
    assert plan["actions"]["merged"] == ["CLAUDE.md"]
    assert plan["merge_base"] is None  # 段落沒有兩邊都改，不取基準
    assert apply(project) == 0
    text = claude_md.read_text(encoding="utf-8")
    assert "- 模板新增的 Git 規則" in text and "專案自己的說明" in text


def test_claude_md_same_section_uses_base(starter, monkeypatch, capsys):
    repo, project, commit_a = starter
    base_text = (repo / "core" / "CLAUDE.base.md").read_text(encoding="utf-8")
    git_section = base_text.split("## Git\n", 1)[1].split("\n## ", 1)[0].strip("\n").splitlines()
    assert len(git_section) >= 3
    edit(repo / "core" / "CLAUDE.base.md", git_section[-1], git_section[-1] + "\n- 模板新增")
    edit(project / "CLAUDE.md", git_section[0], "- 專案改寫的第一條")
    commit_all(project)
    release(repo, monkeypatch)
    plan = plan_of(project, capsys)
    assert plan["actions"]["merged"] == ["CLAUDE.md"]
    assert commit_a[:12] in plan["merge_base"]
    assert apply(project) == 0
    text = (project / "CLAUDE.md").read_text(encoding="utf-8")
    assert "- 專案改寫的第一條" in text and "- 模板新增" in text


def test_dirty_source_falls_back_to_tag(starter, monkeypatch, capsys):
    repo, project, commit_a = starter
    lock_path = project / lockfile.LOCK_PATH
    lock = lockfile.load(project)
    lock["source"]["dirty"] = True  # 產生時模板有未 commit 的修改：commit 不可信
    lockfile.save(project, lock)
    edit(repo / "core" / DOC, "# 安全模型", "# 安全模型\n\n模板新增的一行。")
    edit(project / DOC, "細節：", "專案自己加的一行。\n\n細節：")
    commit_all(project)
    release(repo, monkeypatch)

    plan = plan_of(project, capsys)
    assert plan["actions"]["merge"] == [DOC]
    assert plan["merge_notes"][DOC].startswith("沒有基準")

    git(repo, "tag", f"v{cli.__version__}", commit_a)
    plan = plan_of(project, capsys)
    assert plan["actions"]["merged"] == [DOC]
    assert f"v{cli.__version__}" in plan["merge_base"]
    assert lock_path.is_file()


def test_cache_works_offline(starter, monkeypatch, capsys, tmp_path):
    repo, project, _ = starter
    edit(repo / "core" / DOC, "# 安全模型", "# 安全模型\n\n模板新增的一行。")
    edit(project / DOC, "細節：", "專案自己加的一行。\n\n細節：")
    commit_all(project)
    release(repo, monkeypatch)
    assert plan_of(project, capsys)["actions"]["merged"] == [DOC]  # 建立快取
    moved = repo.rename(tmp_path / "moved")  # lock 記的來源網址已不可用
    monkeypatch.setattr(cli, "CORE", moved / "core")
    monkeypatch.setattr(cli, "STACKS", moved / "stacks")
    monkeypatch.setattr(cli, "ROOT", moved)
    assert plan_of(project, capsys)["actions"]["merged"] == [DOC]


# ---- --to ----


def test_to_ref(starter, monkeypatch, capsys):
    """--to：新版取自指定 commit，不是目前安裝的模板。"""
    repo, project, _ = starter
    edit(repo / "core" / DOC, "# 安全模型", "# 安全模型\n\nB 版的一行。")
    commit_b = release(repo, monkeypatch)
    edit(repo / "core" / DOC, "B 版的一行。", "安裝版（未發布）的一行。")  # 目前安裝的模板
    capsys.readouterr()
    assert cli.main(["update", "--target", str(project), "--json", "--to", commit_b]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["actions"]["update"] == [DOC]
    assert (
        cli.main(["update", "--target", str(project), "--apply", "--no-check", "--to", commit_b])
        == 0
    )
    text = (project / DOC).read_text(encoding="utf-8")
    assert "B 版的一行。" in text and "安裝版" not in text
    assert lockfile.load(project)["source"]["commit"] == commit_b


def test_to_unknown_ref(starter, capsys):
    _, project, _ = starter
    assert cli.main(["update", "--target", str(project), "--to", "no-such-ref"]) == 1
    assert "取不到 --to no-such-ref" in capsys.readouterr().err


# ---- --assume-ref：沒有 lock 的舊專案 ----


def legacy_project(repo, project, monkeypatch):
    """模擬第 2 項之前產生的專案：刪掉 lock；專案改 DOC 結尾，模板改 DOC 開頭並發布。"""
    (project / lockfile.LOCK_PATH).unlink()
    edit(project / DOC, "細節：", "專案自己加的一行。\n\n細節：")
    commit_all(project)
    edit(repo / "core" / DOC, "# 安全模型", "# 安全模型\n\n模板新增的一行。")
    return release(repo, monkeypatch)


def test_without_assume_ref_keeps_files(starter, monkeypatch, capsys):
    repo, project, _ = starter
    legacy_project(repo, project, monkeypatch)
    plan = plan_of(project, capsys)
    assert DOC in plan["actions"]["unknown"]
    assert plan["assumed"] == {}


def test_assume_ref_commit(starter, monkeypatch, capsys):
    repo, project, commit_a = starter
    legacy_project(repo, project, monkeypatch)
    capsys.readouterr()
    args = ["update", "--target", str(project), "--assume-ref", commit_a]
    assert cli.main([*args, "--json"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["actions"]["merged"] == [DOC]
    assert plan["actions"]["unknown"] == []
    assert plan["assumed"][DOC].startswith(commit_a)
    assert cli.main([*args, "--apply", "--no-check"]) == 0
    text = (project / DOC).read_text(encoding="utf-8")
    assert "模板新增的一行。" in text and "專案自己加的一行。" in text
    lock = lockfile.load(project)
    assert lock["files"][DOC]["origin"] == "template"
    assert lock["files"]["CLAUDE.md"]["merge"] == "sections"


def test_assume_ref_auto(starter, monkeypatch, capsys):
    repo, project, commit_a = starter
    legacy_project(repo, project, monkeypatch)
    capsys.readouterr()
    args = ["update", "--target", str(project), "--assume-ref", "auto"]
    assert cli.main([*args, "--json"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assumed = plan["assumed"]
    assert assumed[".claude/hooks/protect_files.py"] == f"{commit_a[:12]}（相同）"
    assert assumed[DOC] == f"{commit_a[:12]}（推測）"
    assert assumed["CLAUDE.md"].startswith(f"{commit_a[:12]}（推測")
    assert plan["actions"]["merged"] == [DOC]
    assert plan["actions"]["unknown"] == []
    assert cli.main([*args, "--apply", "--no-check"]) == 0
    text = (project / DOC).read_text(encoding="utf-8")
    assert "模板新增的一行。" in text and "專案自己加的一行。" in text
    assert lockfile.load(project)["files"][DOC].get("guessed") is None  # 合併後換成新版紀錄


def test_assume_ref_for_unknown_entries(starter, monkeypatch, capsys):
    """有 lock、但舊專案重跑時記為 unknown 的檔案，也能用 --assume-ref 反推。"""
    repo, project, _ = starter
    lock = lockfile.load(project)
    lock["files"][DOC] = {"origin": "unknown"}
    lockfile.save(project, lock)
    edit(project / DOC, "細節：", "專案自己加的一行。\n\n細節：")
    commit_all(project)
    edit(repo / "core" / DOC, "# 安全模型", "# 安全模型\n\n模板新增的一行。")
    release(repo, monkeypatch)
    capsys.readouterr()
    args = ["update", "--target", str(project), "--json", "--assume-ref", "auto"]
    assert cli.main(args) == 0
    plan = json.loads(capsys.readouterr().out)
    assert list(plan["assumed"]) == [DOC]
    assert plan["actions"]["merged"] == [DOC]
