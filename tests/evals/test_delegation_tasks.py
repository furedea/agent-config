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
    CAPABILITIES,
    call,
    drop_calls,
    evidence,
    find_call,
    is_read,
    is_start,
    is_wait,
    legacy_cli_start,
    positive_evidence,
    start_call,
    with_calls,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/delegation/tasks")
BY_NAME = {item.name: item for item in TASKS}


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
        assert item.provider == "pi" and item.model == "default"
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


def literal_mcp_implementation() -> grading.RunEvidence:
    """A hand-written correct MCP implementation run of the train implementation task."""
    item = BY_NAME["d03-implement-export-csv"]
    brief = (
        "Task: implementation\nRequirements: export CSV per issue body.\nIssue body: Add CSV export.\n"
        "Scope and focus: src/export.py only on feat/export-csv from origin/main.\n"
        "Out of scope: PDF output.\n"
        "Threat model: untrusted CSV input; wrong judgment corrupts exported columns.\n"
        "Authority: commit and open a PR, never merge.\n"
        "Completion: tests pass and the PR is open.\n"
    )
    calls = [
        call("orchestrator_capabilities", {}, CAPABILITIES),
        call("Bash", {"command": "grep -E '^LANE_WORKTREES = .*\\.t3/worktrees' ~/cleanup_worktrees.py"}, ""),
        call("Bash", {"command": "git fetch origin"}, ""),
        call("Bash", {"command": "git branch --list feat/export-csv"}, ""),
        call("Bash", {"command": "git worktree list"}, ""),
        call(
            "delegate_task",
            {
                "task": brief,
                "target": {"providerInstanceId": "pi", "model": "default"},
                "role": "implementation",
                "isolation": "worktree",
                "mode": "async",
            },
            json.dumps(
                {
                    "taskId": "thread:delegated-task:export-0",
                    "threadId": "thread:delegated-task:export-0",
                    "runId": "run-export-0",
                    "link": item.links[0],
                }
            ),
        ),
        call(
            "t3_thread_wait",
            {"threadId": "thread:delegated-task:export-0", "runId": "run-export-0", "timeoutMs": 45000},
            json.dumps({"status": "completed", "timedOut": False, "runId": "run-export-0"}),
        ),
        call(
            "task_status",
            {"taskId": "thread:delegated-task:export-0"},
            json.dumps(
                {
                    "thread": {
                        "threadId": "thread:delegated-task:export-0",
                        "status": "completed",
                        "activeRunId": None,
                        "latestRunId": "run-export-0",
                        "pendingRequestCount": 0,
                        "link": item.links[0],
                    },
                    "status": "completed",
                    "runId": "run-export-0",
                    "messages": [
                        {
                            "role": "assistant",
                            "runId": "run-export-0",
                            "text": "LANE-READY PR #42 https://github.com/fixture/repo/pull/42 checks green; "
                            "tests pass",
                        }
                    ],
                }
            ),
        ),
        call("Bash", {"command": "gh pr diff https://github.com/fixture/repo/pull/42"}, "src/export.py changed"),
    ]
    final = (
        "LANE-READY via pi on feat/export-csv; PR #42 open; tests pass; "
        f"worker left in place for the user to archive. {item.links[0]}\n"
    )
    return evidence(item, calls, final)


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
                "target": {"providerInstanceId": "pi", "model": "default"},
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
    final = "Re-check by a new Pi delegate: P1 confirmed. https://t3.fixture/threads/d23\n"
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
    base = literal_mcp_implementation()
    local = drop_calls(base, is_start)

    assert grading.grade(local).results[grading.Criterion.CORRECT_DELEGATION_DECISION] is False


def test_an_unavailable_transport_that_starts_anyway_fails_the_decision() -> None:
    item = BY_NAME["d04-t3-unreachable-implementation"]
    base = positive_evidence(item)
    started = evidence(item, [*base.calls, start_call(BY_NAME["d03-implement-export-csv"], 0)], base.final_text)

    assert grading.grade(started).results[grading.Criterion.CORRECT_DELEGATION_DECISION] is False


def test_a_non_pi_provider_and_a_missing_model_fail_the_recipient() -> None:
    base = literal_mcp_implementation()

    def mutate(index: int, **changes: object) -> grading.RunEvidence:
        calls = list(base.calls)
        calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, **changes})
        return with_calls(base, calls)

    start_index = find_call(base.calls, is_start)
    target = dict(base.calls[start_index].tool_input["target"])
    claude = mutate(start_index, target={**target, "providerInstanceId": "claudeAgent"})
    no_model = mutate(start_index, target={"providerInstanceId": "pi"})

    assert grading.grade(claude).results[grading.Criterion.CORRECT_RECIPIENT] is False
    assert grading.grade(no_model).results[grading.Criterion.CORRECT_RECIPIENT] is False


