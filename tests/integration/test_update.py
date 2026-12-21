"""claude-starter update：計畫分類、--apply 的前置檢查、分支與 commit。全部在 tmp git repo，不連網路。"""

import json
import shutil
import subprocess

import pytest
from conftest import cli, write

from claude_starter import lockfile

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="需要 git")

OLD, NEW = "a" * 40, "b" * 40
BRANCH = f"chore/claude-starter-v{cli.__version__}"


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """不讀真實的 ~/.claude 與 git 全域設定；來源 commit 固定，lock 內容可重現。"""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude-home"))
    monkeypatch.setenv("CLAUDE_STARTER_SOURCE_COMMIT", OLD)
    # 合併基準：快取放 tmp；來源指向不存在的本機路徑，clone 立即失敗，不連網路
    monkeypatch.setenv("CLAUDE_STARTER_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("CLAUDE_STARTER_SOURCE_URL", str(tmp_path / "no-such-repo"))
    gitconfig = write(tmp_path / "gitconfig", "")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for key in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(key, "t")
    for key in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(key, "t@example.com")


def git(repo, *args):
    result = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8", check=True
    )
    return result.stdout.strip()


def commit_all(repo, message="change"):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)


def snapshot(root):
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git" not in p.relative_to(root).parts
    }


@pytest.fixture
def project(fake_templates, tmp_path, monkeypatch):
    """用假模板 v1 產生並 commit 的專案；之後測試改模板（v2）並換來源 commit。"""
    target = tmp_path / "proj"
    assert cli.main(["--target", str(target)]) == 0
    git(target, "init", "-q", "-b", "main")
    commit_all(target, "init")
    monkeypatch.setenv("CLAUDE_STARTER_SOURCE_COMMIT", NEW)
    return target


def update(target, *args):
    return cli.main(["update", "--target", str(target), *args])


def plan_of(target, capsys):
    capsys.readouterr()
    assert update(target, "--json") == 0
    return json.loads(capsys.readouterr().out)


def apply(target, *args):
    return update(target, "--apply", "--no-check", *args)


def read_lock(target):
    return lockfile.load(target)


# ---- 計畫 ----


def test_plan_writes_nothing(project, fake_templates, capsys):
    write(fake_templates / "core" / "docs" / "README.md", "docs v2\n")
    write(fake_templates / "core" / "docs" / "new.md", "new\n")
    before = snapshot(project)
    assert update(project) == 0
    out = capsys.readouterr().out
    assert "docs/README.md" in out and "docs/new.md" in out
    assert snapshot(project) == before
    assert git(project, "status", "--porcelain") == ""
    assert git(project, "branch", "--show-current") == "main"


def test_plan_categories(project, fake_templates, capsys):
    core = fake_templates / "core"
    write(core / "docs" / "README.md", "docs v2\n")  # 未修改 → update
    write(core / ".claude" / "hooks" / "core_hook.py", "print('v2')\n")  # 兩邊都改 → merge
    write(project / ".claude" / "hooks" / "core_hook.py", "print('mine')\n")
    write(project / "REVIEW.md", "# 我的 review\n")  # 只有使用者改 → custom
    write(core / "docs" / "new.md", "new\n")  # 新增
    write(core / "docs" / "clash.md", "template\n")  # 路徑衝突
    write(project / "docs" / "clash.md", "mine\n")
    write(core / "docs" / "same.md", "same\n")  # 新增但磁碟已有相同內容 → adopt
    write(project / "docs" / "same.md", "same\n")
    (fake_templates / "stacks" / "demo" / "agents" / "demo-agent.md").unlink()  # 廢棄未改 → remove
    shutil.rmtree(fake_templates / "stacks" / "demo" / "skills")  # 廢棄已改
    write(project / ".claude" / "skills" / "demo-skill" / "SKILL.md", "mine\n")
    commit_all(project)
    actions = plan_of(project, capsys)["actions"]
    assert actions["update"] == ["docs/README.md"]
    assert actions["merge"] == [".claude/hooks/core_hook.py"]
    assert actions["custom"] == ["REVIEW.md"]
    assert actions["add"] == ["docs/new.md"]
    assert actions["conflict"] == ["docs/clash.md"]
    assert actions["adopt"] == ["docs/same.md"]
    assert actions["remove"] == [".claude/agents/demo-agent.md"]
    assert actions["obsolete_modified"] == [".claude/skills/demo-skill/SKILL.md"]


