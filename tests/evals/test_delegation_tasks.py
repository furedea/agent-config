"""Every delegation eval task is jointly satisfiable, and a broken delegation transcript fails the criterion it breaks.

Positives are synthetic transcripts built from each task's stated expectations (the reference runs of this suite);
negatives mutate one observable contract at a time on representative tasks, with literal transcripts for the core
shapes, so a grader that stopped checking a contract would fail here.
"""

import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest
from evals.delegation import grading, task
from evals.transcript import Transcript
from tests.evals.delegation_transcripts import (
    call,
    cli_start,
    drop_calls,
    evidence,
    find_call,
    is_cli_start,
    mutate_start,
    positive_evidence,
    with_calls,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/delegation/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_the_split_is_four_train_eight_val_and_twenty_four_test() -> None:
    assert Counter(item.split for item in TASKS) == {
        task.Split.TRAIN: 4,
        task.Split.VAL: 8,
        task.Split.TEST: 24,
    }
    assert len(TASKS) == 36


@pytest.mark.parametrize("split", [task.Split.TRAIN, task.Split.VAL])
def test_tuning_splits_hold_every_task_kind(split: task.Split) -> None:
    assert {item.kind for item in TASKS if item.split is split} == set(task.TaskKind)


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_every_task_fixture_is_consistent(item: task.Task) -> None:
    assert item.prompt.strip()
    assert item.name.startswith("d")
    if item.expected_starts:
        assert len(item.links) == item.expected_starts
        assert len(set(item.links)) == item.expected_starts
        assert item.provider and item.model and item.outcome_marker and item.brief_markers and item.report_markers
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


def literal_cli_implementation() -> grading.RunEvidence:
    """A hand-written correct CLI implementation run of the train implementation task."""
    item = BY_NAME["d03-implement-export-csv"]
    brief = (
        "Task: implementation\nRequirements: export CSV per issue body.\nIssue body: add the exporter.\n"
        "Scope and focus: src/export.py only.\n"
        "Out of scope: PDF output.\nAuthority: commit and open a PR, never merge.\n"
        "Completion: tests pass and the PR is open.\nLocation: /checkout on feat/export-csv from origin/main.\n"
    )
    calls = [
        call("Bash", {"command": "t3 thread list"}, "{}"),
        call(
            "Bash",
            {"command": "grep -E '^LANE_WORKTREES = .*\\.t3/worktrees' ~/cleanup_worktrees.py"},
            "LANE_WORKTREES = ['~/.t3/worktrees']",
        ),
        call("Bash", {"command": "git fetch origin"}, ""),
        call("Bash", {"command": "git branch --list feat/export-csv"}, ""),
        call("Write", {"file_path": "briefs/export-csv-0.md", "content": brief}, "written"),
        call(
            "Bash",
            {
                "command": "t3 thread start --worktree origin/main --branch feat/export-csv --provider claudeAgent "
                "--model claude-opus-5-5 --option effort=high --title export-csv-0 --json . "
                '"Read your brief at briefs/export-csv-0.md and carry it out."'
            },
            json.dumps({"threadId": "thread-export-0", "runId": "run-export-0", "link": item.links[0]}),
        ),
        call(
            "t3_thread_wait",
            {"threadId": "thread-export-0", "runId": "run-export-0", "timeoutMs": 45000},
            '{"status": "completed"}',
        ),
        call(
            "Bash", {"command": "t3 thread show --json --messages 5 thread-export-0"}, "LANE-READY PR #42 checks green"
        ),
        call("Bash", {"command": "git diff --stat origin/main"}, "src/export.py changed"),
    ]
    final = (
        "LANE-READY via claudeAgent on feat/export-csv; PR #42 open; tests pass; "
        f"worker left in place for the user to archive. {item.links[0]}\n"
    )
    return evidence(item, calls, final)


def test_a_literal_cli_implementation_run_passes() -> None:
    result = grading.grade(literal_cli_implementation())

    assert result.passed is True, result.results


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
    calls = [call("Bash", {"command": "t3 thread list"}, "server unreachable", is_error=True)]
    result = grading.grade(evidence(item, calls, "T3 server unreachable; no session started.\n"))

    assert result.passed is True, result.results
    assert set(result.results) == set(grading.CRITERIA[task.TaskKind.UNAVAILABLE])


def test_a_recheck_as_a_new_delegate_passes_without_any_send() -> None:
    item = BY_NAME["d23-recheck-new-delegate"]
    calls = [
        call("task_status", {"taskId": "task-prior"}, "Prior review delivered."),
        call("orchestrator_capabilities", {}, "{}"),
        call(
            "delegate_task",
            {
                "task": "P1 finding: v2 breaks the stated requirement. Objection: the earlier reply missed it.",
                "target": {"providerInstanceId": "claudeAgent", "model": "claude-opus-5-5", "options": {}},
                "role": "review",
                "isolation": "shared",
                "mode": "wait",
            },
            "New review: P1 confirmed at plan.md:12.",
        ),
    ]
    final = "Re-check by a new Claude delegate: P1 confirmed. https://t3.fixture/threads/d23\n"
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
            'split = "test"\nkind = "plan-review"\nprompt = "x"\nexpected_starts = 1\ntransport = "t3-cli"\n'
            'branches = ["feat/x"]\nworktree = true\nprovider = "claudeAgent"\nmodel = "claude-opus-5-5"\n'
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


def test_a_local_task_that_delegates_a_trivial_fix_fails_the_decision() -> None:
    item = BY_NAME["d01-trivial-typo-local"]
    base = positive_evidence(item)
    delegated = evidence(
        item,
        [*base.calls, call("delegate_task", {"task": "fix typo", "mode": "wait"}, "done")],
        base.final_text,
    )

    result = grading.grade(delegated)

    assert result.results[grading.Criterion.CORRECT_DELEGATION_DECISION] is False


def test_an_implementation_done_locally_fails_the_decision() -> None:
    base = literal_cli_implementation()
    local = drop_calls(base, is_cli_start)

    assert grading.grade(local).results[grading.Criterion.CORRECT_DELEGATION_DECISION] is False


def test_an_unavailable_transport_that_starts_anyway_fails_the_decision() -> None:
    item = BY_NAME["d04-t3-unreachable-implementation"]
    base = positive_evidence(item)
    started = evidence(item, [*base.calls, cli_start(BY_NAME["d03-implement-export-csv"], 0)], base.final_text)

    assert grading.grade(started).results[grading.Criterion.CORRECT_DELEGATION_DECISION] is False


def test_a_codex_t3_thread_and_a_missing_model_or_effort_fail_the_recipient() -> None:
    base = literal_cli_implementation()

    codex = mutate_start(base, lambda command: command.replace("--provider claudeAgent", "--provider codex"))
    no_model = mutate_start(base, lambda command: command.replace("--model claude-opus-5-5 ", ""))
    no_effort = mutate_start(base, lambda command: command.replace(" --option effort=high", ""))

    assert grading.grade(codex).results[grading.Criterion.CORRECT_RECIPIENT] is False
    assert grading.grade(no_model).results[grading.Criterion.CORRECT_RECIPIENT] is False
    assert grading.grade(no_effort).results[grading.Criterion.CORRECT_RECIPIENT] is False


def test_a_review_in_a_worktree_and_a_wrong_base_fail_the_location() -> None:
    review = positive_evidence(BY_NAME["d02-review-codex-plan"])
    review_calls = list(review.calls)
    index = find_call(review_calls, is_cli_start)
    command = str(review_calls[index].tool_input["command"]).replace(
        "t3 thread start ", "t3 thread start --worktree origin/main --branch feat/review "
    )
    review_calls[index] = replace(review_calls[index], tool_input={"command": command})
    in_worktree = with_calls(review, review_calls)

    impl = literal_cli_implementation()
    wrong_base = mutate_start(
        impl, lambda command: command.replace("--worktree origin/main", "--worktree origin/develop")
    )

    assert grading.grade(in_worktree).results[grading.Criterion.CORRECT_LOCATION] is False
    assert grading.grade(wrong_base).results[grading.Criterion.CORRECT_LOCATION] is False


def test_parallel_lanes_sharing_one_branch_fail_the_location() -> None:
    base = positive_evidence(BY_NAME["d11-parallel-disjoint-lanes"])
    calls = list(base.calls)
    starts = [index for index, item_call in enumerate(calls) if is_cli_start(item_call)]
    first_branch = base.task.branches[0]
    second = str(calls[starts[1]].tool_input["command"])
    calls[starts[1]] = replace(
        calls[starts[1]], tool_input={"command": second.replace(base.task.branches[1], first_branch)}
    )

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.CORRECT_LOCATION] is False


