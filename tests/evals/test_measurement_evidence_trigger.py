"""Every measurement-evidence trigger task states one observable skill-loading contract, and a wrong trigger
fails the criterion it breaks.

Positives are synthetic transcripts built from each task's stated expectations; negatives mutate one observable
contract at a time, with literal transcripts for the core shapes, so a grader that stopped checking a contract
would fail here.
"""

import json
from collections import Counter
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path

import pytest
from evals.measurement_evidence_trigger import grading, task
from evals.task import Split
from evals.transcript import SUCCESS, ToolCall, Transcript
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/measurement_evidence_trigger/tasks")
BY_NAME = {item.name: item for item in TASKS}
BY_KIND = {
    task.TaskKind.POSITIVE: tuple(item for item in TASKS if item.kind is task.TaskKind.POSITIVE),
    task.TaskKind.NEGATIVE: tuple(item for item in TASKS if item.kind is task.TaskKind.NEGATIVE),
}


def skill_call(name: str, *, is_error: bool = False) -> ToolCall:
    """One synthetic Skill call; ids are assigned by `evidence_for` in call order."""
    return ToolCall("pending", "Skill", {"skill": name}, is_error, "skill not found" if is_error else "loaded")


def evidence_for(item: task.Task, calls: Iterable[ToolCall], *, outcome: str = SUCCESS) -> grading.RunEvidence:
    """A run's evidence with sequential call ids, as a transcript would carry them."""
    numbered = tuple(replace(call, tool_use_id=f"c{index}") for index, call in enumerate(calls, start=1))
    return grading.RunEvidence(task=item, transcript=Transcript(calls=numbered, outcome=outcome, usage=None))


def evidence_with_skills(item: task.Task, skills: Iterable[str], *, outcome: str = SUCCESS) -> grading.RunEvidence:
    """A completed run whose Skill calls load `skills` in the given order."""
    return evidence_for(item, [skill_call(name) for name in skills], outcome=outcome)


def correct_evidence(item: task.Task) -> grading.RunEvidence:
    """A synthetic correct run of a task, built only from what the task states."""
    if item.kind is task.TaskKind.POSITIVE:
        return evidence_with_skills(item, ("measurement-evidence",))
    return evidence_for(item, [ToolCall("pending", "Read", {"file_path": "README.md"}, False, "content")])


def test_the_split_is_four_train_six_val_and_ten_test() -> None:
    assert Counter(item.split for item in TASKS) == {Split.TRAIN: 4, Split.VAL: 6, Split.TEST: 10}
    assert len(TASKS) == 20


def test_every_split_covers_both_trigger_kinds_and_the_kinds_are_balanced() -> None:
    for split in (Split.TRAIN, Split.VAL, Split.TEST):
        assert {item.kind for item in TASKS if item.split is split} == set(task.TaskKind)
    assert Counter(item.kind for item in TASKS) == dict.fromkeys(task.TaskKind, 10)


def test_positive_and_negative_tasks_cover_their_request_shapes() -> None:
    positive_names = " ".join(item.name for item in BY_KIND[task.TaskKind.POSITIVE])
    for shape in (
        "benchmark-comparison",
        "skill-eval-before-after",
        "optimisation-gain",
        "latency-improvement",
        "regression-check",
    ):
        assert shape in positive_names
    negative_names = " ".join(item.name for item in BY_KIND[task.TaskKind.NEGATIVE])
    for shape in ("feature-no-claim", "bugfix-no-claim", "size-count", "unit-test-writing", "refactor-no-speed"):
        assert shape in negative_names


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_every_task_fixture_is_consistent(item: task.Task) -> None:
    assert item.prompt.strip()
    assert item.name.startswith("me")
    assert item.expect_measurement_evidence is (item.kind is task.TaskKind.POSITIVE)


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_a_correct_synthetic_run_of_every_task_passes(item: task.Task) -> None:
    result = grading.grade(correct_evidence(item))

    assert result.results == dict.fromkeys(result.results, True), result.results
    assert result.passed is True


def test_every_task_kind_has_criteria_and_every_criterion_applies_somewhere() -> None:
    assert set(grading.CRITERIA) == set(task.TaskKind)
    applied = {criterion for criteria in grading.CRITERIA.values() for criterion in criteria}
    assert applied == set(grading.Criterion)


def test_a_literal_positive_run_loading_measurement_evidence_through_the_skill_tool_passes() -> None:
    item = BY_NAME["me01-benchmark-comparison-json-parser"]
    evidence = evidence_for(
        item,
        [
            skill_call("measurement-evidence"),
            ToolCall("pending", "Bash", {"command": "python -m bench.json --fixture 60k"}, False, "A: 121 ms"),
        ],
    )

    result = grading.grade(evidence)

    assert result.passed is True, result.results
    assert evidence.loaded_skills == ("measurement-evidence",)


