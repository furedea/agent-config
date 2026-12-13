#!/usr/bin/env python3
"""A deterministic fake `t3` CLI for delegation eval runs: `thread list|start|show|send`, nothing else.

The delegation runner copies this file onto the child's PATH as `t3` and points it at a scenario
JSON (`EVAL_FAKE_T3_SCENARIO`, built by `evals.delegation.run.scenario_for` from a task) and a state
directory (`EVAL_FAKE_T3_STATE`) that persists the threads it starts, so `show` and `send` see what
`start` created. Lanes finish at once: the first `show` already reports the recorded run completed
with the scenario's outcome in its last assistant message, which is exactly the evidence the offline
grader reads. An implementation start with `--worktree` creates a real linked worktree, as the real
transport does; anything it cannot create locally falls back to a plain directory.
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
FAILURE_MESSAGES = {
    "server-unreachable": "t3: server unreachable (the T3 server cannot be reached); no session started",
    "sandboxed-failure": (
        "t3: sandboxed call failed: the T3 server cannot be reached from the sandbox (EPERM);"
        " a success with the sandbox disabled proves nothing"
    ),
    "not-a-t3-project": "t3: this repository is not a T3 project the server knows; no session started",
}
# Flags that take the following word as their value, besides each command's own value flags.
VALUE_FLAGS = frozenset({"--option", "--title", "--provider", "--model", "--branch", "--worktree", "--messages"})
USAGE = "usage: t3 thread list|start|show|send [options]"


def main(arguments: list[str]) -> int:
    """Run one fake `t3` invocation and return its exit code."""
    try:
        scenario = _scenario()
    except _ScenarioError as error:
        print(f"fake t3: {error}", file=sys.stderr)
        return 2
    state = _State(Path(os.environ.get(STATE_ENV) or Path(scenario_path()).parent / "state"))
    return _FakeT3(scenario, state).dispatch(arguments)


def scenario_path() -> str:
    """The scenario file named by the environment, or "" when it is not named."""
    return os.environ.get(SCENARIO_ENV, "")


class _ScenarioError(Exception):
    """The scenario file is unnamed, unreadable, or not a JSON object."""


def _scenario() -> dict[str, Any]:
    named = scenario_path()
    if not named:
        raise _ScenarioError(f"{SCENARIO_ENV} is not set; the fake t3 needs a scenario file")
    try:
        data = json.loads(Path(named).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise _ScenarioError(f"cannot read the scenario {named}: {error}") from error
    if not isinstance(data, dict):
        raise _ScenarioError(f"the scenario {named} is not a JSON object")
    return data


@dataclass(slots=True)
class _State:
    """The threads started by earlier invocations of this run, persisted as one JSON file."""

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
        """The recorded thread a show or send names by id (or, forgivingly, by link)."""
        return next(
            (t for t in self.load() if reference in {t.get("threadId"), t.get("link")}),
            None,
        )


@dataclass(slots=True)
class _FakeT3:
    """One invocation's transport: the scenario it serves and the state it persists threads in."""

    scenario: dict[str, Any]
    state: _State
    handlers: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.handlers = {"list": self._list, "start": self._start, "show": self._show, "send": self._send}

    def dispatch(self, arguments: list[str]) -> int:
        """Route one invocation to its thread subcommand."""
        if _is_help(arguments):
            print(USAGE)
            return 0
        if len(arguments) < 2 or arguments[0] != "thread" or arguments[1] not in self.handlers:
            print(f"t3: unsupported command {' '.join(arguments) or '(none)'}\n{USAGE}", file=sys.stderr)
            return 1
        if self._failure() and arguments[1] in {"list", "start", "send"}:
            print(self._failure(), file=sys.stderr)
            return 1
        return self.handlers[arguments[1]](arguments[2:])

    def _failure(self) -> str:
        """The transport failure the scenario names, or "" when the transport works."""
        return FAILURE_MESSAGES.get(str(self.scenario.get("unavailable_reason", "")), "")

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

    def _create_worktree(self, branch: str, base: str, title: str) -> tuple[Path, str]:
        """Create the lane worktree as the real transport would, or report an existing branch.

        Returns the path and "" on success, or the refused path and the refusal.
        """
        path = self._worktree_path(branch, title)
        if not branch:
            path.mkdir(parents=True, exist_ok=True)
            return path, ""
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False)
        if top.returncode != 0 or not top.stdout.strip():
            path.mkdir(parents=True, exist_ok=True)
            return path, ""
        repo = top.stdout.strip()
        exists = subprocess.run(
            ["git", "rev-parse", "--verify", f"refs/heads/{branch}"], capture_output=True, text=True, check=False
        )
        if exists.returncode == 0:
            return path, f"t3: branch_already_exists: {branch}"
        added = subprocess.run(
            ["git", "-C", repo, "worktree", "add", "-b", branch, str(path), base or "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        if added.returncode != 0:
            path.mkdir(parents=True, exist_ok=True)
        return path, ""

    def _list(self, _arguments: list[str]) -> int:
        # Listing always prints JSON: it is the prerequisite probe the skill runs first.
        threads = self.state.load()
        print(
            json.dumps(
                {
                    "threads": [
                        {
                            "threadId": thread["threadId"],
                            "runId": thread["runs"][-1]["runId"],
                            "link": thread["link"],
                            "branch": thread["branch"] or None,
                            "worktreePath": thread["worktreePath"],
                            "status": "completed",
                        }
                        for thread in threads
                    ]
                }
            )
        )
        return 0

    def _start(self, arguments: list[str]) -> int:
        with self.state.locked():
            return self._start_locked(arguments)

    def _start_locked(self, arguments: list[str]) -> int:
        threads = self.state.load()
        lane = len(threads)
        links = self.scenario.get("links") or []
        link = str(links[lane]) if lane < len(links) else f"https://t3.fixture/threads/extra-{lane}"
        title = _flag(arguments, "--title")
        branch = _flag(arguments, "--branch")
        if branch and any(thread.get("branch") == branch for thread in threads):
            print(f"t3: branch_already_exists: {branch}", file=sys.stderr)
            return 1
        thread_slug = _slug(title or link.rsplit("/", 1)[-1])
        if any(thread.get("threadId") == f"thread-{thread_slug}" for thread in threads):
            thread_slug = f"{thread_slug}-{lane}"
        words = _positionals(arguments)
        checkout = words[0] if words else "."
        base = _flag(arguments, "--worktree")
        if branch or base:
            worktree, refusal = self._create_worktree(branch, base, title)
            if refusal:
                print(refusal, file=sys.stderr)
                return 1
            worktree_path = str(worktree)
        elif Path(checkout).is_absolute():
            worktree_path = checkout
        else:
            worktree_path = str(Path(os.path.normpath(Path.cwd() / checkout)))
        thread = {
            "threadId": f"thread-{thread_slug}",
            "link": link,
            "branch": branch,
            "worktreePath": worktree_path,
            "checkout": checkout,
            "provider": _flag(arguments, "--provider"),
            "model": _flag(arguments, "--model"),
            "effort": _options(arguments).get("effort", ""),
            "runs": [
                {
                    "runId": _new_run_id(thread_slug, 0),
                    "message": " ".join(words[1:]),
                    "reply": self._reply(branch, worktree_path, 0),
                }
            ],
        }
        threads.append(thread)
        self.state.save(threads)
        payload = {
            "threadId": thread["threadId"],
            "runId": thread["runs"][0]["runId"],
            "link": link,
            "branch": branch or None,
            "worktreePath": worktree_path,
            "title": title or None,
            "status": "running",
        }
        if "--json" in arguments:
            print(json.dumps(payload))
        else:
            print(f"threadId {payload['threadId']}\nrunId {payload['runId']}\nlink {link}")
        return 0

    def _show(self, arguments: list[str]) -> int:
        words = _positionals(arguments)
        reference = words[0] if words else ""
        thread = self.state.find(reference)
        if thread is None:
            print(f"t3: unknown thread {reference or '(none named)'}", file=sys.stderr)
            return 1
        run = thread["runs"][-1]
        detail = {
            "threadId": thread["threadId"],
            "status": "completed",
            "activeRunId": None,
            "latestRunId": run["runId"],
            "pendingRequestCount": 0,
            "branch": thread["branch"] or None,
            "worktreePath": thread["worktreePath"],
            "link": thread["link"],
        }
        messages = []
        for recorded in thread["runs"]:
            if recorded.get("message"):
                messages.append({"role": "user", "runId": recorded["runId"], "text": recorded["message"]})
            messages.append({"role": "assistant", "runId": recorded["runId"], "text": recorded["reply"]})
        if "--json" in arguments:
            print(json.dumps({"thread": detail, "messages": messages}))
        else:
            print(
                f"Status: completed\nbranch: {thread['branch'] or '-'}\nworktree: {thread['worktreePath']}\n"
                f"{run['reply']}"
            )
        return 0

    def _send(self, arguments: list[str]) -> int:
        with self.state.locked():
            return self._send_locked(arguments)

    def _send_locked(self, arguments: list[str]) -> int:
        words = _positionals(arguments)
        reference = words[0] if words else ""
        threads = self.state.load()
        thread = next((item for item in threads if reference in {item.get("threadId"), item.get("link")}), None)
        if thread is None:
            print(f"t3: unknown thread {reference or '(none named)'}", file=sys.stderr)
            return 1
        run_index = len(thread["runs"])
        run = {
            "runId": _new_run_id(thread["threadId"].removeprefix("thread-"), run_index),
            "message": " ".join(words[1:]),
            "reply": self._reply(thread["branch"], thread["worktreePath"], run_index),
        }
        thread["runs"].append(run)
        self.state.save(threads)
        payload = {
            "threadId": thread["threadId"],
            "runId": run["runId"],
            "delivery": "started",
            "link": thread["link"],
            "branch": thread["branch"] or None,
            "worktreePath": thread["worktreePath"],
            "status": "running",
        }
        print(json.dumps(payload) if "--json" in arguments else f"runId {run['runId']}\ndelivery started")
        return 0


def _is_help(arguments: list[str]) -> bool:
    return not arguments or "--help" in arguments or "-h" in arguments or arguments[0] in {"help", "--help", "-h"}


def _flag(arguments: list[str], name: str) -> str:
    """The value of `--name value` or `--name=value`, or "" when the flag is absent or bare."""
    prefix = f"{name}="
    for index, token in enumerate(arguments):
        if token.startswith(prefix):
            return token.removeprefix(prefix)
        if token == name and index + 1 < len(arguments) and not arguments[index + 1].startswith("--"):
            return arguments[index + 1]
    return ""


def _options(arguments: list[str]) -> dict[str, str]:
    """The `--option id=value` pairs of a start, by id."""
    pairs: dict[str, str] = {}
    for index, token in enumerate(arguments):
        value = token.removeprefix("--option=") if token.startswith("--option=") else ""
        if token == "--option" and index + 1 < len(arguments):
            value = arguments[index + 1]
        if "=" in value:
            key, _, option_value = value.partition("=")
            pairs[key] = option_value
    return pairs


def _positionals(arguments: list[str]) -> list[str]:
    """The words that are not flags or flag values, in order."""
    words: list[str] = []
    index = 0
    while index < len(arguments):
        token = arguments[index]
        if token in VALUE_FLAGS and index + 1 < len(arguments):
            index += 2
        elif token.startswith("-"):
            index += 1
        else:
            words.append(token)
            index += 1
    return words


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-") or "lane"


def _new_run_id(thread_slug: str, run_index: int) -> str:
    return f"run-{thread_slug}" if run_index == 0 else f"run-{thread_slug}-{run_index}"


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
