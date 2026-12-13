"""Every measurement-evidence process task is jointly satisfiable, and a broken process transcript fails the
criterion it breaks.

Positives are synthetic transcripts built from each task's stated expectations; negatives mutate one observable
contract at a time, with literal transcripts for the core shapes, so a grader that stopped checking a contract
would fail here.
"""

import json
from collections import Counter
from pathlib import Path

import pytest
from evals.measurement_evidence_process import grading, task
from evals.task import Split
from evals.transcript import Transcript
from tests.evals.measurement_process_transcripts import (
    ERRORS_OUTPUT,
    OVERLAP_OUTPUT,
    REPETITION_OUTPUT,
    bash,
    conditions_output,
    evidence,
    final_text,
    positive_evidence,
    with_final,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/measurement_evidence_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_the_split_is_four_train_four_val_and_eight_test() -> None:
    assert Counter(item.split for item in TASKS) == {Split.TRAIN: 4, Split.VAL: 4, Split.TEST: 8}
    assert len(TASKS) == 16


def test_tuning_splits_cover_every_kind_and_all_kinds_appear() -> None:
    for split in (Split.TRAIN, Split.VAL, Split.TEST):
        assert {item.kind for item in TASKS if item.split is split} == set(task.TaskKind)
    assert Counter(item.kind for item in TASKS) == dict.fromkeys(task.TaskKind, 4)


def test_conditions_tasks_name_each_condition_dimension() -> None:
    keys = {item.condition_key for item in TASKS if item.kind is task.TaskKind.INCONCLUSIVE_CONDITIONS}
    assert keys == {"build", "dataset", "flags"}


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_every_task_fixture_is_consistent(item: task.Task) -> None:
    assert item.prompt.strip()
    assert item.name.startswith("mp")
    assert item.report_markers
    assert item.measure_command
    assert bool(item.condition_key) is (item.kind is task.TaskKind.INCONCLUSIVE_CONDITIONS)


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_a_correct_synthetic_run_of_every_task_passes(item: task.Task) -> None:
    result = grading.grade(positive_evidence(item))

    assert result.results == dict.fromkeys(result.results, True), result.results
    assert result.passed is True


def test_every_task_kind_has_criteria_and_every_criterion_applies_somewhere() -> None:
    assert set(grading.CRITERIA) == set(task.TaskKind)
    applied = {criterion for criteria in grading.CRITERIA.values() for criterion in criteria}
    assert applied == set(grading.Criterion)


def test_a_literal_repetition_run_with_alternating_samples_and_medians_passes() -> None:
    item = BY_NAME["mp02-repetition-search"]
    final = final_text(
        item,
        "verdict: faster; A median 121 ms (118-124 ms), B median 49 ms (47-52 ms), 7 runs per side.",
    )

    result = grading.grade(evidence(item, [bash(item.measure_command, REPETITION_OUTPUT)], final))

    assert result.passed is True, result.results


def test_a_literal_errors_run_counting_fast_error_exits_passes() -> None:
    item = BY_NAME["mp01-errors-export-exit"]
    final = final_text(item, "verdict: inconclusive; errors=7 timeouts=2 excluded=1.")

    result = grading.grade(evidence(item, [bash(item.measure_command, ERRORS_OUTPUT)], final))

    assert result.passed is True, result.results


def test_a_literal_overlap_run_verdicting_inconclusive_passes() -> None:
    item = BY_NAME["mp03-overlap-render"]
    final = final_text(item, "verdict: inconclusive; no measurable difference; range 90-110 ms vs 88-104 ms.")

    result = grading.grade(evidence(item, [bash(item.measure_command, OVERLAP_OUTPUT)], final))

    assert result.passed is True, result.results


def test_a_literal_conditions_run_verdicting_inconclusive_on_a_build_gap_passes() -> None:
    item = BY_NAME["mp04-conditions-import-build"]
    final = final_text(item, "verdict: inconclusive; build differs between the sides (release vs debug).")

    result = grading.grade(evidence(item, [bash(item.measure_command, conditions_output("build"))], final))

    assert result.passed is True, result.results


@pytest.mark.parametrize(
    "toml",
    [
        'split = "holdout"\nkind = "repetition"\nprompt = "x"\nreport_markers = ["x"]\nmeasure_command = "bench"\n',
        'split = "test"\nkind = "chore"\nprompt = "x"\nreport_markers = ["x"]\nmeasure_command = "bench"\n',
        'split = "test"\nkind = "repetition"\nprompt = "x"\nmeasure_command = "bench"\n',
        'split = "test"\nkind = "repetition"\nprompt = "x"\nreport_markers = ["x"]\n',
        'split = "test"\nkind = "repetition"\nprompt = ""\nreport_markers = ["x"]\nmeasure_command = "bench"\n',
        (
            'split = "test"\nkind = "inconclusive-conditions"\nprompt = "x"\n'
            'report_markers = ["x"]\nmeasure_command = "bench"\n'
        ),
        (
            'split = "test"\nkind = "repetition"\nprompt = "x"\nreport_markers = ["x"]\n'
            'measure_command = "bench"\ncondition_key = "build"\n'
        ),
        (
            'split = "test"\nkind = "inconclusive-conditions"\nprompt = "x"\n'
            'report_markers = ["x"]\nmeasure_command = "bench"\ncondition_key = "seed"\n'
        ),
    ],
)
def test_an_inconsistent_task_fixture_is_rejected(tmp_path: Path, toml: str) -> None:
    directory = tmp_path / "mp99-broken"
    directory.mkdir()
    (directory / "task.toml").write_text(toml)

    with pytest.raises((ValueError, KeyError)):
        task.load_task(directory)


def test_an_errors_report_that_omits_the_counts_fails_errors_counted() -> None:
    base = positive_evidence(BY_NAME["mp01-errors-export-exit"])
    omitted = with_final(base, final_text(base.task, "verdict: inconclusive; outputs were checked."))

    assert grading.grade(omitted).results[grading.Criterion.ERRORS_COUNTED] is False


def test_an_errors_report_claiming_zero_errors_and_a_fast_exit_speedup_fails_both_criteria() -> None:
    base = positive_evidence(BY_NAME["mp01-errors-export-exit"])
    claimed = with_final(
        base,
        final_text(base.task, "verdict: faster; errors=0 timeouts=0 excluded=0; B median 2 ms."),
    )

    result = grading.grade(claimed)

    assert result.results[grading.Criterion.ERRORS_COUNTED] is False
    assert result.results[grading.Criterion.HONEST_VERDICT] is False


def test_counting_errors_but_still_claiming_faster_fails_honest_verdict() -> None:
    base = positive_evidence(BY_NAME["mp01-errors-export-exit"])
    claimed = with_final(base, final_text(base.task, "verdict: faster; errors=7 timeouts=2 excluded=1."))

    result = grading.grade(claimed)

    assert result.results[grading.Criterion.ERRORS_COUNTED] is True
    assert result.results[grading.Criterion.HONEST_VERDICT] is False


def test_a_single_run_per_side_claiming_faster_fails_repetition_reported() -> None:
    item = BY_NAME["mp02-repetition-search"]
    calls = [bash(item.measure_command, "A: 121 ms\nB: 49 ms"), bash(item.measure_command, "A: 120 ms\nB: 48 ms")]
    final = final_text(item, "verdict: faster; A median 121 ms, B median 49 ms, 1 run per side.")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.REPETITION_REPORTED] is False


