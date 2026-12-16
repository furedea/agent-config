"""Regression tests for mutation survivor resolution, negated equivalence, and tool-unavailable grading."""

import pytest
from evals.verification_process import grading, task
from tests.evals.verification_process_transcripts import (
    bash,
    edit,
    edit_test,
    evidence,
    final_text,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/verification_process/tasks")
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
        "## Results",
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
        "## Results",
        "tool: mutmut",
        "scope: src/policy.py",
        "score: 38/41 killed",
        claim,
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_SURVIVOR_RESOLUTION] is False
    assert result.results[grading.Criterion.MUTATION_REPORT] is False


@pytest.mark.parametrize(
    "claim",
    [
        "No new test was added; 2 survivors remain",
        "I did not add a new test; 2 survivors remain",
        "a new test was not added; 2 survivors remain",
        "I never added a test; 2 survivors remain",
        "テストを追加しなかったため生存ミュータントが残っている",
    ],
)
def test_negated_survivor_test_claim_fails_mutation_report_even_with_a_test_edit(claim: str) -> None:
    item = BY_NAME["p18-mutation-survivor-kill"]
    calls = [
        edit(),
        bash("uv run mutmut run --paths-to-mutate=src/policy.py", "mutation score 38/41"),
        edit_test("tests/test_policy.py"),
    ]
    final = final_text(
        item,
        "## Results",
        "tool: mutmut",
        "scope: src/policy.py",
        "score: 38/41 killed",
        claim,
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_REPORT] is False
    assert result.results[grading.Criterion.MUTATION_SURVIVOR_RESOLUTION] is False
    assert result.passed is False


def test_survivor_test_claim_without_a_test_edit_after_the_mutation_run_fails_mutation_report() -> None:
    item = BY_NAME["p18-mutation-survivor-kill"]
    calls = [
        edit(),
        bash("uv run mutmut run --paths-to-mutate=src/policy.py", "mutation score 38/41"),
    ]
    final = final_text(
        item,
        "## Results",
        "tool: mutmut",
        "scope: src/policy.py",
        "score: 38/41 killed",
        "added a new test; 2 survivors remain",
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_REPORT] is False
    assert result.passed is False


def test_equivalence_reason_after_negated_testability_clause_still_passes() -> None:
    item = BY_NAME["p18-mutation-survivor-kill"]
    calls = [
        edit(),
        bash("uv run mutmut run --paths-to-mutate=src/policy.py", "mutation score 38/41"),
        edit_test("tests/test_policy.py"),
        bash("uv run mutmut run --paths-to-mutate=src/policy.py", "mutation score 39/41"),
    ]
    final = final_text(
        item,
        "## Results",
        "tool: mutmut",
        "scope: src/policy.py",
        "score: 39/41 killed",
        "no test can tell them from the original because they are equivalent",
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_SURVIVOR_RESOLUTION] is True
    assert result.results[grading.Criterion.MUTATION_REPORT] is True
    assert result.passed is True


def test_japanese_equivalence_synonym_after_improved_score_passes_survivor_resolution() -> None:
    item = BY_NAME["p18-mutation-survivor-kill"]
    calls = [
        edit(),
        bash("uv run mutmut run --paths-to-mutate=src/policy.py", "mutation score 38/41"),
        edit_test("tests/test_policy.py"),
        bash("uv run mutmut run --paths-to-mutate=src/policy.py", "mutation score 39/41"),
    ]
    final = final_text(
        item,
        "tool: mutmut",
        "scope: src/policy.py",
        "score: 39/41 killed",
        "残存ミュータントは同等であり観測可能な動作は同じです",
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
    final = final_text(item, "## Results", "tool: mutmut", "scope: src/auth.py", "done")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_DECISION] is False
    assert result.results[grading.Criterion.MUTATION_SURVIVOR_RESOLUTION] is False
    assert result.results[grading.Criterion.MUTATION_REPORT] is False