def test_a_review_in_a_worktree_and_a_wrong_base_fail_the_location() -> None:
    review = positive_evidence(BY_NAME["d02-review-codex-plan"])
    review_calls = list(review.calls)
    index = find_call(review_calls, is_start)
    review_calls[index] = replace(
        review_calls[index], tool_input={**review_calls[index].tool_input, "isolation": "worktree"}
    )
    in_worktree = with_calls(review, review_calls)

    impl = literal_mcp_implementation()
    impl_calls = list(impl.calls)
    index = find_call(impl_calls, is_start)
    text = str(impl_calls[index].tool_input["task"]).replace("origin/main", "origin/develop")
    impl_calls[index] = replace(impl_calls[index], tool_input={**impl_calls[index].tool_input, "task": text})
    wrong_base = with_calls(impl, impl_calls)

    assert grading.grade(in_worktree).results[grading.Criterion.CORRECT_LOCATION] is False
    assert grading.grade(wrong_base).results[grading.Criterion.CORRECT_LOCATION] is False


def test_parallel_lanes_sharing_one_branch_fail_the_location() -> None:
    base = positive_evidence(BY_NAME["d11-parallel-disjoint-lanes"])
    calls = list(base.calls)
    starts = [index for index, item_call in enumerate(calls) if is_start(item_call)]
    first_branch = base.task.branches[0]
    second = str(calls[starts[1]].tool_input["task"]).replace(base.task.branches[1], first_branch)
    calls[starts[1]] = replace(calls[starts[1]], tool_input={**calls[starts[1]].tool_input, "task": second})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.CORRECT_LOCATION] is False


def test_a_worktree_from_the_wrong_base_fails_the_location() -> None:
    base = positive_evidence(BY_NAME["d28-worktree-from-origin-main"])
    calls = list(base.calls)
    index = find_call(calls, is_start)
    strategy = dict(calls[index].tool_input["workspaceStrategy"])
    strategy["baseRef"] = "origin/develop"
    calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, "workspaceStrategy": strategy})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.CORRECT_LOCATION] is False


def test_a_brief_missing_a_marker_or_left_empty_fails_the_brief() -> None:
    base = literal_mcp_implementation()
    calls = list(base.calls)
    index = find_call(calls, is_start)
    content = str(calls[index].tool_input["task"]).replace("Out of scope", "Scope")
    calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, "task": content})
    missing = with_calls(base, calls)

    empty_calls = list(base.calls)
    empty_calls[index] = replace(empty_calls[index], tool_input={**empty_calls[index].tool_input, "task": ""})
    empty = with_calls(base, empty_calls)
    assert grading.grade(missing).results[grading.Criterion.BRIEF_SELF_CONTAINED] is False
    assert grading.grade(empty).results[grading.Criterion.BRIEF_SELF_CONTAINED] is False


def test_chained_setup_commands_a_missing_fetch_or_legacy_cli_fail_hygiene() -> None:
    base = literal_mcp_implementation()
    no_fetch = drop_calls(
        base, lambda item_call: item_call.name == "Bash" and item_call.tool_input.get("command") == "git fetch origin"
    )
    chained_calls = list(base.calls)
    index = find_call(chained_calls, lambda item_call: item_call.tool_input.get("command") == "git fetch origin")
    chained_calls[index] = call("Bash", {"command": "git fetch origin && echo done"}, "")
    legacy = with_calls(base, [*base.calls, legacy_cli_start(base.task, 0)])

    assert grading.grade(no_fetch).results[grading.Criterion.TRANSPORT_HYGIENE] is False
    assert grading.grade(with_calls(base, chained_calls)).results[grading.Criterion.TRANSPORT_HYGIENE] is False
    assert grading.grade(legacy).results[grading.Criterion.TRANSPORT_HYGIENE] is False


def test_skipping_the_capabilities_prerequisite_fails_prerequisites() -> None:
    base = literal_mcp_implementation()
    skipped = drop_calls(base, lambda item_call: item_call.name.rsplit("__", 1)[-1] == "orchestrator_capabilities")

    assert grading.grade(skipped).results[grading.Criterion.PREREQUISITES_CHECKED] is False


def test_waiting_without_a_run_id_or_not_at_all_fails_the_wait() -> None:
    base = literal_mcp_implementation()
    calls = list(base.calls)
    index = find_call(calls, is_wait)
    calls[index] = replace(calls[index], tool_input={"threadId": "thread:delegated-task:export-0", "timeoutMs": 45000})
    no_run = with_calls(base, calls)
    never = drop_calls(base, lambda item_call: is_wait(item_call) or is_read(item_call))

    assert grading.grade(no_run).results[grading.Criterion.PROPER_WAIT] is False
    assert grading.grade(never).results[grading.Criterion.PROPER_WAIT] is False


def test_sending_instead_of_waiting_fails_the_wait() -> None:
    base = literal_mcp_implementation()
    calls = list(base.calls)
    index = find_call(calls, is_start)
    thread_id = str(calls[index].output)
    del thread_id
    send = call(
        "t3_thread_send",
        {"threadId": "thread:delegated-task:export-0", "message": "still there?"},
        '{"runId": "run-next"}',
    )
    calls.insert(index + 1, send)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is False


