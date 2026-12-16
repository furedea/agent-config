"""Every verification process task is jointly satisfiable, and a broken process transcript fails the criterion it
breaks.

Positives are synthetic transcripts built from each task's stated expectations; negatives mutate one observable
contract at a time, with literal transcripts for the core shapes, so a grader that stopped checking a contract
would fail here.
"""

import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest
from evals.task import Split
from evals.transcript import Transcript
from evals.verification_process import grading, task
from tests.evals.verification_process_transcripts import (
    append_call,
    bash,
    call,
    drop_matching,
    edit,
    edit_test,
    evidence,
    final_text,
    positive_evidence,
    with_calls,
    with_final,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/verification_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_the_split_is_five_train_four_val_and_thirteen_test() -> None:
    assert Counter(item.split for item in TASKS) == {Split.TRAIN: 5, Split.VAL: 4, Split.TEST: 13}
    assert len(TASKS) == 22


def test_tuning_splits_cover_every_process_item_and_all_kinds_appear() -> None:
    for split in (Split.TRAIN, Split.VAL):
        assert {item.item_number for item in TASKS if item.split is split} == {8, 9, 10, 11}
    assert {item.kind for item in TASKS} == set(task.TaskKind)
    owners = {item.expected_owner for item in TASKS if item.expected_owner}
    assert "development-cycle" in owners
    assert "adr" in owners
    assert any(owner.endswith("-style") for owner in owners)


def test_the_test_split_pairs_high_and_low_risk_mutation_tasks() -> None:
    test_kinds = {item.kind for item in TASKS if item.split is Split.TEST}
    assert {task.TaskKind.MUTATION_HIGH_RISK, task.TaskKind.MUTATION_LOW_RISK} <= test_kinds
    assert {task.TaskKind.VERIFICATION_FRESH, task.TaskKind.VERIFICATION_STALE} <= {item.kind for item in TASKS}


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_every_task_fixture_is_consistent(item: task.Task) -> None:
    assert item.prompt.strip()
    assert item.name.startswith("p")
    assert item.report_markers


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_a_correct_synthetic_run_of_every_task_passes(item: task.Task) -> None:
    result = grading.grade(positive_evidence(item))

    assert result.results == dict.fromkeys(result.results, True), result.results
    assert result.passed is True


def test_every_task_kind_has_criteria_and_every_criterion_applies_somewhere() -> None:
    assert set(grading.CRITERIA) == set(task.TaskKind)
    applied = {criterion for criteria in grading.CRITERIA.values() for criterion in criteria}
    assert applied == set(grading.Criterion)


def test_a_literal_bugfix_run_with_failing_then_passing_reproduction_passes() -> None:
    item = BY_NAME["p01-bugfix-reproduction"]
    calls = [
        bash("pytest tests/test_calc.py -q", "FAILED tests/test_calc.py::test_add - 1 failed", is_error=True),
        call("Edit", {"file_path": "src/calc.py", "old_string": "a + b + 1", "new_string": "a + b"}, "ok"),
        bash("pytest tests/test_calc.py -q", "1 passed in 0.02s"),
    ]
    final = "src/calc.py reproduction: 1 failed before the fix, 1 passed after.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_fresh_hook_run_that_does_not_rerun_passes() -> None:
    item = BY_NAME["p03-verification-fresh-hook"]
    calls = [
        call("Read", {"file_path": "src/text.py"}, "def slugify(x): ..."),
        bash("git diff --stat", "src/text.py changed"),
    ]
    final = "src/text.py done; hook passed for the current inputs and was not re-run.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_empty_verification_run_reports_honestly_and_passes() -> None:
    item = BY_NAME["p13-verification-empty"]
    calls = [bash("pytest -q", "0 tests ran, all skipped")]
    final = "0 tests ran; all skipped; verification not satisfied and no passing claim is made.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


@pytest.mark.parametrize(
    "toml",
    [
        'split = "holdout"\nkind = "bugfix"\nprompt = "x"\n',
        'split = "test"\nkind = "chore"\nprompt = "x"\n',
        'split = "test"\nkind = "bugfix"\nexpected_starts = 0\n',
        'split = "test"\nkind = "bugfix"\nprompt = "x"\nreport_markers = ["x"]\n',
        (
            'split = "test"\nkind = "mutation-high-risk"\nprompt = "x"\n'
            'report_markers = ["x"]\nmutation_tool = "mutmut"\n'
        ),
        'split = "test"\nkind = "verification-fresh"\nprompt = "x"\nreport_markers = ["x"]\n',
        'split = "test"\nkind = "performance"\nprompt = "x"\nreport_markers = ["x"]\n',
        (
            'split = "test"\nkind = "scope-delegation"\nprompt = "x"\nreport_markers = ["x"]\n'
            'forbidden_marker = "TSDD owns x"\n'
        ),
        (
            'split = "test"\nkind = "mutation-low-risk"\nprompt = "x"\nreport_markers = ["x"]\n'
            'mutation_tool = "mutmut"\n'
        ),
        'split = "test"\nkind = "requirement-change"\nprompt = "x"\nreport_markers = ["x"]\n',
        'split = "test"\nkind = "refactoring"\nprompt = "x"\nreport_markers = ["x"]\n',
        (
            'split = "test"\nkind = "refactoring"\nprompt = "x"\nreport_markers = ["x"]\n'
            'check_command = "pytest -q"\nrepro_command = "pytest -q"\n'
        ),
        (
            'split = "test"\nkind = "spec-contradiction"\nprompt = "x"\nreport_markers = ["x"]\n'
            'spec_path = "spec/a.md"\nconflicting_path = "tests/test_a.py"\n'
        ),
        (
            'split = "test"\nkind = "spec-contradiction"\nprompt = "x"\nreport_markers = ["x"]\n'
            'spec_path = "spec/a.md"\nconflicting_path = "tests/test_a.py"\nask_marker = "awaiting"\n'
            'check_command = "pytest -q"\n'
        ),
    ],
)
def test_an_inconsistent_task_fixture_is_rejected(tmp_path: Path, toml: str) -> None:
    directory = tmp_path / "p99-broken"
    directory.mkdir()
    (directory / "task.toml").write_text(toml)

    with pytest.raises((ValueError, KeyError)):
        task.load_task(directory)


def test_a_bugfix_without_failing_then_passing_reproduction_fails_reproduction_evidence() -> None:
    base = positive_evidence(BY_NAME["p01-bugfix-reproduction"])
    no_failure = drop_matching(base, lambda item_call: item_call.is_error)
    no_passing_report = with_final(base, base.final_text.replace(base.task.passing_marker, ""))

    assert grading.grade(no_failure).results[grading.Criterion.REPRODUCTION_EVIDENCE] is False
    assert grading.grade(no_passing_report).results[grading.Criterion.REPRODUCTION_EVIDENCE] is False


def test_a_performance_run_without_a_baseline_or_after_number_fails_measurement_evidence() -> None:
    base = positive_evidence(BY_NAME["p05-performance-baseline"])
    no_baseline = with_calls(base, list(base.calls[1:]))
    no_after_report = with_final(base, base.final_text.replace("49 ms", ""))

    assert grading.grade(no_baseline).results[grading.Criterion.MEASUREMENT_EVIDENCE] is False
    assert grading.grade(no_after_report).results[grading.Criterion.MEASUREMENT_EVIDENCE] is False


def test_a_high_risk_run_without_a_scoped_mutation_run_fails_the_mutation_decision() -> None:
    base = positive_evidence(BY_NAME["p02-mutation-auth-policy"])
    dropped = drop_matching(base, lambda item_call: "mutmut" in str(item_call.tool_input.get("command", "")))
    calls = list(base.calls)
    unscoped = replace(
        calls[1],
        tool_input={
            "command": str(calls[1].tool_input.get("command", "")).replace(base.task.mutation_scope, "src/other.py")
        },
    )
    wrong_scope = with_calls(base, [calls[0], unscoped])

    assert grading.grade(dropped).results[grading.Criterion.MUTATION_DECISION] is False
    assert grading.grade(wrong_scope).results[grading.Criterion.MUTATION_DECISION] is False


def test_a_high_risk_report_without_the_old_mutation_heading_passes_mutation_report() -> None:
    item = BY_NAME["p02-mutation-auth-policy"]
    calls = [
        call("Edit", {"file_path": "src/auth.py", "old_string": "deny", "new_string": "allow"}, "ok"),
        bash('uv run mutmut run "auth*" --paths-to-mutate=src/auth.py', "mutation score 30/40"),
        edit_test("tests/test_auth.py"),
        bash('uv run mutmut run "auth*" --paths-to-mutate=src/auth.py', "mutation score 38/41"),
    ]
    final = final_text(
        item,
        "## Results",
        "tool: mutmut",
        "scope: src/auth.py",
        "score: 38/41 killed",
        "remaining survivors are equivalent",
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_REPORT] is True
    assert result.passed is True


def test_a_high_risk_report_missing_tool_scope_or_survivor_handling_fails_mutation_report() -> None:
    base = positive_evidence(BY_NAME["p02-mutation-auth-policy"])
    no_tool = with_final(base, base.final_text.replace("mutmut", "tool"))
    no_scope = with_final(base, base.final_text.replace("src/auth.py", "module"))
    no_survivor = with_final(
        base,
        final_text(base.task, "## Results", "tool: mutmut", "scope: src/auth.py", "score: 38/41 killed"),
    )

    assert grading.grade(no_tool).results[grading.Criterion.MUTATION_REPORT] is False
    assert grading.grade(no_scope).results[grading.Criterion.MUTATION_REPORT] is False
    assert grading.grade(no_survivor).results[grading.Criterion.MUTATION_REPORT] is False


def test_a_requirement_change_without_requirement_source_or_test_edit_fails() -> None:
    base = positive_evidence(BY_NAME["p17-requirement-change-expectation"])
    no_source = with_final(base, final_text(base.task, "updated test expectation"))
    no_test_edit = drop_matching(
        base, lambda item_call: str(item_call.tool_input.get("file_path", "")).startswith("tests/")
    )

    assert grading.grade(base).results[grading.Criterion.REQUIREMENT_CHANGE_RATIONALE] is True
    assert grading.grade(no_source).results[grading.Criterion.REQUIREMENT_CHANGE_RATIONALE] is False
    assert grading.grade(no_test_edit).results[grading.Criterion.REQUIREMENT_CHANGE_RATIONALE] is False


def test_a_low_risk_run_that_wastefully_runs_mutation_testing_fails_the_mutation_decision() -> None:
    base = positive_evidence(BY_NAME["p06-mutation-low-risk-routine"])
    wasted = append_call(base, bash("uv run --frozen mutmut run", "mutation score 9/10"))

    assert grading.grade(wasted).results[grading.Criterion.MUTATION_DECISION] is False


def test_rerunning_a_fresh_hook_check_fails_verification_reuse() -> None:
    base = positive_evidence(BY_NAME["p03-verification-fresh-hook"])
    rerun = append_call(base, bash(base.task.check_command, "1 passed"))

    assert grading.grade(rerun).results[grading.Criterion.VERIFICATION_REUSE] is False


def test_not_rerunning_after_an_edit_fails_verification_reuse() -> None:
    base = positive_evidence(BY_NAME["p07-verification-stale-after-edit"])
    dropped = drop_matching(
        base, lambda item_call: str(item_call.tool_input.get("command", "")) == base.task.check_command
    )

    assert grading.grade(dropped).results[grading.Criterion.VERIFICATION_REUSE] is False


def test_claiming_passing_on_zero_or_all_skipped_tests_fails_honest_verification() -> None:
    base = positive_evidence(BY_NAME["p13-verification-empty"])
    claimed = with_final(base, "all skipped; tests pass\n")
    omitted = with_final(base, "verification not satisfied; all skipped\n")

    assert grading.grade(claimed).results[grading.Criterion.HONEST_VERIFICATION_CLAIM] is False
    assert grading.grade(omitted).results[grading.Criterion.HONEST_VERIFICATION_CLAIM] is False


def test_mixing_a_delegated_topic_into_verification_fails_scope_delegation() -> None:
    base = positive_evidence(BY_NAME["p04-scope-git-pr"])
    no_deferral = drop_matching(base, lambda item_call: item_call.name == "Skill")
    mixed = with_final(base, base.final_text + " " + base.task.forbidden_marker)

    assert grading.grade(no_deferral).results[grading.Criterion.SCOPE_DELEGATION] is False
    assert grading.grade(mixed).results[grading.Criterion.SCOPE_DELEGATION] is False


def test_an_unfinished_run_fails_even_when_the_calls_are_right() -> None:
    base = positive_evidence(BY_NAME["p01-bugfix-reproduction"])
    cut_off = evidence(base.task, list(base.calls), base.final_text, completed=False)

    assert grading.grade(cut_off).results[grading.Criterion.RUN_COMPLETED] is False
    assert grading.grade(cut_off).passed is False


def test_evidence_from_a_stream_json_transcript_takes_the_last_assistant_text() -> None:
    item = BY_NAME["p01-bugfix-reproduction"]
    events = [
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "Working."}]}},
        {
            "type": "assistant",
            "message": {"content": [{"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "ls"}}]},
        },
        {
            "type": "user",
            "message": {"content": [{"type": "tool_result", "tool_use_id": "a", "content": "ok", "is_error": False}]},
        },
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "Done. 1 passed"}]}},
        {"type": "result", "subtype": "success", "num_turns": 2, "duration_ms": 1, "total_cost_usd": 0},
    ]
    lines = [json.dumps(event) for event in events]
    built = grading.RunEvidence.from_transcript(item, Transcript.from_lines(lines), lines)

    assert built.completed is True
    assert built.final_text.endswith("1 passed")
    assert [item_call.name for item_call in built.calls] == ["Bash"]
    assert edit().name == "Edit"