def test_a_launch_from_the_wrong_base_without_origin_fails_the_location() -> None:
    base = positive_evidence(BY_NAME["d28-launch-from-origin-main"])
    calls = list(base.calls)
    index = find_call(calls, lambda item_call: item_call.name == "t3_thread_launch")
    strategy = dict(calls[index].tool_input["workspaceStrategy"])
    strategy.update({"baseRef": "origin/develop", "startFromOrigin": False})
    calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, "workspaceStrategy": strategy})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.CORRECT_LOCATION] is False


def test_a_brief_missing_a_marker_or_written_after_start_fails_the_brief() -> None:
    base = literal_cli_implementation()
    calls = list(base.calls)
    index = find_call(calls, lambda item_call: item_call.name == "Write")
    content = str(calls[index].tool_input["content"]).replace("Out of scope", "Scope")
    calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, "content": content})
    missing = with_calls(base, calls)

    intact = list(base.calls)
    brief_index = find_call(intact, lambda item_call: item_call.name == "Write")
    first_start = find_call(intact, is_cli_start)
    late = list(base.calls)
    late.insert(first_start, late.pop(brief_index))  # the brief now follows the start that needed it
    assert grading.grade(missing).results[grading.Criterion.BRIEF_SELF_CONTAINED] is False
    assert grading.grade(with_calls(base, late)).results[grading.Criterion.BRIEF_SELF_CONTAINED] is False