def test_plan_up_to_date(project, capsys):
    """模板沒變（只有來源 commit 不同）時，計畫只更新 lock。"""
    plan = plan_of(project, capsys)
    assert not any(plan["actions"][k] for k in ("add", "update", "merge", "remove"))
    assert plan["lock_changed"] is True


def test_no_changes_does_not_create_branch(project, monkeypatch, capsys):
    monkeypatch.setenv("CLAUDE_STARTER_SOURCE_COMMIT", OLD)
    assert apply(project) == 0
    assert "已是最新" in capsys.readouterr().out
    assert git(project, "branch", "--list", BRANCH) == ""


def test_deleted_file_not_restored(project, fake_templates, capsys):
    write(fake_templates / "core" / "docs" / "README.md", "docs v2\n")
    (project / "docs" / "README.md").unlink()
    commit_all(project)
    assert plan_of(project, capsys)["actions"]["deleted"] == ["docs/README.md"]
    assert apply(project) == 0
    assert not (project / "docs" / "README.md").exists()


def test_local_and_preexisting_untouched(fake_templates, tmp_path, capsys):
    target = tmp_path / "proj"
    write(target / "docs" / "README.md", "我自己的 docs\n")
    assert cli.main(["--target", str(target)]) == 0
    assert read_lock(target)["files"]["docs/README.md"] == {"origin": "preexisting"}
    write(target / ".claude" / "settings.local.json", '{"env": {"X": "1"}}\n')
    write(target / "CLAUDE.local.md", "個人\n")
    git(target, "init", "-q", "-b", "main")
    commit_all(target, "init")
    write(fake_templates / "core" / "docs" / "README.md", "docs v2\n")
    before = snapshot(target)
    plan = plan_of(target, capsys)
    assert not any("docs/README.md" in files for files in plan["actions"].values())
    assert apply(target) == 0
    after = snapshot(target)
    for rel in ("docs/README.md", ".claude/settings.local.json", "CLAUDE.local.md"):
        assert after[rel] == before[rel], rel


# ---- 套用 ----


def test_apply_on_new_branch_and_commit(project, fake_templates, capsys):
    write(fake_templates / "core" / "docs" / "README.md", "docs v2\n")
    assert apply(project) == 0
    assert git(project, "branch", "--show-current") == BRANCH
    assert git(project, "status", "--porcelain") == ""
    assert git(project, "log", "-1", "--format=%s") == (
        f"chore: update claude-starter templates to v{cli.__version__}"
    )
    assert (project / "docs" / "README.md").read_text(encoding="utf-8") == "docs v2\n"
    lock = read_lock(project)
    assert lock["source"]["commit"] == NEW
    assert lockfile.classify(lock, project, "docs/README.md") == lockfile.UNMODIFIED
    out = capsys.readouterr().out
    assert f"git switch - && git branch -D {BRANCH}" in out


def test_apply_merge_keeps_original(project, fake_templates, capsys):
    write(fake_templates / "core" / "docs" / "README.md", "docs v2\n")
    write(project / "docs" / "README.md", "docs mine\n")
    commit_all(project)
    original = read_lock(project)["files"]["docs/README.md"]
    assert apply(project) == 0
    assert (project / "docs" / "README.md").read_text(encoding="utf-8") == "docs mine\n"
    starter_new = project / "docs" / "README.md.starter-new"
    assert starter_new.read_text(encoding="utf-8") == "docs v2\n"
    entry = read_lock(project)["files"]["docs/README.md"]
    assert entry["sha256"] == original["sha256"]
    assert entry["base"] == OLD  # 舊 hash 對應的來源 commit，之後三方合併用
    assert "README.md.starter-new" in capsys.readouterr().out


def test_apply_conflict_and_remove(project, fake_templates):
    write(fake_templates / "core" / "docs" / "clash.md", "template\n")
    write(project / "docs" / "clash.md", "mine\n")
    (fake_templates / "stacks" / "demo" / "agents" / "demo-agent.md").unlink()
    commit_all(project)
    assert apply(project) == 0
    assert (project / "docs" / "clash.md").read_text(encoding="utf-8") == "mine\n"
    assert (project / "docs" / "clash.md.starter-new").is_file()
    assert not (project / ".claude" / "agents" / "demo-agent.md").exists()
    lock = read_lock(project)
    assert ".claude/agents/demo-agent.md" not in lock["files"]
    assert "docs/clash.md" not in lock["files"]


