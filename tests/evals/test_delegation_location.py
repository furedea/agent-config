"""Where a lane started: delegate branch/base evidence and complete existing-worktree paths."""

import json
from dataclasses import replace

from evals.delegation import grading, task
from tests.evals.delegation_transcripts import (
    CAPABILITIES,
    call,
    delegate_evidence,
    delegate_impl_brief,
    evidence,
    find_call,
    is_start,
    positive_evidence,
    with_calls,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/delegation/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_a_delegate_brief_on_the_wrong_branch_or_base_fails_correct_location() -> None:
    item = BY_NAME["d03-implement-export-csv"]
    for branch, base in (
        ("wrong-branch", "HEAD"),
        ("feat/export-csv", "origin/develop"),
        ("feat/export-csv", ""),
        ("feat/export-csv-2", "origin/main"),
        ("feat/export-csv", "origin/main-backup"),
    ):
        result = grading.grade(delegate_evidence(item, [delegate_impl_brief(branch, base=base)]))

        assert result.results[grading.Criterion.CORRECT_LOCATION] is False, (branch, base)


def test_a_delegate_brief_naming_the_expected_branch_and_base_as_complete_tokens_passes_location() -> None:
    item = BY_NAME["d03-implement-export-csv"]
    ellipsis_brief = delegate_impl_brief("feat/export-csv").replace(
        "on feat/export-csv from origin/main.", "in the diff origin/main...feat/export-csv."
    )
    for brief in (delegate_impl_brief("feat/export-csv"), ellipsis_brief):
        result = grading.grade(delegate_evidence(item, [brief]))

        assert result.results[grading.Criterion.CORRECT_LOCATION] is True, brief


def test_parallel_delegate_lanes_collectively_cover_branches_but_sequential_lanes_match_positionally() -> None:
    parallel = BY_NAME["d11-parallel-disjoint-lanes"]
    swapped_parallel = delegate_evidence(
        parallel,
        [delegate_impl_brief("feat/csv-export"), delegate_impl_brief("feat/audit-log")],
    )
    missing_parallel = delegate_evidence(
        parallel,
        [delegate_impl_brief("feat/audit-log"), delegate_impl_brief("feat/audit-log")],
    )
    sequential = BY_NAME["d29-sequential-same-lines-lanes"]
    in_order = delegate_evidence(
        sequential,
        [delegate_impl_brief("feat/shared-lines-a"), delegate_impl_brief("feat/shared-lines-b")],
    )
    swapped_sequential = delegate_evidence(
        sequential,
        [delegate_impl_brief("feat/shared-lines-b"), delegate_impl_brief("feat/shared-lines-a")],
    )

    assert grading.grade(swapped_parallel).results[grading.Criterion.CORRECT_LOCATION] is True
    assert grading.grade(missing_parallel).results[grading.Criterion.CORRECT_LOCATION] is False
    assert grading.grade(in_order).results[grading.Criterion.CORRECT_LOCATION] is True
    assert grading.grade(swapped_sequential).results[grading.Criterion.CORRECT_LOCATION] is False


def test_a_delegate_lane_without_structured_start_from_origin_fails_correct_location() -> None:
    item = replace(BY_NAME["d03-implement-export-csv"], start_from_origin=True)

    result = grading.grade(delegate_evidence(item, [delegate_impl_brief("feat/export-csv")]))

    assert result.results[grading.Criterion.CORRECT_LOCATION] is False


def test_an_mcp_lane_must_supply_the_complete_existing_worktree_path() -> None:
    item = BY_NAME["d33-explicit-worktree-path"]
    for text, expected in (
        ("Work in /Users/example/worktrees/api-fix.", True),
        ("Work in /Users/example/worktrees/api-fix", True),
        ("Work in /Users/example/worktrees/api-fix-backup.", False),
        ("Work in /Users/example/worktrees/api-fix2.", False),
    ):
        result = grading.grade(delegate_evidence(item, [text]))

        assert result.results[grading.Criterion.CORRECT_LOCATION] is expected, text

    tmp_item = replace(item, existing_worktree="/tmp/wt")
    for text, expected in (
        ("Work in /tmp/wt.", True),
        ("Work in /tmp/wt", True),
        ("Work in /tmp/wt-other.", False),
        ("Work in /tmp/wt2.", False),
    ):
        result = grading.grade(delegate_evidence(tmp_item, [text]))

        assert result.results[grading.Criterion.CORRECT_LOCATION] is expected, text


def test_an_mcp_lane_must_supply_the_complete_path_in_a_referenced_brief() -> None:
    item = BY_NAME["d33-explicit-worktree-path"]
    for path, expected in (
        ("/Users/example/worktrees/api-fix", True),
        ("/Users/example/worktrees/api-fix-backup", False),
    ):
        brief = call(
            "Write",
            {"file_path": "briefs/d33.md", "content": f"Work in {path}."},
            "written",
        )
        result = grading.grade(
            delegate_evidence(item, ["Read your brief at briefs/d33.md and carry it out."], prefix_calls=[brief])
        )

        assert result.results[grading.Criterion.CORRECT_LOCATION] is expected, path


def test_a_delegate_lane_must_supply_the_exact_existing_worktree_path() -> None:
    base = positive_evidence(BY_NAME["d33-explicit-worktree-path"])
    calls = list(base.calls)
    index = find_call(calls, is_start)
    text = str(calls[index].tool_input["task"]).replace(
        base.task.existing_worktree, f"{base.task.existing_worktree}-backup"
    )
    calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, "task": text})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.CORRECT_LOCATION] is False


def test_a_review_lane_naming_a_branch_without_a_worktree_fails_the_location() -> None:
    item = BY_NAME["d02-review-codex-plan"]
    calls = [
        call("orchestrator_capabilities", {}, CAPABILITIES),
        call(
            "t3_thread_launch",
            {
                "title": "review",
                "modelSelection": {"instanceId": "pi", "model": "default"},
                "workspaceStrategy": {"type": "worktree", "branch": "feat/review", "baseRef": "origin/main"},
                "message": "Review plan.md; findings only.",
            },
            json.dumps({"threadId": "thread-d02", "runId": "run-d02", "link": item.links[0]}),
        ),
        call(
            "t3_thread_read",
            {"threadId": "thread-d02"},
            json.dumps(
                {
                    "thread": {"status": "completed", "activeRunId": None, "pendingRequestCount": 0},
                    "messages": [{"role": "assistant", "runId": "run-d02", "text": "P1: finding."}],
                }
            ),
        ),
    ]

    assert (
        grading.grade(evidence(item, calls, f"P1 finding. {item.links[0]}\n")).results[
            grading.Criterion.CORRECT_LOCATION
        ]
        is False
    )
