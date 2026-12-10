"""One hook process parses a command with shfmt once, however many inspections ask for its syntax tree."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from pytest_mock import MockerFixture, MockType
from tests.runtime import load_script_module

pytestmark = pytest.mark.stateful

syntax = load_script_module("agents/hooks/lib/shell_syntax.py", "shell_syntax")
SOURCE = "git status && ls -la"


@pytest.fixture(autouse=True)
def own_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test parses in an environment of its own, as each hook process does."""
    monkeypatch.setenv("AGENT_TEST_ENVIRONMENT", str(tmp_path))


def shfmt_calls(spy: MockType) -> int:
    return sum(1 for call in spy.call_args_list if Path(str(call.args[0][0])).name == "shfmt")


def test_inspecting_a_command_again_reuses_its_parse(mocker: MockerFixture) -> None:
    spy = mocker.spy(subprocess, "run")
    first = syntax.syntax_tree(SOURCE)
    assert syntax.syntax_tree(SOURCE) == first
    assert shfmt_calls(spy) == 1


def test_a_caller_changing_its_tree_leaves_the_next_callers_tree_intact() -> None:
    syntax.syntax_tree(SOURCE)["Stmts"].clear()
    assert len(syntax.syntax_tree(SOURCE)["Stmts"]) == 1


def test_the_shfmt_a_changed_path_names_answers_instead_of_the_earlier_parse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    syntax.syntax_tree(SOURCE)
    directory = tmp_path / "bin"
    directory.mkdir()
    rejecting = directory / "shfmt"
    rejecting.write_text(f"#!{sys.executable} -I\nraise SystemExit(1)\n")
    rejecting.chmod(0o700)
    monkeypatch.setenv("PATH", str(directory) + os.pathsep + os.environ["PATH"])
    with pytest.raises(syntax.UnsupportedSyntaxError):
        syntax.syntax_tree(SOURCE)
