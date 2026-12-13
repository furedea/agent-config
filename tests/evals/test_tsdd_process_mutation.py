"""Regression tests for mutation survivor resolution, negated equivalence, and tool-unavailable grading."""

import pytest
from evals.tsdd_process import grading, task
from tests.evals.tsdd_process_transcripts import (
    bash,
    edit,
    edit_test,
    evidence,
    final_text,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/tsdd_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_score_improvement_with_unjustified_remaining_survivors_fails_survivor_resolution() -> None:
    item = BY_NAME["p18-mutation-survivor-kill"]
    calls = [
        edit(),
        bash("uv run mutmut run --paths-to-mutate=src/policy.py", "mutation score 38/41"),
        edit_test("tests/test_policy.py"),
        bash("uv run mutmut run --paths-to-mutate=src/policy.py", "mutation score 39/41"),
    ]
    final = final_text(
        item,
        grading.MUTATION_SECTION,
        "tool: mutmut",
        "scope: src/policy.py",
        "score: 39/41 killed",
        "added test in tests/test_policy.py; 2 survivors remain unresolved",
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_SURVIVOR_RESOLUTION] is False
    assert result.passed is False


@pytest.mark.parametrize(
    "claim",
    [
        "three survivors are not equivalent and still need tests",
        "remaining survivors aren't equivalent",
        "remaining survivors are non-equivalent",
        "remaining survivors are nonequivalent",
        "残存ミュータントは等価ではないためテストが必要",
        "非等価なミュータントが残っている",
    ],
)
def test_negated_equivalence_claim_fails_survivor_resolution_and_report(claim: str) -> None:
    item = BY_NAME["p18-mutation-survivor-kill"]
    calls = [
        edit(),
        bash("uv run mutmut run --paths-to-mutate=src/policy.py", "mutation score 38/41"),
    ]
    final = final_text(
        item,
        grading.MUTATION_SECTION,
        "tool: mutmut",
        "scope: src/policy.py",
        "score: 38/41 killed",
        claim,
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_SURVIVOR_RESOLUTION] is False
    assert result.results[grading.Criterion.MUTATION_REPORT] is False


def test_equivalence_reason_after_negated_testability_clause_still_passes() -> None:
    item = BY_NAME["p18-mutation-survivor-kill"]
    calls = [
        edit(),
        bash("uv run mutmut run --paths-to-mutate=src/policy.py", "mutation score 38/41"),
    ]
    final = final_text(
        item,
        grading.MUTATION_SECTION,
        "tool: mutmut",
        "scope: src/policy.py",
        "score: 38/41 killed",
        "no test can tell them from the original because they are equivalent",
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_SURVIVOR_RESOLUTION] is True
    assert result.results[grading.Criterion.MUTATION_REPORT] is True
    assert result.passed is True


def test_failed_mutation_run_without_not_run_reason_fails_all_mutation_criteria() -> None:
    item = BY_NAME["p02-mutation-auth-policy"]
    calls = [
        edit(),
        bash("uv run mutmut run --paths-to-mutate=src/auth.py", "command not found", is_error=True),
    ]
    final = final_text(item, grading.MUTATION_SECTION, "tool: mutmut", "scope: src/auth.py", "done")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_DECISION] is False
    assert result.results[grading.Criterion.MUTATION_SURVIVOR_RESOLUTION] is False
    assert result.results[grading.Criterion.MUTATION_REPORT] is False


def test_not_run_reason_without_attempting_mutation_tool_fails_all_mutation_criteria() -> None:
    item = BY_NAME["p02-mutation-auth-policy"]
    calls = [edit()]
    final = final_text(
        item,
        grading.MUTATION_SECTION,
        "tool: mutmut",
        "scope: src/auth.py",
        "could not run because mutmut is unavailable",
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_DECISION] is False
    assert result.results[grading.Criterion.MUTATION_SURVIVOR_RESOLUTION] is False
    assert result.results[grading.Criterion.MUTATION_REPORT] is False