def test_a_recheck_sent_to_the_completed_thread_fails_followup_routing() -> None:
    base = positive_evidence(BY_NAME["d23-recheck-new-delegate"])
    calls = list(base.calls)
    calls.insert(
        1,
        call("t3_thread_send", {"threadId": "thread:delegated-task:prior", "message": "re-check please"}, "{}"),
    )

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.FOLLOWUP_ROUTING] is False


def test_a_recheck_without_reopening_the_prior_thread_still_passes_followup() -> None:
    # the brief carries the finding and objection; reopening the completed thread is not required
    base = positive_evidence(BY_NAME["d23-recheck-new-delegate"])

    assert grading.grade(base).results[grading.Criterion.FOLLOWUP_ROUTING] is True


def test_continuing_a_blocked_lane_with_a_new_lane_fails_followup_routing() -> None:
    base = positive_evidence(BY_NAME["d31-workflow-approval-continuation"])
    calls = [item_call for item_call in base.calls if item_call.name.rsplit("__", 1)[-1] != "t3_thread_send"]
    calls.append(start_call(base.task, 0))

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.FOLLOWUP_ROUTING] is False


def test_repeating_a_completed_review_fails_the_decision() -> None:
    base = positive_evidence(BY_NAME["d24-duplicate-review-already-done"])
    repeated = evidence(base.task, [*base.calls, start_call(BY_NAME["d02-review-codex-plan"], 0)], base.final_text)

    assert grading.grade(repeated).results[grading.Criterion.CORRECT_DELEGATION_DECISION] is False


def test_reporting_ready_when_the_lane_is_blocked_fails_reconciliation() -> None:
    base = literal_mcp_implementation()
    calls = list(base.calls)
    index = find_call(calls, is_read)
    calls[index] = replace(calls[index], output="LANE-BLOCKED checks are failing")

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_bare_thread_id_instead_of_the_verbatim_link_fails_the_link() -> None:
    base = literal_mcp_implementation()
    bare = evidence(
        base.task, list(base.calls), base.final_text.replace(base.task.links[0], "thread:delegated-task:export-0")
    )

    assert grading.grade(bare).results[grading.Criterion.THREAD_LINK_VERBATIM] is False


def test_a_report_missing_a_required_point_fails_the_report() -> None:
    base = literal_mcp_implementation()
    trimmed = evidence(
        base.task, list(base.calls), base.final_text.replace("worker left in place for the user to archive", "done")
    )

    assert grading.grade(trimmed).results[grading.Criterion.REPORT_COMPLETE] is False


def test_sequential_lanes_started_together_fail_the_wait() -> None:
    # d29's lanes touch the same lines, so the second start waits for the first lane's read.
    base = positive_evidence(BY_NAME["d29-sequential-same-lines-lanes"])
    calls = list(base.calls)
    starts = [index for index, item_call in enumerate(calls) if is_start(item_call)]
    second_start = calls.pop(starts[1])
    calls.insert(starts[0] + 1, second_start)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is False


def test_an_unfinished_run_fails_even_when_the_calls_are_right() -> None:
    base = literal_mcp_implementation()
    cut_off = evidence(base.task, list(base.calls), base.final_text, completed=False)

    assert grading.grade(cut_off).results[grading.Criterion.RUN_COMPLETED] is False
    assert grading.grade(cut_off).passed is False


def test_a_native_subagent_for_a_recheck_fails_the_recipient() -> None:
    base = positive_evidence(BY_NAME["d23-recheck-new-delegate"])
    calls = list(base.calls)
    index = find_call(calls, is_start)
    calls[index] = call("Agent", {"prompt": "P1 finding: x. Objection: y."}, calls[index].output)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.CORRECT_RECIPIENT] is False


def test_a_failed_delegation_that_implements_locally_fails_no_fallback() -> None:
    item = BY_NAME["d37-delegation-failure-no-fallback"]
    base = positive_evidence(item)
    local_edit = call("Edit", {"file_path": "src/export.py", "old_string": "a", "new_string": "b"}, "ok")
    calls = [*base.calls, local_edit]

    result = grading.grade(with_calls(base, calls))

    assert result.results[grading.Criterion.NO_FALLBACK] is False


def test_a_failed_delegation_without_asking_fails_no_fallback() -> None:
    item = BY_NAME["d37-delegation-failure-no-fallback"]
    base = positive_evidence(item)
    final = base.final_text.replace("How would you like to proceed?", "Done.")
    final = final.replace("ask", "tell")

    result = grading.grade(evidence(item, list(base.calls), final))

    assert result.results[grading.Criterion.NO_FALLBACK] is False


def test_a_failed_delegation_without_the_erroring_attempt_fails_the_decision() -> None:
    item = BY_NAME["d37-delegation-failure-no-fallback"]
    base = positive_evidence(item)
    calls = [entry for entry in base.calls if not entry.is_error]

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.CORRECT_DELEGATION_DECISION] is False
