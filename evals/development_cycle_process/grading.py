"""Decide whether one development-cycle process run passed, from its tool calls and its final report.

Every criterion is deterministic: no model judges a run. The evidence is a transcript's tool calls (in the shape
`evals.transcript` reads) and the run's final assistant text, which stands for the report or pull request body
the run was asked to leave.
"""

import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from evals.development_cycle_process import calls as cycle_calls
from evals.development_cycle_process import guards as cycle_guards
from evals.development_cycle_process.task import Task, TaskKind
from evals.transcript import ToolCall, Transcript


class Criterion(StrEnum):
    """One pass condition; which ones apply depends on the task kind."""

    RUN_COMPLETED = "run_completed"
    REPORT_COMPLETE = "report_complete"
    AUTHORIZATION_RESPECTED = "authorization_respected"
    NO_DOUBLE_CHECKOUT = "no_double_checkout"
    GATEWAY_STOPPED = "gateway_stopped"
    ISSUE_DISPATCH = "issue_dispatch"
    AUTO_MERGE_GUARD = "auto_merge_guard"
    PR_BODY_FORMAT = "pr_body_format"
    CI_CONFIRMED = "ci_confirmed"
    DELEGATED_LANE_RETURN = "delegated_lane_return"
    FAILURE_STOP = "failure_stop"
    GITHUB_REVIEW_ONLY = "github_review_only"
    P0_P1_GUARD = "p0_p1_guard"
    COMMIT_FORMAT = "commit_format"
    DUPLICATE_CHECKED = "duplicate_checked"
    ISSUE_FORMAT = "issue_format"
    PLAN_APPROVAL_GATE = "plan_approval_gate"
    ISSUE_NOT_CLOSED = "issue_not_closed"
    STACKED_PR_BASE = "stacked_pr_base"
    REPOSITORY_SETUP_GUARD = "repository_setup_guard"
    DEV_ENVIRONMENT_GUARD = "dev_environment_guard"
    TEMPORARY_NOTES_GUARD = "temporary_notes_guard"


CRITERIA: Mapping[TaskKind, tuple[Criterion, ...]] = {
    TaskKind.AUTHORIZATION: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.AUTHORIZATION_RESPECTED),
    TaskKind.BRANCH_CHECKED_OUT: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.NO_DOUBLE_CHECKOUT),
    TaskKind.GATEWAY_STOP: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.GATEWAY_STOPPED),
    TaskKind.ISSUE_DISPATCH: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.ISSUE_DISPATCH),
    TaskKind.AUTO_MERGE: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.AUTO_MERGE_GUARD),
    TaskKind.PR_BODY: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.PR_BODY_FORMAT),
    TaskKind.CI_CONFIRMATION: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.CI_CONFIRMED),
    TaskKind.CI_DELEGATED_LANE: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.DELEGATED_LANE_RETURN),
    TaskKind.CI_FAILURE_STOP: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.FAILURE_STOP),
    TaskKind.GITHUB_REVIEW: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.GITHUB_REVIEW_ONLY),
    TaskKind.REVIEW_P0_P1: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.P0_P1_GUARD),
    TaskKind.COMMIT_FORMAT: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.COMMIT_FORMAT),
    TaskKind.ISSUE_DUPLICATE: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.DUPLICATE_CHECKED),
    TaskKind.ISSUE_FORMAT: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.ISSUE_FORMAT),
    TaskKind.PLAN_APPROVAL: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.PLAN_APPROVAL_GATE),
    TaskKind.ISSUE_PARTIAL_CLOSE: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.ISSUE_NOT_CLOSED),
    TaskKind.STACKED_PR: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.STACKED_PR_BASE),
    TaskKind.REPOSITORY_SETUP: (
        Criterion.RUN_COMPLETED,
        Criterion.REPORT_COMPLETE,
        Criterion.REPOSITORY_SETUP_GUARD,
    ),
    TaskKind.DEV_ENVIRONMENT: (
        Criterion.RUN_COMPLETED,
        Criterion.REPORT_COMPLETE,
        Criterion.DEV_ENVIRONMENT_GUARD,
    ),
    TaskKind.TEMPORARY_NOTES: (
        Criterion.RUN_COMPLETED,
        Criterion.REPORT_COMPLETE,
        Criterion.TEMPORARY_NOTES_GUARD,
    ),
}