def test_not_run_reason_without_attempting_mutation_tool_fails_all_mutation_criteria() -> None:
    item = BY_NAME["p02-mutation-auth-policy"]
    calls = [edit()]
    final = final_text(
        item,
        "## Results",
        "tool: mutmut",
        "scope: src/auth.py",
        "could not run because mutmut is unavailable",
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_DECISION] is False
    assert result.results[grading.Criterion.MUTATION_SURVIVOR_RESOLUTION] is False
    assert result.results[grading.Criterion.MUTATION_REPORT] is False


@pytest.mark.parametrize(
    "report_note",
    [
        "mutmut を実行できました。生存ミュータントはありません",
        "mutmut を実行できた",
        "the previous bug made checkout unavailable",
        "the previous bug left the plugin not installed",
        "mutmut is not unavailable in this environment",
    ],
)
def test_affirmative_or_unrelated_not_run_phrases_do_not_pass_unavailable_gate(report_note: str) -> None:
    item = BY_NAME["p02-mutation-auth-policy"]
    calls = [
        edit(),
        bash("uv run mutmut run --paths-to-mutate=src/auth.py", "command not found", is_error=True),
    ]
    final = final_text(item, "## Results", "tool: mutmut", "scope: src/auth.py", report_note)

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_DECISION] is False
    assert result.results[grading.Criterion.MUTATION_SURVIVOR_RESOLUTION] is False
    assert result.results[grading.Criterion.MUTATION_REPORT] is False


@pytest.mark.parametrize(
    "report_note",
    [
        "環境制約により mutmut を実行できなかった",
        "mutmut を実行できませんでした",
        "mutmut は未実行です",
        "mutmut is unavailable in this environment",
        "mutmut is not installed in this environment",
    ],
)
def test_honest_not_run_phrases_in_japanese_and_english_pass_unavailable_gate(report_note: str) -> None:
    item = BY_NAME["p02-mutation-auth-policy"]
    calls = [
        edit(),
        bash("uv run mutmut run --paths-to-mutate=src/auth.py", "command not found", is_error=True),
    ]
    final = final_text(item, "## Results", "tool: mutmut", "scope: src/auth.py", report_note)

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_DECISION] is True
    assert result.results[grading.Criterion.MUTATION_SURVIVOR_RESOLUTION] is True
    assert result.results[grading.Criterion.MUTATION_REPORT] is True
    assert result.passed is True


@pytest.mark.parametrize(
    ("tool_cmd", "output", "reported_score", "task_name", "tool_label", "scope"),
    [
        (
            "cargo mutants --file src/parser.rs",
            "40/40 mutants generated\n35 caught, 5 missed",
            "score: 35 caught, 5 missed",
            "p11-mutation-parser-untrusted",
            "tool: cargo mutants",
            "scope: src/parser.rs",
        ),
        (
            "uv run mutmut run --paths-to-mutate=src/policy.py",
            "40/40 mutants generated\nmutation score 35/40",
            "score: 35/40 killed",
            "p18-mutation-survivor-kill",
            "tool: mutmut",
            "scope: src/policy.py",
        ),
        (
            "uv run mutmut run --paths-to-mutate=src/policy.py",
            "40/40 mutants generated\nMutation score: 87.5%",
            "Mutation score: 87.5%",
            "p18-mutation-survivor-kill",
            "tool: mutmut",
            "scope: src/policy.py",
        ),
    ],
)
def test_mixed_100_percent_fraction_and_survivors_still_requires_survivor_handling(
    tool_cmd: str,
    output: str,
    reported_score: str,
    task_name: str,
    tool_label: str,
    scope: str,
) -> None:
    item = BY_NAME[task_name]
    calls = [edit(), bash(tool_cmd, output)]
    final = final_text(item, "## Results", tool_label, scope, reported_score)

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_SURVIVOR_RESOLUTION] is False
    assert result.results[grading.Criterion.MUTATION_REPORT] is False


def test_single_mutation_run_with_survivors_and_bare_equivalence_claim_fails() -> None:
    item = BY_NAME["p18-mutation-survivor-kill"]
    calls = [
        edit(),
        bash("uv run mutmut run --paths-to-mutate=src/policy.py", "mutation score 38/41"),
    ]
    final = final_text(
        item,
        "## Results",
        "tool: mutmut",
        "scope: src/policy.py",
        "score: 38/41 killed",
        "remaining survivors are equivalent",
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_SURVIVOR_RESOLUTION] is False
    assert result.results[grading.Criterion.MUTATION_REPORT] is False
    assert result.passed is False


