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
    (root / "tests/test_cart.py").write_text("def test_total():\n    assert True\n")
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
    guard.record(
        {
            "session_id": session,
            "cwd": str(root),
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
    (project / "tests/test_cart.py").write_text("def test_total():\n    assert False\n")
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
