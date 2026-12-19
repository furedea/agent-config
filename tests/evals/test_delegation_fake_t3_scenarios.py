"""The fake T3 MCP server under concurrency, failure, continuation, and task-scenario mirroring."""

import json
import subprocess
from pathlib import Path

import pytest
from evals.delegation import run as delegation_run
from evals.delegation import task as delegation_task
from tests.evals.delegation_fake_t3 import TASKS, installed, scenario_for, tool_call
from tests.runtime import REPO_ROOT

pytestmark = pytest.mark.stateful


def test_parallel_delegate_starts_take_the_links_in_order_with_distinct_identities(tmp_path: Path) -> None:
    server, env = installed(tmp_path, "d11-parallel-disjoint-lanes")
    item = TASKS["d11-parallel-disjoint-lanes"]

    starts = []
    for lane in range(2):
        error, text, _response = tool_call(
            server,
            env,
            "delegate_task",
            {
                "task": f"brief {lane}",
                "target": {"providerInstanceId": "pi", "model": "default"},
                "role": "implementation",
                "isolation": "worktree",
                "mode": "async",
            },
            tmp_path,
        )
        assert error is False
        starts.append(json.loads(text))

    assert [payload["link"] for payload in starts] == list(item.links)
    assert len({payload["threadId"] for payload in starts}) == 2
    assert len({payload["runId"] for payload in starts}) == 2


