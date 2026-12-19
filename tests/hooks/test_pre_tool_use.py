"""The single PreToolUse entry point answers exactly as the hook that decides would have answered alone."""

import io
import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from tests.runtime import REPO_ROOT, load_script_module

sys.path.insert(0, str(REPO_ROOT / "agents/hooks/lib"))
from hook_chain import Outcome

# The refusal the dispatcher passes through from the delegation guard, read from the guard itself.
guard_delegation = load_script_module("agents/hooks/guard_delegation.py", "guard_delegation_reason")

DISPATCHER = ".claude/hooks/pre_tool_use.py"
INSTALLED = {
    ".claude/hooks": "agents/hooks",
    ".codex/hooks": "agents/codex/hooks",
    ".devin/hooks": "agents/devin/hooks",
    ".gemini/config/hooks": "agents/antigravity/hooks",
}
SESSION = "dispatch-session"
FORBIDDEN = "sudo true"
SECRET_NOTES = "notes.txt"
REVIEWED = "rm /etc/hosts"
# Built at run time so this file itself holds no key-shaped text for the content guards to refuse.
AWS_KEY = "AKIA" + "Q" * 16
# Native session-start commands that register the session each provider's verification step looks up.
REGISTRATION = {
    "claude": (".claude/hooks/verification_session.py", "claude", "session-start"),
    "codex": (".claude/hooks/verification_session.py", "codex", "session-start"),
    "devin": (".devin/hooks/hook_adapter.py", "native", "session-start"),
    "antigravity": (".gemini/config/hooks/hook_adapter.py", "native", "session-start"),
}


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A home directory laid out as agent-harness installs the hooks, pointing at this source tree."""
    path = tmp_path / "home"
    for installed, source in INSTALLED.items():
        (path / installed).parent.mkdir(parents=True, exist_ok=True)
        (path / installed).symlink_to(REPO_ROOT / source)
    monkeypatch.setenv("HOME", str(path))
    for name in ("AGENT_HARNESS_ROOT", "AGENT_WRITE_PROTECTED_PATHS", "AGENT_SECRET_PATH_POLICY", "DEVIN_PROJECT_DIR"):
        monkeypatch.delenv(name, raising=False)
    return path


@pytest.fixture
def worktree(git_project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    # Audit logging refuses a state directory inside the working tree it describes.
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path.parent / (tmp_path.name + "-state")))
    (git_project / SECRET_NOTES).write_text(f"key = {AWS_KEY}\n")
    return git_project


def run(home: Path, relative: str, *arguments: str, payload: dict | str, cwd: Path) -> tuple[int, str, str]:
    # The dispatcher runs through its shebang, as the providers start it; the other hooks give expected answers.
    interpreter = [] if relative == DISPATCHER else [sys.executable, "-I", "-B"]
    result = subprocess.run(
        [*interpreter, str(home / relative), *arguments],
        input=payload if isinstance(payload, str) else json.dumps(payload),
        capture_output=True,
        text=True,
        cwd=cwd,
        timeout=60,
        check=False,
    )
    return result.returncode, result.stdout, result.stderr


def register(home: Path, provider: str, worktree: Path) -> None:
    script, *arguments = REGISTRATION[provider]
    payload = {
        "cwd": str(worktree),
        "session_id": SESSION,
        "conversationId": SESSION,
        "source": "startup",
        "hookEventName": "SessionStart",
        "workspacePaths": [str(worktree)],
    }
    status, _, stderr = run(home, script, *arguments, payload=payload, cwd=worktree)
    assert status == 0, stderr


def claude_call(worktree: Path, tool: str, values: dict) -> dict:
    return {"session_id": SESSION, "cwd": str(worktree), "tool_name": tool, "tool_input": values}


def antigravity_call(worktree: Path, tool: str, values: dict) -> dict:
    return {"conversationId": SESSION, "cwd": str(worktree), "toolCall": {"name": tool, "args": values}}


Call = Callable[[Path, str, dict], dict]
# provider, payload builder, tool, arguments, the hook that decides alone
DECIDING_HOOKS = [
    ("claude", claude_call, "Bash", {"command": FORBIDDEN}, (".claude/hooks/guard_command.py", "forbidden")),
    (
        "claude",
        claude_call,
        "Write",
        {"file_path": "~/.claude/hooks/x.py"},
        (".claude/hooks/guard_file.py", "harness"),
    ),
    ("claude", claude_call, "Read", {"file_path": SECRET_NOTES}, (".claude/hooks/guard_file.py", "read")),
    ("codex", claude_call, "Bash", {"command": FORBIDDEN}, (".codex/hooks/hook_adapter.py", "shell", "forbidden")),
    ("codex", claude_call, "Bash", {"command": "cat .env"}, (".codex/hooks/hook_adapter.py", "paths", "command")),
    ("devin", claude_call, "exec", {"command": FORBIDDEN}, (".devin/hooks/hook_adapter.py", "shell", "forbidden")),
    (
        "antigravity",
        antigravity_call,
        "run_command",
        {"CommandLine": FORBIDDEN},
        (".gemini/config/hooks/hook_adapter.py", "shell", "forbidden"),
    ),
]


@pytest.mark.stateful
@pytest.mark.parametrize(("provider", "call", "tool", "values", "deciding"), DECIDING_HOOKS)
def test_a_denial_is_the_deciding_hooks_own_answer(
    home: Path, worktree: Path, provider: str, call: Call, tool: str, values: dict, deciding: tuple[str, ...]
) -> None:
    register(home, provider, worktree)
    payload = call(worktree, tool, values)

    expected = run(home, deciding[0], *deciding[1:], payload=payload, cwd=worktree)
    assert expected[0] == 2 or "deny" in expected[1]
    assert run(home, DISPATCHER, provider, payload=payload, cwd=worktree) == expected


@pytest.mark.stateful
@pytest.mark.parametrize(
    ("provider", "call", "tool", "values"),
    [
        ("claude", claude_call, "Bash", {"command": "ls"}),
        ("claude", claude_call, "Glob", {"pattern": "*.py"}),
        ("codex", claude_call, "Bash", {"command": "ls"}),
        ("devin", claude_call, "exec", {"command": "ls"}),
    ],
)
def test_a_call_no_hook_objects_to_is_allowed(
    home: Path, worktree: Path, provider: str, call: Call, tool: str, values: dict
) -> None:
    register(home, provider, worktree)

    status, stdout, stderr = run(home, DISPATCHER, provider, payload=call(worktree, tool, values), cwd=worktree)

    assert (status, stderr) == (0, "")
    assert "deny" not in stdout and "ask" not in stdout


@pytest.mark.stateful
def test_antigravity_allows_with_its_allow_decision(home: Path, worktree: Path) -> None:
    register(home, "antigravity", worktree)
    payload = antigravity_call(worktree, "run_command", {"CommandLine": "ls"})

    assert run(home, DISPATCHER, "antigravity", payload=payload, cwd=worktree) == (0, '{"decision":"allow"}\n', "")


@pytest.mark.stateful
def test_an_unregistered_session_is_denied_by_verification_before_any_guard_runs(home: Path, worktree: Path) -> None:
    payload = claude_call(worktree, "Bash", {"command": FORBIDDEN})

    expected = run(
        home, ".claude/hooks/verification_session.py", "claude", "pre-tool-use", payload=payload, cwd=worktree
    )
    assert json.loads(expected[1])["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert run(home, DISPATCHER, "claude", payload=payload, cwd=worktree) == expected


@pytest.mark.stateful
def test_a_payload_that_is_not_json_is_denied(home: Path, worktree: Path) -> None:
    status, stdout, _ = run(home, DISPATCHER, "claude", payload="not json", cwd=worktree)

    assert status == 2 or json.loads(stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.stateful
@pytest.mark.parametrize("arguments", [(), ("unknown",), ("claude", "extra")])
def test_an_unknown_provider_is_refused(home: Path, worktree: Path, arguments: tuple[str, ...]) -> None:
    status, _, stderr = run(home, DISPATCHER, *arguments, payload="{}", cwd=worktree)

    assert status == 2
    assert stderr.startswith("BLOCKED:")


@pytest.mark.stateful
@pytest.mark.parametrize(
    ("provider", "call", "tool", "values", "deciding"),
    [
        ("claude", claude_call, "Bash", {"command": REVIEWED}, (".claude/hooks/guard_command.py", "allowed")),
        (
            "antigravity",
            antigravity_call,
            "run_command",
            {"CommandLine": REVIEWED},
            (".gemini/config/hooks/hook_adapter.py", "shell", "allowed"),
        ),
    ],
)
def test_a_review_is_the_asking_hooks_own_answer(
    home: Path, worktree: Path, provider: str, call: Call, tool: str, values: dict, deciding: tuple[str, ...]
) -> None:
    register(home, provider, worktree)
    payload = call(worktree, tool, values)

    expected = run(home, deciding[0], *deciding[1:], payload=payload, cwd=worktree)
    assert "ask" in expected[1]
    assert run(home, DISPATCHER, provider, payload=payload, cwd=worktree) == expected


def test_a_failure_outside_the_hooks_denies(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    dispatcher = load_script_module("agents/hooks/pre_tool_use.py", "pre_tool_use_failure")

    def broken(*_: object, **__: object) -> None:
        raise FileNotFoundError("working directory removed")

    monkeypatch.setattr(dispatcher.hook_chain, "run", broken)
    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))

    assert dispatcher.main(["claude"]) == 2
    assert capsys.readouterr().err.startswith("BLOCKED: FileNotFoundError: working directory removed")


@pytest.mark.stateful
def test_declared_hooks_run_from_the_harness_root_when_one_is_set(
    home: Path, worktree: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """agent-harness installs under a runtime root and names it in AGENT_HARNESS_ROOT instead of HOME."""
    register(home, "claude", worktree)
    payload = claude_call(worktree, "Bash", {"command": FORBIDDEN})
    expected = run(home, ".claude/hooks/guard_command.py", "forbidden", payload=payload, cwd=worktree)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.setenv("AGENT_HARNESS_ROOT", str(home))
    monkeypatch.setenv("HOME", str(elsewhere))

    assert run(home, DISPATCHER, "claude", payload=payload, cwd=worktree) == expected


@pytest.mark.stateful
@pytest.mark.parametrize(
    ("provider", "call", "tool", "values", "allowed"),
    [
        ("claude", claude_call, "mcp__t3-code__delegate_task", {"task": "x"}, False),
        (
            "claude",
            claude_call,
            "mcp__t3-code__delegate_task",
            {"task": "x", "target": {"providerInstanceId": "pi", "model": "default"}},
            True,
        ),
        ("antigravity", antigravity_call, "mcp__t3-code__delegate_task", {"task": "x"}, False),
        (
            "antigravity",
            antigravity_call,
            "mcp__t3-code__delegate_task",
            {"task": "x", "target": {"driverKind": "pi", "model": "default"}},
            True,
        ),
        (
            "claude",
            claude_call,
            "mcp__t3-code__tool_call",
            {"name": "delegate_task", "arguments": {"task": "x"}},
            False,
        ),
        (
            "claude",
            claude_call,
            "mcp__t3-code__tool_call",
            {
                "name": "delegate_task",
                "arguments": {"task": "x", "target": {"providerInstanceId": "pi", "model": "default"}},
            },
            True,
        ),
        (
            "claude",
            claude_call,
            "mcp_t3-code_tool_call",
            {"name": "delegate_task", "arguments": {"task": "x"}},
            False,
        ),
        (
            "claude",
            claude_call,
            "mcp_t3-code_tool_call",
            {
                "name": "delegate_task",
                "arguments": {"task": "x", "target": {"providerInstanceId": "pi", "model": "default"}},
            },
            True,
        ),
    ],
)
def test_the_dispatcher_enforces_the_approved_worker_delegation_guard(
    home: Path, worktree: Path, provider: str, call: Call, tool: str, values: dict, allowed: bool
) -> None:
    register(home, provider, worktree)
    payload = call(worktree, tool, values)

    status, stdout, stderr = run(home, DISPATCHER, provider, payload=payload, cwd=worktree)

    if provider == "antigravity":
        answer = json.loads(stdout)
        assert answer["decision"] == ("allow" if allowed else "deny")
        if not allowed:
            assert guard_delegation.REASON in answer["reason"]
    elif allowed:
        assert status == 0, stderr
        assert "deny" not in stdout
    else:
        assert status == 2
        assert guard_delegation.REASON in stderr


@pytest.mark.parametrize(
    "failure",
    [Outcome(2, "", "BLOCKED: PreToolUse hooks timed out after 50 seconds\n"), FileNotFoundError("gone")],
    ids=["exhausted budget", "crash"],
)
def test_antigravity_reads_a_chain_failure_as_its_json_refusal(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture, failure: Outcome | Exception
) -> None:
    """Antigravity reads one JSON object, not the exit status, so a refusal it cannot read would let the call pass."""
    dispatcher = load_script_module("agents/hooks/pre_tool_use.py", "pre_tool_use_antigravity_failure")

    def chain(*_: object, **__: object) -> Outcome:
        if isinstance(failure, Exception):
            raise failure
        return failure

    monkeypatch.setattr(dispatcher.hook_chain, "run", chain)
    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))

    assert dispatcher.main(["antigravity"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["decision"] == "deny"
    assert answer["reason"].startswith("BLOCKED:")
