import json
import os
import sys
from pathlib import Path

import pytest
from conftest import REPO, cli, write

from claude_starter import lockfile


@pytest.fixture(autouse=True)
def isolated_user_settings(tmp_path, monkeypatch):
    """產生器會讀使用者層 settings 判斷全域 hook 是否已部署；測試一律指向 tmp，不讀真實的 ~/.claude。"""
    home = tmp_path / "claude-home"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home))
    return home


REAL_FILES = [
    "CLAUDE.md",
    "REVIEW.md",
    ".gitignore",
    ".claude/settings.json",
    ".claude/hooks/protect_files.py",
    ".claude/hooks/ruff_format.py",
    ".claude/hooks/stop_check.py",
    ".claude/hooks/session_start.py",
    "scripts/check.sh",
    ".github/workflows/ci.yml",
    ".github/workflows/claude-code-review.yml",
    ".github/CODEOWNERS",
    ".claude/skills/verify-app/SKILL.md",
    "docs/agents/project-instructions.md",
    "docs/guides/cloud-environment.md",
    ".claude/settings.local.json.example",
    ".claude/skills/plan-feature/SKILL.md",
    ".claude/skills/progress/SKILL.md",
    ".claude/skills/ship-pr/SKILL.md",
    ".claude/skills/steward/SKILL.md",
    ".claude/agents/verifier.md",
    ".claude/agents/architect.md",
    ".claude/agents/security-reviewer.md",
    "docs/agents/agent-task-contract.md",
    "docs/agents/delegation-guidelines.md",
    "docs/integrations/mcp/overview.md",
    "docs/integrations/mcp/examples/documentation.json",
]


def tree(root: Path):
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


@pytest.fixture
def real_target(tmp_path):
    target = tmp_path / "proj"
    assert cli.main(["--target", str(target)]) == 0
    return target


def hook_commands(settings):
    for entries in settings["hooks"].values():
        for entry in entries:
            for h in entry["hooks"]:
                yield entry.get("matcher"), h


LAUNCHER = 'sh "$CLAUDE_PROJECT_DIR"/.claude/hooks/run_hook.sh '


def hook_script(h):
    """`sh .../run_hook.sh <mode> <script>` → script 名稱。"""
    assert h["command"].startswith(LAUNCHER), h["command"]
    return h["command"].rsplit(" ", 1)[1]


# ---- 真實模板 ----


def test_list(capsys):
    assert cli.main(["--list"]) == 0
    out = capsys.readouterr().out
    assert "python-fastapi（預設）" in out
    assert "_template" not in out


def test_apply_default_stack_real_templates(real_target):
    for rel in REAL_FILES:
        assert (real_target / rel).is_file(), rel


