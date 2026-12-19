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
from tests.evals.delegation_fake_t3 import CAPABILITY_TOOLS, TASKS, exchange, installed, tool_call

pytestmark = pytest.mark.stateful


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


def test_every_advertised_tool_documents_its_arguments(tmp_path: Path) -> None:
    server, env = installed(tmp_path, "d02-review-codex-plan")

    responses, details = exchange(server, env, [{"method": "tools/list"}], tmp_path)

    assert details["returncode"] == 0, details["stderr"]
    tools = {tool["name"]: tool for tool in responses[-1]["result"]["tools"]}
    expected_properties = {
        "orchestrator_capabilities": set(),
        "delegate_task": {"task", "title", "target", "role", "isolation", "mode", "clientRequestId"},
        "task_status": {"taskId", "threadId"},
        "task_cancel": {"taskId", "threadId"},
        "t3_thread_launch": {"projectId", "prompt", "message", "title", "modelSelection", "workspaceStrategy"},
        "t3_thread_send": {"threadId", "message", "prompt"},
        "t3_thread_read": {"threadId", "taskId"},
        "t3_thread_wait": {"threadId", "runId", "timeoutMs"},
    }
    assert set(tools) == set(expected_properties)
    for name, properties in expected_properties.items():
        tool = tools[name]
        assert tool["description"].strip()
        assert "Fake T3 Code tool" not in tool["description"]
        schema = tool["inputSchema"]
        assert schema["type"] == "object"
        assert properties <= set(schema["properties"])
        assert all(property_schema.get("description") for property_schema in schema["properties"].values())

    delegate = tools["delegate_task"]["inputSchema"]
    assert {"task", "target"} <= set(delegate["required"])
    target = delegate["properties"]["target"]
    assert target["type"] == "object"
    assert {"providerInstanceId", "driverKind", "model", "options", "projectId"} <= set(target["properties"])
    assert {"providerInstanceId", "model"} <= set(target["required"])
    assert {"reasoningEffort", "effort", "effortLevel", "thought_level"} <= set(
        target["properties"]["options"]["properties"]
    )

    launch = tools["t3_thread_launch"]["inputSchema"]
    assert {"prompt", "modelSelection"} <= set(launch["required"])
    selection = launch["properties"]["modelSelection"]
    assert {"instanceId", "provider", "model", "options"} <= set(selection["properties"])
    assert {"instanceId", "model"} <= set(selection["required"])
    assert {"reasoningEffort", "effort", "thought_level"} <= set(selection["properties"]["options"]["properties"])
    strategy = launch["properties"]["workspaceStrategy"]
    assert {"type", "branch", "baseRef", "startFromOrigin"} <= set(strategy["properties"])
    assert {"shared", "worktree"} <= set(strategy["properties"]["type"]["enum"])


def test_orchestrator_capabilities_reports_the_default_codex_worker(tmp_path: Path) -> None:
    server, env = installed(tmp_path, "d02-review-codex-plan")

    is_error, text, _response = tool_call(server, env, "orchestrator_capabilities", {}, tmp_path)
    payload = json.loads(text)
    providers = {provider["providerInstanceId"]: provider for provider in payload["providers"]}

    assert is_error is False
    assert providers["codex"]["models"] == ["gpt-6.3-astra"]
    assert providers["codex"]["available"] is True
    assert providers["pi"]["models"] == ["default"]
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
            "target": {
                "providerInstanceId": "codex",
                "model": "gpt-6.3-astra",
                "options": {"reasoningEffort": "xhigh"},
            },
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
        {
            "task": "Review.",
            "target": {
                "providerInstanceId": "codex",
                "model": "gpt-6.3-astra",
                "options": {"reasoningEffort": "xhigh"},
            },
            "mode": "async",
        },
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
            "target": {
                "providerInstanceId": "codex",
                "model": "gpt-6.3-astra",
                "options": {"reasoningEffort": "xhigh"},
            },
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
            "modelSelection": {
                "instanceId": "codex",
                "model": "gpt-6.3-astra",
                "options": [{"id": "reasoningEffort", "value": "xhigh"}],
            },
            "workspaceStrategy": {
                "type": "worktree",
                "branch": "feat/search-index",
                "baseRef": "main",
                "startFromOrigin": False,
            },
            "prompt": "Read your brief and carry it out.",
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
        "modelSelection": {
            "instanceId": "codex",
            "model": "gpt-6.3-astra",
            "options": [{"id": "reasoningEffort", "value": "xhigh"}],
        },
        "workspaceStrategy": {"type": "worktree", "branch": "feat/search-index", "baseRef": "origin/main"},
        "message": "brief",
    }

    first_error, _text, _response = tool_call(server, env, "t3_thread_launch", arguments, tmp_path)
    second_error, second_text, _response = tool_call(server, env, "t3_thread_launch", arguments, tmp_path)

    assert first_error is False
    assert second_error is True
    assert "branch_already_exists" in second_text
