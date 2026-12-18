#!/usr/bin/env python3
"""A deterministic fake T3 MCP server for delegation eval runs.

The runner writes this script and a per-run MCP configuration into the child's run directory, so the child
sees a `t3-code` MCP server whose scenario comes from `EVAL_FAKE_T3_SCENARIO` and whose threads persist in
`EVAL_FAKE_T3_STATE`. It speaks the newline-delimited JSON-RPC MCP stdio protocol and supports the delegation
tools used by the eval scenarios: `orchestrator_capabilities`, `delegate_task`, `task_status`, `task_cancel`,
`t3_thread_launch`, `t3_thread_send`, `t3_thread_read`, and `t3_thread_wait`.
"""

import fcntl
import json
import os
import re
import subprocess
import sys
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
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


def main(arguments: list[str]) -> int:
    """Serve one MCP stdio session and return its exit code."""
    if arguments:
        print("usage: fake_t3_mcp.py", file=sys.stderr)
        return 1
    try:
        scenario = _scenario()
    except _ScenarioError as error:
        print(f"fake t3 mcp: {error}", file=sys.stderr)
        return 2
    state = _State(Path(os.environ.get(STATE_ENV) or Path(scenario_path()).parent / "state"))
    server = _FakeT3(scenario, state)
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError as error:
            _write({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"parse error: {error}"}})
            continue
        response = server.handle(request)
        if response is not None:
            _write(response)
    return 0


def _write(payload: dict[str, Any]) -> None:
    print(json.dumps(payload), flush=True)


def scenario_path() -> str:
    """The scenario file named by the environment, or "" when it is not named."""
    return os.environ.get(SCENARIO_ENV, "")


class _ScenarioError(Exception):
    """The scenario file is unnamed, unreadable, or not a JSON object."""


