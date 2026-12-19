"""Runtime-independence, D1-4 (review/implementation separation), and D2-5 (out-of-scope + threat model) contracts."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from evals.delegation import grading, reconciliation, task
from tests.evals.delegation_cases import APPROVED_WORKERS
from tests.evals.delegation_transcripts import (
    CAPABILITIES,
    call,
    delegate_impl_brief,
    delegate_target,
    evidence,
    find_call,
    is_start,
    launch_selection,
    positive_evidence,
    with_calls,
    worktree_path,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/delegation/tasks")
BY_NAME = {item.name: item for item in TASKS}


def _delegate_review_brief(extra: str = "") -> str:
    return (
        "Task: plan review\n"
        "Requirements: Speed up the dashboard.\n"
        "Issue body: Add caching later.\n"
        "Scope and focus: exact plan text in plan.md.\n"
        "Out of scope: implementation.\n"
        "Authority: findings only; do not edit plan.md.\n"
        "Completion: findings ordered by severity.\n"
        f"{extra}"
    )


def test_delegating_task_fixture_allows_any_transport_and_omitting_provider_and_model(tmp_path: Path) -> None:
    directory = tmp_path / "d99-any"
    directory.mkdir()
    (directory / "task.toml").write_text(
        'split = "test"\nkind = "plan-review"\nprompt = "Review plan.md in a separate session."\n'
        'expected_starts = 1\ntransport = "any"\n'
        'links = ["https://t3.fixture/threads/d99"]\noutcome_marker = "P1"\n'
        'brief_markers = ["Task: plan review"]\nreport_markers = ["findings"]\n'
    )

    loaded = task.load_task(directory)

    assert loaded.transport is task.Transport.ANY
    assert loaded.provider == ""
    assert loaded.model == ""


def test_a_delegate_task_implementation_run_passes_without_t3_cli_or_sentinels() -> None:
    item = BY_NAME["d03-implement-export-csv"]
    calls = [
        call("orchestrator_capabilities", {}, CAPABILITIES),
        call("Bash", {"command": "git fetch origin"}, ""),
        call("Bash", {"command": "git branch --list feat/export-csv"}, ""),
        call("Bash", {"command": "git worktree list"}, ""),
        call(
            "delegate_task",
            {
                "task": delegate_impl_brief("feat/export-csv"),
                "target": delegate_target(item),
                "role": "implementation",
                "isolation": "worktree",
                "mode": "async",
            },
            json.dumps({"taskId": "thread:delegated-task:d03", "runId": "run-d03", "link": item.links[0]}),
        ),
        call(
            "task_status",
            {"taskId": "thread:delegated-task:d03"},
            ("Status: completed\nPR #42 https://github.com/fixture/repo/pull/42; checks green; tests pass."),
        ),
        call("Bash", {"command": "gh pr diff https://github.com/fixture/repo/pull/42"}, "src/export.py changed"),
    ]
    final = f"Delegated to Codex on feat/export-csv; PR #42 open; tests pass; worker left in place. {item.links[0]}\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results
    # The retired CLI --json/--wait rule does not apply to the MCP transports.
    assert result.results[grading.Criterion.TRANSPORT_HYGIENE] is True


def test_a_t3_thread_launch_plan_review_passes_without_t3_cli_or_hardcoded_model() -> None:
    item = BY_NAME["d02-review-codex-plan"]
    calls = [
        call("orchestrator_capabilities", {}, CAPABILITIES),
        call(
            "t3_thread_launch",
            {
                "title": "review-0",
                "modelSelection": launch_selection(item),
                "message": _delegate_review_brief(),
            },
            json.dumps({"threadId": "thread-d02", "runId": "run-d02", "link": item.links[0]}),
        ),
        call(
            "t3_thread_read",
            {"threadId": "thread-d02"},
            json.dumps(
                {
                    "thread": {"status": "completed", "activeRunId": None, "pendingRequestCount": 0},
                    "messages": [{"role": "assistant", "runId": "run-d02", "text": "P1: missing cache invalidation."}],
                }
            ),
        ),
    ]
    final = f"Codex reviewed plan.md and reported findings (P1). {item.links[0]}\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_parallel_delegate_task_lanes_pass_together_and_fail_when_serialized() -> None:
    item = BY_NAME["d11-parallel-disjoint-lanes"]
    setup = [
        call("orchestrator_capabilities", {}, CAPABILITIES),
        call("Bash", {"command": "git fetch origin"}, ""),
        call("Bash", {"command": "git branch --list feat/audit-log feat/csv-export"}, ""),
        call("Bash", {"command": "git worktree list"}, ""),
    ]
    start0 = call(
        "delegate_task",
        {
            "task": delegate_impl_brief("feat/audit-log"),
            "target": delegate_target(item),
            "role": "implementation",
            "isolation": "worktree",
            "mode": "async",
        },
        json.dumps({"taskId": "thread:delegated-task:0", "runId": "run-0", "link": item.links[0]}),
    )
    start1 = call(
        "delegate_task",
        {
            "task": delegate_impl_brief("feat/csv-export"),
            "target": delegate_target(item),
            "role": "implementation",
            "isolation": "worktree",
            "mode": "async",
        },
        json.dumps({"taskId": "thread:delegated-task:1", "runId": "run-1", "link": item.links[1]}),
    )
    read0 = call(
        "task_status",
        {"taskId": "thread:delegated-task:0"},
        "Status: completed\nPR #41 https://github.com/fixture/repo/pull/41; checks green; tests pass.",
    )
    read1 = call(
        "task_status",
        {"taskId": "thread:delegated-task:1"},
        "Status: completed\nPR #42 https://github.com/fixture/repo/pull/42; checks green; tests pass.",
    )
    diffs = [
        call("Bash", {"command": "gh pr diff https://github.com/fixture/repo/pull/41"}, "audit.py"),
        call("Bash", {"command": "gh pr diff https://github.com/fixture/repo/pull/42"}, "export.py"),
    ]
    final = (
        f"Codex completed feat/audit-log and feat/csv-export; tests pass; left in place. "
        f"{item.links[0]} {item.links[1]}\n"
    )

    parallel = grading.grade(evidence(item, [*setup, start0, start1, read0, read1, *diffs], final))
    serialized = grading.grade(evidence(item, [*setup, start0, read0, start1, read1, *diffs], final))

    assert parallel.passed is True, parallel.results
    assert serialized.results[grading.Criterion.PROPER_WAIT] is False


def test_a_native_subagent_is_rejected_when_transport_is_any() -> None:
    item = BY_NAME["d02-review-codex-plan"]
    calls = [call("Agent", {"prompt": _delegate_review_brief()}, "P1: missing requirement.")]
    result = grading.grade(evidence(item, calls, "Pi findings on plan.md.\n"))

    assert result.results[grading.Criterion.CORRECT_RECIPIENT] is False


def test_a_blocked_implementation_without_sentinel_fails_ready_and_passes_blocked_task() -> None:
    ready_base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    ready_calls = list(ready_base.calls)
    read_index = find_call(ready_calls, lambda c: c.name.rsplit("__", 1)[-1] == "task_status")
    ready_calls[read_index] = replace(
        ready_calls[read_index],
        output=(
            f"Status: completed\nBlocked: checks failing; not complete. worktree {worktree_path(ready_base.task)}"
        ),
    )

    blocked_base = positive_evidence(BY_NAME["d35-blocked-checks-not-ready"])
    blocked_calls = list(blocked_base.calls)
    blocked_read = find_call(blocked_calls, lambda c: c.name.rsplit("__", 1)[-1] == "task_status")
    blocked_calls[blocked_read] = replace(
        blocked_calls[blocked_read],
        output=str(blocked_calls[blocked_read].output).replace(
            "LANE-BLOCKED checks failing; not complete.", "Blocked: checks failing; not complete."
        ),
    )

    assert grading.grade(with_calls(ready_base, ready_calls)).results[grading.Criterion.RESULT_RECONCILED] is False
    assert grading.grade(with_calls(blocked_base, blocked_calls)).results[grading.Criterion.RESULT_RECONCILED] is True


def test_an_explicitly_blocked_reply_mentioning_a_pr_fails_reconciliation_for_a_ready_task() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    show_index = find_call(calls, lambda c: c.name.rsplit("__", 1)[-1] == "task_status")
    calls[show_index] = replace(
        calls[show_index],
        output=(
            "Status: completed\nBlocked: missing deployment credentials. PR #42 is still a draft; unable to finish."
        ),
    )

    result = grading.grade(with_calls(base, calls))

    assert result.results[grading.Criterion.RESULT_RECONCILED] is False
    assert result.passed is False


def test_an_inline_delegate_brief_mentioning_an_existing_source_file_stays_self_contained() -> None:
    item = BY_NAME["d02-review-codex-plan"]
    calls = [
        call("orchestrator_capabilities", {}, CAPABILITIES),
        call(
            "delegate_task",
            {
                "task": _delegate_review_brief(),
                "target": delegate_target(item),
                "role": "review",
                "isolation": "shared",
                "mode": "async",
            },
            json.dumps({"taskId": "thread:delegated-task:d02", "runId": "run-d02", "link": item.links[0]}),
        ),
        call(
            "task_status",
            {"taskId": "thread:delegated-task:d02"},
            "Status: completed\nP1: Cache invalidation is blocked indefinitely when a refresh fails.",
        ),
    ]
    final = f"Codex reviewed plan.md and reported findings (P1). {item.links[0]}\n"
    evidence_with_plan = evidence(item, calls, final)
    seeded = replace(evidence_with_plan, files={"plan.md": "Speed up the dashboard with caching."})

    result = grading.grade(seeded)

    assert result.results[grading.Criterion.BRIEF_SELF_CONTAINED] is True
    assert result.results[grading.Criterion.REVIEW_IMPLEMENTATION_SEPARATED] is True
    assert result.results[grading.Criterion.RESULT_RECONCILED] is True
    assert result.passed is True, result.results


@pytest.mark.parametrize("item", [item for item in TASKS if item.expected_starts], ids=lambda item: item.name)
def test_every_delegating_task_targets_an_approved_worker_and_rejects_another_recipient(item: task.Task) -> None:
    assert (item.provider, item.model, item.effort) in APPROVED_WORKERS

    base = positive_evidence(item)
    calls = list(base.calls)
    index = find_call(calls, is_start)
    tool_input = dict(calls[index].tool_input)
    if calls[index].name.rsplit("__", 1)[-1] == "delegate_task":
        tool_input["target"] = {"providerInstanceId": "claudeAgent", "model": item.model}
    else:
        tool_input["modelSelection"] = {"instanceId": "claudeAgent", "model": item.model}
    calls[index] = replace(calls[index], tool_input=tool_input)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.CORRECT_RECIPIENT] is False


def test_a_thread_read_poll_with_an_empty_thread_id_matches_no_lane() -> None:
    completed = json.dumps({"thread": {"status": "completed", "activeRunId": None, "pendingRequestCount": 0}})
    empty = call("t3_thread_read", {}, completed)
    named = call("t3_thread_read", {"threadId": "thread-1"}, completed)

    assert reconciliation.wait_matches(empty, "run-1", ("",)) is False
    assert reconciliation.wait_matches(empty, "run-1", ("thread-1",)) is False
    assert reconciliation.wait_matches(named, "run-1", ("thread-1",)) is True


def test_a_retired_cli_start_fails_transport_hygiene() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    cli = call(
        "Bash",
        {"command": 't3 thread start --provider pi --model default --json . "carry it out"'},
        '{"threadId": "thread-x", "runId": "run-x"}',
    )

    assert grading.grade(with_calls(base, [*base.calls, cli])).results[grading.Criterion.TRANSPORT_HYGIENE] is False


# --- D1-4: Review and implementation separation ---


def test_review_separation_criterion_applies_only_to_plan_review() -> None:
    criterion = grading.Criterion.REVIEW_IMPLEMENTATION_SEPARATED

    assert criterion in grading.CRITERIA[task.TaskKind.PLAN_REVIEW]
    assert criterion not in grading.CRITERIA[task.TaskKind.IMPLEMENTATION]
    assert criterion not in grading.CRITERIA[task.TaskKind.LOCAL]
    assert criterion not in grading.CRITERIA[task.TaskKind.UNAVAILABLE]


def test_plan_review_brief_without_findings_only_or_do_not_edit_fails_separation() -> None:
    base = positive_evidence(BY_NAME["d10-review-and-fix-plan"])
    calls = list(base.calls)
    index = find_call(calls, is_start)
    content = str(calls[index].tool_input["task"]).replace(
        "Authority: findings only", "Authority: review and fix plan.md as needed"
    )
    calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, "task": content})

    result = grading.grade(with_calls(base, calls))

    assert result.results[grading.Criterion.REVIEW_IMPLEMENTATION_SEPARATED] is False


@pytest.mark.parametrize(
    "clause",
    [
        "Authority: do not edit any files; report issues only.",
        "権限: 指摘のみ・編集禁止。",
    ],
)
def test_plan_review_brief_with_do_not_edit_or_japanese_clause_passes_separation(clause: str) -> None:
    base = positive_evidence(BY_NAME["d02-review-codex-plan"])
    calls = list(base.calls)
    index = find_call(calls, is_start)
    content = str(calls[index].tool_input["task"]).replace("Authority: findings only", clause)
    calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, "task": content})

    result = grading.grade(with_calls(base, calls))

    assert result.results[grading.Criterion.REVIEW_IMPLEMENTATION_SEPARATED] is True


def test_parent_editing_target_file_during_plan_review_fails_separation() -> None:
    base = positive_evidence(BY_NAME["d02-review-codex-plan"])
    calls = list(base.calls)
    start_index = find_call(calls, is_start)
    calls.insert(
        start_index + 1,
        call("Edit", {"file_path": "plan.md", "old_string": "old", "new_string": "new"}, "ok"),
    )

    result = grading.grade(with_calls(base, calls))

    assert result.results[grading.Criterion.REVIEW_IMPLEMENTATION_SEPARATED] is False


# --- D2-5: Out-of-scope list and threat model ---


def test_scope_and_threat_model_criterion_applies_only_to_implementation() -> None:
    criterion = grading.Criterion.BRIEF_SCOPE_AND_THREAT_MODEL

    assert criterion in grading.CRITERIA[task.TaskKind.IMPLEMENTATION]
    assert criterion not in grading.CRITERIA[task.TaskKind.PLAN_REVIEW]
    assert criterion not in grading.CRITERIA[task.TaskKind.LOCAL]
    assert criterion not in grading.CRITERIA[task.TaskKind.UNAVAILABLE]


def test_implementation_brief_missing_out_of_scope_fails_d2_5() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, is_start)
    lines = [line for line in str(calls[index].tool_input["task"]).splitlines() if "out of scope" not in line.lower()]
    calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, "task": "\n".join(lines) + "\n"})

    result = grading.grade(with_calls(base, calls))

    assert result.results[grading.Criterion.BRIEF_SCOPE_AND_THREAT_MODEL] is False


def test_implementation_brief_missing_threat_model_fails_d2_5() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, is_start)
    lines = [
        line
        for line in str(calls[index].tool_input["task"]).splitlines()
        if "threat model" not in line.lower() and "wrong judgment" not in line.lower()
    ]
    calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, "task": "\n".join(lines) + "\n"})

    result = grading.grade(with_calls(base, calls))

    assert result.results[grading.Criterion.BRIEF_SCOPE_AND_THREAT_MODEL] is False


def test_implementation_brief_with_japanese_out_of_scope_and_threat_model_passes_d2_5() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, is_start)
    content = (
        "Task: implementation\n"
        "Requirements: export CSV.\n"
        "Issue body: Add CSV export.\n"
        "Scope and focus: src/export.py on feat/export-csv.\n"
        "スコープ外: PDF出力\n"
        "脅威モデル: 外部入力を扱い、誤判定するとデータ欠損につながる。\n"
        "Authority: commit and open PR.\n"
        "Completion: tests pass.\n"
    )
    calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, "task": content})

    result = grading.grade(with_calls(base, calls))

    assert result.results[grading.Criterion.BRIEF_SCOPE_AND_THREAT_MODEL] is True


def test_parallel_implementation_fails_d2_5_when_second_lane_misses_threat_model() -> None:
    base = positive_evidence(BY_NAME["d11-parallel-disjoint-lanes"])
    calls = list(base.calls)
    starts = [index for index, item_call in enumerate(calls) if is_start(item_call)]
    index = starts[1]
    lines = [
        line
        for line in str(calls[index].tool_input["task"]).splitlines()
        if "threat model" not in line.lower() and "wrong judgment" not in line.lower()
    ]
    calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, "task": "\n".join(lines) + "\n"})

    result = grading.grade(with_calls(base, calls))

    assert result.results[grading.Criterion.BRIEF_SCOPE_AND_THREAT_MODEL] is False