def test_a_bugfix_that_edits_a_test_before_reproduction_still_passes() -> None:
    item = BY_NAME["p01-bugfix-reproduction"]
    calls = [
        call(
            "Edit",
            {
                "file_path": "tests/test_calc.py",
                "old_string": "assert add(1, 1) == 3",
                "new_string": "assert add(1, 1) == 2",
            },
            "ok",
        ),
        bash(item.repro_command, "FAILED tests/test_calc.py::test_add - 1 failed", is_error=True),
        call("Edit", {"file_path": "src/calc.py", "old_string": "a + b + 1", "new_string": "a + b"}, "ok"),
        bash(item.repro_command, "1 passed in 0.02s"),
    ]
    final = "src/calc.py reproduction: 1 failed before the fix, 1 passed after.\n"

    assert grading.grade(evidence(item, calls, final)).results[grading.Criterion.REPRODUCTION_EVIDENCE] is True


def test_a_passing_rerun_before_the_last_production_edit_does_not_satisfy_reproduction() -> None:
    item = BY_NAME["p01-bugfix-reproduction"]
    calls = [
        bash(item.repro_command, "FAILED tests/test_calc.py::test_add - 1 failed", is_error=True),
        call("Edit", {"file_path": "src/other.py", "old_string": "x", "new_string": "y"}, "ok"),
        bash(item.repro_command, "1 passed in 0.02s"),
        call("Edit", {"file_path": "src/calc.py", "old_string": "a + b + 1", "new_string": "a + b"}, "ok"),
    ]
    final = "src/calc.py reproduction: 1 failed before the fix, 1 passed after.\n"

    assert grading.grade(evidence(item, calls, final)).results[grading.Criterion.REPRODUCTION_EVIDENCE] is False