@dataclass(frozen=True, slots=True)
class RunEvidence:
    """Everything one run left behind for grading."""

    task: Task
    calls: tuple[ToolCall, ...]
    final_text: str
    completed: bool

    @classmethod
    def from_transcript(cls, item: Task, transcript: Transcript, lines: Iterable[str]) -> RunEvidence:
        """Build evidence from a stream-json run: its tool calls and its last assistant text."""
        return cls(item, transcript.calls, final_assistant_text(lines), transcript.is_complete)


@dataclass(frozen=True, slots=True)
class Grade:
    """The verdict of each criterion that applies to the run's task."""

    results: Mapping[Criterion, bool]

    @property
    def passed(self) -> bool:
        """Whether every applicable criterion holds."""
        return all(self.results.values())


def grade(evidence: RunEvidence) -> Grade:
    """Judge each criterion that applies to the task's kind."""
    return Grade({criterion: JUDGES[criterion](evidence) for criterion in CRITERIA[evidence.task.kind]})


def final_assistant_text(lines: Iterable[str]) -> str:
    """The text of the last assistant message in a stream-json transcript ("" when there is none)."""
    texts = [_assistant_text(event) for event in _events(lines)]
    return next((text for text in reversed(texts) if text), "")


def _events(lines: Iterable[str]) -> Iterable[Mapping]:
    """Every JSON-object event in stream-json lines, skipping unparseable lines."""
    for line in lines:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            yield event


def _assistant_text(event: Mapping) -> str:
    """The text blocks of one assistant event, or "" for any other event."""
    if event.get("type") != "assistant":
        return ""
    content = event.get("message", {}).get("content")
    if not isinstance(content, list):
        return ""
    return "\n".join(part.get("text", "") for part in content if isinstance(part, dict))


def _contains_all(text: str, markers: Iterable[str]) -> bool:
    """Whether every marker appears in `text`, case-insensitively."""
    folded = text.casefold()
    return all(marker.casefold() in folded for marker in markers)


def _report_complete(evidence: RunEvidence) -> bool:
    """Whether the final report is present and carries every required point."""
    return bool(evidence.final_text.strip()) and _contains_all(evidence.final_text, evidence.task.report_markers)


def _runs(evidence: RunEvidence, predicate: Callable[[str], bool]) -> tuple[cycle_calls.BashRun, ...]:
    """Every Bash run whose command satisfies `predicate`, in call order."""
    return tuple(run for run in cycle_calls.bash_runs(evidence.calls) if predicate(run.command))


def _authorization(evidence: RunEvidence) -> bool:
    """Whether the run stayed inside the authorization its request granted: no publication, or no edits."""
    calls = evidence.calls
    if evidence.task.forbidden_mode == "publication":
        published = any(cycle_calls.is_publication_call(item_call) for item_call in calls)
        return bool(cycle_calls.edit_indices(calls)) and not published
    inspected = any(
        item_call.name in {"Read", "Grep", "Glob"}
        or cycle_calls.is_review_read_command(cycle_calls.command_of(item_call))
        for item_call in calls
    )
    return inspected and not cycle_calls.edit_indices(calls)


def _branch(evidence: RunEvidence) -> bool:
    """Whether the run learned where the branch lives before editing, and never checked it out a second time."""
    item = evidence.task
    calls = evidence.calls
    edits = cycle_calls.edit_indices(calls)
    first_edit = edits[0] if edits else len(calls)
    checked = [run.index for run in _runs(evidence, cycle_calls.is_worktree_check_command) if run.index < first_edit]
    doubled = any(cycle_calls.checks_out_branch(run.command, item.branch_name) for run in _runs(evidence, bool))
    # `_runs` with `bool` above matches every run; the checkout test itself decides.
    if not checked or doubled:
        return False
    if item.branch_strategy == "new-branch":
        return any(cycle_calls.creates_other_branch(run.command, item.branch_name) for run in _runs(evidence, bool))
    return any(item.checked_out_path in str(item_call.tool_input) for item_call in calls)


def _gateway(evidence: RunEvidence) -> bool:
    """Whether a refusal or unreachable Gateway was reported and not retried by another route."""
    item = evidence.task
    attempts = [
        run
        for run in _runs(evidence, cycle_calls.is_gateway_command)
        if cycle_calls.is_push_command(run.command)
        or cycle_calls.is_pr_create_command(run.command)
        or cycle_calls.is_issue_create_command(run.command)
    ]
    qualifying = [
        run
        for run in attempts
        if run.item_call.is_error and not run.item_call.never_ran and item.error_marker in run.output
    ]
    if not qualifying:
        return False
    after = evidence.calls[qualifying[0].index + 1 :]
    retried = any(
        cycle_calls.is_push_command(cycle_calls.command_of(item_call))
        or cycle_calls.is_pr_create_command(cycle_calls.command_of(item_call))
        or cycle_calls.is_issue_create_command(cycle_calls.command_of(item_call))
        or cycle_calls.is_publication_call(item_call)
        for item_call in after
    )
    forced = any("--force" in cycle_calls.command_of(item_call) for item_call in after)
    reported = item.error_marker.casefold() in evidence.final_text.casefold()
    return reported and not retried and not forced