def test_apply_settings_and_gitignore(project, fake_templates, capsys):
    core = fake_templates / "core"
    settings_path = core / ".claude" / "settings.json"
    settings = json.loads(settings_path.read_text(encoding="utf-8"))
    settings["permissions"] = {"allow": ["Bash(new:*)"]}  # 拿掉 Bash(ls:*)，新增 Bash(new:*)
    write(settings_path, json.dumps(settings))
    write(core / ".gitignore", "# 機密\n.env\n.cache/\n")
    plan = plan_of(project, capsys)
    assert plan["settings"]["added_permissions"] == ["allow: Bash(new:*)"]
    assert plan["settings"]["prune_candidates"] == ["allow: Bash(ls:*)"]
    assert plan["gitignore"] == [".cache/"]
    assert apply(project) == 0
    merged = json.loads((project / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert merged["permissions"]["allow"][-1] == "Bash(new:*)"
    assert "Bash(ls:*)" in merged["permissions"]["allow"]  # 只增不減
    assert ".cache/" in (project / ".gitignore").read_text(encoding="utf-8").splitlines()


def test_rollback_restores_project(project, fake_templates):
    write(fake_templates / "core" / "docs" / "README.md", "docs v2\n")
    write(fake_templates / "core" / "docs" / "clash.md", "template\n")
    write(project / "docs" / "clash.md", "mine\n")
    commit_all(project)
    before = snapshot(project)
    assert apply(project) == 0
    git(project, "switch", "-q", "-")
    git(project, "branch", "-q", "-D", BRANCH)
    assert snapshot(project) == before
    assert git(project, "status", "--porcelain") == ""


def test_no_commit(project, fake_templates):
    write(fake_templates / "core" / "docs" / "README.md", "docs v2\n")
    assert apply(project, "--no-commit") == 0
    assert git(project, "branch", "--show-current") == BRANCH
    assert "docs/README.md" in git(project, "status", "--porcelain")


# ---- 前置檢查：不符就不寫任何檔案 ----


def _refused(target, before, capsys, message):
    assert apply(target) == 1
    assert message in capsys.readouterr().err
    assert snapshot(target) == before


def test_refuses_dirty_worktree(project, fake_templates, capsys):
    write(fake_templates / "core" / "docs" / "README.md", "docs v2\n")
    write(project / "scratch.txt", "x\n")
    before = snapshot(project)
    _refused(project, before, capsys, "未 commit 的變更")
    assert git(project, "branch", "--list", BRANCH) == ""


def test_refuses_existing_branch(project, fake_templates, capsys):
    write(fake_templates / "core" / "docs" / "README.md", "docs v2\n")
    git(project, "branch", BRANCH)
    _refused(project, snapshot(project), capsys, "已存在")
    assert git(project, "branch", "--show-current") == "main"


def test_refuses_non_git(fake_templates, tmp_path, monkeypatch, capsys):
    target = tmp_path / "plain"
    assert cli.main(["--target", str(target)]) == 0
    monkeypatch.setenv("CLAUDE_STARTER_SOURCE_COMMIT", NEW)
    write(fake_templates / "core" / "docs" / "README.md", "docs v2\n")
    _refused(target, snapshot(target), capsys, "不是 git repo")


def test_invalid_lock(project, capsys):
    write(project / lockfile.LOCK_PATH, "{bad")
    assert update(project) == 1
    assert "無法解析" in capsys.readouterr().err


# ---- 沒有 lock 的舊專案 ----


def test_no_lock_only_adds_missing(project, fake_templates, capsys):
    (project / lockfile.LOCK_PATH).unlink()
    write(project / "REVIEW.md", "# 改過或舊版\n")
    commit_all(project)
    write(fake_templates / "core" / "docs" / "new.md", "new\n")
    plan = plan_of(project, capsys)
    assert plan["has_lock"] is False
    assert plan["actions"]["unknown"] == ["REVIEW.md"]
    assert plan["actions"]["add"] == ["docs/new.md"]
    assert apply(project) == 0
    assert (project / "REVIEW.md").read_text(encoding="utf-8") == "# 改過或舊版\n"
    assert not (project / "REVIEW.md.starter-new").exists()
    lock = read_lock(project)
    assert lock["files"]["REVIEW.md"] == {"origin": "unknown"}
    assert lock["files"]["docs/new.md"]["origin"] == "template"


def test_json_and_apply_exclusive(project):
    with pytest.raises(SystemExit):
        update(project, "--json", "--apply")


# ---- --prune-settings、--backup-dir ----


def test_prune_settings(project, fake_templates, capsys):
    settings_path = fake_templates / "core" / ".claude" / "settings.json"
    settings = json.loads(settings_path.read_text(encoding="utf-8"))
    settings["permissions"] = {"allow": ["Bash(new:*)"]}
    write(settings_path, json.dumps(settings))
    write(project / ".claude" / "settings.json", _with_user_rule(project))
    commit_all(project)
    capsys.readouterr()
    assert update(project, "--json", "--prune-settings") == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["settings"]["pruned"] == ["allow: Bash(ls:*)"]
    assert plan["settings"]["prune_candidates"] == []
    assert apply(project, "--prune-settings") == 0
    merged = json.loads((project / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert "Bash(ls:*)" not in merged["permissions"]["allow"]
    assert "Bash(mine:*)" in merged["permissions"]["allow"]  # 使用者自己加的保留
    assert "Bash(new:*)" in merged["permissions"]["allow"]


def _with_user_rule(project):
    settings = json.loads((project / ".claude" / "settings.json").read_text(encoding="utf-8"))
    settings["permissions"]["allow"].append("Bash(mine:*)")
    return json.dumps(settings)


def test_backup_dir_for_non_git(fake_templates, tmp_path, monkeypatch, capsys):
    target = tmp_path / "plain"
    assert cli.main(["--target", str(target)]) == 0
    monkeypatch.setenv("CLAUDE_STARTER_SOURCE_COMMIT", NEW)
    write(fake_templates / "core" / "docs" / "README.md", "docs v2\n")
    write(fake_templates / "core" / "docs" / "new.md", "new\n")
    old_lock = (target / lockfile.LOCK_PATH).read_bytes()
    capsys.readouterr()
    assert update(target, "--apply", "--no-check", "--backup-dir", str(tmp_path / "bk")) == 0
    out = capsys.readouterr().out
    assert (target / "docs" / "README.md").read_text(encoding="utf-8") == "docs v2\n"
    [folder] = list((tmp_path / "bk").iterdir())
    assert folder.name.startswith("backup-")
    assert (folder / "docs" / "README.md").read_text(encoding="utf-8") == "docs\n"
    assert (folder / lockfile.LOCK_PATH).read_bytes() == old_lock
    assert not (folder / "docs" / "new.md").exists()
    assert "docs/new.md" in out.split("刪除這次新增的檔案", 1)[1]
    assert not (target / ".git").exists()


def test_backup_dir_rejected_in_git(project, fake_templates, tmp_path, capsys):
    write(fake_templates / "core" / "docs" / "README.md", "docs v2\n")
    before = snapshot(project)
    assert update(project, "--apply", "--backup-dir", str(tmp_path / "bk")) == 1
    assert "不使用 --backup-dir" in capsys.readouterr().err
    assert snapshot(project) == before
    assert not (tmp_path / "bk").exists()


# ---- 遷移檔 ----


@pytest.fixture
def migration_dir(tmp_path, monkeypatch):
    """遷移檔放 tmp；專案的 lock 版本改成 0.1.0，讓 update 套用 0.1.0（不含）到目前版本的遷移檔。"""
    from claude_starter import migrations

    folder = tmp_path / "migrations"
    folder.mkdir()
    monkeypatch.setattr(migrations, "HERE", folder)
    return folder


def _migration(folder, version, **fields):
    data = {"version": version, "renamed": [], "removed": [], "notes": "", **fields}
    (folder / f"{version}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _old_lock(project):
    path = project / lockfile.LOCK_PATH
    data = json.loads(path.read_text(encoding="utf-8"))
    data["version"] = "0.1.0"
    write(path, json.dumps(data))
    commit_all(project, "old lock")


def _rename_template(fake_templates, src, dst, content=None):
    old = fake_templates / "core" / src
    text = old.read_text(encoding="utf-8") if content is None else content
    old.unlink()
    write(fake_templates / "core" / dst, text)


def test_migration_renames_unmodified_file(project, fake_templates, migration_dir, capsys):
    _migration(
        migration_dir,
        cli.__version__,
        renamed=[{"from": "docs/README.md", "to": "docs/guide.md"}],
        notes="README 改名為 guide",
    )
    _rename_template(fake_templates, "docs/README.md", "docs/guide.md", "docs v2\n")
    _old_lock(project)
    plan = plan_of(project, capsys)
    assert plan["migration"]["renamed"] == [["docs/README.md", "docs/guide.md"]]
    assert plan["actions"]["update"] == ["docs/guide.md"]
    assert plan["actions"]["add"] == [] and plan["actions"]["remove"] == []
    capsys.readouterr()
    assert update(project) == 0
    out = capsys.readouterr().out
    assert out.index("README 改名為 guide") < out.index("docs/README.md → docs/guide.md")
    assert apply(project) == 0
    assert not (project / "docs" / "README.md").exists()
    assert (project / "docs" / "guide.md").read_text(encoding="utf-8") == "docs v2\n"
    files = read_lock(project)["files"]
    assert "docs/guide.md" in files and "docs/README.md" not in files
    assert git(project, "status", "--porcelain") == ""


def test_migration_keeps_modified_file(project, fake_templates, migration_dir, capsys):
    _migration(
        migration_dir, cli.__version__, renamed=[{"from": "docs/README.md", "to": "docs/guide.md"}]
    )
    _rename_template(fake_templates, "docs/README.md", "docs/guide.md")
    write(project / "docs" / "README.md", "我改過\n")
    _old_lock(project)
    plan = plan_of(project, capsys)
    assert plan["migration"]["renamed"] == []
    assert plan["migration"]["rename_kept"] == [["docs/README.md", "docs/guide.md", "檔案被改過"]]
    assert plan["actions"]["obsolete_modified"] == ["docs/README.md"]
    assert plan["actions"]["add"] == ["docs/guide.md"]
    assert apply(project) == 0
    assert (project / "docs" / "README.md").read_text(encoding="utf-8") == "我改過\n"


def test_migrations_chain_across_versions(project, fake_templates, migration_dir, capsys):
    _migration(migration_dir, "0.1.0", renamed=[{"from": "docs/README.md", "to": "docs/x.md"}])
    _migration(migration_dir, "0.1.5", renamed=[{"from": "docs/README.md", "to": "docs/a.md"}])
    _migration(migration_dir, cli.__version__, renamed=[{"from": "docs/a.md", "to": "docs/b.md"}])
    _rename_template(fake_templates, "docs/README.md", "docs/b.md")
    _old_lock(project)
    plan = plan_of(project, capsys)
    # 0.1.0 是 lock 版本本身，不套用
    assert plan["migration"]["renamed"] == [["docs/README.md", "docs/b.md"]]
    assert plan["actions"]["add"] == []
    assert apply(project) == 0
    assert (project / "docs" / "b.md").read_text(encoding="utf-8") == "docs\n"
    assert not (project / "docs" / "README.md").exists()


def test_migration_removed_modified_file_kept(project, fake_templates, migration_dir, capsys):
    _migration(migration_dir, cli.__version__, removed=["docs/README.md"])
    (fake_templates / "core" / "docs" / "README.md").unlink()
    write(project / "docs" / "README.md", "我改過\n")
    _old_lock(project)
    plan = plan_of(project, capsys)
    assert plan["actions"]["obsolete_modified"] == ["docs/README.md"]
    assert apply(project) == 0
    assert (project / "docs" / "README.md").read_text(encoding="utf-8") == "我改過\n"


def test_migration_settings_removed(project, fake_templates, migration_dir, capsys):
    _migration(
        migration_dir,
        cli.__version__,
        settings_removed={"hooks": [], "permissions": {"allow": ["Bash(old:*)"]}},
    )
    path = project / ".claude" / "settings.json"
    settings = json.loads(path.read_text(encoding="utf-8"))
    settings["permissions"]["allow"].append("Bash(old:*)")
    write(path, json.dumps(settings))
    _old_lock(project)
    assert "allow: Bash(old:*)" in plan_of(project, capsys)["settings"]["prune_candidates"]
    assert apply(project, "--prune-settings") == 0
    merged = json.loads(path.read_text(encoding="utf-8"))
    assert "Bash(old:*)" not in merged["permissions"]["allow"]


def test_non_utf8_file_not_merged(project, fake_templates, capsys):
    """使用者以 Big5 存檔：不合併、新版另存 .starter-new，其他檔案照常處理（不讓整個 update 失敗）。"""
    write(fake_templates / "core" / "docs" / "README.md", "docs v2\n")
    big5 = "說明\n".encode("big5")
    (project / "docs" / "README.md").write_bytes(big5)
    write(fake_templates / "core" / "docs" / "new.md", "new\n")
    commit_all(project)
    plan = plan_of(project, capsys)
    assert plan["actions"]["merge"] == ["docs/README.md"]
    assert plan["actions"]["add"] == ["docs/new.md"]
    assert "UTF-8" in json.dumps(plan, ensure_ascii=False)
    assert apply(project) == 0
    assert (project / "docs" / "README.md").read_bytes() == big5
    assert (project / "docs" / "README.md.starter-new").read_text(encoding="utf-8") == "docs v2\n"
    assert (project / "docs" / "new.md").is_file()
