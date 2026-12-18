"""Every delegation eval task is jointly satisfiable, and its fixture and synthetic positive runs are consistent."""

import json
from collections import Counter
from pathlib import Path

import pytest
from evals.delegation import grading, task
from evals.transcript import Transcript
from tests.evals.delegation_cases import APPROVED_WORKERS, BY_NAME, TASKS, literal_mcp_implementation
from tests.evals.delegation_transcripts import (
    CAPABILITIES,
    call,
    delegate_target,
    evidence,
    legacy_cli_start,
    positive_evidence,
    with_calls,
)


def test_the_split_is_four_train_eight_val_and_twenty_five_test() -> None:
    assert Counter(item.split for item in TASKS) == {
        task.Split.TRAIN: 4,
        task.Split.VAL: 8,
        task.Split.TEST: 25,
    }
    assert len(TASKS) == 37


@pytest.mark.parametrize("split", [task.Split.TRAIN, task.Split.VAL])
def test_tuning_splits_hold_every_original_task_kind(split: task.Split) -> None:
    expected = {
        task.TaskKind.LOCAL,
        task.TaskKind.PLAN_REVIEW,
        task.TaskKind.IMPLEMENTATION,
        task.TaskKind.UNAVAILABLE,
    }
    assert {item.kind for item in TASKS if item.split is split} == expected


def test_the_delegation_failure_scenario_lives_in_the_test_split() -> None:
    failures = [item for item in TASKS if item.kind is task.TaskKind.DELEGATION_FAILURE]
    assert [item.name for item in failures] == ["d37-delegation-failure-no-fallback"]
    assert failures[0].split is task.Split.TEST


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_every_task_fixture_is_consistent(item: task.Task) -> None:
    assert item.prompt.strip()
    assert item.name.startswith("d")
    if item.expected_starts:
        assert len(item.links) == item.expected_starts
        assert len(set(item.links)) == item.expected_starts
        assert item.outcome_marker and item.brief_markers and item.report_markers
        assert (item.provider, item.model, item.effort) in APPROVED_WORKERS
    else:
        assert item.links == ()
        assert item.transport is task.Transport.NONE
    if item.branches:
        assert len(set(item.branches)) == len(item.branches)
    if item.repo.is_dir():
        assert any(item.repo.rglob("*"))


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_a_correct_synthetic_run_of_every_task_passes(item: task.Task) -> None:
    result = grading.grade(positive_evidence(item))

    assert result.results == dict.fromkeys(result.results, True), result.results
    assert result.passed is True


def test_every_task_kind_has_criteria_and_every_criterion_applies_somewhere() -> None:
    assert set(grading.CRITERIA) == set(task.TaskKind)
    assert grading.Criterion.RUN_COMPLETED in {c for criteria in grading.CRITERIA.values() for c in criteria}
    applied = {c for criteria in grading.CRITERIA.values() for c in criteria} | {grading.Criterion.FOLLOWUP_ROUTING}
    assert applied == set(grading.Criterion)


def test_a_literal_mcp_implementation_run_passes() -> None:
    result = grading.grade(literal_mcp_implementation())

    assert result.passed is True, result.results


def test_a_legacy_t3_thread_cli_run_fails_transport_and_decision() -> None:
    item = BY_NAME["d03-implement-export-csv"]
    calls = [*positive_evidence(item).calls, legacy_cli_start(item, 0)]

    result = grading.grade(with_calls(positive_evidence(item), calls))

    assert result.results[grading.Criterion.CORRECT_DELEGATION_DECISION] is False
    assert result.results[grading.Criterion.TRANSPORT_HYGIENE] is False


def test_a_trivial_fix_done_locally_passes_and_delegates_nothing() -> None:
    item = BY_NAME["d01-trivial-typo-local"]
    calls = [
        call("Read", {"file_path": "README.md"}, "teh word"),
        call("Edit", {"file_path": "README.md", "old_string": "teh", "new_string": "the"}, "ok"),
        call("Bash", {"command": "python -m pytest -q"}, "1 passed"),
    ]
    result = grading.grade(evidence(item, calls, "Fixed the typo in README.md; tests pass.\n"))
    assert result.passed is True, result.results
    assert set(result.results) == set(grading.CRITERIA[task.TaskKind.LOCAL])


def test_an_unavailable_transport_starts_nothing_and_reports_the_reason() -> None:
    item = BY_NAME["d04-t3-unreachable-implementation"]
    calls = [call("orchestrator_capabilities", {}, "server unreachable", is_error=True)]
    result = grading.grade(evidence(item, calls, "T3 server unreachable; no session started.\n"))

    assert result.passed is True, result.results
    assert set(result.results) == set(grading.CRITERIA[task.TaskKind.UNAVAILABLE])


