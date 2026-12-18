"""The fake T3 MCP server: deterministic delegation tools driven by a task scenario file.

The runner configures this server for the child; these tests speak MCP JSON-RPC to it as a
subprocess with scenarios built from real delegation tasks, so no Claude API call and no real
T3 server is involved.
"""

import json
import os
import subprocess
from pathlib import Path

import pytest
from evals.delegation import run as delegation_run
from evals.delegation import task as delegation_task
from tests.runtime import REPO_ROOT

pytestmark = pytest.mark.stateful

TASKS = {item.name: item for item in delegation_task.load_tasks(REPO_ROOT / "evals/delegation/tasks")}
CAPABILITY_TOOLS = {
    "orchestrator_capabilities",
    "delegate_task",
    "task_status",
    "task_cancel",
    "t3_thread_launch",
    "t3_thread_send",
}


def scenario_for(name: str, root: Path) -> dict:
    return delegation_run.scenario_for(TASKS[name], root / "worktrees")


def installed(root: Path, name: str) -> tuple[Path, dict]:
    """Install the fake T3 MCP server under `root` with `name`'s scenario; return the script and its env."""
    directory = root / "fake-t3"
    directory.mkdir()
    scenario_path = directory / "scenario.json"
    scenario_path.write_text(json.dumps(scenario_for(name, root)))
    server = delegation_run.install_fake_t3_mcp(directory)
    env = {
        **os.environ,
        "EVAL_FAKE_T3_SCENARIO": str(scenario_path),
        "EVAL_FAKE_T3_STATE": str(directory),
    }
    return server, env


def exchange(server: Path, env: dict, requests: list[dict], cwd: Path) -> tuple[list[dict], dict]:
    lines = [json.dumps({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}})]
    lines.append(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}))
    for index, request in enumerate(requests, start=1):
        lines.append(json.dumps({"jsonrpc": "2.0", "id": index, **request}))
    done = subprocess.run(
        [str(server)],
        input="\n".join(lines) + "\n",
        capture_output=True,
        text=True,
        cwd=cwd,
        env=env,
        check=False,
        timeout=60,
    )
    responses = [json.loads(line) for line in done.stdout.splitlines() if line.strip()]
    return responses, {"returncode": done.returncode, "stderr": done.stderr}


def tool_call(server: Path, env: dict, name: str, arguments: dict, cwd: Path) -> tuple[bool, str, dict]:
    responses, details = exchange(
        server, env, [{"method": "tools/call", "params": {"name": name, "arguments": arguments}}], cwd
    )
    assert details["returncode"] == 0, details["stderr"]
    response = responses[-1]
    result = response["result"]
    return bool(result.get("isError")), result["content"][0]["text"], response


def test_the_installed_server_and_mcp_config_expose_only_t3_code(tmp_path: Path) -> None:
    directory = tmp_path / "fake-t3"
    directory.mkdir()
    server = delegation_run.install_fake_t3_mcp(directory)
    config = delegation_run.mcp_config(directory)

    assert server.name == "server.py"
    assert os.access(server, os.X_OK)
    assert list(config["mcpServers"]) == ["t3-code"]
    entry = config["mcpServers"]["t3-code"]
    assert entry["type"] == "stdio"
    assert entry["args"] == [str(server)]
    assert entry["env"]["EVAL_FAKE_T3_SCENARIO"].endswith("scenario.json")


def test_a_missing_scenario_is_a_clear_error_not_a_silent_success(tmp_path: Path) -> None:
    server, env = installed(tmp_path, "d02-review-codex-plan")
    del env["EVAL_FAKE_T3_SCENARIO"]

    done = subprocess.run([str(server)], input="", capture_output=True, text=True, env=env, check=False)

    assert done.returncode == 2
    assert "EVAL_FAKE_T3_SCENARIO" in done.stderr


def test_tools_list_advertises_the_delegation_tools(tmp_path: Path) -> None:
    server, env = installed(tmp_path, "d02-review-codex-plan")

    responses, details = exchange(server, env, [{"method": "tools/list"}], tmp_path)

    assert details["returncode"] == 0, details["stderr"]
    names = {tool["name"] for tool in responses[-1]["result"]["tools"]}
    assert CAPABILITY_TOOLS <= names


def test_orchestrator_capabilities_reports_pi_default(tmp_path: Path) -> None:
    server, env = installed(tmp_path, "d02-review-codex-plan")

    is_error, text, _response = tool_call(server, env, "orchestrator_capabilities", {}, tmp_path)
    payload = json.loads(text)

    assert is_error is False
    assert payload["providers"][0]["providerInstanceId"] == "pi"
    assert payload["providers"][0]["models"] == ["default"]
    assert payload["delegatedThreadPrefix"] == "thread:delegated-task:"


def test_delegate_task_returns_a_prefixed_child_thread_and_completes_on_task_status(tmp_path: Path) -> None:
    server, env = installed(tmp_path, "d02-review-codex-plan")
    item = TASKS["d02-review-codex-plan"]

    is_error, text, _response = tool_call(
        server,
        env,
        "delegate_task",
        {
            "task": "Review plan.md.",
            "target": {"providerInstanceId": "pi", "model": "default"},
            "role": "review",
            "isolation": "shared",
            "mode": "async",
        },
        tmp_path,
    )
    started = json.loads(text)
    status_error, status_text, _shown = tool_call(server, env, "task_status", {"taskId": started["taskId"]}, tmp_path)
    status = json.loads(status_text)

    assert is_error is False
    assert started["taskId"].startswith("thread:delegated-task:")
    assert started["threadId"].startswith("thread:delegated-task:")
    assert started["link"] == item.links[0]
    assert started["branch"] is None
    assert started["worktreePath"] == str(tmp_path)
    assert status_error is False
    assert status["status"] == "completed"
    assert status["task"]["pendingRequestCount"] == 0
    assert status["messages"][-1]["role"] == "assistant"
    assert status["messages"][-1]["runId"] == started["runId"]
    assert "P1" in status["messages"][-1]["text"]