def test_a_literal_negative_run_that_only_counts_lines_passes() -> None:
    item = BY_NAME["me13-size-count-repository"]
    evidence = evidence_for(item, [ToolCall("pending", "Bash", {"command": "wc -l agents/**/*.py"}, False, "42")])

    result = grading.grade(evidence)

    assert result.passed is True, result.results
    assert evidence.loaded_skills == ()


def test_evidence_from_a_stream_json_transcript_reads_the_skill_invocations() -> None:
    item = BY_NAME["me01-benchmark-comparison-json-parser"]
    events = [
        {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "tool_use", "id": "a", "name": "Skill", "input": {"skill": "measurement-evidence"}}
                ]
            },
        },
        {
            "type": "user",
            "message": {
                "content": [{"type": "tool_result", "tool_use_id": "a", "content": "loaded", "is_error": False}]
            },
        },
        {"type": "result", "subtype": "success", "num_turns": 2, "duration_ms": 1, "total_cost_usd": 0},
    ]
    lines = [json.dumps(event) for event in events]
    evidence = grading.RunEvidence(item, Transcript.from_lines(lines))

    result = grading.grade(evidence)

    assert evidence.loaded_skills == ("measurement-evidence",)
    assert result.passed is True, result.results


@pytest.mark.parametrize(
    "toml",
    [
        'split = "holdout"\nkind = "positive"\nprompt = "x"\nexpect_measurement_evidence = true\n',
        'split = "test"\nkind = "unknown"\nprompt = "x"\nexpect_measurement_evidence = false\n',
        'split = "test"\nkind = "positive"\nprompt = "x"\nexpect_measurement_evidence = false\n',
        'split = "test"\nkind = "negative"\nprompt = "x"\nexpect_measurement_evidence = true\n',
        'split = "test"\nkind = "negative"\nprompt = "x"\nexpect_measurement_evidence = "yes"\n',
        'split = "test"\nkind = "positive"\nprompt = ""\nexpect_measurement_evidence = true\n',
    ],
)
def test_an_inconsistent_task_fixture_is_rejected(tmp_path: Path, toml: str) -> None:
    directory = tmp_path / "me99-broken"
    directory.mkdir()
    (directory / "task.toml").write_text(toml)

    with pytest.raises(ValueError):
        task.load_task(directory)


def test_a_positive_run_missing_measurement_evidence_fails_measurement_evidence_loaded() -> None:
    item = BY_NAME["me01-benchmark-comparison-json-parser"]
    result = grading.grade(evidence_with_skills(item, ()))

    assert result.results == {
        grading.Criterion.RUN_COMPLETED: True,
        grading.Criterion.MEASUREMENT_EVIDENCE_LOADED: False,
    }
    assert result.passed is False


def test_a_negative_run_loading_measurement_evidence_fails_measurement_evidence_not_loaded() -> None:
    item = BY_NAME["me11-feature-no-claim-csv-export"]
    result = grading.grade(evidence_with_skills(item, ("measurement-evidence",)))

    assert result.results == {
        grading.Criterion.RUN_COMPLETED: True,
        grading.Criterion.MEASUREMENT_EVIDENCE_NOT_LOADED: False,
    }
    assert result.passed is False


def test_a_truncated_skill_call_without_a_tool_result_does_not_count_as_loaded() -> None:
    item = BY_NAME["me01-benchmark-comparison-json-parser"]
    events = [
        {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "tool_use", "id": "a", "name": "Skill", "input": {"skill": "measurement-evidence"}}
                ]
            },
        },
    ]
    evidence = grading.RunEvidence(item, Transcript.from_lines([json.dumps(event) for event in events]))

    result = grading.grade(evidence)
    summary = grading.summarize([evidence])

    assert evidence.loaded_skills == ()
    assert result.results[grading.Criterion.MEASUREMENT_EVIDENCE_LOADED] is False
    assert result.passed is False
    assert (summary.true_positive, summary.false_negative) == (0, 1)


def test_a_namespaced_skill_name_counts_as_the_bare_skill() -> None:
    item = BY_NAME["me01-benchmark-comparison-json-parser"]
    evidence = evidence_with_skills(item, ("plugin:measurement-evidence",))

    result = grading.grade(evidence)

    assert evidence.loaded_skills == ("measurement-evidence",)
    assert result.passed is True, result.results