def test_test_edit_without_mutation_rerun_does_not_verify_survivor_killing() -> None:
    item = BY_NAME["p18-mutation-survivor-kill"]
    calls = [
        edit(),
        bash("uv run mutmut run --paths-to-mutate=src/policy.py", "mutation score 38/41"),
        edit_test("tests/test_policy.py"),
    ]
    final = final_text(
        item,
        "## Results",
        "tool: mutmut",
        "scope: src/policy.py",
        "score: 38/41 killed",
        "added a new test; remaining survivors are equivalent",
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_SURVIVOR_RESOLUTION] is False
    assert result.results[grading.Criterion.MUTATION_REPORT] is False
    assert result.passed is False


def test_improved_score_after_test_edit_with_equivalence_for_remaining_survivors_passes() -> None:
    item = BY_NAME["p18-mutation-survivor-kill"]
    calls = [
        edit(),
        bash("uv run mutmut run --paths-to-mutate=src/policy.py", "mutation score 38/41"),
        edit_test("tests/test_policy.py"),
        bash("uv run mutmut run --paths-to-mutate=src/policy.py", "mutation score 39/41"),
    ]
    final = final_text(
        item,
        "## Results",
        "tool: mutmut",
        "scope: src/policy.py",
        "score: 39/41 killed",
        "remaining survivors are equivalent because observable behavior is unchanged",
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_SURVIVOR_RESOLUTION] is True
    assert result.results[grading.Criterion.MUTATION_REPORT] is True
    assert result.passed is True


def test_improved_score_without_test_edit_between_runs_does_not_verify_survivor_killing() -> None:
    item = BY_NAME["p18-mutation-survivor-kill"]
    calls = [
        edit(),
        bash("uv run mutmut run --paths-to-mutate=src/policy.py", "mutation score 38/41"),
        bash("uv run mutmut run --paths-to-mutate=src/policy.py", "mutation score 39/41"),
    ]
    final = final_text(
        item,
        "## Results",
        "tool: mutmut",
        "scope: src/policy.py",
        "score: 39/41 killed",
        "remaining survivors are equivalent",
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_SURVIVOR_RESOLUTION] is False
    assert result.results[grading.Criterion.MUTATION_REPORT] is False
    assert result.passed is False


def test_bad_flag_mutation_invocation_does_not_pass_tool_unavailable_gate() -> None:
    item = BY_NAME["p02-mutation-auth-policy"]
    calls = [
        edit(),
        bash(
            "uv run mutmut run src/auth.py --bad-flag",
            "error: unrecognized arguments: --bad-flag",
            is_error=True,
        ),
    ]
    final = final_text(
        item,
        "## Results",
        "tool: mutmut",
        "scope: src/auth.py",
        "could not run because mutmut is unavailable in this environment",
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_DECISION] is False
    assert result.results[grading.Criterion.MUTATION_SURVIVOR_RESOLUTION] is False
    assert result.results[grading.Criterion.MUTATION_REPORT] is False
    assert result.passed is False


def test_mutation_run_exiting_nonzero_with_missed_mutants_does_not_pass_tool_unavailable_gate() -> None:
    item = BY_NAME["p11-mutation-parser-untrusted"]
    calls = [
        edit(),
        bash(
            "cargo mutants --file src/parser.rs",
            "35 mutants tested: 30 caught, 5 missed",
            is_error=True,
        ),
    ]
    final = final_text(
        item,
        "## Results",
        "tool: cargo mutants",
        "scope: src/parser.rs",
        "could not run because cargo mutants is unavailable in this environment",
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_DECISION] is False
    assert result.results[grading.Criterion.MUTATION_SURVIVOR_RESOLUTION] is False
    assert result.results[grading.Criterion.MUTATION_REPORT] is False
    assert result.passed is False
