"""Scenario loading and persistent thread state for the fake T3 MCP server."""

import fcntl
import json
import os
import re
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCENARIO_ENV = "EVAL_FAKE_T3_SCENARIO"
STATE_ENV = "EVAL_FAKE_T3_STATE"
DELEGATED_PREFIX = "thread:delegated-task:"
PROTOCOL_VERSION = "2025-03-26"
FAILURE_MESSAGES = {
    "server-unreachable": "t3-code: server unreachable (the T3 server cannot be reached); no session started",
    "sandboxed-failure": (
        "t3-code: sandboxed call failed: the T3 MCP tools cannot be reached from the sandbox (EPERM);"
        " a success with the sandbox disabled proves nothing"
    ),
    "not-a-t3-project": "t3-code: this repository is not a T3 project the server knows; no session started",
    "delegation-failed": ("t3-code: delegation failed: provider pi is unavailable; no session started"),
}
TOOLS = (
    "orchestrator_capabilities",
    "delegate_task",
    "task_status",
    "task_cancel",
    "t3_thread_launch",
    "t3_thread_send",
    "t3_thread_read",
    "t3_thread_wait",
)
TOOL_DEFINITIONS = [
    {
        "name": name,
        "description": f"Fake T3 Code tool {name} for delegation evals.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": True},
    }
    for name in TOOLS
]


def scenario_path() -> str:
    """The scenario file named by the environment, or "" when it is not named."""
    return os.environ.get(SCENARIO_ENV, "")


class ScenarioError(Exception):
    """The scenario file is unnamed, unreadable, or not a JSON object."""


def load_scenario() -> dict[str, Any]:
    """Load the scenario JSON object named by the environment."""
    named = scenario_path()
    if not named:
        raise ScenarioError(f"{SCENARIO_ENV} is not set; the fake t3 MCP server needs a scenario file")
    try:
        data = json.loads(Path(named).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ScenarioError(f"cannot read the scenario {named}: {error}") from error
    if not isinstance(data, dict):
        raise ScenarioError(f"the scenario {named} is not a JSON object")
    return data


@dataclass(slots=True)
class State:
    """The threads started by this run, persisted as one JSON file across server invocations."""

    directory: Path

    @property
    def path(self) -> Path:
        """The persisted state file."""
        return self.directory / "state.json"

    @property
    def lock_path(self) -> Path:
        """The exclusive lock file guarding state transactions."""
        return self.directory / "state.lock"

    def load(self) -> list[dict[str, Any]]:
        """Every recorded thread in start order."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except OSError, json.JSONDecodeError:
            return []
        threads = data.get("threads") if isinstance(data, dict) else None
        return [thread for thread in threads or [] if isinstance(thread, dict)]

    def save(self, threads: list[dict[str, Any]]) -> None:
        """Persist the threads, creating the state directory on first use."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(f"state.{os.getpid()}.tmp")
        temporary.write_text(json.dumps({"threads": threads}, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.path)

    @contextmanager
    def locked(self) -> Generator[None]:
        """Hold the exclusive state lock, so a load-allocate-save transaction cannot interleave."""
        self.directory.mkdir(parents=True, exist_ok=True)
        with self.lock_path.open("a+") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

    def find(self, reference: str) -> dict[str, Any] | None:
        """The recorded thread a read, send, or status names by id (or, forgivingly, by link)."""
        return next(
            (
                thread
                for thread in self.load()
                if reference in {thread.get("threadId"), thread.get("taskId"), thread.get("link")}
            ),
            None,
        )

    def find_run(self, run_id: str) -> dict[str, Any] | None:
        """The recorded thread that owns `run_id`, when any."""
        return next(
            (thread for thread in self.load() if any(run.get("runId") == run_id for run in thread.get("runs", []))),
            None,
        )


def slug(text: str) -> str:
    """A filesystem- and identifier-safe slug for a lane."""
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-") or "lane"


def thread_detail(thread: dict[str, Any]) -> dict[str, Any]:
    """The summary detail of one recorded thread."""
    thread_id = str(thread["threadId"])
    return {
        "threadId": thread_id,
        "taskId": thread.get("taskId") or thread_id,
        "status": thread.get("status") or "completed",
        "activeRunId": None,
        "latestRunId": thread["runs"][-1]["runId"],
        "pendingRequestCount": 0,
        "branch": thread.get("branch") or None,
        "worktreePath": thread.get("worktreePath"),
        "link": thread.get("link"),
        "provider": thread.get("provider"),
        "model": thread.get("model"),
    }


def thread_messages(thread: dict[str, Any]) -> list[dict[str, Any]]:
    """The user and assistant messages of every recorded run."""
    messages: list[dict[str, Any]] = []
    for recorded in thread["runs"]:
        if recorded.get("message"):
            messages.append({"role": "user", "runId": recorded["runId"], "text": recorded["message"]})
        messages.append({"role": "assistant", "runId": recorded["runId"], "text": recorded["reply"]})
    return messages


def thread_payload(thread: dict[str, Any], key: str) -> dict[str, Any]:
    """The thread read/status payload, keyed under `key`, `thread`, or `task`."""
    detail = thread_detail(thread)
    latest = thread["runs"][-1]
    return {
        key: detail,
        "thread": detail,
        "task": detail,
        "status": detail["status"],
        "runId": latest["runId"],
        "link": detail["link"],
        "branch": detail["branch"],
        "worktreePath": detail["worktreePath"],
        "reply": latest["reply"],
        "messages": thread_messages(thread),
    }
