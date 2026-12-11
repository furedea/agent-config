"""Security boundary tests for symlinked glob parents and partially quoted rm operands."""

import os
from pathlib import Path

import pytest
from tests.hooks.system_programs import trust_directory, use_system_programs
from tests.runtime import load_script_module

pytestmark = pytest.mark.stateful

guard = load_script_module("agents/hooks/guard_command.py", "guard_command")


@pytest.fixture(autouse=True)
def system_rm(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Resolve rm and wrappers to root-owned system programs, as on a deployed machine."""
    for name in [name for name in os.environ if name.startswith(("LD_", "DYLD_", "BASH_FUNC_"))]:
        monkeypatch.delenv(name)
    for name in ("BASH_ENV", "ENV"):
        monkeypatch.delenv(name, raising=False)
    directory = tmp_path_factory.mktemp("system") / "bin"
    use_system_programs(directory, monkeypatch, "rm", "nohup", "nice", "timeout", "stdbuf")
    trust_directory(directory, monkeypatch)


def judged(project: Path, command: str) -> str:
    payload: dict = {
        "session_id": "session-a",
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "cwd": str(project),
    }
    return guard.decide("allowed", payload).decision


def test_a_glob_under_a_symlink_parent_outside_the_worktree_asks(
    git_project: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    outside = tmp_path_factory.mktemp("outside")
    (git_project / "link").symlink_to(outside)
    assert judged(git_project, "rm link/*.txt") == "ask"


def test_a_glob_under_a_symlink_to_git_metadata_asks(git_project: Path) -> None:
    (git_project / "gitlink").symlink_to(git_project / ".git")
    assert judged(git_project, "rm gitlink/*") == "ask"


@pytest.mark.parametrize(
    "command",
    [
        'rm "../"*.txt',
        "rm '/etc'/*.conf",
        'rm "sub"/../../x/*.txt',
        'rm $PWD/".git"/HEAD',
        'rm $PWD/".."/outside/victim.txt',
        "rm /*.txt",
        "printf %n PATH; rm scratch.txt",
        "printf -- '%1$n' PATH && rm scratch.txt",
        "[[ -n ${PATH:=/tmp/x} ]]; rm scratch.txt",
        "for i in ${PATH:=/tmp/x}; do echo; done; rm scratch.txt",
        "case ${PATH:=/tmp/x} in *) ;; esac; rm scratch.txt",
        "echo <<EOF\n${PATH:=/tmp/x}\nEOF\nrm scratch.txt",
        "rm =victim",
    ],
)
def test_a_partially_quoted_expansion_or_glob_asks(git_project: Path, command: str) -> None:
    assert judged(git_project, command) == "ask"


def test_a_quoted_leading_equals_filename_is_allowed(git_project: Path) -> None:
    assert judged(git_project, "rm '=victim'") == "allow"


@pytest.mark.parametrize(
    "command",
    [
        "rm $HOME/{../../victim,x}",
        "rm $HOME/{.git/config,x}",
        "rm $HOME/.g*/config",
    ],
)
def test_a_home_spelling_whose_suffix_spreads_or_globs_in_a_parent_asks(
    git_project: Path, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    monkeypatch.setenv("HOME", str(git_project))
    assert judged(git_project, command) == "ask"
    assert judged(git_project, "rm $HOME/*.log") == "allow"


@pytest.mark.parametrize(
    "command",
    [
        "rm -- *(e:id:)",
        "rm *(.)",
        "rm @(a|b)",
    ],
)
def test_a_glob_with_shell_specific_syntax_asks(git_project: Path, command: str) -> None:
    assert judged(git_project, command) == "ask"


@pytest.mark.parametrize(
    "command",
    [
        "rm -- *[[:alpha:]]",
        "rm -- *[=a=].txt",
        "rm -- *[.a.].txt",
    ],
)
def test_a_glob_with_a_posix_character_class_asks(git_project: Path, command: str) -> None:
    assert judged(git_project, command) == "ask"


def test_unquoted_home_cleanup_call_asks_when_home_has_glob_characters(
    git_project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", "/tmp/user[dev].x")
    assert judged(git_project, "$HOME/.claude/hooks/cleanup_worktrees.py") == "ask"
    assert judged(git_project, '"$HOME/.claude/hooks/cleanup_worktrees.py"') == "allow"