def test_generated_settings_valid(real_target):
    settings = json.loads((real_target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert len(settings["hooks"]["PreToolUse"]) == 1
    # 專案層不可有 Bash 的 PreToolUse hook：內建 /steward 的 watch 會拒絕啟動
    assert not [e for e in settings["hooks"]["PreToolUse"] if "Bash" in e.get("matcher", "")]
    assert not (real_target / ".claude" / "hooks" / "block_dangerous_bash.py").exists()
    assert len(settings["hooks"]["PostToolUse"]) == 1
    assert (real_target / ".claude" / "hooks" / "run_hook.sh").is_file()
    for _, h in hook_commands(settings):
        script = hook_script(h)
        assert (real_target / ".claude" / "hooks" / script).is_file(), script
    matchers = {hook_script(h): m for m, h in hook_commands(settings)}
    assert set(matchers["protect_files.py"].split("|")) == {
        "Read",
        "Edit",
        "MultiEdit",
        "Write",
        "Grep",
    }
    ruff = [h for _, h in hook_commands(settings) if h["command"].endswith("ruff_format.py")]
    assert len(ruff) == 1 and 0 < ruff[0]["timeout"] <= 60
    deny = settings["permissions"]["deny"]
    for rule in (
        "Bash(git add -A)",
        "Bash(git add .)",
        "Bash(git add --all)",
        "Bash(git commit -a:*)",
    ):
        assert rule in deny, rule
    assert "Bash(uv run alembic downgrade:*)" in deny  # stack deny 也合併進來
    assert "sandbox" not in settings  # sandbox 不預設啟用
    assert "Notification" not in settings["hooks"]  # 可選 hooks 不預設註冊
    assert [
        hook_script(h)
        for _, h in hook_commands({"hooks": {"S": settings["hooks"]["SessionStart"]}})
    ] == ["session_start.py"]
    assert (real_target / ".claude" / "hooks" / "README.md").is_file()
    assert (real_target / "docs" / "security" / "security-model.md").is_file()


def test_generated_markdown(real_target):
    claude_md = (real_target / "CLAUDE.md").read_text(encoding="utf-8")
    assert cli.MARKER not in claude_md
    assert "## 技術棧規則" in claude_md
    review = (real_target / "REVIEW.md").read_text(encoding="utf-8")
    scope = [
        line.strip()
        for line in (REPO / "stacks" / "python-fastapi" / "review-scope.txt")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    block = cli.SCOPE_BLOCK.search(review).group(1).strip().splitlines()
    assert block == scope


def test_reapply_idempotent(real_target):
    before = tree(real_target)
    assert cli.main(["--target", str(real_target)]) == 0
    assert tree(real_target) == before


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX 執行權限")
def test_hooks_executable(real_target):
    hooks = list((real_target / ".claude" / "hooks").glob("*.py"))
    assert hooks
    for h in hooks:
        assert os.stat(h).st_mode & 0o100, h.name


@pytest.mark.parametrize("platform", ["win32", "darwin", "linux"])
def test_hook_commands_platform_independent(tmp_path, monkeypatch, platform):
    monkeypatch.setattr(sys, "platform", platform)
    target = tmp_path / "proj"
    assert cli.main(["--target", str(target)]) == 0
    settings = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    core = json.loads((REPO / "core" / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert settings["hooks"]["PreToolUse"] == core["hooks"]["PreToolUse"]
    for _, h in hook_commands(settings):
        hook_script(h)
        assert "python" not in h["command"], h["command"]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX 執行權限")
def test_check_script_executable(real_target):
    script = real_target / "scripts" / "check.sh"
    assert os.stat(script).st_mode & 0o100
    assert script.read_bytes().count(b"\r") == 0
    assert "*.sh text eol=lf" in (real_target / "scripts" / ".gitattributes").read_text(
        encoding="utf-8"
    )


def test_stop_hook_registered(real_target):
    settings = json.loads((real_target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    commands = [h["command"] for e in settings["hooks"]["Stop"] for h in e["hooks"]]
    assert commands == [LAUNCHER + "soft stop_check.py"]


def test_stack_scripts_not_overwritten(fake_templates, tmp_path):
    write(fake_templates / "stacks" / "demo" / "scripts" / "check.sh", "#!/bin/sh\nexit 0\n")
    target = tmp_path / "proj"
    write(target / "scripts" / "check.sh", "custom\n")
    assert cli.main(["--target", str(target)]) == 0
    assert (target / "scripts" / "check.sh").read_text(encoding="utf-8") == "custom\n"
    assert cli.main(["--target", str(target), "--force"]) == 0
    assert (target / "scripts" / "check.sh").read_text(encoding="utf-8") == "#!/bin/sh\nexit 0\n"


def test_codeowners_composed(real_target):
    text = (real_target / ".github" / "CODEOWNERS").read_text(encoding="utf-8")
    core = (REPO / "core" / ".github" / "CODEOWNERS").read_text(encoding="utf-8")
    assert text.startswith(core)
    assert text.rstrip().endswith("/pyproject.toml      @<owner>")
    assert "接在 core" not in text  # stack 檔的註解不複製


def test_codeowners_without_stack_file(fake_templates, tmp_path):
    write(fake_templates / "core" / ".github" / "CODEOWNERS", "/.claude/ @<owner>\n")
    target = tmp_path / "proj"
    assert cli.main(["--target", str(target)]) == 0
    assert (target / ".github" / "CODEOWNERS").read_text(encoding="utf-8") == "/.claude/ @<owner>\n"


def test_stack_docs_do_not_overwrite_core_docs(fake_templates, tmp_path):
    write(fake_templates / "stacks" / "demo" / "docs" / "guides" / "extra.md", "stack\n")
    write(fake_templates / "stacks" / "demo" / "docs" / "README.md", "stack readme\n")
    target = tmp_path / "proj"
    assert cli.main(["--target", str(target)]) == 0
    assert (target / "docs" / "guides" / "extra.md").read_text(encoding="utf-8") == "stack\n"
    assert (target / "docs" / "README.md").read_text(encoding="utf-8") == "docs\n"


def test_launcher_files_copied(real_target):
    hooks = real_target / ".claude" / "hooks"
    assert (hooks / "run_hook.sh").read_bytes().count(b"\r") == 0
    assert "*.sh text eol=lf" in (hooks / ".gitattributes").read_text(encoding="utf-8")


# ---- 錯誤輸入 ----


def test_invalid_stack(tmp_path, capsys):
    target = tmp_path / "proj"
    assert cli.main(["--stack", "nope", "--target", str(target)]) == 1
    out = capsys.readouterr().out
    assert "找不到技術棧：nope" in out
    assert "python-fastapi" in out
    assert not target.exists()


def test_underscore_stack_rejected(tmp_path):
    assert cli.main(["--stack", "_template", "--target", str(tmp_path / "p")]) == 1


def test_target_is_file(tmp_path, capsys):
    target = write(tmp_path / "file.txt", "x")
    assert cli.main(["--target", str(target)]) == 1
    captured = capsys.readouterr()
    assert "不是資料夾" in captured.out + captured.err
    assert target.read_text(encoding="utf-8") == "x"


# ---- fixture 模板 ----


def test_apply_custom_stack(fake_templates, tmp_path):
    target = tmp_path / "proj"
    assert cli.main(["--stack", "demo", "--target", str(target)]) == 0
    assert (target / ".claude" / "hooks" / "demo_hook.py").is_file()
    assert (target / ".claude" / "hooks" / "core_hook.py").is_file()
    assert (target / ".claude" / "skills" / "demo-skill" / "SKILL.md").is_file()
    assert (target / ".claude" / "agents" / "demo-agent.md").is_file()
    settings = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert settings["permissions"]["allow"] == ["Bash(ls:*)", "Bash(demo:*)"]
    assert "_comment" not in settings
    claude_md = (target / "CLAUDE.md").read_text(encoding="utf-8")
    assert "- demo 指令" in claude_md and "## Demo 規則" in claude_md
    assert "app/**" in (target / "REVIEW.md").read_text(encoding="utf-8")
    assert ".demo-cache/" in (target / ".gitignore").read_text(encoding="utf-8")
    # 特殊處理的檔案不會被原樣複製
    assert not (target / "CLAUDE.base.md").exists()


def test_target_created(fake_templates, tmp_path):
    target = tmp_path / "a" / "b" / "c"
    assert cli.main(["--target", str(target)]) == 0
    assert (target / "CLAUDE.md").is_file()


def test_no_overwrite_by_default(fake_templates, tmp_path, capsys):
    target = tmp_path / "proj"
    write(target / "CLAUDE.md", "custom md")
    write(target / ".claude" / "settings.json", "{}")
    assert cli.main(["--target", str(target)]) == 0
    assert (target / "CLAUDE.md").read_text(encoding="utf-8") == "custom md"
    settings = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert "permissions" in settings and "hooks" in settings
    out = capsys.readouterr().out
    assert "略過（已存在）：CLAUDE.md" in out
    assert "既有 CLAUDE.md 未修改" in out
    assert "合併：.claude/settings.json" in out


def test_force_overwrites(fake_templates, tmp_path):
    target = tmp_path / "proj"
    write(target / "CLAUDE.md", "custom md")
    write(target / ".claude" / "settings.json", "{}")
    write(target / ".claude" / "hooks" / "core_hook.py", "custom")
    assert cli.main(["--target", str(target), "--force"]) == 0
    assert "## Demo 規則" in (target / "CLAUDE.md").read_text(encoding="utf-8")
    assert "permissions" in json.loads(
        (target / ".claude" / "settings.json").read_text(encoding="utf-8")
    )
    assert (target / ".claude" / "hooks" / "core_hook.py").read_text(
        encoding="utf-8"
    ) == "print('core')\n"


def test_force_keeps_custom_gitignore(fake_templates, tmp_path):
    target = tmp_path / "proj"
    write(target / ".gitignore", "my-rule/\n")
    assert cli.main(["--target", str(target), "--force"]) == 0
    text = (target / ".gitignore").read_text(encoding="utf-8")
    assert "my-rule/" in text and ".env" in text


# ---- 選用 hooks（D1、D2）與 stack rules / agents（F2）----


OPTIONAL = (".claude/hooks/notify.py", ".claude/hooks/block_dangerous_bash.py")


def test_optional_hooks_not_copied_by_default(real_target):
    for rel in OPTIONAL:
        assert not (real_target / rel).exists(), rel
    assert not (real_target / ".claude" / "settings.local.json").exists()


@pytest.mark.parametrize(
    "flags,scripts,events",
    [
        (["--with-notify"], ["notify.py"], {"Notification"}),
        (["--with-bash-guard"], ["block_dangerous_bash.py"], {"PreToolUse"}),
        (
            ["--with-notify", "--with-bash-guard"],
            ["notify.py", "block_dangerous_bash.py"],
            {"Notification", "PreToolUse"},
        ),
    ],
)
def test_optional_hooks_registered(tmp_path, flags, scripts, events):
    target = tmp_path / "proj"
    assert cli.main(["--target", str(target), *flags]) == 0
    hooks = target / ".claude" / "hooks"
    present = {p.name for p in hooks.glob("*.py")}
    for script in ("notify.py", "block_dangerous_bash.py"):
        assert (script in present) == (script in scripts), script
    local = json.loads((target / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
    assert set(local["hooks"]) == events
    registered = {hook_script(h) for _, h in hook_commands(local)}
    assert registered == set(scripts)
    assert ".claude/settings.local.json" in (target / ".gitignore").read_text(encoding="utf-8")
    shared = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert "Notification" not in shared["hooks"]
    assert "block_dangerous_bash.py" not in {hook_script(h) for _, h in hook_commands(shared)}


def test_bash_guard_only_in_local_settings(tmp_path, capsys):
    """--with-bash-guard：guard 註冊在 settings.local.json（Bash matcher、guard 模式），進 git 的 settings 不變。"""
    target = tmp_path / "proj"
    assert cli.main(["--target", str(target), "--with-bash-guard"]) == 0
    local = json.loads((target / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
    [(matcher, item)] = list(hook_commands(local))
    assert matcher == "Bash"
    assert item["command"] == LAUNCHER + "guard block_dangerous_bash.py"
    copied = (target / ".claude" / "hooks" / "block_dangerous_bash.py").read_bytes()
    assert copied == (REPO / "user" / "hooks" / "block_dangerous_bash.py").read_bytes()
    assert "/steward watch 將無法啟動" in capsys.readouterr().err
    shared = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert not [e for e in shared["hooks"]["PreToolUse"] if "Bash" in e.get("matcher", "")]


def test_optional_hooks_merge_existing_local(tmp_path):
    target = tmp_path / "proj"
    write(
        target / ".claude" / "settings.local.json",
        json.dumps({"permissions": {"allow": ["Bash(make:*)"]}}),
    )
    assert cli.main(["--target", str(target), "--with-notify"]) == 0
    local = json.loads((target / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
    assert local["permissions"]["allow"] == ["Bash(make:*)"]
    assert "Notification" in local["hooks"]
    assert cli.main(["--target", str(target), "--with-notify"]) == 0
    again = json.loads((target / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
    assert again == local


def test_with_session_start_is_noop(tmp_path, capsys):
    """session_start.py 已預設註冊；舊參數仍可用，只印提示，不產生 settings.local.json。"""
    target = tmp_path / "proj"
    assert cli.main(["--target", str(target), "--with-session-start"]) == 0
    assert "不再需要 --with-session-start" in capsys.readouterr().out
    assert not (target / ".claude" / "settings.local.json").exists()
    assert (target / ".claude" / "hooks" / "session_start.py").is_file()


def test_warns_without_global_guard(tmp_path, capsys):
    assert cli.main(["--target", str(tmp_path / "proj")]) == 0
    captured = capsys.readouterr()
    assert "沒有部署全域的危險指令 guard" in captured.err
    assert "4b." in captured.out


def test_no_warning_with_global_guard(tmp_path, isolated_user_settings, capsys):
    deploy_global_guard(isolated_user_settings)
    assert cli.main(["--target", str(tmp_path / "proj")]) == 0
    captured = capsys.readouterr()
    assert "沒有部署全域的危險指令 guard" not in captured.err
    assert "4b." not in captured.out


# ---- lock 檔 ----

LOCK = ".claude/claude-starter.lock.json"
# 不記 hash 的檔案：settings.json、.gitignore 走合併；settings.local.json 不列入；lock 本身
NOT_IN_LOCK = {".claude/settings.json", ".gitignore", ".claude/settings.local.json", LOCK}


def read_lock(target):
    return json.loads((target / LOCK).read_text(encoding="utf-8"))


def test_lock_lists_every_template_file(real_target):
    lock = read_lock(real_target)
    assert lock["schema"] == 1
    assert lock["version"] == cli.__version__
    assert lock["stack"] == "python-fastapi"
    assert lock["options"] == []
    files = set(tree(real_target)) - NOT_IN_LOCK
    assert set(lock["files"]) == files
    for rel, entry in lock["files"].items():
        assert entry["origin"] == "template", rel
        assert entry["sha256"] == lockfile.hash_file(real_target / rel), rel
    claude_md = lock["files"]["CLAUDE.md"]
    assert claude_md["merge"] == "sections"
    assert "## Quality Gate" in claude_md["sections"] and "" in claude_md["sections"]
    assert "session_start.py" in lock["managed"]["settings"]["hooks"]
    assert "Bash(git push --force*)" in lock["managed"]["settings"]["permissions"]["deny"]
    assert ".claude/settings.local.json" in lock["managed"]["gitignore"]
    assert (real_target / LOCK).read_bytes().count(b"\r\n") == 0


def test_lock_unchanged_on_rerun(real_target, capsys):
    before = (real_target / LOCK).read_bytes()
    for _ in range(2):
        assert cli.main(["--target", str(real_target)]) == 0
        assert (real_target / LOCK).read_bytes() == before
    assert f"已是最新：{LOCK}" in capsys.readouterr().out


def test_lock_keeps_hash_of_modified_file(real_target):
    """使用者改過的檔案重跑時被略過，lock 保留寫入當下的 hash（之後才能判斷為已修改）。"""
    original = read_lock(real_target)["files"]["CLAUDE.md"]
    write(real_target / "CLAUDE.md", "# 改過\n")
    assert cli.main(["--target", str(real_target)]) == 0
    assert read_lock(real_target)["files"]["CLAUDE.md"] == original
    assert lockfile.classify(read_lock(real_target), real_target, "CLAUDE.md") == lockfile.MODIFIED


def test_lock_force_records_new_hash(real_target):
    write(real_target / "REVIEW.md", "# 改過\n")
    assert cli.main(["--target", str(real_target), "--force"]) == 0
    entry = read_lock(real_target)["files"]["REVIEW.md"]
    assert entry["sha256"] == lockfile.hash_file(real_target / "REVIEW.md")


def test_lock_preexisting_and_identical(tmp_path):
    """產生前已存在：內容不同記為 preexisting（不記 hash），與模板相同記為 template。"""
    target = tmp_path / "proj"
    write(target / "CLAUDE.md", "# 我的專案\n")
    reference = tmp_path / "ref"
    assert cli.main(["--target", str(reference)]) == 0
    same = ".claude/hooks/protect_files.py"
    write(target / same, (reference / same).read_text(encoding="utf-8"))
    assert cli.main(["--target", str(target)]) == 0
    files = read_lock(target)["files"]
    assert files["CLAUDE.md"] == {"origin": "preexisting"}
    assert files[same] == read_lock(reference)["files"][same]


def test_lock_legacy_project_marks_unknown(real_target, capsys):
    """沒有 lock 的舊 claude-starter 專案重跑：與模板不同的既有檔案記為 unknown。"""
    (real_target / LOCK).unlink()
    write(real_target / "CLAUDE.md", "# 舊版模板或使用者修改\n")
    assert cli.main(["--target", str(real_target)]) == 0
    files = read_lock(real_target)["files"]
    assert files["CLAUDE.md"] == {"origin": "unknown"}
    assert files["REVIEW.md"]["origin"] == "template"  # 與模板相同
    assert "無法判斷是否被修改" in capsys.readouterr().out


def test_lock_options_persist(tmp_path):
    target = tmp_path / "proj"
    assert cli.main(["--target", str(target), "--with-notify"]) == 0
    assert cli.main(["--target", str(target), "--with-bash-guard"]) == 0
    lock = read_lock(target)
    assert lock["options"] == ["with-bash-guard", "with-notify"]
    assert lock["files"][".claude/hooks/notify.py"]["origin"] == "template"
    assert lock["files"][".claude/hooks/block_dangerous_bash.py"]["origin"] == "template"


def test_lock_source_commit(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CLAUDE_STARTER_SOURCE_COMMIT", "a" * 40)
    target = tmp_path / "proj"
    assert cli.main(["--target", str(target)]) == 0
    assert read_lock(target)["source"] == {"url": None, "commit": "a" * 40, "dirty": False}
    monkeypatch.setenv("CLAUDE_STARTER_SOURCE_COMMIT", "")
    assert cli.main(["--target", str(tmp_path / "other")]) == 0
    assert "之後 update 將沒有合併基準" in capsys.readouterr().err


def test_no_lock_when_apply_fails(tmp_path, monkeypatch):
    target = tmp_path / "proj"
    write(target / ".claude" / "settings.json", "{}")
    monkeypatch.setattr(cli, "merge_into_existing", lambda existing, template, managed: existing)
    assert cli.main(["--target", str(target)]) == 1
    assert not (target / LOCK).exists()


@pytest.mark.parametrize("content", ["{not json", "[]"])
def test_invalid_lock_aborts_without_writing(tmp_path, capsys, content):
    target = tmp_path / "proj"
    write(target / LOCK, content)
    assert cli.main(["--target", str(target)]) == 1
    assert sorted(tree(target)) == [LOCK]
    assert "未做任何修改" in capsys.readouterr().err


def test_stack_rules_and_agents_copied(fake_templates, tmp_path):
    write(
        fake_templates / "stacks" / "demo" / "rules" / "db.md",
        "---\npaths:\n  - db/**\n---\n- rule\n",
    )
    target = tmp_path / "proj"
    assert cli.main(["--target", str(target)]) == 0
    assert (target / ".claude" / "rules" / "db.md").is_file()
    assert (target / ".claude" / "agents" / "demo-agent.md").is_file()


# ---- 既有專案：settings.json 合併、雜物、--stack 驗證 ----


def test_existing_settings_registers_hooks(tmp_path):
    target = tmp_path / "proj"
    write(
        target / ".claude" / "settings.json",
        json.dumps({"permissions": {"allow": ["Bash(make:*)"]}}),
    )
    assert cli.main(["--target", str(target)]) == 0
    settings = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert settings["permissions"]["allow"][0] == "Bash(make:*)"
    scripts = [hook_script(h) for _, h in hook_commands(settings)]
    for script in ("protect_files.py", "ruff_format.py"):
        assert scripts.count(script) == 1, script
    assert "block_dangerous_bash.py" not in scripts
    assert "Bash(git add .)" in settings["permissions"]["deny"]


OLD_BASH_FORMATS = [
    'python3 -X utf8 "$CLAUDE_PROJECT_DIR"/.claude/hooks/block_dangerous_bash.py',
    'sh "$CLAUDE_PROJECT_DIR"/.claude/hooks/run_hook.sh guard block_dangerous_bash.py',
]


def existing_with_bash_hook(target, command):
    write(
        target / ".claude" / "settings.json",
        json.dumps(
            {
                "hooks": {
                    "PreToolUse": [
                        {"matcher": "Bash", "hooks": [{"type": "command", "command": command}]}
                    ]
                }
            }
        ),
    )


def deploy_global_guard(home):
    command = '"/usr/bin/python3" -X utf8 "' + str(home) + '/hooks/block_dangerous_bash.py"'
    write(
        home / "settings.json",
        json.dumps(
            {
                "hooks": {
                    "PreToolUse": [
                        {"matcher": "Bash", "hooks": [{"type": "command", "command": command}]}
                    ]
                }
            }
        ),
    )


@pytest.mark.parametrize("old", OLD_BASH_FORMATS)
def test_retired_bash_hook_removed_when_global_deployed(
    tmp_path, isolated_user_settings, capsys, old
):
    target = tmp_path / "proj"
    existing_with_bash_hook(target, old)
    deploy_global_guard(isolated_user_settings)
    assert cli.main(["--target", str(target)]) == 0
    settings = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert "block_dangerous_bash.py" not in {hook_script(h) for _, h in hook_commands(settings)}
    assert not [e for e in settings["hooks"]["PreToolUse"] if e.get("matcher") == "Bash"]
    assert "移除專案層註冊：block_dangerous_bash.py" in capsys.readouterr().out


@pytest.mark.parametrize("old", OLD_BASH_FORMATS)
def test_retired_bash_hook_kept_without_global(tmp_path, capsys, old):
    """全域層沒部署時保留專案層的 guard（多擋），並警告 watch 無法啟動。"""
    target = tmp_path / "proj"
    existing_with_bash_hook(target, old)
    assert cli.main(["--target", str(target)]) == 0
    settings = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert old in [h["command"] for _, h in hook_commands(settings)]
    err = capsys.readouterr().err
    assert "保留專案層的 block_dangerous_bash.py" in err and "claude-starter user install" in err


def test_retired_bash_hook_kept_when_user_settings_invalid(tmp_path, isolated_user_settings):
    target = tmp_path / "proj"
    existing_with_bash_hook(target, OLD_BASH_FORMATS[1])
    write(isolated_user_settings / "settings.json", "{not json")
    assert cli.main(["--target", str(target)]) == 0
    settings = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert OLD_BASH_FORMATS[1] in [h["command"] for _, h in hook_commands(settings)]


def test_global_hook_with_project_dir_does_not_count(tmp_path, isolated_user_settings):
    """使用者層的指令若仍指向 $CLAUDE_PROJECT_DIR，不算全域部署。"""
    target = tmp_path / "proj"
    existing_with_bash_hook(target, OLD_BASH_FORMATS[1])
    write(
        isolated_user_settings / "settings.json",
        json.dumps(
            {
                "hooks": {
                    "PreToolUse": [
                        {
                            "matcher": "Bash",
                            "hooks": [{"type": "command", "command": OLD_BASH_FORMATS[1]}],
                        }
                    ]
                }
            }
        ),
    )
    assert cli.main(["--target", str(target)]) == 0
    settings = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert OLD_BASH_FORMATS[1] in [h["command"] for _, h in hook_commands(settings)]


@pytest.mark.parametrize("content", ["{not json", "[]", '{"hooks": []}'])
def test_invalid_existing_settings_aborts(tmp_path, capsys, content):
    target = tmp_path / "proj"
    write(target / ".claude" / "settings.json", content)
    before = tree(target)
    assert cli.main(["--target", str(target)]) == 1
    assert tree(target) == before
    assert "無法解析" in capsys.readouterr().err


def test_force_keeps_existing_permissions(tmp_path):
    target = tmp_path / "proj"
    write(
        target / ".claude" / "settings.json",
        json.dumps({"permissions": {"allow": ["Bash(make:*)"]}, "model": "x"}),
    )
    assert cli.main(["--target", str(target), "--force"]) == 0
    settings = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert "Bash(make:*)" in settings["permissions"]["allow"]
    assert settings["model"] == "x"
    assert "protect_files.py" in {hook_script(h) for _, h in hook_commands(settings)}


def test_existing_settings_reapply_idempotent(tmp_path, capsys):
    target = tmp_path / "proj"
    write(
        target / ".claude" / "settings.json",
        json.dumps({"permissions": {"allow": ["Bash(make:*)"]}}),
    )
    assert cli.main(["--target", str(target)]) == 0
    before = tree(target)
    capsys.readouterr()
    assert cli.main(["--target", str(target)]) == 0
    assert tree(target) == before
    assert "已是最新：.claude/settings.json" in capsys.readouterr().out


def test_unregistered_hook_fails(tmp_path, monkeypatch, capsys):
    target = tmp_path / "proj"
    write(target / ".claude" / "settings.json", "{}")
    monkeypatch.setattr(cli, "merge_into_existing", lambda existing, template, managed: existing)
    assert cli.main(["--target", str(target)]) == 1
    err = capsys.readouterr().err
    assert "已複製但未註冊" in err
    assert "protect_files.py" in err and "stop_check.py" in err


def test_junk_files_not_copied(fake_templates, tmp_path):
    for name in cli.JUNK_NAMES:
        write(fake_templates / "core" / name, "junk")
        write(fake_templates / "core" / "docs" / name, "junk")
        write(fake_templates / "stacks" / "demo" / "hooks" / name, "junk")
    target = tmp_path / "proj"
    assert cli.main(["--target", str(target)]) == 0
    assert not [p for p in target.rglob("*") if p.name in cli.JUNK_NAMES]


@pytest.mark.parametrize("stack", ["../core", "../stacks/python-fastapi", "python-fastapi/"])
def test_stack_path_traversal_rejected(tmp_path, stack):
    target = tmp_path / "proj"
    assert cli.main(["--stack", stack, "--target", str(target)]) == 1
    assert not target.exists()
