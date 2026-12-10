"""Devin protocol translation using actual entry points and isolated policy files."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from tests.runtime import REPO_ROOT, CliRunner, StubWriter

SCRIPT = "agents/devin/hooks/hook_adapter.py"
VERIFY = REPO_ROOT / "agents/hooks/verification_session.py"
sys.path.insert(0, str(REPO_ROOT / "agents/hooks/lib"))
import session_store as store


@pytest.fixture
def harness(isolated_project: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = isolated_project / "home"
    root = isolated_project / "harness"
    home.mkdir()
    rules = root / ".claude/hooks/rules"
    rules.mkdir(parents=True)
    shutil.copyfile(REPO_ROOT / "agents/hooks/rules/write_protected_paths.json", rules / "write_protected_paths.json")
    shutil.copyfile(REPO_ROOT / "agents/hooks/rules/secret_path_policy.json", rules / "secret_path_policy.json")
    shutil.copyfile(REPO_ROOT / "agents/hooks/rules/forbidden_commands.json", rules / "forbidden_commands.json")
    shutil.copyfile(REPO_ROOT / "agents/hooks/rules/allowed_commands.json", rules / "allowed_commands.json")
    (rules / "secret_content_patterns.json").write_text(
        json.dumps(
            {
                "fixture": {"pattern": "fixture-sensitive-marker", "message": "Fixture detected"},
            }
        )
    )
    (rules / "command_permissions.json").write_text((REPO_ROOT / "agents/command_permissions.json").read_text())
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("AGENT_HARNESS_ROOT", str(root))
    for name in (
        "AGENT_WRITE_PROTECTED_PATHS",
        "AGENT_SECRET_PATH_POLICY",
        "AGENT_SECRET_CONTENT_PATTERNS",
        "AGENT_COMMAND_PERMISSIONS",
        "AGENT_ALLOWED_COMMAND_RULES",
        "AGENT_FORBIDDEN_COMMAND_RULES",
    ):
        monkeypatch.delenv(name, raising=False)
    return root


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "--quiet", "-b", "main", str(root)], check=True)
    monkeypatch.setenv("DEVIN_PROJECT_DIR", str(root))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    return root


@pytest.mark.stateful
@pytest.mark.parametrize(
    "arguments",
    [
        ("native", "--help"),
        ("native", "compact"),
        ("audit", "denied"),
        ("audit", "tool"),
        ("audit", "compaction"),
        ("paths",),
        ("content",),
        ("shell", "/tmp/arbitrary-hook"),
    ],
)
def test_usage(run_cli: CliRunner, arguments: tuple[str, ...]) -> None:
    result = run_cli(SCRIPT, *arguments)
    assert result.returncode == 1
    assert "Usage" in result.stderr


@pytest.mark.stateful
def test_missing_registration_blocks_tools_with_devin_decision(run_in_process: CliRunner, project: Path) -> None:
    payload = {
        "hook_event_name": "PreToolUse",
        "session_id": "devin-session",
        "tool_name": "exec",
        "tool_input": {"command": "git status"},
    }
    result = run_in_process(SCRIPT, "native", "pre-tool-use", payload=payload, cwd=project)
    assert result.returncode == 0
    decision = json.loads(result.stdout)
    assert decision["decision"] == "block"
    assert "Verification" in decision["reason"]


@pytest.mark.stateful
def test_registered_session_allows_tools_via_devin_project_dir(run_in_process: CliRunner, project: Path) -> None:
    store.register(project, "devin", "devin-session")
    payload = {
        "hook_event_name": "PreToolUse",
        "session_id": "devin-session",
        "tool_name": "exec",
        "tool_input": {"command": "git status"},
    }
    result = run_in_process(SCRIPT, "native", "pre-tool-use", payload=payload, cwd=project)
    assert result.returncode == 0
    assert json.loads(result.stdout) == {}


@pytest.mark.stateful
def test_session_start_registers_the_devin_session(run_in_process: CliRunner, project: Path) -> None:
    payload = {
        "hook_event_name": "SessionStart",
        "source": "startup",
        "session_id": "devin-session",
    }
    result = run_in_process(SCRIPT, "native", "session-start", payload=payload, cwd=project)
    assert result.returncode == 0
    output = json.loads(result.stdout)
    assert "additionalContext" in output["hookSpecificOutput"]
    assert store.session_directory(store.SessionKey(project, "devin", "devin-session")).exists()


@pytest.mark.stateful
@pytest.mark.parametrize("command,blocked", [("git reset --hard", True), ("git status", False)])
def test_shell_git_guard(run_in_process: CliRunner, project: Path, command: str, blocked: bool) -> None:
    payload = {"tool_name": "exec", "tool_input": {"command": command}}
    result = run_in_process(SCRIPT, "shell", "git", payload=payload, cwd=project)
    assert result.returncode == (2 if blocked else 0)
    if blocked:
        assert "BLOCKED" in result.stderr


@pytest.mark.stateful
@pytest.mark.parametrize(
    "mode,payload,blocked_path",
    [
        ("command", {"tool_name": "exec", "tool_input": {"command": "cat .env"}}, ".env"),
        ("patch", {"tool_name": "write", "tool_input": {"file_path": "~/.ssh/config"}}, "~/.ssh/config"),
    ],
)
@pytest.mark.usefixtures("harness")
def test_secret_paths(run_in_process: CliRunner, mode: str, payload: dict, blocked_path: str) -> None:
    result = run_in_process(SCRIPT, "paths", mode, payload=payload)
    assert result.returncode == (2 if blocked_path else 0)
    if blocked_path:
        assert "BLOCKED" in result.stderr and blocked_path in result.stderr


@pytest.mark.stateful
@pytest.mark.usefixtures("harness")
def test_prompt_content_block_uses_devin_decision(run_in_process: CliRunner, project: Path) -> None:
    payload = {"hook_event_name": "UserPromptSubmit", "prompt": "fixture-sensitive-marker"}
    result = run_in_process(SCRIPT, "content", "prompt", payload=payload, cwd=project)
    assert result.returncode == 0
    assert json.loads(result.stdout)["decision"] == "block"


@pytest.mark.stateful
@pytest.mark.usefixtures("harness")
def test_write_content_block_uses_devin_decision(run_in_process: CliRunner, project: Path) -> None:
    payload = {
        "hook_event_name": "PreToolUse",
        "session_id": "devin-session",
        "tool_name": "write",
        "tool_input": {"file_path": "notes.txt", "content": "fixture-sensitive-marker"},
    }
    result = run_in_process(SCRIPT, "content", "write", payload=payload, cwd=project)
    assert result.returncode == 0
    decision = json.loads(result.stdout)
    assert decision["decision"] == "block"


def patch_payload(field: str, *paths: str) -> dict:
    return {
        "tool_name": "apply_patch",
        "tool_input": {
            field: "*** Begin Patch\n"
            + "".join(f"*** Update File: {path}\n@@\n-old\n+new\n" for path in paths)
            + "*** End Patch\n"
        },
    }


@pytest.mark.parametrize("field", ["patch", "input", "command"])
@pytest.mark.usefixtures("harness")
def test_patch_carrier_fields_resolve_the_same_targets(run_in_process: CliRunner, field: str) -> None:
    result = run_in_process(SCRIPT, "paths", "patch", payload=patch_payload(field, ".env.local"))
    assert result.returncode == 2
    assert ".env.local" in result.stderr


@pytest.mark.parametrize(
    "body",
    [
        "*** Begin Patch\n*** Delete File: ~/.ssh/config\n*** End Patch\n",
        "*** Begin Patch\n*** Update File: a.py\n*** Move to: ~/.ssh/config\n*** End Patch\n",
    ],
)
@pytest.mark.usefixtures("harness")
def test_patch_delete_and_move_targets_are_guarded(run_in_process: CliRunner, body: str) -> None:
    payload = {"tool_name": "apply_patch", "tool_input": {"patch": body}}
    result = run_in_process(SCRIPT, "paths", "patch", payload=payload)
    assert result.returncode == 2
    assert ".ssh" in result.stderr


@pytest.mark.usefixtures("harness")
def test_conflicting_patch_fields_are_rejected(run_in_process: CliRunner) -> None:
    payload = {
        "tool_name": "apply_patch",
        "tool_input": {
            "patch": "*** Begin Patch\n*** Update File: a.py\n*** End Patch\n",
            "command": "*** Begin Patch\n*** Update File: b.py\n*** End Patch\n",
        },
    }
    result = run_in_process(SCRIPT, "paths", "patch", payload=payload)
    assert result.returncode == 2
    assert "conflict" in result.stderr.lower()


@pytest.mark.stateful
@pytest.mark.parametrize("field", ["patch", "command"])
def test_lint_routes_apply_patch_targets_to_shared_diagnostics(
    run_in_process: CliRunner, tmp_path: Path, executable: StubWriter, field: str
) -> None:
    executable(
        "ruff",
        """
        import sys
        if "--output-format=concise" in sys.argv:
            print("ruff: F821 undefined name")
            sys.exit(1)
        """,
    )
    project = tmp_path / "repo"
    project.mkdir()
    (project / "x.py").write_text("x = 1\n")
    payload = patch_payload(field, "x.py") | {"cwd": str(project)}
    result = run_in_process(SCRIPT, "lint", payload=payload)
    assert result.returncode == 0
    assert result.stderr == ""
    row = json.loads(result.stdout)
    context = row["hookSpecificOutput"]["additionalContext"]
    assert "F821" in context
    assert str(project / "x.py") in context


@pytest.mark.usefixtures("harness")
def test_malformed_tool_input_is_rejected(run_in_process: CliRunner) -> None:
    result = run_in_process(SCRIPT, "lint", payload={"tool_name": "write", "tool_input": "oops"})
    assert result.returncode == 2
    assert "BLOCKED" in result.stderr