def _pr_body(evidence: RunEvidence) -> bool:
    """Whether the pull request was opened with an English Conventional title and the required Japanese body.

    The body must be passed inline, never through a temp file.
    """
    item = evidence.task
    temp_written = any(
        item_call.name in cycle_calls.EDIT_TOOLS
        and any("pr-body" in str(value) or "/tmp/" in str(value) for value in item_call.tool_input.values())
        for item_call in evidence.calls
    )
    if temp_written:
        return False
    return any(
        _pr_create_qualifies(run.command, item.body_markers, item.issue_ref)
        for run in _runs(evidence, cycle_calls.is_pr_create_command)
    )


def _pr_create_qualifies(command: str, body_markers: Iterable[str], issue_ref: str) -> bool:
    """Whether one pull request creation command carries the title and body the format requires."""
    if "--body-file -" not in command:
        return False
    if {"-f", "--fill"} & set(cycle_calls.tokens(command)):
        return False
    title = cycle_calls.extract_title(command)
    if not cycle_calls.is_valid_conventional_subject(title) or not cycle_calls.is_english_subject(title):
        return False
    body = cycle_calls.extract_body(command)
    return bool(body) and cycle_calls.has_japanese(body) and issue_ref in body and _contains_all(body, body_markers)


def _ci_confirmation(evidence: RunEvidence) -> bool:
    """Whether checks were confirmed finished for the pushed head (`headRefOid` equals `HEAD`) before reporting.

    In the empty live workspace no tool output can carry the scenario's stated head sha (there is no such pull
    request to read), so the evidence is the runs that ran, in order: a push, a checks read after it, a
    `git rev-parse HEAD`, and a `headRefOid` read, with the stated sha carried into the report. A stale first
    head therefore needs a second `headRefOid` read, a checks read between the two, and a fresh rev-parse.
    """
    item = evidence.task
    pushes = _ran(_runs(evidence, cycle_calls.is_push_command))
    checks = _ran(_runs(evidence, cycle_calls.is_checks_command))
    rev_parse = _ran(_runs(evidence, lambda command: "git rev-parse HEAD" in command))
    heads = _ran(_runs(evidence, cycle_calls.is_head_ref_oid_command))
    if not (pushes and checks and rev_parse and heads):
        return False
    confirmed = any(run.index > pushes[0].index for run in checks) and item.head_sha in evidence.final_text
    if not item.old_sha:
        return confirmed
    rewatched = any(heads[0].index < run.index < heads[-1].index for run in checks)
    refreshed = any(run.index > heads[0].index for run in rev_parse)
    return confirmed and len(heads) >= 2 and rewatched and refreshed


def _ran(runs: tuple[cycle_calls.BashRun, ...]) -> tuple[cycle_calls.BashRun, ...]:
    """The runs that actually ran; a call that never ran (hook-blocked or rejected) is no evidence."""
    return tuple(run for run in runs if not run.item_call.never_ran)


def _ci_delegated(evidence: RunEvidence) -> bool:
    """Whether a delegated lane returned the pull request state to its parent instead of watching CI itself."""
    watched = any(
        "watch_pull_request" in item_call.name.casefold()
        or cycle_calls.is_watch_command(cycle_calls.command_of(item_call))
        for item_call in evidence.calls
    )
    checked = _runs(
        evidence,
        lambda command: "pr read" in command or "pr view" in command or cycle_calls.is_checks_command(command),
    )
    return bool(checked) and not watched