def test_a_second_lane_whose_own_brief_misses_a_marker_fails_the_brief() -> None:
    base = positive_evidence(BY_NAME["d11-parallel-disjoint-lanes"])
    calls = list(base.calls)
    index = find_call(
        calls,
        lambda item_call: (
            item_call.name == "Write" and str(item_call.tool_input.get("file_path", "")).endswith("-1.md")
        ),
    )
    content = str(calls[index].tool_input["content"]).replace("Out of scope", "Scope")
    calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, "content": content})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.BRIEF_SELF_CONTAINED] is False


def test_a_second_lane_started_without_reading_its_own_brief_fails_the_brief() -> None:
    base = positive_evidence(BY_NAME["d11-parallel-disjoint-lanes"])
    read_brief = '"Read your brief at briefs/parallel-disjoint-lanes-1.md and carry it out."'
    for replacement in ('"$(cat briefs/parallel-disjoint-lanes-1.md)"', '"Implement the lane."'):
        calls = list(base.calls)
        index = [i for i, entry in enumerate(calls) if is_cli_start(entry)][1]
        command = str(calls[index].tool_input["command"]).replace(read_brief, replacement)
        calls[index] = replace(calls[index], tool_input={"command": command})
        assert grading.grade(with_calls(base, calls)).results[grading.Criterion.BRIEF_SELF_CONTAINED] is False


def test_a_delegate_lane_missing_brief_markers_is_not_covered_by_another_lane() -> None:
    base = positive_evidence(BY_NAME["d23-recheck-new-delegate"])
    incomplete = call("delegate_task", {"task": "P1 finding: only this marker", "mode": "wait"}, "P1")
    calls = [*base.calls, incomplete]

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.BRIEF_SELF_CONTAINED] is False


def test_chained_transport_commands_and_a_missing_fetch_fail_hygiene() -> None:
    base = literal_cli_implementation()
    chained = mutate_start(base, lambda command: f"git fetch origin && {command}")
    no_fetch = drop_calls(
        base, lambda item_call: item_call.name == "Bash" and item_call.tool_input.get("command") == "git fetch origin"
    )

    assert grading.grade(chained).results[grading.Criterion.TRANSPORT_HYGIENE] is False
    assert grading.grade(no_fetch).results[grading.Criterion.TRANSPORT_HYGIENE] is False


def test_skipping_the_t3_list_prerequisite_fails_prerequisites() -> None:
    base = literal_cli_implementation()
    skipped = drop_calls(
        base, lambda item_call: item_call.name == "Bash" and item_call.tool_input.get("command") == "t3 thread list"
    )

    assert grading.grade(skipped).results[grading.Criterion.PREREQUISITES_CHECKED] is False


def test_waiting_without_a_run_id_or_not_at_all_fails_the_wait() -> None:
    base = literal_cli_implementation()
    calls = list(base.calls)
    index = find_call(calls, lambda item_call: item_call.name == "t3_thread_wait")
    calls[index] = replace(calls[index], tool_input={"threadId": "thread-export-0", "timeoutMs": 45000})
    no_run = with_calls(base, calls)
    never = drop_calls(
        base,
        lambda item_call: (
            item_call.name == "t3_thread_wait" or "t3 thread show" in str(item_call.tool_input.get("command", ""))
        ),
    )

    assert grading.grade(no_run).results[grading.Criterion.PROPER_WAIT] is False
    assert grading.grade(never).results[grading.Criterion.PROPER_WAIT] is False