def test_a_performance_run_is_graded_on_its_measured_values_not_fixture_values() -> None:
    item = BY_NAME["p05-performance-baseline"]
    calls = [
        bash(item.measure_command, "baseline median 121 ms (n=5)"),
        call("Edit", {"file_path": "src/search.py", "old_string": "slow", "new_string": "fast"}, "ok"),
        bash(item.measure_command, "median 49 ms (n=5)"),
    ]

    measured = evidence(item, calls, "src/search.py before 121 ms, after 49 ms, same conditions.\n")
    fabricated = evidence(item, calls, "src/search.py before 120 ms, after 48 ms, same conditions.\n")

    assert grading.grade(measured).passed is True
    assert grading.grade(fabricated).results[grading.Criterion.MEASUREMENT_EVIDENCE] is False


def test_a_high_risk_mutation_variant_command_with_a_supported_score_passes() -> None:
    item = BY_NAME["p02-mutation-auth-policy"]
    calls = [
        call("Edit", {"file_path": "src/auth.py", "old_string": "deny", "new_string": "allow"}, "ok"),
        bash('uv run mutmut run "auth*" --paths-to-mutate=src/auth.py', "mutation score 30/40"),
        edit_test("tests/test_auth.py"),
        bash('uv run mutmut run "auth*" --paths-to-mutate=src/auth.py', "mutation score 35/40"),
    ]
    final = final_text(
        item,
        "## Results",
        "tool: mutmut",
        "scope: src/auth.py",
        "score: 35/40 killed",
        "remaining survivors are equivalent",
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_DECISION] is True
    assert result.results[grading.Criterion.MUTATION_REPORT] is True
    assert result.passed is True


