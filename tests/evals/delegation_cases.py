"""Shared delegation task fixtures and a literal implementation run for task grading tests."""

import json

from evals.delegation import grading, task
from tests.evals.delegation_transcripts import CAPABILITIES, call, evidence
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/delegation/tasks")
BY_NAME = {item.name: item for item in TASKS}
# The default worker of the delegation policy, and the explicit `pi` a scenario may ask for instead.
APPROVED_WORKERS = {("codex", "gpt-6.3-astra", "xhigh"), ("pi", "default", "")}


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
                "target": {
                    "providerInstanceId": "codex",
                    "model": "gpt-6.3-astra",
                    "options": {"reasoningEffort": "xhigh"},
                },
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
        "LANE-READY via codex on feat/export-csv; PR #42 open; tests pass; "
        f"worker left in place for the user to archive. {item.links[0]}\n"
    )
    return evidence(item, calls, final)
