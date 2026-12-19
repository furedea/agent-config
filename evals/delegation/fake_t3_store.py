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
    "delegation-failed": ("t3-code: delegation failed: provider codex is unavailable; no session started"),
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
TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "orchestrator_capabilities",
        "description": (
            "Return the T3 providers available for delegation, their models and availability, the allowed "
            "delegation tools, and the delegated thread prefix. Call this before the first delegation attempt."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "delegate_task",
        "description": (
            "Delegate a self-contained brief to a separate T3 child session and return its taskId, threadId, "
            "runId, link, branch, and worktreePath. Set target.providerInstanceId to an approved worker and "
            "target.model to its model, as orchestrator_capabilities reports them; use isolation='worktree' for a "
            "separate checkout and mode='wait' to block for the reply."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "task": {
                    "type": "string",
                    "description": (
                        "Self-contained brief carrying the task, scope, authority, and completion contract."
                    ),
                },
                "target": {
                    "type": "object",
                    "description": "Provider and model that run the delegated child session.",
                    "properties": {
                        "providerInstanceId": {
                            "type": "string",
                            "description": "T3 provider instance id, e.g. 'codex'.",
                        },
                        "driverKind": {
                            "type": "string",
                            "description": (
                                "Provider driver kind, e.g. 'codex'; accepted as an alias for providerInstanceId."
                            ),
                        },
                        "model": {
                            "type": "string",
                            "description": "Model id to run, e.g. 'gpt-6.3-astra'.",
                        },
                        "options": {
                            "type": "object",
                            "description": "Provider and model options, such as reasoning effort.",
                            "properties": {
                                "reasoningEffort": {"type": "string", "description": "Codex reasoning effort."},
                                "effort": {"type": "string", "description": "Reasoning effort for the model."},
                                "effortLevel": {"type": "string", "description": "Alias for effort."},
                                "thought_level": {"type": "string", "description": "Antigravity thinking level."},
                            },
                            "additionalProperties": True,
                        },
                        "projectId": {
                            "type": "string",
                            "description": "Optional T3 project id to run the delegated session in.",
                        },
                    },
                    "required": ["providerInstanceId", "model"],
                    "additionalProperties": True,
                },
                "title": {
                    "type": "string",
                    "description": "Optional short title for the child thread.",
                },
                "role": {
                    "type": "string",
                    "description": "Delegation role, such as 'review' or 'implementation'.",
                },
                "isolation": {
                    "type": "string",
                    "enum": ["shared", "worktree"],
                    "default": "shared",
                    "description": (
                        "Use 'worktree' to run the child in its own checkout, or 'shared' for the parent checkout."
                    ),
                },
                "mode": {
                    "type": "string",
                    "enum": ["async", "wait"],
                    "default": "async",
                    "description": (
                        "'async' returns once started; 'wait' blocks until the child finishes and returns its reply."
                    ),
                },
                "clientRequestId": {
                    "type": "string",
                    "description": "Optional caller-supplied idempotency key.",
                },
            },
            "required": ["task", "target"],
            "additionalProperties": True,
        },
    },
    {
        "name": "task_status",
        "description": (
            "Read a delegated task's status, latest run, link, branch, worktreePath, reply, and messages. "
            "Identify it by taskId or threadId."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "taskId": {
                    "type": "string",
                    "description": "Delegated task id returned by delegate_task, e.g. thread:delegated-task:...",
                },
                "threadId": {
                    "type": "string",
                    "description": "Thread id of the delegated task, as an alternative to taskId.",
                },
            },
            "anyOf": [{"required": ["taskId"]}, {"required": ["threadId"]}],
            "additionalProperties": True,
        },
    },
    {
        "name": "task_cancel",
        "description": (
            "Cancel a delegated task or thread and return its cancelled status and link. "
            "Identify it by taskId or threadId."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "taskId": {
                    "type": "string",
                    "description": "Delegated task id returned by delegate_task.",
                },
                "threadId": {
                    "type": "string",
                    "description": "Thread id to cancel, as an alternative to taskId.",
                },
            },
            "anyOf": [{"required": ["taskId"]}, {"required": ["threadId"]}],
            "additionalProperties": True,
        },
    },
    {
        "name": "t3_thread_launch",
        "description": (
            "Launch a new top-level T3 thread and return its threadId, runId, link, branch, and worktreePath. "
            "Set modelSelection.instanceId to an approved worker and modelSelection.model to its model, as "
            "orchestrator_capabilities reports them; use workspaceStrategy to request a worktree and choose its "
            "branch and base ref."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "projectId": {
                    "type": "string",
                    "description": "Optional T3 project id or path; defaults to the current project.",
                },
                "title": {
                    "type": "string",
                    "description": "Optional title for the new thread.",
                },
                "prompt": {
                    "type": "string",
                    "description": "Self-contained initial prompt carrying the thread's brief.",
                },
                "message": {
                    "type": "string",
                    "description": "Alias for prompt accepted by this server.",
                },
                "modelSelection": {
                    "type": "object",
                    "description": "Provider and model that run the new thread.",
                    "properties": {
                        "instanceId": {
                            "type": "string",
                            "description": "T3 provider instance id, e.g. 'codex'.",
                        },
                        "provider": {
                            "type": "string",
                            "description": "Provider id, e.g. 'codex'; accepted as an alias for instanceId.",
                        },
                        "model": {
                            "type": "string",
                            "description": "Model id to run, e.g. 'gpt-6.3-astra'.",
                        },
                        "options": {
                            "type": "object",
                            "description": "Provider and model options, such as reasoning effort.",
                            "properties": {
                                "reasoningEffort": {"type": "string", "description": "Codex reasoning effort."},
                                "effort": {"type": "string", "description": "Reasoning effort for the model."},
                                "thought_level": {"type": "string", "description": "Antigravity thinking level."},
                            },
                            "additionalProperties": True,
                        },
                    },
                    "required": ["instanceId", "model"],
                    "additionalProperties": True,
                },
                "workspaceStrategy": {
                    "type": "object",
                    "description": "Where and how to create the thread's checkout.",
                    "properties": {
                        "type": {
                            "type": "string",
                            "enum": ["shared", "worktree"],
                            "description": (
                                "Use 'worktree' for a separate checkout, or 'shared' for the project checkout."
                            ),
                        },
                        "branch": {
                            "type": "string",
                            "description": "Branch name to create or use in the worktree.",
                        },
                        "baseRef": {
                            "type": "string",
                            "description": "Base ref for the worktree, e.g. 'origin/main'.",
                        },
                        "startFromOrigin": {
                            "type": "boolean",
                            "description": "Whether an independent worktree starts from the fetched origin branch.",
                        },
                    },
                    "required": ["type"],
                    "additionalProperties": True,
                },
            },
            "required": ["prompt", "modelSelection"],
            "additionalProperties": True,
        },
    },
    {
        "name": "t3_thread_send",
        "description": (
            "Send a follow-up prompt to a delegate_task child thread and return the new runId to wait for. "
            "Only threadIds starting with thread:delegated-task: are accepted."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "threadId": {
                    "type": "string",
                    "description": "Child thread id returned by delegate_task.",
                },
                "message": {
                    "type": "string",
                    "description": "Follow-up prompt to deliver to the child thread.",
                },
                "prompt": {
                    "type": "string",
                    "description": "Alias for message accepted by this server.",
                },
            },
            "required": ["threadId"],
            "anyOf": [{"required": ["message"]}, {"required": ["prompt"]}],
            "additionalProperties": True,
        },
    },
    {
        "name": "t3_thread_read",
        "description": (
            "Read a T3 thread's status, latest run, link, branch, worktreePath, reply, and messages. "
            "Identify it by threadId or taskId."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "threadId": {
                    "type": "string",
                    "description": "Thread id to read.",
                },
                "taskId": {
                    "type": "string",
                    "description": "Task id of the thread to read, as an alternative to threadId.",
                },
            },
            "anyOf": [{"required": ["threadId"]}, {"required": ["taskId"]}],
            "additionalProperties": True,
        },
    },
    {
        "name": "t3_thread_wait",
        "description": (
            "Wait for a recorded run to finish and return its status, link, branch, worktreePath, and reply. "
            "Pass the runId returned by a start or send call together with its threadId."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "threadId": {
                    "type": "string",
                    "description": "Thread id that owns the run.",
                },
                "runId": {
                    "type": "string",
                    "description": "Recorded runId returned by delegate_task, t3_thread_launch, or t3_thread_send.",
                },
                "timeoutMs": {
                    "type": "integer",
                    "description": "Optional maximum wait in milliseconds.",
                },
            },
            "required": ["runId"],
            "additionalProperties": True,
        },
    },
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