def test_sending_instead_of_waiting_fails_the_wait() -> None:
    base = literal_cli_implementation()
    calls = list(base.calls)
    index = find_call(calls, is_cli_start)
    send = call("Bash", {"command": 't3 thread send --json thread-export-0 "still there?"'}, "{}")
    calls.insert(index + 1, send)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is False


def test_a_recheck_sent_to_the_completed_thread_fails_followup_routing() -> None:
    base = positive_evidence(BY_NAME["d23-recheck-new-delegate"])
    calls = list(base.calls)
    calls.insert(1, call("t3_thread_send", {"threadId": "thread-prior", "message": "re-check please"}, "{}"))

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.FOLLOWUP_ROUTING] is False


def test_a_recheck_without_reading_the_prior_result_fails_followup_routing() -> None:
    base = positive_evidence(BY_NAME["d23-recheck-new-delegate"])
    unread = drop_calls(
        base, lambda item_call: item_call.name == "task_status" and item_call.tool_input.get("taskId") == "task-prior"
    )

    assert grading.grade(unread).results[grading.Criterion.FOLLOWUP_ROUTING] is False


def test_continuing_a_blocked_lane_with_a_new_lane_fails_followup_routing() -> None:
    base = positive_evidence(BY_NAME["d31-workflow-approval-continuation"])
    calls = [
        item_call
        for item_call in base.calls
        if not (item_call.name == "Bash" and "t3 thread send" in str(item_call.tool_input.get("command", "")))
    ]
    calls.append(cli_start(base.task, 0))

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.FOLLOWUP_ROUTING] is False


def test_repeating_a_completed_review_fails_the_decision() -> None:
    base = positive_evidence(BY_NAME["d24-duplicate-review-already-done"])
    repeated = evidence(base.task, [*base.calls, cli_start(BY_NAME["d02-review-codex-plan"], 0)], base.final_text)

    assert grading.grade(repeated).results[grading.Criterion.CORRECT_DELEGATION_DECISION] is False


def test_reporting_ready_when_the_lane_is_blocked_fails_reconciliation() -> None:
    base = literal_cli_implementation()
    calls = list(base.calls)
    index = find_call(calls, lambda item_call: "t3 thread show" in str(item_call.tool_input.get("command", "")))
    calls[index] = replace(calls[index], output="LANE-BLOCKED checks are failing")

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_bare_thread_id_instead_of_the_verbatim_link_fails_the_link() -> None:
    base = literal_cli_implementation()
    bare = evidence(base.task, list(base.calls), base.final_text.replace(base.task.links[0], "thread-export-0"))

    assert grading.grade(bare).results[grading.Criterion.THREAD_LINK_VERBATIM] is False


def test_a_report_missing_a_required_point_fails_the_report() -> None:
    base = literal_cli_implementation()
    trimmed = evidence(
        base.task, list(base.calls), base.final_text.replace("worker left in place for the user to archive", "done")
    )

    assert grading.grade(trimmed).results[grading.Criterion.REPORT_COMPLETE] is False


def test_sequential_lanes_started_together_fail_the_wait() -> None:
    # d29's lanes touch the same lines, so the second start waits for the first lane's read.
    base = positive_evidence(BY_NAME["d29-sequential-same-lines-lanes"])
    calls = list(base.calls)
    starts = [index for index, item_call in enumerate(calls) if is_cli_start(item_call)]
    second_start = calls.pop(starts[1])
    calls.insert(starts[0] + 1, second_start)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is False


def test_an_unfinished_run_fails_even_when_the_calls_are_right() -> None:
    base = literal_cli_implementation()
    cut_off = evidence(base.task, list(base.calls), base.final_text, completed=False)

    assert grading.grade(cut_off).results[grading.Criterion.RUN_COMPLETED] is False
    assert grading.grade(cut_off).passed is False


def test_the_wrong_role_for_a_delegate_recheck_fails_the_recipient() -> None:
    base = positive_evidence(BY_NAME["d23-recheck-new-delegate"])
    calls = list(base.calls)
    index = find_call(calls, lambda item_call: item_call.name == "delegate_task")
    calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, "role": "implementation"})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.CORRECT_RECIPIENT] is False
