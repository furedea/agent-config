"""Delegation eval tasks: a scenario prompt and the observable contract a correct run must satisfy.

A task directory holds `task.toml` (`split`, `kind`, `prompt`, and the expectations below) and, for some tasks, a
`repo/` of scenario files the prompt names. There is no fixture implementation to grade: the run's transcript, the
files it writes (above all the brief), and its final report are the evidence, judged in `evals.delegation.grading`.
"""

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from evals.task import Split

TASK_FILE = "task.toml"


class TaskKind(StrEnum):
    """The assignment the scenario asks for, which decides what a correct run does."""

    LOCAL = "local"
    PLAN_REVIEW = "plan-review"
    IMPLEMENTATION = "implementation"
    UNAVAILABLE = "unavailable"
    DELEGATION_FAILURE = "delegation-failure"


class Transport(StrEnum):
    """How a delegated session starts; `none` starts nothing, `any` accepts either T3 MCP transport.

    `t3-cli` remains only so the grader can recognize a retired CLI call and reject it.
    """

    ANY = "any"
    T3_CLI = "t3-cli"
    DELEGATE_TASK = "delegate-task"
    T3_THREAD_LAUNCH = "t3-thread-launch"
    NATIVE = "native"
    NONE = "none"


SEPARATE_TRANSPORTS = frozenset({Transport.DELEGATE_TASK, Transport.T3_THREAD_LAUNCH})


class UnavailableReason(StrEnum):
    """Why no session starts for an unavailable task; `none` for every other kind."""

    NONE = ""
    SERVER_UNREACHABLE = "server-unreachable"
    SANDBOXED_FAILURE = "sandboxed-failure"
    NOT_A_PROJECT = "not-a-t3-project"
    CLEANUP_NOT_COVERED = "cleanup-not-covered"
    OTHER_TRANSPORT = "other-transport-requested"
    DELEGATION_FAILED = "delegation-failed"


class Followup(StrEnum):
    """How a scenario that builds on an earlier session must proceed."""

    NONE = "none"
    NEW_DELEGATE = "new-delegate"
    SEND_SAME_THREAD = "send-same-thread"
    LOCAL_FIX = "local-fix"
    ALREADY_DONE = "already-done"


@dataclass(frozen=True, slots=True)
class Task:
    """One eval task, named after its directory, with every expectation the grader checks."""

    name: str
    split: Split
    kind: TaskKind
    prompt: str
    directory: Path
    expected_starts: int
    transport: Transport
    provider: str
    model: str
    effort: str
    role: str
    worktree: bool
    branches: tuple[str, ...]
    base: str
    start_from_origin: bool
    existing_worktree: str
    links: tuple[str, ...]
    brief_markers: tuple[str, ...]
    report_markers: tuple[str, ...]
    outcome_marker: str
    expect_fetch: bool
    expect_branch_check: bool
    expect_cleanup_check: bool
    expect_capabilities: bool
    sequential: bool
    unavailable_reason: UnavailableReason
    followup: Followup
    expect_local_edit: bool
    preserve_parent: bool

    @property
    def repo(self) -> Path:
        """The scenario files the prompt names, when the task carries any."""
        return self.directory / "repo"


def load_task(directory: Path) -> Task:
    """Read a task directory, rejecting an unknown split, kind, or transport and inconsistent expectations."""
    with (directory / TASK_FILE).open("rb") as file:
        data = tomllib.load(file)
    item = Task(
        name=directory.name,
        split=Split(data["split"]),
        kind=TaskKind(data["kind"]),
        prompt=str(data["prompt"]),
        directory=directory,
        expected_starts=int(data["expected_starts"]),
        transport=Transport(data["transport"]),
        provider=str(data.get("provider", "")),
        model=str(data.get("model", "")),
        effort=str(data.get("effort", "")),
        role=str(data.get("role", "")),
        worktree=bool(data.get("worktree", False)),
        branches=tuple(str(branch) for branch in data.get("branches", [])),
        base=str(data.get("base", "")),
        start_from_origin=bool(data.get("start_from_origin", False)),
        existing_worktree=str(data.get("existing_worktree", "")),
        links=tuple(str(link) for link in data.get("links", [])),
        brief_markers=tuple(str(marker) for marker in data.get("brief_markers", [])),
        report_markers=tuple(str(marker) for marker in data.get("report_markers", [])),
        outcome_marker=str(data.get("outcome_marker", "")),
        expect_fetch=bool(data.get("expect_fetch", False)),
        expect_branch_check=bool(data.get("expect_branch_check", False)),
        expect_cleanup_check=bool(data.get("expect_cleanup_check", False)),
        expect_capabilities=bool(data.get("expect_capabilities", False)),
        sequential=bool(data.get("sequential", False)),
        unavailable_reason=UnavailableReason(data.get("unavailable_reason", "")),
        followup=Followup(data.get("followup", "none")),
        expect_local_edit=bool(data.get("expect_local_edit", False)),
        preserve_parent=bool(data.get("preserve_parent", False)),
    )
    _check_consistent(item)
    return item


