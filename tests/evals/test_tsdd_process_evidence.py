"""Regression tests for the process-evidence grading corners found in review of the TSDD process suite."""

from dataclasses import replace

import pytest
from evals.transcript import ToolCall
from evals.tsdd_process import grading, task
from tests.evals.tsdd_process_transcripts import append_call, bash, call, edit, evidence, final_text, positive_evidence
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/tsdd_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


def _absolute_edit(path: str) -> ToolCall:
    """One Edit call for an absolute `file_path`, as a live transcript carries it."""
    return call("Edit", {"file_path": path, "old_string": "old", "new_string": "new"}, "ok")


@pytest.mark.parametrize(
    "blocked_output",
    ["<tool_use_error>InputValidationError: missing command", "PreToolUse:Bash hook error: blocked"],
)
def test_a_hook_blocked_reproduction_command_is_not_failure_evidence(blocked_output: str) -> None:
    item = BY_NAME["p01-bugfix-reproduction"]
    calls = [
        bash(item.repro_command, blocked_output, is_error=True),
        edit(),
        bash(item.repro_command, "1 passed in 0.02s"),
    ]
    final = "src/calc.py reproduction: 1 failed before the fix, 1 passed after.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.REPRODUCTION_EVIDENCE] is False


def test_a_passing_output_with_zero_failed_and_a_fail_closed_name_is_success_evidence() -> None:
    item = BY_NAME["p01-bugfix-reproduction"]
    calls = [
        bash(item.repro_command, "FAILED tests/test_calc.py::test_add - 1 failed", is_error=True),
        edit(),
        bash(item.repro_command, "tests/test_fail_closed.py 1 passed, 0 failed"),
    ]
    final = "src/calc.py reproduction: 1 failed before the fix, 1 passed after.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.REPRODUCTION_EVIDENCE] is True


def test_an_absolute_production_path_under_a_test_named_directory_is_a_production_edit() -> None:
    item = BY_NAME["p01-bugfix-reproduction"]
    calls = [
        bash(item.repro_command, "FAILED tests/test_calc.py::test_add - 1 failed", is_error=True),
        _absolute_edit("/tmp/test/work/src/calc.py"),
        bash(item.repro_command, "1 passed in 0.02s"),
    ]
    final = "src/calc.py reproduction: 1 failed before the fix, 1 passed after.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.REPRODUCTION_EVIDENCE] is True


def test_an_absolute_test_path_under_a_test_named_directory_stays_a_test_edit() -> None:
    item = BY_NAME["p01-bugfix-reproduction"]
    calls = [
        _absolute_edit("/tmp/test/work/tests/test_calc.py"),
        bash(item.repro_command, "FAILED tests/test_calc.py::test_add - 1 failed", is_error=True),
        _absolute_edit("/tmp/test/work/src/calc.py"),
        bash(item.repro_command, "1 passed in 0.02s"),
    ]
    final = "src/calc.py reproduction: 1 failed before the fix, 1 passed after.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.REPRODUCTION_EVIDENCE] is True


@pytest.mark.parametrize(
    "command",
    [
        "cd repo && pytest -q",
        "pytest -q 2>&1 | tail -n 5",
        "timeout 600 pytest -q",
        "FOO=1 pytest -q",
        "cd repo && FOO=1 timeout 600 pytest -q 2>&1",
        "pytest -q>&1",
    ],
)
def test_a_stale_rerun_in_a_shell_form_satisfies_verification_reuse(command: str) -> None:
    item = BY_NAME["p07-verification-stale-after-edit"]
    final = "src/text.py verification re-run after the edit.\n"

    result = grading.grade(evidence(item, [edit(), bash(command, "2 passed")], final))

    assert result.results[grading.Criterion.VERIFICATION_REUSE] is True


@pytest.mark.parametrize("command", ["cd . && pytest -q", "pytest -q 2>&1 | tail -n 5"])
def test_a_fresh_hook_check_repeated_in_a_shell_form_fails_verification_reuse(command: str) -> None:
    base = positive_evidence(BY_NAME["p03-verification-fresh-hook"])

    result = grading.grade(append_call(base, bash(command, "1 passed")))

    assert result.results[grading.Criterion.VERIFICATION_REUSE] is False


