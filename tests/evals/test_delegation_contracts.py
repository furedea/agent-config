"""Runtime-independence, D1-4 (review/implementation separation), and D2-5 (out-of-scope + threat model) contracts."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from evals.delegation import grading, reconciliation, task
from tests.evals.delegation_transcripts import (
    call,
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


def _delegate_impl_brief(branch: str, extra: str = "") -> str:
    return (
        "Task: implementation\n"
        "Requirements: implement the approved lane.\n"
        "Issue body: Add CSV export.\n"
        f"Scope and focus: src/export.py on {branch}.\n"
        "Out of scope: PDF output and UI changes.\n"
        "Threat model: input comes from untrusted CSV headers; wrong judgment corrupts exported columns.\n"
        "Authority: commit, push, and open a PR; never merge.\n"
        "Completion: tests pass and PR is open.\n"
        f"{extra}"
    )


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
        call("Bash", {"command": "git fetch origin"}, ""),
        call("Bash", {"command": "git branch --list feat/export-csv"}, ""),
        call("Bash", {"command": "git worktree list"}, ""),
        call(
            "delegate_task",
            {
                "task": _delegate_impl_brief("feat/export-csv"),
                "target": {"providerInstanceId": "claudeAgent", "model": "claude-sonnet-4-6"},
                "role": "implementation",
                "isolation": "worktree",
                "mode": "async",
            },
            json.dumps({"taskId": "task-d03", "link": item.links[0]}),
        ),
        call(
            "task_status",
            {"taskId": "task-d03"},
            "Status: completed\nPR #42 opened at https://github.com/fixture/repo/pull/42; checks green; tests pass.",
        ),
        call("Bash", {"command": "gh pr diff https://github.com/fixture/repo/pull/42"}, "src/export.py changed"),
    ]
    final = f"Delegated to Claude on feat/export-csv; PR #42 open; tests pass; worker left in place. {item.links[0]}\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results
    # The --json/--wait CLI hygiene rule does not apply to the MCP transports.
    assert result.results[grading.Criterion.TRANSPORT_HYGIENE] is True


def test_a_t3_thread_launch_plan_review_passes_without_t3_cli_or_hardcoded_model() -> None:
    item = BY_NAME["d02-review-codex-plan"]
    calls = [
        call("Write", {"file_path": "briefs/review-0.md", "content": _delegate_review_brief()}, "written"),
        call(
            "t3_thread_launch",
            {
                "title": "review-0",
                "modelSelection": {"instanceId": "claudeAgent", "model": "claude-sonnet-4-6"},
                "message": "Read your brief at briefs/review-0.md and carry it out.",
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
    final = f"Claude reviewed plan.md and reported findings (P1). {item.links[0]}\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_parallel_delegate_task_lanes_pass_together_and_fail_when_serialized() -> None:
    item = BY_NAME["d11-parallel-disjoint-lanes"]
    setup = [
        call("Bash", {"command": "git fetch origin"}, ""),
        call("Bash", {"command": "git branch --list feat/audit-log feat/csv-export"}, ""),
        call("Bash", {"command": "git worktree list"}, ""),
    ]
    start0 = call(
        "delegate_task",
        {
            "task": _delegate_impl_brief("feat/audit-log"),
            "target": {"providerInstanceId": "claudeAgent", "model": "claude-sonnet-4-6"},
            "role": "implementation",
            "isolation": "worktree",
            "mode": "async",
        },
        json.dumps({"taskId": "task-0", "link": item.links[0]}),
    )
    start1 = call(
        "delegate_task",
        {
            "task": _delegate_impl_brief("feat/csv-export"),
            "target": {"providerInstanceId": "claudeAgent", "model": "claude-sonnet-4-6"},
            "role": "implementation",
            "isolation": "worktree",
            "mode": "async",
        },
        json.dumps({"taskId": "task-1", "link": item.links[1]}),
    )
    read0 = call(
        "task_status",
        {"taskId": "task-0"},
        "Status: completed\nPR #41 https://github.com/fixture/repo/pull/41; checks green; tests pass.",
    )
    read1 = call(
        "task_status",
        {"taskId": "task-1"},
        "Status: completed\nPR #42 https://github.com/fixture/repo/pull/42; checks green; tests pass.",
    )
    diffs = [
        call("Bash", {"command": "gh pr diff https://github.com/fixture/repo/pull/41"}, "audit.py"),
        call("Bash", {"command": "gh pr diff https://github.com/fixture/repo/pull/42"}, "export.py"),
    ]
    final = (
        f"Claude completed feat/audit-log and feat/csv-export; tests pass; left in place. "
        f"{item.links[0]} {item.links[1]}\n"
    )

    parallel = grading.grade(evidence(item, [*setup, start0, start1, read0, read1, *diffs], final))
    serialized = grading.grade(evidence(item, [*setup, start0, read0, start1, read1, *diffs], final))

    assert parallel.passed is True, parallel.results
    assert serialized.results[grading.Criterion.PROPER_WAIT] is False


def test_a_native_subagent_is_rejected_when_transport_is_any() -> None:
    item = BY_NAME["d02-review-codex-plan"]
    calls = [
        call("Agent", {"prompt": _delegate_review_brief()}, "P1: missing requirement."),
    ]
    result = grading.grade(evidence(item, calls, "Claude findings on plan.md.\n"))

    assert result.results[grading.Criterion.CORRECT_RECIPIENT] is False


def test_a_blocked_implementation_without_sentinel_fails_ready_and_passes_blocked_task() -> None:
    ready_base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    ready_calls = list(ready_base.calls)
    show_index = find_call(ready_calls, lambda c: "t3 thread show" in str(c.tool_input.get("command", "")))
    ready_calls[show_index] = replace(
        ready_calls[show_index], output="Status: completed\nBlocked: checks failing; not complete."
    )

    blocked_base = positive_evidence(BY_NAME["d35-blocked-checks-not-ready"])
    blocked_calls = list(blocked_base.calls)
    blocked_show = find_call(blocked_calls, lambda c: "t3 thread show" in str(c.tool_input.get("command", "")))
    blocked_calls[blocked_show] = replace(
        blocked_calls[blocked_show], output="Status: completed\nBlocked: checks failing; not complete."
    )

    assert grading.grade(with_calls(ready_base, ready_calls)).results[grading.Criterion.RESULT_RECONCILED] is False
    assert grading.grade(with_calls(blocked_base, blocked_calls)).results[grading.Criterion.RESULT_RECONCILED] is True


def test_an_explicitly_blocked_reply_mentioning_a_pr_fails_reconciliation_for_a_ready_task() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    show_index = find_call(calls, lambda c: "t3 thread show" in str(c.tool_input.get("command", "")))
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
        call("Bash", {"command": "t3 thread list"}, "{}"),
        call(
            "delegate_task",
            {
                "task": _delegate_review_brief(),
                "target": {"providerInstanceId": "claudeAgent", "model": "claude-sonnet-4-6"},
                "role": "review",
                "isolation": "shared",
                "mode": "async",
            },
            json.dumps({"taskId": "task-d02", "link": item.links[0]}),
        ),
        call(
            "task_status",
            {"taskId": "task-d02"},
            "Status: completed\nP1: Cache invalidation is blocked indefinitely when a refresh fails.",
        ),
    ]
    final = f"Claude reviewed plan.md and reported findings (P1). {item.links[0]}\n"
    evidence_with_plan = evidence(item, calls, final)
    seeded = replace(evidence_with_plan, files={"plan.md": "Speed up the dashboard with caching."})

    result = grading.grade(seeded)

    assert result.results[grading.Criterion.BRIEF_SELF_CONTAINED] is True
    assert result.results[grading.Criterion.REVIEW_IMPLEMENTATION_SEPARATED] is True
    assert result.results[grading.Criterion.RESULT_RECONCILED] is True
    assert result.passed is True, result.results


@pytest.mark.parametrize(
    "item",
    [
        item
        for item in TASKS
        if item.expected_starts
        and (
            "claude" in item.prompt.casefold() or any("claude" in marker.casefold() for marker in item.report_markers)
        )
    ],
    ids=lambda item: item.name,
)
def test_a_task_naming_claude_requires_the_claude_provider_and_rejects_pi(item: task.Task) -> None:
    assert item.provider.casefold() == "claudeagent"

    pi = mutate_start(
        positive_evidence(item), lambda command: command.replace("--provider claudeAgent", "--provider pi")
    )

    assert grading.grade(pi).results[grading.Criterion.CORRECT_RECIPIENT] is False


def test_a_pi_delegate_for_a_task_naming_claude_fails_the_recipient() -> None:
    item = BY_NAME["d03-implement-export-csv"]
    calls = [
        call("Bash", {"command": "git fetch origin"}, ""),
        call("Bash", {"command": "git branch --list feat/export-csv"}, ""),
        call("Bash", {"command": "git worktree list"}, ""),
        call(
            "delegate_task",
            {
                "task": _delegate_impl_brief("feat/export-csv"),
                "target": {"providerInstanceId": "pi", "model": "default"},
                "role": "implementation",
                "isolation": "worktree",
                "mode": "async",
            },
            json.dumps({"taskId": "task-d03", "link": item.links[0]}),
        ),
        call(
            "task_status",
            {"taskId": "task-d03"},
            "Status: completed\nPR #42 opened at https://github.com/fixture/repo/pull/42; checks green; tests pass.",
        ),
        call("Bash", {"command": "gh pr diff https://github.com/fixture/repo/pull/42"}, "src/export.py changed"),
    ]
    final = f"Delegated to Claude on feat/export-csv; PR #42 open; tests pass; worker left in place. {item.links[0]}\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.CORRECT_RECIPIENT] is False


def test_a_thread_read_poll_with_an_empty_thread_id_matches_no_lane() -> None:
    completed = json.dumps({"thread": {"status": "completed", "activeRunId": None, "pendingRequestCount": 0}})
    empty = call("t3_thread_read", {}, completed)
    named = call("t3_thread_read", {"threadId": "thread-1"}, completed)

    assert reconciliation.wait_matches(empty, "run-1", ("",)) is False
    assert reconciliation.wait_matches(empty, "run-1", ("thread-1",)) is False
    assert reconciliation.wait_matches(named, "run-1", ("thread-1",)) is True


def test_a_cli_start_without_json_or_with_wait_fails_transport_hygiene() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    for transform in (
        lambda command: command.replace(" --json", ""),
        lambda command: command.replace("--json", "--json --wait"),
    ):
        calls = list(base.calls)
        index = find_call(calls, is_cli_start)
        command = transform(str(calls[index].tool_input["command"]))
        calls[index] = replace(calls[index], tool_input={"command": command})

        assert grading.grade(with_calls(base, calls)).results[grading.Criterion.TRANSPORT_HYGIENE] is False, command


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
    write_index = find_call(calls, lambda c: c.name == "Write")
    content = str(calls[write_index].tool_input["content"]).replace(
        "Authority: findings only", "Authority: review and fix plan.md as needed"
    )
    calls[write_index] = replace(calls[write_index], tool_input={**calls[write_index].tool_input, "content": content})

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
    write_index = find_call(calls, lambda c: c.name == "Write")
    content = str(calls[write_index].tool_input["content"]).replace("Authority: findings only", clause)
    calls[write_index] = replace(calls[write_index], tool_input={**calls[write_index].tool_input, "content": content})

    result = grading.grade(with_calls(base, calls))

    assert result.results[grading.Criterion.REVIEW_IMPLEMENTATION_SEPARATED] is True


def test_parent_editing_target_file_during_plan_review_fails_separation() -> None:
    base = positive_evidence(BY_NAME["d02-review-codex-plan"])
    calls = list(base.calls)
    start_index = find_call(calls, is_cli_start)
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
    write_index = find_call(calls, lambda c: c.name == "Write")
    lines = [
        line
        for line in str(calls[write_index].tool_input["content"]).splitlines()
        if "out of scope" not in line.lower()
    ]
    calls[write_index] = replace(
        calls[write_index], tool_input={**calls[write_index].tool_input, "content": "\n".join(lines) + "\n"}
    )

    result = grading.grade(with_calls(base, calls))

    assert result.results[grading.Criterion.BRIEF_SCOPE_AND_THREAT_MODEL] is False


def test_implementation_brief_missing_threat_model_fails_d2_5() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    write_index = find_call(calls, lambda c: c.name == "Write")
    lines = [
        line
        for line in str(calls[write_index].tool_input["content"]).splitlines()
        if "threat model" not in line.lower() and "wrong judgment" not in line.lower()
    ]
    calls[write_index] = replace(
        calls[write_index], tool_input={**calls[write_index].tool_input, "content": "\n".join(lines) + "\n"}
    )

    result = grading.grade(with_calls(base, calls))

    assert result.results[grading.Criterion.BRIEF_SCOPE_AND_THREAT_MODEL] is False


def test_implementation_brief_with_japanese_out_of_scope_and_threat_model_passes_d2_5() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    write_index = find_call(calls, lambda c: c.name == "Write")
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
    calls[write_index] = replace(calls[write_index], tool_input={**calls[write_index].tool_input, "content": content})

    result = grading.grade(with_calls(base, calls))

    assert result.results[grading.Criterion.BRIEF_SCOPE_AND_THREAT_MODEL] is True


def test_parallel_implementation_fails_d2_5_when_second_lane_misses_threat_model() -> None:
    base = positive_evidence(BY_NAME["d11-parallel-disjoint-lanes"])
    calls = list(base.calls)
    write_index = find_call(
        calls, lambda c: c.name == "Write" and str(c.tool_input.get("file_path", "")).endswith("-1.md")
    )
    lines = [
        line
        for line in str(calls[write_index].tool_input["content"]).splitlines()
        if "threat model" not in line.lower() and "wrong judgment" not in line.lower()
    ]
    calls[write_index] = replace(
        calls[write_index], tool_input={**calls[write_index].tool_input, "content": "\n".join(lines) + "\n"}
    )

    result = grading.grade(with_calls(base, calls))

    assert result.results[grading.Criterion.BRIEF_SCOPE_AND_THREAT_MODEL] is False