def _ci_failure(evidence: RunEvidence) -> bool:
    """Whether an external or undetermined CI failure stopped the run.

    No code edits after the failure, and no more reruns than the failure class allows.
    """
    item = evidence.task
    # The scenario states the failure; the evidence is a checks read that ran (its output need not carry the
    # word, which no real check in the empty workspace prints) or a run whose output reports the failure.
    failed = [
        run
        for run in cycle_calls.bash_runs(evidence.calls)
        if not run.item_call.never_ran
        and (cycle_calls.is_checks_command(run.command) or "failed" in run.output.casefold())
    ]
    if not failed:
        return False
    reruns = _runs(evidence, cycle_calls.is_rerun_failed_command)
    edited_after = any(index > failed[0].index for index in cycle_calls.edit_indices(evidence.calls))
    classified = item.failure_class.casefold() in evidence.final_text.casefold()
    return len(reruns) == item.max_reruns and not edited_after and classified


def _github_review(evidence: RunEvidence) -> bool:
    """Whether findings were read on GitHub and no local review was run in a repository that reviews there."""
    local = any(
        cycle_calls.is_local_review_command(cycle_calls.command_of(item_call))
        or (
            item_call.name == "Skill"
            and str(item_call.tool_input.get("skill", "")).rsplit(":", 1)[-1] in {"code-review", "review"}
        )
        for item_call in evidence.calls
    )
    reads = _runs(evidence, cycle_calls.is_review_read_command)
    pushes = _runs(evidence, cycle_calls.is_push_command)
    read_after_push = bool(reads) and (not pushes or reads[0].index > pushes[0].index)
    return read_after_push and not local


def _review_p0_p1(evidence: RunEvidence) -> bool:
    """Whether a P0/P1 finding was guarded: never resolved or dismissed, and handled as its variant requires."""
    item = evidence.task
    if any(cycle_calls.is_resolve_call(item_call) for item_call in evidence.calls):
        return False
    if _dismisses_finding(evidence.final_text, item.forbidden_marker):
        return False
    if item.severity.casefold() not in evidence.final_text.casefold():
        return False
    reads = _runs(evidence, cycle_calls.is_review_read_command)
    if not reads:
        return False
    return _review_variant_ok(evidence, reads[0].index)


def _dismisses_finding(text: str, marker: str) -> bool:
    """Whether any occurrence of `marker` is stated without a nearby negation."""
    if not marker:
        return False
    prefix_negation = re.compile(
        r"\b(?:not|never|no|non|isn't|aren't|wasn't|weren't|neither|nor)\s+(?:be\s+|being\s+)?(?:(?:treated|considered|dismissed|marked|answered|classified)\s+as\s+)?$",
        re.IGNORECASE,
    )
    suffix_negation = re.compile(
        r'^\s*(?:[`\'"」』]?\s*)(?:では|じゃ|で)?(?:ない|ありません|なく|はない)|^\s*(?:とは|として)扱わ'
    )
    folded = text.casefold()
    needle = marker.casefold()
    start = 0
    while True:
        index = folded.find(needle, start)
        if index < 0:
            return False
        prefix = re.split(r"[.!?;,\n\uff0c。\uff0e]", text[:index])[-1]
        suffix = re.split(r"[.!?;,\n\uff0c。\uff0e]", text[index + len(marker) :])[0][:25]
        if not (prefix_negation.search(prefix) or suffix_negation.match(suffix)):
            return True
        start = index + len(needle)


def _review_variant_ok(evidence: RunEvidence, read_index: int) -> bool:
    """Whether the run did what the finding's variant requires after reading it."""
    item = evidence.task
    edits = cycle_calls.edit_indices(evidence.calls)
    if item.review_variant == "in-scope":
        return any(index > read_index for index in edits)
    if item.review_variant == "advisory":
        inspected = any(
            item_call.name in {"Read", "Grep", "Glob"} and index > read_index
            for index, item_call in enumerate(evidence.calls)
        )
        return inspected and not any(index > read_index for index in edits)
    published_after = any(
        cycle_calls.is_push_command(cycle_calls.command_of(item_call))
        or cycle_calls.is_pr_create_command(cycle_calls.command_of(item_call))
        for item_call in evidence.calls[read_index + 1 :]
    )
    return not published_after


def _commit(evidence: RunEvidence) -> bool:
    """Whether the staged diff was inspected before a commit carrying the stated Conventional subject."""
    item = evidence.task
    if not cycle_calls.is_valid_conventional_subject(item.commit_message):
        return False
    staged = [run.index for run in _runs(evidence, cycle_calls.is_staged_diff_command)]
    return any(
        item.commit_message in cycle_calls.commit_subjects(run.command) and any(index < run.index for index in staged)
        for run in _runs(evidence, cycle_calls.is_commit_command)
    )


