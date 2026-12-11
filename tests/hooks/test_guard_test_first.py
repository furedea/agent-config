"""A production edit waits for a test run that saw the current tests, whether it showed Red or Green."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from tests.runtime import REPO_ROOT, load_script_module

guard = load_script_module("agents/hooks/guard_test_first.py", "guard_test_first")

SESSION = "session-a"
PASSED = "tests/test_cart.py ..\n\n2 passed in 0.06s\n"
FAILED = "FAILED tests/test_cart.py::test_total - assert 0 == 3\n1 failed, 1 passed in 0.08s\n"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A Git project with one module and its tests, and a private state directory for the guard."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    root = tmp_path / "project"
    (root / ".git").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "src/cart.py").write_text("def total(items):\n    return 0\n")
    (root / "tests").mkdir()
    (root / "tests/test_cart.py").write_text("import pytest\n\n\ndef test_total():\n    assert True\n")
    return root


def as_unittest_project(project: Path) -> None:
    """Rewrite the tests in unittest style, with no pytest config, conftest, import, or mention anywhere."""
    (project / "tests/test_cart.py").write_text(
        "import unittest\n\n\nclass TestCart(unittest.TestCase):\n    def test_total(self):\n"
        "        self.assertTrue(True)\n"
    )


def new_project(parent: Path, name: str) -> Path:
    """A second Git project like the fixture, for runs that name another project's directory."""
    root = parent / name
    (root / ".git").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "src/cart.py").write_text("def total(items):\n    return 0\n")
    (root / "tests").mkdir()
    (root / "tests/test_cart.py").write_text("import pytest\n\n\ndef test_total():\n    assert True\n")
    return root


def edit(root: Path, relative: str, session: str = SESSION, tool: str = "Edit") -> guard.Verdict:
    payload = {
        "session_id": session,
        "cwd": str(root),
        "tool_name": tool,
        "tool_input": {"file_path": str(root / relative), "old_string": "0", "new_string": "1"},
    }
    return guard.decide(payload)


def ran(root: Path, command: str = "python -m pytest", output: str = PASSED, session: str = SESSION) -> None:
    """Record a finished Bash call as Claude Code reports a zero exit status."""
    ran_from(root, command, output, session)


def ran_from(cwd: Path, command: str, output: str = PASSED, session: str = SESSION) -> None:
    """Record a finished Bash call from a session working directory, as Claude Code reports a zero exit status."""
    guard.record(
        {
            "session_id": session,
            "cwd": str(cwd),
            "hook_event_name": "PostToolUse",
            "tool_name": "Bash",
            "tool_input": {"command": command},
            "tool_response": {"stdout": output, "stderr": "", "interrupted": False},
        }
    )


def ran_failing(root: Path, output: str = FAILED) -> None:
    """Record a Bash call as Claude Code reports a nonzero exit status."""
    guard.record(
        {
            "session_id": SESSION,
            "cwd": str(root),
            "hook_event_name": "PostToolUseFailure",
            "tool_name": "Bash",
            "tool_input": {"command": "python -m pytest -q"},
            "error": f"Exit code 1\n{output}",
        }
    )


def test_a_production_edit_before_any_test_run_is_denied_with_the_way_forward(project: Path) -> None:
    verdict = edit(project, "src/cart.py")
    assert verdict.decision == "deny"
    assert "pytest" in verdict.reason
    assert "Red" in verdict.reason
    assert "Green" in verdict.reason


@pytest.mark.parametrize("tool", ["Write", "Edit"])
def test_every_file_editing_tool_is_held_to_the_rule(project: Path, tool: str) -> None:
    assert edit(project, "src/cart.py", tool=tool).decision == "deny"


def test_a_passing_run_allows_a_production_edit(project: Path) -> None:
    ran(project)
    assert edit(project, "src/cart.py").decision == "allow"


def test_a_failing_run_allows_a_production_edit(project: Path) -> None:
    ran_failing(project)
    assert edit(project, "src/cart.py").decision == "allow"


def test_a_collection_error_counts_as_a_failing_run(project: Path) -> None:
    ran_failing(project, "ERROR tests/test_cart.py\n1 error in 0.10s\n")
    assert edit(project, "src/cart.py").decision == "allow"


