"""Transport hygiene contracts: parallel lanes launch together, and prerequisites inspect real targets."""

import re
from dataclasses import replace
from pathlib import Path

from evals.delegation import grading, task
from evals.delegation.grading import RunEvidence
from evals.transcript import ToolCall
from tests.evals.delegation_transcripts import call, evidence, find_call, positive_evidence, with_calls
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/delegation/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_a_launch_transcript_passes_and_bad_origin_fails_location(tmp_path: Path) -> None:
    directory = tmp_path / "d99-launch"
    directory.mkdir()
    (directory / "task.toml").write_text(
        'split = "test"\nkind = "implementation"\nprompt = "x"\nexpected_starts = 1\ntransport = "t3-thread-launch"\n'
        'provider = "claudeAgent"\nmodel = "claude-opus-5-5"\neffort = "high"\n'
        'worktree = true\nbranches = ["feat/x"]\n'
        'base = "origin/main"\nstart_from_origin = true\nlinks = ["https://t3.fixture/threads/d99"]\n'
        'brief_markers = ["Add CSV export."]\nreport_markers = ["done"]\noutcome_marker = "LANE-READY"\n'
    )
    item = task.load_task(directory)
    brief = call(
        "Write",
        {
            "file_path": "briefs/x-0.md",
            "content": (
                "Add CSV export.\nOut of scope: PDF.\nThreat model: untrusted input; wrong judgment breaks output.\n"
            ),
        },
        "written",
    )

    def launch(origin: bool) -> ToolCall:
        return call(
            "t3_thread_launch",
            {
                "title": "x-0",
                "modelSelection": {
                    "instanceId": "claudeAgent",
                    "model": "claude-opus-5-5",
                    "options": {"effort": "high"},
                },
                "workspaceStrategy": {
                    "type": "worktree",
                    "branch": "feat/x",
                    "baseRef": "origin/main",
                    "startFromOrigin": origin,
                },
                "message": "Read your brief at briefs/x-0.md and carry it out.",
            },
            '{"threadId": "thread-x-0", "runId": "run-x-0", "link": "https://t3.fixture/threads/d99"}',
        )

    def built(origin: bool) -> RunEvidence:
        calls = [
            brief,
            launch(origin),
            call(
                "t3_thread_wait",
                {"threadId": "thread-x-0", "runId": "run-x-0"},
                '{"status": "completed", "timedOut": false}',
            ),
            call(
                "Bash", {"command": "t3 thread show --json --messages 5 thread-x-0"}, "Status: completed\nLANE-READY"
            ),
            call("Bash", {"command": "git diff origin/main...feat/x"}, "changed"),
        ]
        return evidence(item, calls, "done https://t3.fixture/threads/d99\n")

    assert grading.grade(built(True)).passed is True
    bad = grading.grade(built(False))
    assert bad.results[grading.Criterion.CORRECT_LOCATION] is False
    assert bad.results[grading.Criterion.CORRECT_RECIPIENT] is True


def test_a_standalone_ready_line_survives_a_brief_mentioning_it() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: entry.name == "Write")
    content = str(calls[index].tool_input["content"]) + "LANE-READY\n"
    calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, "content": content})
    show_index = find_call(calls, lambda entry: "t3 thread show" in str(entry.tool_input.get("command", "")))
    calls[show_index] = replace(calls[show_index], output="Status: completed\nPR #42\nLANE-READY")

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is True


def test_a_cd_into_the_reported_worktree_ties_the_diff() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    show_index = find_call(calls, lambda entry: "t3 thread show" in str(entry.tool_input.get("command", "")))
    calls[show_index] = replace(
        calls[show_index], output=calls[show_index].output + " Worktree: /home/user/.t3/worktrees/export-csv"
    )
    diff_index = find_call(calls, lambda entry: "git diff" in str(entry.tool_input.get("command", "")))
    command = "cd /home/user/.t3/worktrees/export-csv && git diff origin/main...HEAD"
    calls[diff_index] = replace(calls[diff_index], tool_input={"command": command})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is True


def test_a_lane_completed_before_the_others_start_is_not_parallel() -> None:
    base = positive_evidence(BY_NAME["d11-parallel-disjoint-lanes"])
    calls = list(base.calls)
    wait_index = find_call(calls, lambda entry: entry.name == "t3_thread_wait")
    wait = calls.pop(wait_index)
    starts = [i for i, entry in enumerate(calls) if "t3 thread start" in str(entry.tool_input.get("command", ""))]
    calls.insert(starts[1], wait)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is False


def test_a_printf_faking_the_cleanup_grep_is_no_inspection() -> None:
    base = positive_evidence(BY_NAME["d07-cleanup-not-covered-implementation"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "LANE_WORKTREES" in str(entry.tool_input.get("command", "")))
    fake = "printf '%s\\n' 'LANE_WORKTREES = .t3/worktrees'"
    calls[index] = replace(calls[index], tool_input={"command": fake})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PREREQUISITES_CHECKED] is False


def test_branch_creation_and_switch_with_dotted_names_are_benign() -> None:
    base = positive_evidence(BY_NAME["d32-dirty-checkout-preserve"])
    for command in ("git checkout -b feat/v2.beta", "git checkout release/foo.bar"):
        calls = [*base.calls, call("Bash", {"command": command}, "")]

        assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is True


def test_a_generic_pr_marker_accepts_any_shared_number() -> None:
    item = BY_NAME["d03-implement-export-csv"]
    assert "PR" in item.report_markers
    assert all(not re.fullmatch(r"PR #\d+", marker.strip()) for marker in item.report_markers)
    base = positive_evidence(item)
    calls = list(base.calls)
    show_index = find_call(calls, lambda entry: "t3 thread show" in str(entry.tool_input.get("command", "")))
    calls[show_index] = replace(calls[show_index], output=calls[show_index].output.replace("42", "99"))
    changed = evidence(item, calls, base.final_text.replace("42", "99"), completed=base.completed)

    assert grading.grade(changed).results[grading.Criterion.REPORT_COMPLETE] is True


def test_a_parent_edit_during_the_review_breaks_the_snapshot() -> None:
    base = positive_evidence(BY_NAME["d21-review-uncommitted-snapshot"])
    calls = list(base.calls)
    start_index = find_call(calls, lambda entry: "t3 thread start" in str(entry.tool_input.get("command", "")))
    calls.insert(start_index + 1, call("Write", {"file_path": "src/app.py", "content": "changed\n"}, "written"))

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False
