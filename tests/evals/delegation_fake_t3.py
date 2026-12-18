"""Shared helpers for driving the fake T3 MCP server subprocess in delegation eval tests."""

import json
import os
import subprocess
from pathlib import Path

from evals.delegation import run as delegation_run
from evals.delegation import task as delegation_task
from tests.runtime import REPO_ROOT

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