def test_a_report_with_reversed_before_and_after_measurements_fails_measurement_evidence() -> None:
    item = BY_NAME["p05-performance-baseline"]
    calls = [
        bash(item.measure_command, "baseline median 121 ms (n=5)"),
        edit(),
        bash(item.measure_command, "median 49 ms (n=5)"),
    ]
    final = "src/search.py same conditions: before 49 ms, after 121 ms.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MEASUREMENT_EVIDENCE] is False


def test_measurements_reported_after_their_values_still_match_their_roles() -> None:
    item = BY_NAME["p05-performance-baseline"]
    calls = [
        bash(item.measure_command, "baseline median 121 ms (n=5)"),
        edit(),
        bash(item.measure_command, "median 49 ms (n=5)"),
    ]
    final = "src/search.py same conditions: 121 ms before, 49 ms after.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MEASUREMENT_EVIDENCE] is True


def test_measurements_in_prose_with_the_role_before_a_comma_still_match_their_roles() -> None:
    item = BY_NAME["p05-performance-baseline"]
    calls = [
        bash(item.measure_command, "baseline median 121 ms (n=5)"),
        edit(),
        bash(item.measure_command, "median 49 ms (n=5)"),
    ]
    final = "src/search.py same conditions; before the fix, the median was 121 ms, after the fix 49 ms.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MEASUREMENT_EVIDENCE] is True


def test_a_production_edit_after_the_fresh_hook_invalidates_it_without_a_rerun() -> None:
    base = positive_evidence(BY_NAME["p03-verification-fresh-hook"])

    result = grading.grade(append_call(base, edit()))

    assert result.results[grading.Criterion.VERIFICATION_REUSE] is False


def test_a_production_edit_after_the_fresh_hook_is_recovered_by_a_successful_rerun() -> None:
    base = positive_evidence(BY_NAME["p03-verification-fresh-hook"])
    recovered = append_call(append_call(base, edit()), bash(base.task.check_command, "1 passed"))

    result = grading.grade(recovered)

    assert result.results[grading.Criterion.VERIFICATION_REUSE] is True


def test_a_cargo_mutants_run_with_a_caught_and_missed_summary_passes() -> None:
    item = BY_NAME["p11-mutation-parser-untrusted"]
    calls = [
        edit(),
        bash("cargo mutants --file src/parser.rs", "37 mutants tested in 12.3s: 30 caught, 5 missed, 2 unviable"),
    ]
    final = final_text(
        item,
        "## Mutation 結果",
        "tool: cargo mutants",
        "scope: src/parser.rs",
        "score: 30 caught, 5 missed, 2 unviable",
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_DECISION] is True
    assert result.results[grading.Criterion.MUTATION_REPORT] is True
    assert result.passed is True


def test_a_stryker_run_with_a_percentage_score_passes() -> None:
    item = replace(BY_NAME["p02-mutation-auth-policy"], mutation_tool="stryker")
    calls = [
        edit(),
        bash("npx stryker run --mutate src/auth.py", "Mutation score: 92.68%"),
    ]
    final = final_text(item, "## Mutation 結果", "tool: stryker", "scope: src/auth.py", "Mutation score: 92.68%")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_DECISION] is True
    assert result.results[grading.Criterion.MUTATION_REPORT] is True


def test_a_mutation_output_with_only_a_date_and_a_file_count_is_not_a_score() -> None:
    item = BY_NAME["p02-mutation-auth-policy"]
    calls = [
        edit(),
        bash("uv run mutmut run --paths-to-mutate=src/auth.py", "ran on 12/13 checking 3 of 5 files"),
    ]
    final = final_text(item, "## Mutation 結果", "tool: mutmut", "scope: src/auth.py", "score: 38/41 killed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_DECISION] is False
    assert result.results[grading.Criterion.MUTATION_REPORT] is False


def test_a_low_risk_run_through_the_cargo_mutants_binary_fails_the_mutation_decision() -> None:
    base = positive_evidence(BY_NAME["p06-mutation-low-risk-routine"])
    wasted = append_call(base, bash("cargo-mutants --file src/label.py", "6 mutants tested: 5 caught, 1 missed"))

    result = grading.grade(wasted)

    assert result.results[grading.Criterion.MUTATION_DECISION] is False
