"""Regression tests for shell parsing edge cases in the Python-style process grader."""

from evals.python_style_process import grading, task
from tests.evals.python_style_process_transcripts import bash, evidence, final_text
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/python_style_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_a_one_line_case_does_not_swallow_the_following_frozen_run() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    command = 'case $x in a) :;; esac\nuv run --frozen pytest "$(pwd)"'
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = "pytest --frozen run attempted.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True


def test_definitions_inside_a_subshell_function_do_not_leak() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "setup() (\n verify() { uv run --frozen ty check src; }\n)\nsetup\nverify"
    calls = [bash(command, "verify: command not found")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False