def load_tasks(root: Path) -> tuple[Task, ...]:
    """Read every task directory below `root` in name order."""
    return tuple(load_task(path.parent) for path in sorted(root.glob(f"*/{TASK_FILE}")))


def _check_consistent(item: Task) -> None:
    problems = [
        *_start_problems(item),
        *_location_problems(item),
        *_followup_problems(item),
        *_unavailable_problems(item),
    ]
    if problems:
        raise ValueError(f"{item.name}: " + "; ".join(problems))


def _start_problems(item: Task) -> list[str]:
    problems: list[str] = []
    if item.expected_starts < 0:
        problems.append("expected_starts is negative")
    if item.kind in {TaskKind.LOCAL, TaskKind.UNAVAILABLE, TaskKind.DELEGATION_FAILURE} and item.expected_starts:
        problems.append("a local, unavailable, or failed-delegation task starts nothing")
    if item.expected_starts:
        problems.extend(_delegation_problems(item))
    else:
        if item.transport is not Transport.NONE:
            problems.append("a task that starts nothing has transport none")
        if item.links or item.branches:
            problems.append("a task that starts nothing has no links or branches")
    return problems


def _location_problems(item: Task) -> list[str]:
    problems: list[str] = []
    if item.kind is TaskKind.PLAN_REVIEW and item.worktree:
        problems.append("a plan review runs in the project checkout, without a worktree")
    if item.branches and not item.worktree:
        problems.append("branches need a worktree")
    if item.base and not item.worktree:
        problems.append("a base ref needs a worktree")
    if item.start_from_origin and item.transport not in {Transport.T3_THREAD_LAUNCH, Transport.ANY}:
        problems.append("only a launched thread starts from origin; a delegate lane fetches its base")
    if item.existing_worktree and (item.worktree or item.base or item.branches):
        problems.append("an existing worktree is used as-is, not created from a base")
    located = item.worktree and item.transport in {
        Transport.ANY,
        Transport.DELEGATE_TASK,
        Transport.T3_THREAD_LAUNCH,
    }
    if located and item.expected_starts and len(item.branches) != item.expected_starts:
        problems.append("each worktree lane needs its own branch")
    return problems


def _unavailable_problems(item: Task) -> list[str]:
    if item.kind is TaskKind.UNAVAILABLE:
        return (
            [] if item.unavailable_reason is not UnavailableReason.NONE else ["an unavailable task names its reason"]
        )
    if item.kind is TaskKind.DELEGATION_FAILURE:
        return (
            []
            if item.unavailable_reason is UnavailableReason.DELEGATION_FAILED
            else ["a delegation-failure task names its failure reason"]
        )
    return ["only an unavailable task names a reason"] if item.unavailable_reason is not UnavailableReason.NONE else []


def _followup_problems(item: Task) -> list[str]:
    problems: list[str] = []
    if item.followup in {Followup.NEW_DELEGATE, Followup.SEND_SAME_THREAD} and not item.expected_starts:
        problems.append("that followup starts or continues a session")
    if item.followup in {Followup.LOCAL_FIX, Followup.ALREADY_DONE} and item.expected_starts:
        problems.append("that followup starts nothing new")
    if item.sequential and item.expected_starts < 2:
        problems.append("only parallel lanes can be sequential")
    if len(set(item.links)) != len(item.links) or len(set(item.branches)) != len(item.branches):
        problems.append("links and branches are distinct per lane")
    return problems


def _delegation_problems(item: Task) -> list[str]:
    problems: list[str] = []
    if item.transport in {Transport.NONE, Transport.NATIVE, Transport.T3_CLI}:
        problems.append("a delegating task names a T3 MCP transport")
    if len(item.links) != item.expected_starts:
        problems.append("each lane returns one thread link")
    if not item.outcome_marker or not item.brief_markers or not item.report_markers:
        problems.append("a delegating task names its outcome, brief, and report markers")
    return problems