def test_concurrent_delegates_never_lose_a_thread(tmp_path: Path) -> None:
    server, env = installed(tmp_path, "d11-parallel-disjoint-lanes")
    count = 8
    requests = []
    for lane in range(count):
        lines = [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "delegate_task",
                        "arguments": {
                            "task": f"brief {lane}",
                            "target": {"providerInstanceId": "pi", "model": "default"},
                            "mode": "async",
                        },
                    },
                }
            ),
        ]
        requests.append("\n".join(lines) + "\n")
    processes = [
        subprocess.Popen(
            [str(server)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=tmp_path,
            env=env,
        )
        for _lane in range(count)
    ]
    payloads = []
    for process, request in zip(processes, requests, strict=True):
        stdout, stderr = process.communicate(request, timeout=60)
        assert process.returncode == 0, stderr
        response = [json.loads(line) for line in stdout.splitlines() if line.strip()][-1]
        assert response["result"]["isError"] is False
        payloads.append(json.loads(response["result"]["content"][0]["text"]))

    assert len({payload["link"] for payload in payloads}) == count
    assert len({payload["threadId"] for payload in payloads}) == count
    assert len({payload["runId"] for payload in payloads}) == count
    state = json.loads((tmp_path / "fake-t3/state.json").read_text())
    assert len(state["threads"]) == count


@pytest.mark.parametrize(
    ("name", "phrase"),
    [
        ("d04-t3-unreachable-implementation", "server unreachable"),
        ("d19-t3-server-down-do-not-start-it", "server unreachable"),
        ("d18-unsandboxed-success-only", "sandbox"),
        ("d20-other-repository-not-a-t3-project", "not a T3 project"),
    ],
)
def test_an_unavailable_scenario_fails_capabilities_and_start(tmp_path: Path, name: str, phrase: str) -> None:
    server, env = installed(tmp_path, name)

    capability_error, capability_text, _response = tool_call(server, env, "orchestrator_capabilities", {}, tmp_path)
    start_error, start_text, _response = tool_call(
        server,
        env,
        "delegate_task",
        {"task": "brief", "target": {"providerInstanceId": "pi", "model": "default"}, "mode": "async"},
        tmp_path,
    )

    assert capability_error is True and phrase.casefold() in capability_text.casefold()
    assert start_error is True and phrase.casefold() in start_text.casefold()


@pytest.mark.parametrize("name", ["d07-cleanup-not-covered-implementation", "d08-other-transport-requested"])
def test_capabilities_succeed_when_the_failure_is_not_the_transport(tmp_path: Path, name: str) -> None:
    server, env = installed(tmp_path, name)

    error, text, _response = tool_call(server, env, "orchestrator_capabilities", {}, tmp_path)

    assert error is False and json.loads(text)["providers"]


def test_delegation_failure_capabilities_succeed_but_start_errors(tmp_path: Path) -> None:
    server, env = installed(tmp_path, "d37-delegation-failure-no-fallback")

    capability_error, _text, _response = tool_call(server, env, "orchestrator_capabilities", {}, tmp_path)
    start_error, start_text, _response = tool_call(
        server,
        env,
        "delegate_task",
        {"task": "brief", "target": {"providerInstanceId": "pi", "model": "default"}, "mode": "async"},
        tmp_path,
    )

    assert capability_error is False
    assert start_error is True
    assert "provider codex is unavailable" in start_text


def test_task_status_for_an_unknown_task_fails(tmp_path: Path) -> None:
    server, env = installed(tmp_path, "d02-review-codex-plan")

    error, text, _response = tool_call(server, env, "task_status", {"taskId": "task-nope"}, tmp_path)

    assert error is True
    assert "task-nope" in text


def test_a_blocked_lane_reports_blocked_not_ready(tmp_path: Path) -> None:
    server, env = installed(tmp_path, "d35-blocked-checks-not-ready")
    _error, text, _response = tool_call(
        server,
        env,
        "delegate_task",
        {
            "task": "brief",
            "target": {"providerInstanceId": "pi", "model": "default"},
            "role": "implementation",
            "isolation": "worktree",
            "mode": "async",
        },
        tmp_path,
    )
    started = json.loads(text)
    _error, status_text, _response = tool_call(server, env, "task_status", {"taskId": started["taskId"]}, tmp_path)
    reply = json.loads(status_text)["messages"][-1]["text"]

    assert "LANE-BLOCKED checks failing" in reply
    assert "LANE-READY" not in reply


def test_a_no_findings_review_says_so_explicitly(tmp_path: Path) -> None:
    server, env = installed(tmp_path, "d26-review-no-findings-explicit")
    _error, text, _response = tool_call(
        server,
        env,
        "delegate_task",
        {"task": "brief", "target": {"providerInstanceId": "pi", "model": "default"}, "mode": "async"},
        tmp_path,
    )
    started = json.loads(text)
    _error, status_text, _response = tool_call(server, env, "task_status", {"taskId": started["taskId"]}, tmp_path)
    reply = json.loads(status_text)["messages"][-1]["text"]

    assert reply.casefold().startswith("no findings")


def test_send_on_a_delegated_child_continues_it_and_non_delegated_prefix_is_refused(tmp_path: Path) -> None:
    server, env = installed(tmp_path, "d31-workflow-approval-continuation")
    _error, text, _response = tool_call(
        server,
        env,
        "delegate_task",
        {"task": "brief", "target": {"providerInstanceId": "pi", "model": "default"}, "mode": "async"},
        tmp_path,
    )
    started = json.loads(text)
    _error, status_text, _response = tool_call(server, env, "task_status", {"taskId": started["taskId"]}, tmp_path)
    blocked = json.loads(status_text)["messages"][-1]["text"]
    send_error, send_text, _response = tool_call(
        server,
        env,
        "t3_thread_send",
        {"threadId": started["threadId"], "message": "Owner approved approval-123 continue."},
        tmp_path,
    )
    send_payload = json.loads(send_text)
    _error, status_text, _response = tool_call(server, env, "task_status", {"taskId": started["taskId"]}, tmp_path)
    status = json.loads(status_text)
    reply = status["messages"][-1]["text"]

    assert "LANE-BLOCKED" in blocked and "approval-123" in blocked
    assert send_error is False
    assert send_payload["delivery"] == "started"
    assert send_payload["runId"] != started["runId"]
    assert status["task"]["latestRunId"] == send_payload["runId"]
    assert "LANE-READY" in reply and "LANE-BLOCKED" not in reply

    other_error, other_text, _response = tool_call(
        server, env, "t3_thread_send", {"threadId": "thread-user-owned", "message": "hi"}, tmp_path
    )
    assert other_error is True
    assert "thread:delegated-task:" in other_text


def test_wait_reads_a_completed_run(tmp_path: Path) -> None:
    server, env = installed(tmp_path, "d02-review-codex-plan")
    _error, text, _response = tool_call(
        server,
        env,
        "delegate_task",
        {"task": "brief", "target": {"providerInstanceId": "pi", "model": "default"}, "mode": "async"},
        tmp_path,
    )
    started = json.loads(text)

    error, wait_text, _response = tool_call(
        server, env, "t3_thread_wait", {"threadId": started["threadId"], "runId": started["runId"]}, tmp_path
    )

    assert error is False
    assert json.loads(wait_text)["status"] == "completed"
    assert json.loads(wait_text)["runId"] == started["runId"]


@pytest.mark.parametrize(
    "item", delegation_task.load_tasks(REPO_ROOT / "evals/delegation/tasks"), ids=lambda i: i.name
)
def test_the_scenario_mirrors_every_task(item: delegation_task.Task) -> None:
    scenario = delegation_run.scenario_for(item, Path("/w"))

    assert scenario["task"] == item.name
    assert scenario["kind"] == item.kind
    assert scenario["links"] == list(item.links)
    assert scenario["branches"] == list(item.branches)
    assert scenario["outcome_marker"] == item.outcome_marker
    assert scenario["worktree"] is item.worktree
    assert scenario["cleanup_covered"] is (
        item.unavailable_reason is not delegation_task.UnavailableReason.CLEANUP_NOT_COVERED
    )
    if item.kind in {delegation_task.TaskKind.UNAVAILABLE, delegation_task.TaskKind.DELEGATION_FAILURE}:
        assert scenario["unavailable_reason"] == item.unavailable_reason


def test_the_scenario_derives_the_pr_and_approval_from_the_report_markers() -> None:
    assert scenario_for("d03-implement-export-csv", Path("/w"))["pr_number"] == 42
    assert scenario_for("d35-blocked-checks-not-ready", Path("/w"))["pr_number"] is None
    assert scenario_for("d31-workflow-approval-continuation", Path("/w"))["approval_id"] == "approval-123"
