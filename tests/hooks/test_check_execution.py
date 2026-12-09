"""A pytest run whose marker expression deselects every collected test has nothing to verify; it is not a failure."""

from pathlib import Path

import pytest
from tests.runtime import StubWriter, load_script_module

execution = load_script_module("agents/hooks/lib/check_execution.py", "check_execution")
selection = load_script_module("agents/hooks/lib/check_selection.py", "check_selection")
dev_shell = load_script_module("agents/hooks/lib/dev_shell.py", "dev_shell")

PURE_SUITE = selection.Invocation("pytest", "pure suite", ("uv", "run", "pytest", "-m", "not stateful"))


@pytest.mark.parametrize(
    ("returncode", "output", "expected"),
    [
        pytest.param(5, "12 deselected in 0.05s\n", True, id="every test deselected"),
        pytest.param(5, "\n", True, id="a project whose addopts quiet the summary"),
        pytest.param(1, "1 failed, 3 passed, 2 deselected in 0.10s\n", False, id="a failure beside deselected tests"),
        pytest.param(0, "3 passed, 2 deselected in 0.10s\n", False, id="a pass"),
    ],
)
def test_a_run_with_no_test_left_by_the_added_marker_expression_is_nothing_to_verify(
    returncode: int, output: str, *, expected: bool
) -> None:
    end = dev_shell.ProcessEnd(returncode, output, timed_out=False, truncated=False)
    assert execution.deselected_all(PURE_SUITE, end) is expected


def test_selected_files_that_the_project_options_deselect_still_fail() -> None:
    files = selection.Invocation("pytest", "1 files", ("uv", "run", "pytest", "tests/test_app.py"))
    end = dev_shell.ProcessEnd(5, "3 deselected in 0.01s\n", timed_out=False, truncated=False)
    assert not execution.deselected_all(files, end)


@pytest.mark.stateful
def test_a_pure_suite_of_a_project_whose_tests_are_all_stateful_is_skipped(
    executable: StubWriter, tmp_path: Path
) -> None:
    executable("uv", "import sys\nprint('4 deselected in 0.02s')\nsys.exit(5)\n")
    result = execution.execute(PURE_SUITE, tmp_path, 30)
    assert result.status == execution.Status.SKIPPED