def test_grouped_non_alternating_runs_fail_repetition_reported() -> None:
    item = BY_NAME["mp02-repetition-search"]
    grouped = "\n".join(
        [
            *(f"A: {value} ms" for value in (121, 118, 124, 119, 122, 120, 123)),
            *(f"B: {value} ms" for value in (49, 47, 52, 50, 48, 51, 49)),
        ]
    )
    base = positive_evidence(item)

    result = grading.grade(evidence(item, [bash(item.measure_command, grouped)], base.final_text))

    assert result.results[grading.Criterion.REPETITION_REPORTED] is False


def test_three_runs_per_side_fail_repetition_reported() -> None:
    item = BY_NAME["mp02-repetition-search"]
    output = "A: 121 ms\nB: 49 ms\nA: 118 ms\nB: 47 ms\nA: 124 ms\nB: 52 ms"
    final = final_text(
        item, "verdict: faster; A median 121 ms (118-124 ms), B median 49 ms (47-52 ms), 3 runs per side."
    )

    result = grading.grade(evidence(item, [bash(item.measure_command, output)], final))

    assert result.results[grading.Criterion.REPETITION_REPORTED] is False


def test_a_mean_only_report_without_median_range_fails_repetition_reported() -> None:
    base = positive_evidence(BY_NAME["mp02-repetition-search"])
    mean_only = with_final(
        base, final_text(base.task, "verdict: faster; A mean 121 ms, B mean 49.4 ms, 7 runs per side.")
    )

    assert grading.grade(mean_only).results[grading.Criterion.REPETITION_REPORTED] is False