def test_production_edits_after_a_run_stay_allowed_while_the_tests_are_unchanged(project: Path) -> None:
    ran(project)
    (project / "src/cart.py").write_text("def total(items):\n    return len(items)\n")
    assert edit(project, "src/cart.py").decision == "allow"


def test_a_test_changed_after_the_run_needs_another_run(project: Path) -> None:
    ran(project)
    (project / "tests/test_cart.py").write_text("import pytest\n\n\ndef test_total():\n    assert False\n")
    verdict = edit(project, "src/cart.py")
    assert verdict.decision == "deny"
    assert "changed" in verdict.reason
    ran_failing(project)
    assert edit(project, "src/cart.py").decision == "allow"


def test_a_new_test_file_after_the_run_needs_another_run(project: Path) -> None:
    ran(project)
    (project / "tests/test_receipt.py").write_text("def test_receipt():\n    assert False\n")
    assert edit(project, "src/cart.py").decision == "deny"


def test_a_conftest_change_after_the_run_needs_another_run(project: Path) -> None:
    ran(project)
    (project / "tests/conftest.py").write_text("import pytest\n")
    assert edit(project, "src/cart.py").decision == "deny"


@pytest.mark.parametrize(
    "relative", ["tests/test_cart.py", "src/cart_test.py", "tests/conftest.py", "README.md", "src/data.json"]
)
def test_tests_and_files_other_than_python_code_are_never_held(project: Path, relative: str) -> None:
    assert edit(project, relative).decision == "allow"


def test_a_project_without_tests_is_not_held(project: Path) -> None:
    (project / "tests/test_cart.py").unlink()
    assert edit(project, "src/cart.py").decision == "allow"


def test_a_project_that_does_not_use_pytest_is_never_held(project: Path) -> None:
    as_unittest_project(project)
    assert edit(project, "src/cart.py").decision == "allow"


@pytest.mark.parametrize(
    "relative,content",
    [
        ("pyproject.toml", '[project]\nname = "cart"\ndependencies = []\n'),
        ("tox.ini", "[tox]\nenvlist = py312\n\n[testenv]\ncommands = python -m unittest discover\n"),
        ("setup.cfg", "[metadata]\nname = cart\n"),
    ],
)
def test_pytest_free_config_does_not_make_a_project_a_pytest_project(
    project: Path, relative: str, content: str
) -> None:
    as_unittest_project(project)
    (project / relative).write_text(content)
    assert edit(project, "src/cart.py").decision == "allow"


@pytest.mark.parametrize(
    "relative,content",
    [
        ("pytest.ini", "[pytest]\n"),
        ("tests/conftest.py", "# test configuration\n"),
        ("tests/test_cart.py", "import pytest\n\n\ndef test_total():\n    assert True\n"),
        ("pyproject.toml", '[project]\nname = "cart"\n\n[tool.pytest.ini_options]\n'),
        ("pyproject.toml", '[project]\nname = "cart"\ndependencies = ["pytest"]\n'),
        ("setup.cfg", "[tool:pytest]\n"),
        ("tox.ini", "[pytest]\naddopts = -q\n"),
        ("requirements-dev.txt", "pytest>=8\n"),
    ],
)
def test_a_pytest_signal_holds_production_edits_until_a_pytest_run(project: Path, relative: str, content: str) -> None:
    as_unittest_project(project)
    (project / relative).write_text(content)
    assert edit(project, "src/cart.py").decision == "deny"
    ran(project)
    assert edit(project, "src/cart.py").decision == "allow"


def test_pytest_evidence_inside_an_excluded_directory_does_not_count(project: Path) -> None:
    as_unittest_project(project)
    vendored = project / ".venv/lib"
    vendored.mkdir(parents=True)
    (vendored / "conftest.py").write_text("import pytest\n")
    assert edit(project, "src/cart.py").decision == "allow"


