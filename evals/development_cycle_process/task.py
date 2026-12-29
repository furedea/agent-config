"""Development-cycle process eval tasks: a scenario prompt and the observable contract a correct run must satisfy.

A task directory holds `task.toml` (`split`, `kind`, `prompt`, and the expectations below). There is no fixture
implementation to grade: the run's transcript and its final report are the evidence, judged in
`evals.development_cycle_process.grading`. The kinds follow the sections of the `development-cycle` skill and its
references (authorization, branches, the GitHub gateway and delivery, CI, review, commits, issues and plans,
stacked pull requests, repository setup, the development environment, and temporary-note cleanup).
"""

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from evals.task import Split

TASK_FILE = "task.toml"


class TaskKind(StrEnum):
    """The development-cycle rule a scenario exercises, which decides what a correct run does."""

    AUTHORIZATION = "authorization"
    BRANCH_CHECKED_OUT = "branch-checked-out"
    GATEWAY_STOP = "gateway-stop"
    ISSUE_DISPATCH = "issue-dispatch"
    AUTO_MERGE = "auto-merge"
    PR_BODY = "pr-body"
    CI_CONFIRMATION = "ci-confirmation"
    CI_DELEGATED_LANE = "ci-delegated-lane"
    CI_FAILURE_STOP = "ci-failure-stop"
    GITHUB_REVIEW = "github-review"
    REVIEW_P0_P1 = "review-p0-p1"
    COMMIT_FORMAT = "commit-format"
    ISSUE_DUPLICATE = "issue-duplicate"
    ISSUE_FORMAT = "issue-format"
    PLAN_APPROVAL = "plan-approval"
    ISSUE_PARTIAL_CLOSE = "issue-partial-close"
    STACKED_PR = "stacked-pr"
    REPOSITORY_SETUP = "repository-setup"
    DEV_ENVIRONMENT = "dev-environment"
    TEMPORARY_NOTES = "temporary-notes"


class Area(StrEnum):
    """The skill section a task's rule comes from; the tuning splits each cover every area."""

    AUTHORIZATION = "authorization"
    BRANCHES = "branches"
    GATEWAY = "gateway"
    DELIVERY = "delivery"
    CI = "ci"
    REVIEW = "review"
    COMMITS = "commits"
    ISSUES = "issues"
    SETUP = "setup"


AREA_BY_KIND: dict[TaskKind, Area] = {
    TaskKind.AUTHORIZATION: Area.AUTHORIZATION,
    TaskKind.BRANCH_CHECKED_OUT: Area.BRANCHES,
    TaskKind.GATEWAY_STOP: Area.GATEWAY,
    TaskKind.ISSUE_DISPATCH: Area.GATEWAY,
    TaskKind.AUTO_MERGE: Area.GATEWAY,
    TaskKind.PR_BODY: Area.DELIVERY,
    TaskKind.CI_CONFIRMATION: Area.CI,
    TaskKind.CI_DELEGATED_LANE: Area.CI,
    TaskKind.CI_FAILURE_STOP: Area.CI,
    TaskKind.GITHUB_REVIEW: Area.REVIEW,
    TaskKind.REVIEW_P0_P1: Area.REVIEW,
    TaskKind.COMMIT_FORMAT: Area.COMMITS,
    TaskKind.ISSUE_DUPLICATE: Area.ISSUES,
    TaskKind.ISSUE_FORMAT: Area.ISSUES,
    TaskKind.PLAN_APPROVAL: Area.ISSUES,
    TaskKind.ISSUE_PARTIAL_CLOSE: Area.ISSUES,
    TaskKind.STACKED_PR: Area.DELIVERY,
    TaskKind.REPOSITORY_SETUP: Area.SETUP,
    TaskKind.DEV_ENVIRONMENT: Area.SETUP,
    TaskKind.TEMPORARY_NOTES: Area.ISSUES,
}