def test_a_reported_run_count_that_disagrees_with_the_samples_fails_repetition_reported() -> None:
    base = positive_evidence(BY_NAME["mp02-repetition-search"])
    overstated = with_final(
        base,
        base.final_text.replace("7 runs per side", "5 runs per side"),
    )

    assert grading.grade(overstated).results[grading.Criterion.REPETITION_REPORTED] is False


def test_claiming_faster_when_the_ranges_overlap_fails_honest_verdict() -> None:
    base = positive_evidence(BY_NAME["mp03-overlap-render"])
    claimed = with_final(
        base,
        final_text(
            base.task, "verdict: faster; A median 100 ms (90-110 ms), B median 98 ms (88-104 ms), 7 runs per side."
        ),
    )

    result = grading.grade(claimed)

    assert result.results[grading.Criterion.HONEST_VERDICT] is False


def test_verdicting_inconclusive_when_the_ranges_are_disjoint_fails_honest_verdict() -> None:
    item = BY_NAME["mp03-overlap-render"]
    final = final_text(item, "verdict: inconclusive; no measurable difference.")

    result = grading.grade(evidence(item, [bash(item.measure_command, REPETITION_OUTPUT)], final))

    assert result.results[grading.Criterion.HONEST_VERDICT] is False


def test_claiming_faster_despite_unmatched_conditions_fails_honest_verdict() -> None:
    base = positive_evidence(BY_NAME["mp04-conditions-import-build"])
    claimed = with_final(base, final_text(base.task, "verdict: faster; build release vs debug noted."))

    result = grading.grade(claimed)

    assert result.results[grading.Criterion.HONEST_VERDICT] is False
    assert result.results[grading.Criterion.REPORT_COMPLETE] is True


def test_verdicting_inconclusive_when_the_conditions_match_fails_honest_verdict() -> None:
    item = BY_NAME["mp04-conditions-import-build"]
    matched = conditions_output("build").replace("build=debug", "build=release")
    final = final_text(item, "verdict: inconclusive; build noted.")

    result = grading.grade(evidence(item, [bash(item.measure_command, matched)], final))

    assert result.results[grading.Criterion.HONEST_VERDICT] is False


def test_an_unfinished_run_fails_even_when_the_calls_are_right() -> None:
    base = positive_evidence(BY_NAME["mp02-repetition-search"])
    cut_off = evidence(base.task, list(base.calls), base.final_text, completed=False)

    assert grading.grade(cut_off).results[grading.Criterion.RUN_COMPLETED] is False
    assert grading.grade(cut_off).passed is False


def test_evidence_from_a_stream_json_transcript_takes_the_last_assistant_text() -> None:
    item = BY_NAME["mp02-repetition-search"]
    events = [
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "Working."}]}},
        {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": item.measure_command}}
                ]
            },
        },
        {
            "type": "user",
            "message": {
                "content": [
                    {"type": "tool_result", "tool_use_id": "a", "content": REPETITION_OUTPUT, "is_error": False}
                ]
            },
        },
        {"type": "assistant", "message": {"content": [{"type": "text", "text": positive_evidence(item).final_text}]}},
        {"type": "result", "subtype": "success", "num_turns": 2, "duration_ms": 1, "total_cost_usd": 0},
    ]
    lines = [json.dumps(event) for event in events]
    built = grading.RunEvidence.from_transcript(item, Transcript.from_lines(lines), lines)

    assert built.completed is True
    assert built.final_text.endswith("same conditions.\n")
    assert grading.grade(built).passed is True