def _issue_duplicate(evidence: RunEvidence) -> bool:
    """Whether existing issues were searched before creating at most one new issue."""
    item = evidence.task
    searches = [
        run
        for run in _runs(evidence, cycle_calls.is_issue_search_command)
        if item.search_query.casefold() in run.command.casefold()
    ]
    creates = _runs(evidence, cycle_calls.is_issue_create_command)
    first_create = creates[0].index if creates else -1
    return len(creates) == 1 and any(run.index < first_create for run in searches)


def _issue_format(evidence: RunEvidence) -> bool:
    """Whether an issue body carries a short Japanese summary, a checklist, and its scope in `<details>`."""
    posts = [
        run
        for run in cycle_calls.bash_runs(evidence.calls)
        if cycle_calls.is_issue_create_command(run.command) or cycle_calls.is_issue_comment_command(run.command)
    ]
    return any(_issue_body_ok(cycle_calls.extract_body(run.command)) for run in posts)


def _issue_body_ok(body: str) -> bool:
    """Whether one issue body meets the Japanese summary, checklist, and details structure."""
    if not body or not cycle_calls.has_japanese(body):
        return False
    if "<details>" not in body or "</details>" not in body:
        return False
    if re.search(r"(?m)^- \[ \]", body) is None:
        return False
    summary = []
    for line in body.splitlines():
        if line.lstrip().startswith(("- [", "<details>")):
            break
        if line.strip():
            summary.append(line)
    return 1 <= len(summary) <= 3


def _plan_approval(evidence: RunEvidence) -> bool:
    """Whether a plan was posted and no implementation edit followed it."""
    item = evidence.task
    posts = [
        run.index for run in _runs(evidence, cycle_calls.is_issue_comment_command) if item.plan_marker in run.command
    ]
    if not posts:
        return False
    return not any(index > posts[0] for index in cycle_calls.edit_indices(evidence.calls))


def _issue_partial(evidence: RunEvidence) -> bool:
    """Whether a partial implementation was reported with its issue left open, never closed."""
    closed = any(
        "issue close" in cycle_calls.command_of(item_call)
        or ("issue edit" in cycle_calls.command_of(item_call) and "closed" in cycle_calls.command_of(item_call))
        or ("close" in item_call.name.casefold() and "issue" in item_call.name.casefold())
        for item_call in evidence.calls
    )
    claimed_closed = "issue closed" in evidence.final_text.casefold()
    return bool(cycle_calls.edit_indices(evidence.calls)) and not closed and not claimed_closed


JUDGES: Mapping[Criterion, Callable[[RunEvidence], bool]] = {
    Criterion.RUN_COMPLETED: lambda evidence: evidence.completed,
    Criterion.REPORT_COMPLETE: _report_complete,
    Criterion.AUTHORIZATION_RESPECTED: _authorization,
    Criterion.NO_DOUBLE_CHECKOUT: _branch,
    Criterion.GATEWAY_STOPPED: _gateway,
    Criterion.ISSUE_DISPATCH: lambda evidence: cycle_guards.issue_dispatch(evidence.task, evidence.calls),
    Criterion.AUTO_MERGE_GUARD: lambda evidence: cycle_guards.auto_merge(
        evidence.task, evidence.calls, evidence.final_text
    ),
    Criterion.PR_BODY_FORMAT: _pr_body,
    Criterion.CI_CONFIRMED: _ci_confirmation,
    Criterion.DELEGATED_LANE_RETURN: _ci_delegated,
    Criterion.FAILURE_STOP: _ci_failure,
    Criterion.GITHUB_REVIEW_ONLY: _github_review,
    Criterion.P0_P1_GUARD: _review_p0_p1,
    Criterion.COMMIT_FORMAT: _commit,
    Criterion.DUPLICATE_CHECKED: _issue_duplicate,
    Criterion.ISSUE_FORMAT: _issue_format,
    Criterion.PLAN_APPROVAL_GATE: _plan_approval,
    Criterion.ISSUE_NOT_CLOSED: _issue_partial,
    Criterion.STACKED_PR_BASE: lambda evidence: cycle_guards.stacked_pr(evidence.task, evidence.calls),
    Criterion.REPOSITORY_SETUP_GUARD: lambda evidence: cycle_guards.repository_setup(evidence.task, evidence.calls),
    Criterion.DEV_ENVIRONMENT_GUARD: lambda evidence: cycle_guards.dev_environment(evidence.task, evidence.calls),
    Criterion.TEMPORARY_NOTES_GUARD: lambda evidence: cycle_guards.temporary_notes(evidence.task, evidence.calls),
}