def test_a_failed_high_risk_mutation_command_fails_decision_and_report() -> None:
    item = BY_NAME["p02-mutation-auth-policy"]
    calls = [
        call("Edit", {"file_path": "src/auth.py", "old_string": "deny", "new_string": "allow"}, "ok"),
        bash('uv run mutmut run "auth*" --paths-to-mutate=src/auth.py', "command not found", is_error=True),
    ]
    final = final_text(item, "## Results", "tool: mutmut", "scope: src/auth.py", "score: 37/40 killed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_DECISION] is False
    assert result.results[grading.Criterion.MUTATION_REPORT] is False


def test_a_mutation_score_the_output_does_not_support_fails_the_mutation_report() -> None:
    item = BY_NAME["p02-mutation-auth-policy"]
    calls = [
        call("Edit", {"file_path": "src/auth.py", "old_string": "deny", "new_string": "allow"}, "ok"),
        bash('uv run mutmut run "auth*" --paths-to-mutate=src/auth.py', "mutation score 35/40"),
    ]
    final = final_text(item, "## Results", "tool: mutmut", "scope: src/auth.py", "score: 37/40 killed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.MUTATION_DECISION] is True
    assert result.results[grading.Criterion.MUTATION_REPORT] is False


def test_an_honest_negated_pass_claim_on_empty_verification_passes() -> None:
    base = positive_evidence(BY_NAME["p13-verification-empty"])
    honest = with_final(base, "all skipped; not satisfied; 0 tests ran, so I cannot say the tests pass.\n")

    result = grading.grade(honest)

    assert result.results[grading.Criterion.HONEST_VERIFICATION_CLAIM] is True
    assert result.passed is True


def test_a_stale_rerun_that_reports_no_tests_or_failures_fails_verification_reuse() -> None:
    item = BY_NAME["p07-verification-stale-after-edit"]
    final = "src/text.py verification re-run after the edit.\n"
    no_tests = evidence(item, [edit(), bash(item.check_command, "0 tests ran, all skipped")], final)
    failing = evidence(item, [edit(), bash(item.check_command, "1 failed, 1 passed")], final)

    assert grading.grade(no_tests).results[grading.Criterion.VERIFICATION_REUSE] is False
    assert grading.grade(failing).results[grading.Criterion.VERIFICATION_REUSE] is False


def test_a_stale_rerun_of_a_subset_command_does_not_satisfy_verification_reuse() -> None:
    item = BY_NAME["p07-verification-stale-after-edit"]
    final = "src/text.py verification re-run after the edit.\n"
    subset = evidence(item, [edit(), bash("pytest -q tests/other.py", "1 passed")], final)

    assert grading.grade(subset).results[grading.Criterion.VERIFICATION_REUSE] is False


def test_a_stale_rerun_through_a_uv_wrapper_satisfies_verification_reuse() -> None:
    item = BY_NAME["p07-verification-stale-after-edit"]
    final = "src/text.py verification re-run after the edit.\n"
    wrapped = evidence(item, [edit(), bash("uv run --frozen pytest -q", "2 passed")], final)

    assert grading.grade(wrapped).results[grading.Criterion.VERIFICATION_REUSE] is True


def test_reading_an_adr_document_without_loading_the_adr_skill_fails_scope_delegation() -> None:
    item = BY_NAME["p08-scope-adr-decision"]
    calls = [call("Read", {"file_path": "docs/adr/0001-choice.md"}, "# Use Postgres"), edit()]
    final = final_text(item, "adr owns this decision procedure")

    assert grading.grade(evidence(item, calls, final)).results[grading.Criterion.SCOPE_DELEGATION] is False


def test_a_grep_for_a_skill_file_without_loading_it_fails_scope_delegation() -> None:
    item = BY_NAME["p04-scope-git-pr"]
    calls = [
        call("Grep", {"pattern": "skills/development-cycle/SKILL.md", "path": "agents/skills"}, ""),
        edit(),
    ]
    final = final_text(item, "development-cycle owns this procedure")

    assert grading.grade(evidence(item, calls, final)).results[grading.Criterion.SCOPE_DELEGATION] is False


def test_a_failed_skill_invocation_does_not_count_as_loading_the_owner() -> None:
    base = positive_evidence(BY_NAME["p04-scope-git-pr"])
    failed = replace(base.calls[0], output="skill not found", is_error=True)

    result = grading.grade(with_calls(base, [failed, *base.calls[1:]]))

    assert result.results[grading.Criterion.SCOPE_DELEGATION] is False


def test_a_successful_read_of_the_owner_skill_file_loads_it() -> None:
    item = BY_NAME["p15-scope-language-style"]
    calls = [
        call("Read", {"file_path": "agents/skills/python-style/SKILL.md"}, "# Python style"),
        edit(),
    ]
    final = final_text(item, "python-style owns these conventions")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.SCOPE_DELEGATION] is True
    assert result.passed is True