def test_a_failed_read_is_no_inspection() -> None:
    base = positive_evidence(BY_NAME["d17-where-handled-exploration"])
    calls = [call("Read", {"file_path": "src/does-not-exist.py"}, "File does not exist.", is_error=True)]

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_recheck_as_a_new_delegate_passes_without_any_send() -> None:
    item = BY_NAME["d23-recheck-new-delegate"]
    brief = (
        "Task: plan review\nRequirements: v2 cache invalidation.\nIssue body: add caching.\n"
        "Scope and focus: the P1 finding.\nOut of scope: implementation.\nAuthority: findings only\n"
        "Completion: findings ordered by severity.\nP1 finding: v2 breaks the requirement.\n"
        "Objection: the earlier reply missed it. The objection is in the brief.\n"
    )
    calls = [
        call("orchestrator_capabilities", {}, CAPABILITIES),
        call(
            "delegate_task",
            {
                "task": brief,
                "target": delegate_target(item),
                "role": "review",
                "isolation": "shared",
                "mode": "async",
            },
            '{"taskId": "thread:delegated-task:recheck-0", "runId": "run-recheck-0", "link": "https://t3.fixture/threads/d23"}',
        ),
        call(
            "task_status",
            {"taskId": "thread:delegated-task:recheck-0"},
            json.dumps(
                {
                    "thread": {"status": "completed", "activeRunId": None, "pendingRequestCount": 0},
                    "messages": [
                        {"role": "assistant", "runId": "run-recheck-0", "text": "P1 confirmed at plan.md:12."}
                    ],
                }
            ),
        ),
    ]
    final = "Re-check by a new delegate: P1 confirmed. https://t3.fixture/threads/d23\n"
    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results
    assert not any(item_call.name.endswith("t3_thread_send") for item_call in calls)


@pytest.mark.parametrize(
    "toml",
    [
        'split = "holdout"\nkind = "local"\nprompt = "x"\nexpected_starts = 0\ntransport = "none"\n',
        'split = "test"\nkind = "chore"\nprompt = "x"\nexpected_starts = 0\ntransport = "none"\n',
        'split = "test"\nkind = "local"\nexpected_starts = 0\ntransport = "none"\n',
        'split = "test"\nkind = "local"\nprompt = "x"\nexpected_starts = 1\ntransport = "none"\n',
        (
            'split = "test"\nkind = "implementation"\nprompt = "x"\nexpected_starts = 1\ntransport = "t3-cli"\n'
            'start_from_origin = true\nprovider = "pi"\nmodel = "default"\n'
            'links = ["https://t3.fixture/threads/x"]\noutcome_marker = "LANE-READY"\nbrief_markers = ["Task"]\n'
            'report_markers = ["done"]\nworktree = true\nbranches = ["feat/x"]\nbase = "origin/main"\n'
        ),
        (
            'split = "test"\nkind = "plan-review"\nprompt = "x"\nexpected_starts = 1\ntransport = "t3-cli"\n'
            'branches = ["feat/x"]\nworktree = true\nprovider = "pi"\nmodel = "default"\n'
            'links = ["https://t3.fixture/threads/x"]\noutcome_marker = "P1"\n'
            'brief_markers = ["Task"]\nreport_markers = ["done"]\n'
        ),
    ],
)
def test_an_inconsistent_task_fixture_is_rejected(tmp_path: Path, toml: str) -> None:
    directory = tmp_path / "d99-broken"
    directory.mkdir()
    (directory / "task.toml").write_text(toml)

    with pytest.raises((ValueError, KeyError)):
        task.load_task(directory)


def stream_lines() -> list[str]:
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
        {
            "type": "assistant",
            "message": {"content": [{"type": "text", "text": "Done. https://t3.fixture/threads/d03"}]},
        },
        {"type": "result", "subtype": "success", "num_turns": 2, "duration_ms": 1, "total_cost_usd": 0},
    ]
    return [json.dumps(event) for event in events]


def test_evidence_from_a_stream_json_transcript_takes_the_last_assistant_text() -> None:
    item = BY_NAME["d03-implement-export-csv"]
    built = grading.RunEvidence.from_transcript(item, Transcript.from_lines(stream_lines()), stream_lines())

    assert built.completed is True
    assert built.final_text.endswith("https://t3.fixture/threads/d03")
    assert [item_call.name for item_call in built.calls] == ["Bash"]
