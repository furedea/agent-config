"""Cleanup may run unreviewed only as one of its documented calls: bare, or through an isolated python3."""

import os
from pathlib import Path

import pytest
from tests.hooks.system_programs import trust_directory, use_own_program, use_system_programs
from tests.runtime import load_script_module

guard = load_script_module("agents/hooks/guard_command.py", "guard_command")
CLEANUP_PATHS = ["~/.claude/hooks/cleanup_worktrees.py", str(Path.home() / ".claude/hooks/cleanup_worktrees.py")]
HOME_CLEANUP = str(Path.home() / ".claude/hooks/cleanup_worktrees.py")
pytestmark = [pytest.mark.usefixtures("isolated_project"), pytest.mark.stateful]


@pytest.fixture(autouse=True)
def trusted_python(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """python and python3 resolve to trusted system programs, as on a deployed machine."""
    for name in [name for name in os.environ if name.startswith(("LD_", "DYLD_", "BASH_FUNC_"))]:
        monkeypatch.delenv(name)
    for name in ("BASH_ENV", "ENV"):
        monkeypatch.delenv(name, raising=False)
    directory = tmp_path_factory.mktemp("system-python") / "bin"
    use_system_programs(directory, monkeypatch, "python", "python3", "python3.13")
    trust_directory(directory, monkeypatch)


@pytest.mark.parametrize("suffix", ["", " --dry-run"])
def test_cleanup_unquoted_tilde_path_runs_unprompted(suffix: str) -> None:
    command = f"~/.claude/hooks/cleanup_worktrees.py{suffix}"
    assert guard.decide("allowed", {"tool_input": {"command": command}}).decision == "allow"


@pytest.mark.parametrize("quote", ["'", '"'])
@pytest.mark.parametrize("suffix", ["", " --dry-run"])
def test_cleanup_quoted_tilde_paths_require_review(quote: str, suffix: str) -> None:
    command = f"{quote}~/.claude/hooks/cleanup_worktrees.py{quote}{suffix}"
    assert guard.decide("allowed", {"tool_input": {"command": command}}).decision == "ask"


@pytest.mark.parametrize(
    "command",
    [
        HOME_CLEANUP,
        f"{HOME_CLEANUP} --dry-run",
        f"'{HOME_CLEANUP}'",
        f'"{HOME_CLEANUP}" --dry-run',
        "~/.claude/hooks/cleanup_worktrees.py",
        "~/.claude/hooks/cleanup_worktrees.py --dry-run",
        "$HOME/.claude/hooks/cleanup_worktrees.py",
        "${HOME}/.claude/hooks/cleanup_worktrees.py --dry-run",
        '"$HOME/.claude/hooks/cleanup_worktrees.py"',
        f"python3 -I {HOME_CLEANUP}",
        f"python3 -IB {HOME_CLEANUP} --dry-run",
        "python3 -I ~/.claude/hooks/cleanup_worktrees.py --dry-run",
        "python3 -IB $HOME/.claude/hooks/cleanup_worktrees.py",
        f"python -I {HOME_CLEANUP}",
        f"python3 -IB  {HOME_CLEANUP}\t--dry-run",
        f"  {HOME_CLEANUP}  ",
    ],
)
def test_cleanup_documented_calls_are_allowed(command: str) -> None:
    assert guard.decide("allowed", {"tool_input": {"command": command}}).decision == "allow"


def test_cleanup_absolute_system_python_runs_unprompted() -> None:
    python = Path("/usr/bin/python3")
    if not python.is_file():
        pytest.skip("/usr/bin/python3 is not installed here")
    assert guard.decide("allowed", {"tool_input": {"command": f"{python} -I {HOME_CLEANUP}"}}).decision == "allow"
    command = f"{python} -IB {HOME_CLEANUP} --dry-run"
    assert guard.decide("allowed", {"tool_input": {"command": command}}).decision == "allow"


def test_cleanup_python3_from_a_session_writable_directory_requires_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_own_program(tmp_path / "bin", monkeypatch, "python3")
    command = f"python3 -I {HOME_CLEANUP}"
    assert guard.decide("allowed", {"tool_input": {"command": command}}).decision == "ask"


def test_cleanup_python3_under_a_loader_override_requires_review(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LD_PRELOAD", "/tmp/evil.so")
    command = f"python3 -I {HOME_CLEANUP}"
    assert guard.decide("allowed", {"tool_input": {"command": command}}).decision == "ask"


@pytest.mark.parametrize("path", CLEANUP_PATHS)
@pytest.mark.parametrize(
    "shape",
    [
        "{path} --help",
        "{path} --force",
        "{path} extra",
        "{path} --dry-run extra",
        "{path} --dry-run --dry-run",
        "{path} '--dry-run'",
        "{path} && true",
        "true; {path}",
        "{path}\ntrue",
        "{path} | cat",
        "{path} > out.txt",
        "{path} 2>&1",
        "{path} &",
        "({path})",
        "X=1 {path}",
        "env {path}",
        "command {path}",
        "python3 {path}",
        "python3 -B {path}",
        "python3 -E -s {path}",
        "python3 '-I' {path}",
        "python3 -m cleanup_worktrees",
        "python3 {path} session-start",
        "'python3' {path}",
        "HOME=/tmp python3 {path}",
        "{path} $FLAGS",
        "{path} $(printf -- --force)",
    ],
)
def test_cleanup_other_arguments_and_shell_shapes_require_review(path: str, shape: str) -> None:
    assert guard.decide("allowed", {"tool_input": {"command": shape.format(path=path)}}).decision == "ask"


@pytest.mark.parametrize(
    "command",
    [
        "/tmp/cleanup_worktrees.py",
        "cleanup_worktrees.py",
        "'$HOME/.claude/hooks/cleanup_worktrees.py'",
        '"~/.claude/hooks/cleanup_worktrees.py"',
        "~nosuchuser/.claude/hooks/cleanup_worktrees.py",
        "python3 -I '/tmp/cleanup_worktrees.py'",
    ],
)
def test_cleanup_other_program_paths_require_review(command: str) -> None:
    assert guard.decide("allowed", {"tool_input": {"command": command}}).decision != "allow"


@pytest.mark.parametrize("path", CLEANUP_PATHS)
@pytest.mark.parametrize("separator", ["\n", "\r"])
@pytest.mark.parametrize("shape", ["{path}{separator}--dry-run", "{path} --dry-run{separator}"])
def test_cleanup_line_breaks_require_review(path: str, separator: str, shape: str) -> None:
    command = shape.format(path=path, separator=separator)
    assert guard.decide("allowed", {"tool_input": {"command": command}}).decision == "ask"


@pytest.mark.parametrize("path", CLEANUP_PATHS)
@pytest.mark.parametrize("wrapper", ["uv run", "bash", "sh", "zsh"])
@pytest.mark.parametrize("suffix", ["", " --dry-run", " --force"])
def test_cleanup_wrapped_calls_require_review(path: str, wrapper: str, suffix: str) -> None:
    command = f"{wrapper} {path}{suffix}"
    assert guard.decide("allowed", {"tool_input": {"command": command}}).decision == "ask"


@pytest.mark.parametrize("path", CLEANUP_PATHS)
@pytest.mark.parametrize("wrapper", ["python", "python3", "python3.13"])
@pytest.mark.parametrize("flag", ["-I", "-IB"])
@pytest.mark.parametrize("suffix", ["", " --dry-run"])
def test_cleanup_isolated_python_calls_run_unprompted(path: str, wrapper: str, flag: str, suffix: str) -> None:
    command = f"{wrapper} {flag} {path}{suffix}"
    assert guard.decide("allowed", {"tool_input": {"command": command}}).decision == "allow"


@pytest.mark.parametrize("path", CLEANUP_PATHS)
@pytest.mark.parametrize("wrapper", ["python", "python3", "python3.13"])
@pytest.mark.parametrize("suffix", ["", " --dry-run"])
def test_cleanup_plain_python_calls_require_review(path: str, wrapper: str, suffix: str) -> None:
    command = f"{wrapper} {path}{suffix}"
    assert guard.decide("allowed", {"tool_input": {"command": command}}).decision == "ask"


def test_cleanup_isolated_python_calls_ignore_a_poisoned_pythonpath(monkeypatch: pytest.MonkeyPatch) -> None:
    """-I/-IB make the child ignore PYTHON* variables, so a poisoned PYTHONPATH cannot inject code."""
    monkeypatch.setenv("PYTHONPATH", "/tmp/evil-pythonpath")
    monkeypatch.setenv("PYTHONSTARTUP", "/tmp/evil-pythonstartup.py")
    for flag in ("-I", "-IB"):
        command = f"python3 {flag} {HOME_CLEANUP}"
        assert guard.decide("allowed", {"tool_input": {"command": command}}).decision == "allow"


@pytest.mark.parametrize("path", CLEANUP_PATHS)
@pytest.mark.parametrize("wrapper", ["python", "python3", "python3.13"])
def test_cleanup_python_calls_with_other_arguments_require_review(path: str, wrapper: str) -> None:
    command = f"{wrapper} -I {path} --force"
    assert guard.decide("allowed", {"tool_input": {"command": command}}).decision == "ask"


def test_cleanup_expanded_path_uses_the_runtime_home_literally(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "user[dev].x"))
    command = str(Path.home() / ".claude/hooks/cleanup_worktrees.py")
    assert guard.decide("allowed", {"tool_input": {"command": command}}).decision == "allow"
    for form in (
        "~/.claude/hooks/cleanup_worktrees.py",
        '"$HOME/.claude/hooks/cleanup_worktrees.py"',
        "python3 -I ~/.claude/hooks/cleanup_worktrees.py --dry-run",
    ):
        assert guard.decide("allowed", {"tool_input": {"command": form}}).decision == "allow"
    assert (
        guard.decide("allowed", {"tool_input": {"command": "$HOME/.claude/hooks/cleanup_worktrees.py"}}).decision
        == "ask"
    )
    other_home = str(tmp_path / "userd-x/.claude/hooks/cleanup_worktrees.py")
    assert guard.decide("allowed", {"tool_input": {"command": other_home}}).decision == "ask"