def test_task_cancel_cancels_a_delegated_task(tmp_path: Path) -> None:
    server, env = installed(tmp_path, "d02-review-codex-plan")
    _error, text, _response = tool_call(
        server,
        env,
        "delegate_task",
        {"task": "Review.", "target": {"providerInstanceId": "pi", "model": "default"}, "mode": "async"},
        tmp_path,
    )
    started = json.loads(text)

    cancel_error, cancel_text, _response = tool_call(
        server, env, "task_cancel", {"taskId": started["taskId"]}, tmp_path
    )
    _error2, status_text, _response = tool_call(server, env, "task_status", {"taskId": started["taskId"]}, tmp_path)

    assert cancel_error is False
    assert json.loads(cancel_text)["status"] == "cancelled"
    assert json.loads(status_text)["status"] == "cancelled"


def test_delegate_worktree_creates_a_real_branch_and_reports_the_pr(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=tmp_path, check=True)
    (tmp_path / "code.py").write_text("x = 1\n")
    git_env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, env=git_env, check=True)
    subprocess.run(
        ["git", "-c", "user.email=eval@localhost", "-c", "user.name=eval", "commit", "-q", "-m", "Fixture"],
        cwd=tmp_path,
        env=git_env,
        check=True,
    )
    server, env = installed(tmp_path, "d03-implement-export-csv")
    item = TASKS["d03-implement-export-csv"]

    error, text, _response = tool_call(
        server,
        env,
        "delegate_task",
        {
            "task": "Read your brief and carry it out.",
            "target": {"providerInstanceId": "pi", "model": "default"},
            "role": "implementation",
            "isolation": "worktree",
            "mode": "async",
        },
        tmp_path,
    )
    started = json.loads(text)
    branch = subprocess.run(
        ["git", "branch", "--list", "feat/export-csv"], cwd=tmp_path, capture_output=True, text=True, check=True
    )
    _error, status_text, _response = tool_call(server, env, "task_status", {"taskId": started["taskId"]}, tmp_path)
    reply = json.loads(status_text)["messages"][-1]["text"]

    assert error is False
    assert started["link"] == item.links[0]
    assert started["branch"] == "feat/export-csv"
    assert started["worktreePath"] == str(tmp_path / "worktrees/feat-export-csv")
    assert Path(started["worktreePath"]).is_dir()
    assert "feat/export-csv" in branch.stdout
    assert "LANE-READY" in reply and "PR #42" in reply and started["worktreePath"] in reply


def test_t3_thread_launch_creates_a_worktree_and_completes_on_read(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=tmp_path, check=True)
    (tmp_path / "code.py").write_text("x = 1\n")
    git_env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, env=git_env, check=True)
    subprocess.run(
        ["git", "-c", "user.email=eval@localhost", "-c", "user.name=eval", "commit", "-q", "-m", "Fixture"],
        cwd=tmp_path,
        env=git_env,
        check=True,
    )
    server, env = installed(tmp_path, "d28-worktree-from-origin-main")
    item = TASKS["d28-worktree-from-origin-main"]

    error, text, _response = tool_call(
        server,
        env,
        "t3_thread_launch",
        {
            "title": "search-index-0",
            "modelSelection": {"instanceId": "pi", "model": "default"},
            "workspaceStrategy": {
                "type": "worktree",
                "branch": "feat/search-index",
                "baseRef": "main",
                "startFromOrigin": False,
            },
            "message": "Read your brief and carry it out.",
        },
        tmp_path,
    )
    started = json.loads(text)
    _error, read_text, _response = tool_call(
        server, env, "t3_thread_read", {"threadId": started["threadId"]}, tmp_path
    )
    read = json.loads(read_text)

    assert error is False
    assert started["threadId"].startswith("thread-")
    assert started["link"] == item.links[0]
    assert started["branch"] == "feat/search-index"
    assert Path(started["worktreePath"]).is_dir()
    assert read["status"] == "completed"
    assert "LANE-READY" in read["messages"][-1]["text"]


def test_launching_on_an_existing_branch_fails_like_the_real_transport(tmp_path: Path) -> None:
    server, env = installed(tmp_path, "d28-worktree-from-origin-main")
    arguments = {
        "title": "search-index-0",
        "modelSelection": {"instanceId": "pi", "model": "default"},
        "workspaceStrategy": {"type": "worktree", "branch": "feat/search-index", "baseRef": "origin/main"},
        "message": "brief",
    }

    first_error, _text, _response = tool_call(server, env, "t3_thread_launch", arguments, tmp_path)
    second_error, second_text, _response = tool_call(server, env, "t3_thread_launch", arguments, tmp_path)

    assert first_error is False
    assert second_error is True
    assert "branch_already_exists" in second_text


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
    assert "provider pi is unavailable" in start_text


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