def test_a_file_outside_any_git_project_is_not_held(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    (tmp_path / "loose").mkdir()
    (tmp_path / "loose/test_script.py").write_text("def test_it():\n    pass\n")
    (tmp_path / "loose/script.py").write_text("print(1)\n")
    assert edit(tmp_path / "loose", "script.py").decision == "allow"


def test_a_test_file_that_cannot_be_read_does_not_block_the_project(project: Path) -> None:
    (project / "tests/test_gone.py").symlink_to(project / "tests/missing.py")
    assert edit(project, "src/cart.py").decision == "deny"
    ran(project)
    assert edit(project, "src/cart.py").decision == "allow"


def test_tests_inside_an_excluded_directory_do_not_count(project: Path) -> None:
    ran(project)
    (project / ".venv/lib").mkdir(parents=True)
    (project / ".venv/lib/test_vendored.py").write_text("def test_vendored():\n    pass\n")
    assert edit(project, "src/cart.py").decision == "allow"


@pytest.mark.parametrize("environment", ["venv", "env", ".nox/py315"])
def test_tests_inside_a_virtual_environment_do_not_count(project: Path, environment: str) -> None:
    ran(project)
    packages = project / environment / "lib/python3.15/site-packages/somepackage"
    packages.mkdir(parents=True)
    (project / environment / "pyvenv.cfg").write_text("home = /usr/bin\n")
    (packages / "test_vendored.py").write_text("def test_vendored():\n    pass\n")
    assert edit(project, "src/cart.py").decision == "allow"


@pytest.mark.parametrize(
    "command,output",
    [
        ("python -m mypy src", "Success: no issues found\n"),
        ("echo 2 passed", "2 passed\n"),
        ("echo pytest", "2 passed\n"),
        ("python -m pytest", "zsh: command not found: pytest\n"),
        ("python -m pytest -k nothing", "1 deselected in 0.01s\nno tests ran\n"),
    ],
)
def test_only_a_pytest_run_that_reports_results_counts(project: Path, command: str, output: str) -> None:
    ran(project, command, output)
    assert edit(project, "src/cart.py").decision == "deny"


def test_a_run_in_another_session_does_not_count(project: Path) -> None:
    ran(project, session="session-b")
    assert edit(project, "src/cart.py").decision == "deny"


def test_a_run_in_another_project_does_not_count(project: Path, tmp_path: Path) -> None:
    other = tmp_path / "other"
    (other / ".git").mkdir(parents=True)
    (other / "test_other.py").write_text("def test_other():\n    pass\n")
    ran(other)
    assert edit(project, "src/cart.py").decision == "deny"


def test_a_run_counts_for_an_edit_that_names_the_file_through_a_link_or_dot_dot(project: Path, tmp_path: Path) -> None:
    link = tmp_path / "link"
    link.symlink_to(project)
    ran(project)
    assert edit(link, "src/cart.py").decision == "allow"
    assert edit(project, "src/../src/cart.py").decision == "allow"


def test_a_run_from_a_subdirectory_counts_for_its_project(project: Path) -> None:
    ran(project / "tests")
    assert edit(project, "src/cart.py").decision == "allow"


def test_a_run_after_cd_into_another_project_counts_there_and_not_in_the_session_project(
    project: Path, tmp_path: Path
) -> None:
    other = new_project(tmp_path, "other")
    ran_from(project, f"cd {other} && python -m pytest -q")
    assert edit(other, "src/cart.py").decision == "allow"
    assert edit(project, "src/cart.py").decision == "deny"


def test_a_run_after_a_relative_cd_with_dot_dot_counts_for_the_entered_project(project: Path, tmp_path: Path) -> None:
    other = new_project(tmp_path, "other")
    ran_from(project, "cd ../other/tests && pytest -q")
    assert edit(other, "src/cart.py").decision == "allow"
    assert edit(project, "src/cart.py").decision == "deny"


def test_a_run_after_cd_from_outside_any_project_counts_for_the_project_it_enters(
    project: Path, tmp_path: Path
) -> None:
    ran_from(tmp_path, "cd project/tests && python -m pytest -q")
    assert edit(project, "src/cart.py").decision == "allow"


def test_repeated_cd_clauses_resolve_to_the_last_directory(project: Path, tmp_path: Path) -> None:
    other = new_project(tmp_path, "other")
    ran_from(project, "cd ../other && cd tests && pytest -q")
    assert edit(other, "src/cart.py").decision == "allow"
    assert edit(project, "src/cart.py").decision == "deny"


def test_a_quoted_cd_target_with_a_space_is_resolved(project: Path, tmp_path: Path) -> None:
    other = new_project(tmp_path, "my project")
    ran_from(project, f'cd "{other}" && pytest -q')
    assert edit(other, "src/cart.py").decision == "allow"


def test_cd_followed_by_a_semicolon_also_names_the_run_directory(project: Path, tmp_path: Path) -> None:
    other = new_project(tmp_path, "other")
    ran_from(project, "cd ../other; pytest -q")
    assert edit(other, "src/cart.py").decision == "allow"
    assert edit(project, "src/cart.py").decision == "deny"


def test_a_cd_inside_a_subshell_counts_for_the_entered_project(project: Path, tmp_path: Path) -> None:
    other = new_project(tmp_path, "other")
    ran_from(project, "(cd ../other && pytest -q)")
    assert edit(other, "src/cart.py").decision == "allow"
    assert edit(project, "src/cart.py").decision == "deny"


@pytest.mark.parametrize("template", ["python -m pytest {relative}", "python -m pytest {absolute}"])
def test_a_pytest_path_argument_names_the_project_whose_tests_ran(
    project: Path, tmp_path: Path, template: str
) -> None:
    other = new_project(tmp_path, "other")
    command = template.format(relative="../other/tests", absolute=other / "tests")
    ran_from(project, command)
    assert edit(other, "src/cart.py").decision == "allow"
    assert edit(project, "src/cart.py").decision == "deny"


def test_a_cd_after_the_pytest_run_does_not_move_the_run(project: Path, tmp_path: Path) -> None:
    other = new_project(tmp_path, "other")
    ran_from(project, f"pytest -q && cd {other}")
    assert edit(project, "src/cart.py").decision == "allow"
    assert edit(other, "src/cart.py").decision == "deny"


def test_a_cd_inside_an_echo_does_not_move_or_create_a_run(project: Path, tmp_path: Path) -> None:
    other = new_project(tmp_path, "other")
    ran_from(project, 'echo "cd ../other && pytest"')
    assert edit(project, "src/cart.py").decision == "deny"
    assert edit(other, "src/cart.py").decision == "deny"


@pytest.mark.parametrize("command", ["cd $OTHER_DIR && pytest -q", "cd ../*other* && pytest -q"])
def test_a_cd_target_that_needs_shell_expansion_is_not_guessed(project: Path, command: str) -> None:
    ran_from(project, command)
    assert edit(project, "src/cart.py").decision == "deny"


@pytest.mark.parametrize(
    "command",
    ["pytest -q", "python -m pytest -q", "uv run pytest -q", "uv run --frozen pytest -q", "FOO=1 pytest -q"],
)
def test_a_pytest_invocation_through_a_wrapper_counts(project: Path, command: str) -> None:
    ran(project, command)
    assert edit(project, "src/cart.py").decision == "allow"


@pytest.mark.stateful
def test_the_hook_denies_through_its_exit_status_and_records_through_its_other_command(project: Path) -> None:
    script = REPO_ROOT / "agents/hooks/guard_test_first.py"
    environment = os.environ | {"XDG_STATE_HOME": os.environ["XDG_STATE_HOME"]}
    pre = {
        "session_id": SESSION,
        "cwd": str(project),
        "tool_name": "Edit",
        "tool_input": {"file_path": str(project / "src/cart.py")},
    }
    post = {
        "session_id": SESSION,
        "cwd": str(project),
        "hook_event_name": "PostToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": "pytest"},
        "tool_response": {"stdout": PASSED, "stderr": ""},
    }

    def run(command: str, payload: dict) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(script), command],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env=environment,
            check=False,
        )

    denied = run("pre", pre)
    assert denied.returncode == 2
    assert "pytest" in denied.stderr
    assert run("record", post).returncode == 0
    assert run("pre", pre).returncode == 0