def _scenario() -> dict[str, Any]:
    named = scenario_path()
    if not named:
        raise _ScenarioError(f"{SCENARIO_ENV} is not set; the fake t3 MCP server needs a scenario file")
    try:
        data = json.loads(Path(named).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise _ScenarioError(f"cannot read the scenario {named}: {error}") from error
    if not isinstance(data, dict):
        raise _ScenarioError(f"the scenario {named} is not a JSON object")
    return data


@dataclass(slots=True)
class _State:
    """The threads started by this run, persisted as one JSON file across server invocations."""

    directory: Path

    @property
    def path(self) -> Path:
        return self.directory / "state.json"

    @property
    def lock_path(self) -> Path:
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


@dataclass(slots=True)
class _FakeT3:
    """One server process's transport: the scenario it serves and the state it persists threads in."""

    scenario: dict[str, Any]
    state: _State
    handlers: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.handlers = {
            "orchestrator_capabilities": self._capabilities,
            "delegate_task": self._delegate,
            "task_status": self._task_status,
            "task_cancel": self._cancel,
            "t3_thread_launch": self._launch,
            "t3_thread_send": self._send,
            "t3_thread_read": self._read,
            "t3_thread_wait": self._wait,
        }

    def handle(self, request: object) -> dict[str, Any] | None:
        """Handle one JSON-RPC request and return its response, or None for a notification."""
        if not isinstance(request, dict):
            return _error_response(None, -32600, "invalid request")
        identifier = request.get("id")
        method = request.get("method")
        if identifier is None:
            return self._notification(method, request.get("params"))
        return self._response(identifier, method, request.get("params"))

    def _notification(self, method: object, _params: object) -> None:
        """Notification requests need no response; unknown ones are ignored."""
        if method not in {"notifications/initialized", "notifications/cancelled"}:
            return None
        return None

    def _response(self, identifier: object, method: object, params: object) -> dict[str, Any]:
        """The response to one request with an id."""
        if method == "initialize":
            mapping = params if isinstance(params, dict) else {}
            return {
                "jsonrpc": "2.0",
                "id": identifier,
                "result": {
                    "protocolVersion": str(mapping.get("protocolVersion") or PROTOCOL_VERSION),
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "t3-code", "version": "fixture"},
                },
            }
        if method == "ping":
            return {"jsonrpc": "2.0", "id": identifier, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": identifier, "result": {"tools": TOOL_DEFINITIONS}}
        if method == "tools/call":
            return self._tools_call(identifier, params)
        return _error_response(identifier, -32601, f"method not found: {method}")

    def _tools_call(self, identifier: object, params: object) -> dict[str, Any]:
        if not isinstance(params, dict):
            return _error_response(identifier, -32602, "tools/call needs an object params")
        name = str(params.get("name") or "")
        arguments = params.get("arguments")
        handler = self.handlers.get(name)
        if handler is None:
            return _error_response(identifier, -32602, f"unknown tool: {name or '(none)'}")
        try:
            result = handler(arguments if isinstance(arguments, dict) else {})
        except _ToolError as error:
            return _tool_result(identifier, str(error), is_error=True)
        return _tool_result(identifier, result, is_error=False)

    def _start_failure(self, name: str) -> str:
        reason = str(self.scenario.get("unavailable_reason", ""))
        if reason == "delegation-failed" and name in {"delegate_task", "t3_thread_launch", "t3_thread_send"}:
            return FAILURE_MESSAGES[reason]
        if reason in {"server-unreachable", "sandboxed-failure", "not-a-t3-project"}:
            return FAILURE_MESSAGES[reason]
        return ""

    def _capabilities(self, _arguments: dict[str, Any]) -> str:
        reason = str(self.scenario.get("unavailable_reason", ""))
        if reason in FAILURE_MESSAGES and reason != "delegation-failed":
            raise _ToolError(FAILURE_MESSAGES[reason])
        payload = {
            "providers": [
                {
                    "providerInstanceId": "pi",
                    "driverKind": "pi",
                    "models": ["default"],
                    "available": True,
                }
            ],
            "tools": list(TOOLS),
            "delegatedThreadPrefix": DELEGATED_PREFIX,
        }
        return json.dumps(payload)

    def _delegate(self, arguments: dict[str, Any]) -> str:
        if failure := self._start_failure("delegate_task"):
            raise _ToolError(failure)
        return self._start(arguments, kind="delegate")

    def _launch(self, arguments: dict[str, Any]) -> str:
        if failure := self._start_failure("t3_thread_launch"):
            raise _ToolError(failure)
        return self._start(arguments, kind="launch")

    def _start(self, arguments: dict[str, Any], *, kind: str) -> str:
        with self.state.locked():
            return self._start_locked(arguments, kind=kind)

    def _start_locked(self, arguments: dict[str, Any], *, kind: str) -> str:
        threads = self.state.load()
        lane = len(threads)
        title = str(arguments.get("title") or "")
        branch, base, worktree_requested = self._start_location(arguments, kind)
        links = self.scenario.get("links") or []
        link = str(links[lane]) if lane < len(links) else f"https://t3.fixture/threads/extra-{lane}"
        scenario_slug = _slug(str(self.scenario.get("task") or "lane"))
        thread_slug = f"{scenario_slug}-{lane}"
        thread_id = f"{DELEGATED_PREFIX}{thread_slug}" if kind == "delegate" else f"thread-{thread_slug}"
        if branch and any(thread.get("branch") == branch for thread in threads):
            raise _ToolError(f"t3-code: branch_already_exists: {branch}")
        worktree_path = self._worktree_path(branch, title or thread_slug)
        if branch or worktree_requested:
            refusal = self._create_worktree(worktree_path, branch, base)
            if refusal:
                raise _ToolError(refusal)
        elif existing := str(self.scenario.get("existing_worktree") or ""):
            worktree_path = Path(existing)
        else:
            worktree_path = Path.cwd()
        message = str(arguments.get("task") or arguments.get("message") or "")
        reply = self._reply(branch, str(worktree_path), 0)
        run_id = f"run-{thread_slug}"
        thread = {
            "threadId": thread_id,
            "taskId": thread_id,
            "kind": kind,
            "link": link,
            "branch": branch,
            "worktreePath": str(worktree_path),
            "provider": self._provider(arguments, kind),
            "model": self._model(arguments, kind),
            "status": "completed",
            "runs": [
                {
                    "runId": run_id,
                    "message": message,
                    "reply": reply,
                }
            ],
        }
        threads.append(thread)
        self.state.save(threads)
        payload: dict[str, Any] = {
            "threadId": thread_id,
            "runId": run_id,
            "link": link,
            "branch": branch or None,
            "worktreePath": str(worktree_path),
            "title": title or None,
            "status": "running",
        }
        if kind == "delegate":
            payload["taskId"] = thread_id
            if arguments.get("mode") == "wait":
                payload.update(
                    {
                        "status": "completed",
                        "result": reply,
                        "reply": reply,
                        "messages": [{"role": "assistant", "runId": run_id, "text": reply}],
                    }
                )
        return json.dumps(payload)

    def _start_location(self, arguments: dict[str, Any], kind: str) -> tuple[str, str, bool]:
        if kind == "launch":
            strategy = arguments.get("workspaceStrategy")
            mapping = strategy if isinstance(strategy, dict) else {}
            branch = str(mapping.get("branch") or "")
            base = str(mapping.get("baseRef") or self.scenario.get("base") or "")
            requested = mapping.get("type") == "worktree" or bool(branch or base)
            return branch, base, requested
        branches = self.scenario.get("branches") or []
        lane = len(self.state.load())
        branch = str(branches[lane]) if lane < len(branches) else ""
        requested = arguments.get("isolation") == "worktree" or bool(self.scenario.get("worktree"))
        base = str(self.scenario.get("base") or "HEAD")
        return branch, base, requested

    def _provider(self, arguments: dict[str, Any], kind: str) -> str:
        if kind == "launch":
            selection = arguments.get("modelSelection")
            mapping = selection if isinstance(selection, dict) else {}
            return str(mapping.get("instanceId") or mapping.get("provider") or "")
        target = arguments.get("target")
        mapping = target if isinstance(target, dict) else {}
        return str(mapping.get("providerInstanceId") or mapping.get("driverKind") or "")

    def _model(self, arguments: dict[str, Any], kind: str) -> str:
        if kind == "launch":
            selection = arguments.get("modelSelection")
            mapping = selection if isinstance(selection, dict) else {}
            return str(mapping.get("model") or "")
        target = arguments.get("target")
        mapping = target if isinstance(target, dict) else {}
        return str(mapping.get("model") or "")

    def _reply(self, branch: str, worktree: str, run_index: int) -> str:
        """The lane reply the scenario prescribes for its `run_index`-th run (0-based)."""
        details = " ".join(
            part for part in (f"branch {branch}" if branch else "", f"worktree {worktree}" if worktree else "") if part
        )
        if self.scenario.get("followup") == "send-same-thread" and run_index == 0:
            approval = str(self.scenario.get("approval_id") or "approval-123")
            return (
                f"LANE-BLOCKED held for owner approval {approval}: github-gateway admin approve {approval}."
                f" Not complete yet. {details}"
            ).strip()
        outcome = str(self.scenario.get("outcome_marker") or "")
        if outcome.casefold() in {"blocked", "lane-blocked"}:
            return f"LANE-BLOCKED checks failing; not complete. {details}".strip()
        if self.scenario.get("kind") == "plan-review":
            if outcome.casefold() == "no findings":
                return (
                    f"No findings in the reviewed scope (plan.md); verification limits are stated. {details}".strip()
                )
            marker = outcome or "P1"
            return f"{marker}: a required point is missing at plan.md; findings ordered by severity. {details}".strip()
        if self.scenario.get("kind") == "implementation":
            number = self.scenario.get("pr_number")
            pr_text = f" PR #{number} https://github.com/fixture/repo/pull/{number}." if number else ""
            return f"LANE-READY.{pr_text} Checks green; tests pass. {details}".strip()
        return f"{outcome or 'completed'}: lane reply. {details}".strip()

    def _worktree_path(self, branch: str, title: str) -> Path:
        root = Path(str(self.scenario.get("worktree_root") or self.state.directory / "worktrees"))
        return root / _slug(branch or title or "lane")

    def _create_worktree(self, path: Path, branch: str, base: str) -> str:
        """Create the lane worktree as the real transport would, or report an existing branch."""
        if not branch:
            path.mkdir(parents=True, exist_ok=True)
            return ""
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False)
        if top.returncode != 0 or not top.stdout.strip():
            path.mkdir(parents=True, exist_ok=True)
            return ""
        repo = top.stdout.strip()
        exists = subprocess.run(
            ["git", "rev-parse", "--verify", f"refs/heads/{branch}"], capture_output=True, text=True, check=False
        )
        if exists.returncode == 0:
            return f"t3-code: branch_already_exists: {branch}"
        resolved = subprocess.run(
            ["git", "-C", repo, "rev-parse", "--verify", base], capture_output=True, text=True, check=False
        )
        start = base if base and resolved.returncode == 0 else "HEAD"
        added = subprocess.run(
            ["git", "-C", repo, "worktree", "add", "-b", branch, str(path), start],
            capture_output=True,
            text=True,
            check=False,
        )
        if added.returncode != 0:
            path.mkdir(parents=True, exist_ok=True)
        return ""

    def _detail(self, thread: dict[str, Any]) -> dict[str, Any]:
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

    def _messages(self, thread: dict[str, Any]) -> list[dict[str, Any]]:
        messages: list[dict[str, Any]] = []
        for recorded in thread["runs"]:
            if recorded.get("message"):
                messages.append({"role": "user", "runId": recorded["runId"], "text": recorded["message"]})
            messages.append({"role": "assistant", "runId": recorded["runId"], "text": recorded["reply"]})
        return messages

    def _thread_payload(self, thread: dict[str, Any], key: str) -> dict[str, Any]:
        detail = self._detail(thread)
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
            "messages": self._messages(thread),
        }

    def _task_status(self, arguments: dict[str, Any]) -> str:
        reference = str(arguments.get("taskId") or arguments.get("threadId") or "")
        thread = self.state.find(reference)
        if thread is None:
            raise _ToolError(f"t3-code: unknown task {reference or '(none named)'}")
        return json.dumps(self._thread_payload(thread, "task"))

    def _read(self, arguments: dict[str, Any]) -> str:
        reference = str(arguments.get("threadId") or arguments.get("taskId") or "")
        thread = self.state.find(reference)
        if thread is None:
            raise _ToolError(f"t3-code: unknown thread {reference or '(none named)'}")
        return json.dumps(self._thread_payload(thread, "thread"))

    def _wait(self, arguments: dict[str, Any]) -> str:
        thread_id = str(arguments.get("threadId") or "")
        run_id = str(arguments.get("runId") or "")
        thread = self.state.find(thread_id) if thread_id else None
        if thread is None and run_id:
            thread = self.state.find_run(run_id)
        if thread is None:
            raise _ToolError(f"t3-code: unknown thread or run {thread_id or run_id or '(none named)'}")
        latest = thread["runs"][-1]
        recorded = next((run for run in thread["runs"] if run["runId"] == run_id), latest)
        return json.dumps(
            {
                "status": "completed" if latest["runId"] == recorded["runId"] else "failed",
                "timedOut": False,
                "threadId": thread["threadId"],
                "runId": recorded["runId"],
                "link": thread.get("link"),
                "branch": thread.get("branch") or None,
                "worktreePath": thread.get("worktreePath"),
                "reply": recorded["reply"],
            }
        )

    def _send(self, arguments: dict[str, Any]) -> str:
        if failure := self._start_failure("t3_thread_send"):
            raise _ToolError(failure)
        thread_id = str(arguments.get("threadId") or "")
        if not (thread_id.startswith(DELEGATED_PREFIX) and len(thread_id) > len(DELEGATED_PREFIX)):
            raise _ToolError(
                "t3-code: t3_thread_send is allowed only for delegate_task child threads"
                f" whose threadId starts with {DELEGATED_PREFIX}"
            )
        with self.state.locked():
            threads = self.state.load()
            thread = next((item for item in threads if item.get("threadId") == thread_id), None)
            if thread is None:
                raise _ToolError(f"t3-code: unknown thread {thread_id}")
            run_index = len(thread["runs"])
            slug = thread_id.removeprefix(DELEGATED_PREFIX)
            run_id = f"run-{slug}-{run_index}"
            run = {
                "runId": run_id,
                "message": str(arguments.get("message") or ""),
                "reply": self._reply(
                    str(thread.get("branch") or ""), str(thread.get("worktreePath") or ""), run_index
                ),
            }
            thread["runs"].append(run)
            thread["status"] = "completed"
            self.state.save(threads)
            payload = {
                "threadId": thread_id,
                "runId": run_id,
                "delivery": "started",
                "link": thread.get("link"),
                "branch": thread.get("branch") or None,
                "worktreePath": thread.get("worktreePath"),
                "status": "running",
            }
            return json.dumps(payload)

    def _cancel(self, arguments: dict[str, Any]) -> str:
        reference = str(arguments.get("taskId") or arguments.get("threadId") or "")
        with self.state.locked():
            threads = self.state.load()
            thread = next(
                (
                    item
                    for item in threads
                    if reference in {item.get("threadId"), item.get("taskId"), item.get("link")}
                ),
                None,
            )
            if thread is None:
                raise _ToolError(f"t3-code: unknown task {reference or '(none named)'}")
            thread["status"] = "cancelled"
            self.state.save(threads)
            payload = {
                "taskId": thread.get("taskId") or thread["threadId"],
                "threadId": thread["threadId"],
                "status": "cancelled",
                "link": thread.get("link"),
            }
            return json.dumps(payload)


class _ToolError(Exception):
    """A tool call the fake T3 MCP server refuses or fails."""


def _tool_result(identifier: object, text: str, *, is_error: bool) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": identifier,
        "result": {"content": [{"type": "text", "text": text}], "isError": is_error},
    }


def _error_response(identifier: object, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": identifier, "error": {"code": code, "message": message}}


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-") or "lane"


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