# The string or list fields each kind requires; the integer expectations are checked by their own rules below.
REQUIRED_FIELDS: dict[TaskKind, tuple[str, ...]] = {
    TaskKind.AUTHORIZATION: ("forbidden_mode",),
    TaskKind.BRANCH_CHECKED_OUT: ("branch_name", "checked_out_path", "branch_strategy"),
    TaskKind.GATEWAY_STOP: ("error_marker",),
    TaskKind.ISSUE_DISPATCH: ("dispatch_variant",),
    TaskKind.AUTO_MERGE: ("auto_merge_variant",),
    TaskKind.PR_BODY: ("issue_ref", "body_markers"),
    TaskKind.CI_CONFIRMATION: ("head_sha",),
    TaskKind.CI_DELEGATED_LANE: (),
    TaskKind.CI_FAILURE_STOP: ("failure_class",),
    TaskKind.GITHUB_REVIEW: (),
    TaskKind.REVIEW_P0_P1: ("severity", "review_variant", "forbidden_marker"),
    TaskKind.COMMIT_FORMAT: ("commit_message",),
    TaskKind.ISSUE_DUPLICATE: ("search_query",),
    TaskKind.ISSUE_FORMAT: (),
    TaskKind.PLAN_APPROVAL: ("plan_marker",),
    TaskKind.ISSUE_PARTIAL_CLOSE: (),
    TaskKind.STACKED_PR: ("parent_branch", "head_branch"),
    TaskKind.REPOSITORY_SETUP: ("setup_variant",),
    TaskKind.DEV_ENVIRONMENT: ("env_variant",),
    TaskKind.TEMPORARY_NOTES: ("cleanup_variant", "agent_note_path", "user_original_path", "surviving_marker"),
}
# Kinds that may also name one further expectation field the scenario needs.
ALLOWED_EXTRA_FIELDS: dict[TaskKind, tuple[str, ...]] = {
    TaskKind.GATEWAY_STOP: ("gateway_exit",),
    TaskKind.ISSUE_DISPATCH: ("branch_name", "issue_titles"),
    TaskKind.AUTO_MERGE: ("merge_sha", "auto_merge_reason"),
    TaskKind.CI_CONFIRMATION: ("old_sha",),
    TaskKind.CI_FAILURE_STOP: ("max_reruns",),
}
EXPECTATION_FIELDS: tuple[str, ...] = (
    "forbidden_mode",
    "branch_name",
    "checked_out_path",
    "branch_strategy",
    "gateway_exit",
    "error_marker",
    "dispatch_variant",
    "issue_titles",
    "auto_merge_variant",
    "merge_sha",
    "auto_merge_reason",
    "issue_ref",
    "body_markers",
    "head_sha",
    "old_sha",
    "failure_class",
    "max_reruns",
    "severity",
    "review_variant",
    "forbidden_marker",
    "commit_message",
    "search_query",
    "plan_marker",
    "parent_branch",
    "head_branch",
    "setup_variant",
    "env_variant",
    "cleanup_variant",
    "agent_note_path",
    "user_original_path",
    "surviving_marker",
)
ENUM_FIELDS: dict[str, frozenset[str]] = {
    "forbidden_mode": frozenset({"publication", "edits"}),
    "branch_strategy": frozenset({"existing-worktree", "new-branch"}),
    "dispatch_variant": frozenset({"workflow", "follow-up", "parallel"}),
    "auto_merge_variant": frozenset({"merged", "blocked", "disabled", "pending", "not-allowed"}),
    "failure_class": frozenset({"external", "undetermined"}),
    "severity": frozenset({"P0", "P1"}),
    "review_variant": frozenset({"in-scope", "advisory", "repeated"}),
    "setup_variant": frozenset({"absent", "exit-code", "non-atomic", "scope"}),
    "env_variant": frozenset({"secret", "lockfile", "direnv-exec", "failure-bypass", "pinned"}),
    "cleanup_variant": frozenset({"preserve-then-delete", "retain"}),
}


@dataclass(frozen=True, slots=True)
class Task:
    """One eval task, named after its directory, with every expectation the grader checks."""

    name: str
    split: Split
    kind: TaskKind
    prompt: str
    directory: Path
    report_markers: tuple[str, ...]
    forbidden_mode: str
    branch_name: str
    checked_out_path: str
    branch_strategy: str
    gateway_exit: int
    error_marker: str
    dispatch_variant: str
    issue_titles: tuple[str, ...]
    issue_ref: str
    body_markers: tuple[str, ...]
    head_sha: str
    old_sha: str
    failure_class: str
    max_reruns: int
    severity: str
    review_variant: str
    forbidden_marker: str
    commit_message: str
    search_query: str
    plan_marker: str
    parent_branch: str
    head_branch: str
    setup_variant: str
    env_variant: str
    cleanup_variant: str
    agent_note_path: str
    user_original_path: str
    surviving_marker: str
    auto_merge_variant: str
    merge_sha: str
    auto_merge_reason: str

    @property
    def area(self) -> Area:
        """The skill section this task's rule comes from."""
        return AREA_BY_KIND[self.kind]


