import copy

from conftest import cli

HOOK_A = {"matcher": "Bash", "hooks": [{"type": "command", "command": "a"}]}
HOOK_B = {"matcher": "Read", "hooks": [{"type": "command", "command": "b"}]}
HOOK_C = {"matcher": "Edit", "hooks": [{"type": "command", "command": "c"}]}


def test_permission_lists_dedup():
    result = cli.merge_settings(
        {"permissions": {"allow": ["A", "B"]}}, {"permissions": {"allow": ["B", "C"]}}
    )
    assert result["permissions"]["allow"] == ["A", "B", "C"]


def test_permission_scalar_overrides():
    result = cli.merge_settings(
        {"permissions": {"defaultMode": "default"}}, {"permissions": {"defaultMode": "plan"}}
    )
    assert result["permissions"]["defaultMode"] == "plan"


def test_hooks_events_merged():
    base = {"hooks": {"PreToolUse": [HOOK_A, HOOK_B]}}
    extra = {"hooks": {"PostToolUse": [HOOK_C]}}
    result = cli.merge_settings(base, extra)
    assert result["hooks"]["PreToolUse"] == [HOOK_A, HOOK_B]
    assert result["hooks"]["PostToolUse"] == [HOOK_C]


def test_identical_hook_entry_not_duplicated():
    base = {"hooks": {"PreToolUse": [HOOK_A]}}
    extra = {"hooks": {"PreToolUse": [copy.deepcopy(HOOK_A), HOOK_B]}}
    result = cli.merge_settings(base, extra)
    assert result["hooks"]["PreToolUse"] == [HOOK_A, HOOK_B]


def test_underscore_keys_dropped():
    result = cli.merge_settings({}, {"_comment": "x", "model": "m"})
    assert "_comment" not in result
    assert result["model"] == "m"


def test_other_keys_overridden():
    assert cli.merge_settings({"model": "a"}, {"model": "b"})["model"] == "b"


def test_inputs_not_mutated():
    base = {"permissions": {"allow": ["A"]}, "hooks": {"PreToolUse": [HOOK_A]}}
    extra = {"permissions": {"allow": ["B"]}, "hooks": {"PreToolUse": [HOOK_B]}}
    base_copy, extra_copy = copy.deepcopy(base), copy.deepcopy(extra)
    cli.merge_settings(base, extra)
    assert base == base_copy
    assert extra == extra_copy