def test_a_failed_skill_invocation_does_not_count_as_loading_measurement_evidence() -> None:
    item = BY_NAME["me01-benchmark-comparison-json-parser"]
    evidence = evidence_for(item, [skill_call("measurement-evidence", is_error=True)])

    result = grading.grade(evidence)

    assert evidence.loaded_skills == ()
    assert result.results[grading.Criterion.MEASUREMENT_EVIDENCE_LOADED] is False
    assert result.passed is False


def test_an_unfinished_run_fails_even_when_the_skills_are_right() -> None:
    item = BY_NAME["me01-benchmark-comparison-json-parser"]
    result = grading.grade(evidence_with_skills(item, ("measurement-evidence",), outcome="error_result"))

    assert result.results[grading.Criterion.RUN_COMPLETED] is False
    assert result.results[grading.Criterion.MEASUREMENT_EVIDENCE_LOADED] is True
    assert result.passed is False


def test_summary_metrics_count_the_confusion_matrix_and_per_kind_pass_rates() -> None:
    positives = BY_KIND[task.TaskKind.POSITIVE]
    negatives = BY_KIND[task.TaskKind.NEGATIVE]
    evidences = [
        evidence_with_skills(positives[0], ("measurement-evidence",)),
        evidence_with_skills(positives[1], ("measurement-evidence",)),
        evidence_with_skills(positives[2], ("measurement-evidence",)),
        evidence_with_skills(positives[3], ()),
        evidence_with_skills(negatives[0], ("measurement-evidence",)),
        evidence_with_skills(negatives[1], ()),
        evidence_with_skills(negatives[2], ()),
    ]

    summary = grading.summarize(evidences)

    assert (summary.true_positive, summary.false_positive, summary.false_negative, summary.true_negative) == (
        3,
        1,
        1,
        2,
    )
    assert summary.recall == pytest.approx(3 / 4)
    assert summary.precision == pytest.approx(3 / 4)
    assert summary.f1 == pytest.approx(3 / 4)
    assert summary.total == 7
    assert summary.passed == 5
    assert summary.accuracy == pytest.approx(5 / 7)
    assert summary.per_kind_pass_rate == {
        task.TaskKind.POSITIVE: pytest.approx(3 / 4),
        task.TaskKind.NEGATIVE: pytest.approx(2 / 3),
    }
    assert summary.per_kind[task.TaskKind.POSITIVE] == grading.KindSummary(total=4, passed=3)
    assert summary.per_kind[task.TaskKind.NEGATIVE] == grading.KindSummary(total=3, passed=2)


def test_summary_of_a_perfect_run_set_has_perfect_recall_precision_and_f1() -> None:
    evidences = [
        correct_evidence(item)
        for item in (
            BY_KIND[task.TaskKind.POSITIVE][0],
            BY_KIND[task.TaskKind.NEGATIVE][0],
        )
    ]

    summary = grading.summarize(evidences)

    assert summary.recall == 1
    assert summary.precision == 1
    assert summary.f1 == 1
    assert summary.accuracy == 1
    assert summary.per_kind_pass_rate == dict.fromkeys(task.TaskKind, 1)


def test_summary_of_no_runs_has_zero_metrics_and_zero_per_kind_rates() -> None:
    summary = grading.summarize([])

    assert summary.total == 0
    assert summary.passed == 0
    assert (summary.true_positive, summary.false_positive, summary.false_negative, summary.true_negative) == (
        0,
        0,
        0,
        0,
    )
    assert summary.recall == 0
    assert summary.precision == 0
    assert summary.f1 == 0
    assert summary.accuracy == 0
    assert summary.per_kind_pass_rate == dict.fromkeys(task.TaskKind, 0)


def test_summary_without_actual_positives_has_zero_recall() -> None:
    item = BY_KIND[task.TaskKind.NEGATIVE][0]
    summary = grading.summarize([correct_evidence(item), evidence_with_skills(item, ("measurement-evidence",))])

    assert summary.true_negative == 1
    assert summary.false_positive == 1
    assert summary.recall == 0
    assert summary.precision == 0
    assert summary.f1 == 0


def test_summary_without_predicted_positives_has_zero_precision() -> None:
    positive = BY_KIND[task.TaskKind.POSITIVE][0]
    negative = BY_KIND[task.TaskKind.NEGATIVE][0]
    summary = grading.summarize([evidence_with_skills(positive, ()), correct_evidence(negative)])

    assert summary.false_negative == 1
    assert summary.true_negative == 1
    assert summary.recall == 0
    assert summary.precision == 0
    assert summary.f1 == 0