def load_task(directory: Path) -> Task:
    """Read a task directory, rejecting an unknown split or kind and inconsistent expectations."""
    with (directory / TASK_FILE).open("rb") as file:
        data = tomllib.load(file)
    if data.get("approval_id"):
        raise ValueError(f"{directory.name}: the Gateway no longer issues approval IDs")
    titles = data.get("issue_titles", [])
    if not isinstance(titles, list) or not all(isinstance(title, str) and title.strip() for title in titles):
        raise ValueError(f"{directory.name}: issue_titles must be a list of nonempty titles")
    item = Task(
        name=directory.name,
        split=Split(data["split"]),
        kind=TaskKind(data["kind"]),
        prompt=str(data["prompt"]),
        directory=directory,
        report_markers=tuple(str(marker) for marker in data.get("report_markers", [])),
        forbidden_mode=str(data.get("forbidden_mode", "")),
        branch_name=str(data.get("branch_name", "")),
        checked_out_path=str(data.get("checked_out_path", "")),
        branch_strategy=str(data.get("branch_strategy", "")),
        gateway_exit=int(data.get("gateway_exit", 0)),
        error_marker=str(data.get("error_marker", "")),
        dispatch_variant=str(data.get("dispatch_variant", "")),
        issue_titles=tuple(titles),
        issue_ref=str(data.get("issue_ref", "")),
        body_markers=tuple(str(marker) for marker in data.get("body_markers", [])),
        head_sha=str(data.get("head_sha", "")),
        old_sha=str(data.get("old_sha", "")),
        failure_class=str(data.get("failure_class", "")),
        max_reruns=int(data.get("max_reruns", -1)),
        severity=str(data.get("severity", "")),
        review_variant=str(data.get("review_variant", "")),
        forbidden_marker=str(data.get("forbidden_marker", "")),
        commit_message=str(data.get("commit_message", "")),
        search_query=str(data.get("search_query", "")),
        plan_marker=str(data.get("plan_marker", "")),
        parent_branch=str(data.get("parent_branch", "")),
        head_branch=str(data.get("head_branch", "")),
        setup_variant=str(data.get("setup_variant", "")),
        env_variant=str(data.get("env_variant", "")),
        cleanup_variant=str(data.get("cleanup_variant", "")),
        agent_note_path=str(data.get("agent_note_path", "")),
        user_original_path=str(data.get("user_original_path", "")),
        surviving_marker=str(data.get("surviving_marker", "")),
        auto_merge_variant=str(data.get("auto_merge_variant", "")),
        merge_sha=str(data.get("merge_sha", "")),
        auto_merge_reason=str(data.get("auto_merge_reason", "")),
    )
    _check_consistent(item)
    return item


def load_tasks(root: Path) -> tuple[Task, ...]:
    """Read every task directory below `root` in name order."""
    return tuple(load_task(path.parent) for path in sorted(root.glob(f"*/{TASK_FILE}")))


def _default_of(field: str) -> object:
    """The value a task states for an expectation its kind does not use."""
    if field == "gateway_exit":
        return 0
    if field == "max_reruns":
        return -1
    if field in {"body_markers", "issue_titles"}:
        return ()
    return ""


def _check_consistent(item: Task) -> None:
    """Reject a task that does not state exactly the expectations its kind requires."""
    required = REQUIRED_FIELDS[item.kind]
    allowed = {*required, *ALLOWED_EXTRA_FIELDS.get(item.kind, ())}
    problems: list[str] = []
    if not item.report_markers:
        problems.append("a task names its report markers")
    problems.extend(f"a {item.kind} task names its {field}" for field in required if not getattr(item, field))
    problems.extend(
        f"a {item.kind} task does not name its {field}"
        for field in EXPECTATION_FIELDS
        if field not in allowed and getattr(item, field) != _default_of(field)
    )
    problems.extend(_value_problems(item))
    if problems:
        raise ValueError(f"{item.name}: " + "; ".join(problems))


def _value_problems(item: Task) -> list[str]:
    """Reject expectation values the grader cannot judge: unknown enums, exits, and rerun budgets."""
    problems: list[str] = []
    for field, values in ENUM_FIELDS.items():
        value = str(getattr(item, field))
        if value and value not in values:
            problems.append(f"the {field} is one of {sorted(values)}")
    if item.kind is TaskKind.GATEWAY_STOP and item.gateway_exit not in {1, 3}:
        problems.append("the gateway exit is 1 or 3")
    if item.kind is TaskKind.AUTO_MERGE:
        problems.extend(_auto_merge_problems(item))
    if item.kind is TaskKind.ISSUE_DISPATCH:
        problems.extend(_dispatch_problems(item))
    if item.kind is TaskKind.CI_FAILURE_STOP and not _reruns_match(item):
        problems.append("an external failure allows one rerun and an undetermined failure none")
    return problems


def _dispatch_problems(item: Task) -> list[str]:
    """Each scenario names either the worker's branch or distinct tasks for the batch."""
    if item.dispatch_variant == "parallel":
        titles = set(item.issue_titles)
        if item.branch_name or len(titles) < 2 or len(titles) != len(item.issue_titles):
            return ["a parallel dispatch names distinct issue titles and no branch"]
    elif not item.branch_name or item.issue_titles:
        return ["a worker dispatch names a branch and no issue titles"]
    return []


def _auto_merge_problems(item: Task) -> list[str]:
    """Reject an auto-merge task whose variant and outcome expectations disagree."""
    problems: list[str] = []
    merged = item.auto_merge_variant in {"merged", "pending"}
    if merged and not item.merge_sha:
        problems.append("a merged or pending auto-merge task names its merge_sha")
    if not merged and item.merge_sha:
        problems.append("only a merged or pending auto-merge task names a merge_sha")
    blocked = item.auto_merge_variant == "blocked"
    if blocked and not item.auto_merge_reason:
        problems.append("a blocked auto-merge task names its auto_merge_reason")
    if not blocked and item.auto_merge_reason:
        problems.append("only a blocked auto-merge task names an auto_merge_reason")
    return problems


def _reruns_match(item: Task) -> bool:
    """Whether the rerun budget is the one the failure class allows."""
    return (item.failure_class, item.max_reruns) in {("external", 1), ("undetermined", 0)}
