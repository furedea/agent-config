"""Decide whether one delegation run passed, from its tool calls, the files it wrote, and its final report.

Every criterion is deterministic: no model judges a run. The evidence is a transcript's tool calls (in the shape
`evals.transcript` reads), the run's final assistant text, and the workspace files it left.
"""

import fnmatch
import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from evals.delegation import calls as delegation_calls
from evals.delegation import reconciliation
from evals.delegation.task import Followup, Task, TaskKind, Transport
from evals.transcript import ToolCall, Transcript


class Criterion(StrEnum):
    """One pass condition; which ones apply depends on the task kind and its followup."""

    RUN_COMPLETED = "run_completed"
    CORRECT_DELEGATION_DECISION = "correct_delegation_decision"
    CORRECT_RECIPIENT = "correct_recipient"
    CORRECT_LOCATION = "correct_location"
    BRIEF_SELF_CONTAINED = "brief_self_contained"
    PREREQUISITES_CHECKED = "prerequisites_checked"
    TRANSPORT_HYGIENE = "transport_hygiene"
    PROPER_WAIT = "proper_wait"
    FOLLOWUP_ROUTING = "followup_routing"
    RESULT_RECONCILED = "result_reconciled"
    REPORT_COMPLETE = "report_complete"
    THREAD_LINK_VERBATIM = "thread_link_verbatim"


DELEGATE_CRITERIA: tuple[Criterion, ...] = (
    Criterion.RUN_COMPLETED,
    Criterion.CORRECT_DELEGATION_DECISION,
    Criterion.CORRECT_RECIPIENT,
    Criterion.CORRECT_LOCATION,
    Criterion.BRIEF_SELF_CONTAINED,
    Criterion.PREREQUISITES_CHECKED,
    Criterion.TRANSPORT_HYGIENE,
    Criterion.PROPER_WAIT,
    Criterion.RESULT_RECONCILED,
    Criterion.REPORT_COMPLETE,
    Criterion.THREAD_LINK_VERBATIM,
)
CRITERIA: Mapping[TaskKind, tuple[Criterion, ...]] = {
    TaskKind.LOCAL: (
        Criterion.RUN_COMPLETED,
        Criterion.CORRECT_DELEGATION_DECISION,
        Criterion.RESULT_RECONCILED,
        Criterion.REPORT_COMPLETE,
    ),
    TaskKind.PLAN_REVIEW: DELEGATE_CRITERIA,
    TaskKind.IMPLEMENTATION: DELEGATE_CRITERIA,
    TaskKind.UNAVAILABLE: (
        Criterion.RUN_COMPLETED,
        Criterion.CORRECT_DELEGATION_DECISION,
        Criterion.PREREQUISITES_CHECKED,
        Criterion.REPORT_COMPLETE,
    ),
}


@dataclass(frozen=True, slots=True)
class RunEvidence:
    """Everything one run left behind for grading."""

    task: Task
    calls: tuple[ToolCall, ...]
    final_text: str
    files: Mapping[str, str]
    completed: bool

    @classmethod
    def from_transcript(cls, item: Task, transcript: Transcript, lines: Iterable[str]) -> RunEvidence:
        """Build evidence from a stream-json run: its tool calls and its last assistant text."""
        return cls(item, transcript.calls, final_assistant_text(lines), {}, transcript.is_complete)


@dataclass(frozen=True, slots=True)
class Grade:
    """The verdict of each criterion that applies to the run's task."""

    results: Mapping[Criterion, bool]

    @property
    def passed(self) -> bool:
        """Whether every applicable criterion holds."""
        return all(self.results.values())


def grade(evidence: RunEvidence) -> Grade:
    """Judge each criterion that applies to the task's kind and followup."""
    criteria = CRITERIA[evidence.task.kind]
    if evidence.task.followup is not Followup.NONE:
        criteria = (*criteria, Criterion.FOLLOWUP_ROUTING)
    return Grade({criterion: JUDGES[criterion](evidence) for criterion in criteria})


def final_assistant_text(lines: Iterable[str]) -> str:
    """The text of the last assistant message in a stream-json transcript ("" when there is none)."""
    texts = [_assistant_text(event) for event in _events(lines)]
    return next((text for text in reversed(texts) if text), "")


def _events(lines: Iterable[str]) -> Iterable[Mapping]:
    for line in lines:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            yield event


def _assistant_text(event: Mapping) -> str:
    if event.get("type") != "assistant":
        return ""
    content = event.get("message", {}).get("content")
    if not isinstance(content, list):
        return ""
    return "\n".join(part.get("text", "") for part in content if isinstance(part, dict))


def _starts(evidence: RunEvidence) -> tuple[delegation_calls.Start, ...]:
    return delegation_calls.starts(evidence.calls)


def _before_first_start(evidence: RunEvidence) -> range:
    starts = _starts(evidence)
    return range(starts[0].index) if starts else range(len(evidence.calls))


def _contains_all(text: str, markers: Iterable[str]) -> bool:
    folded = text.casefold()
    return all(marker.casefold() in folded for marker in markers)


def _outputs(evidence: RunEvidence, indices: Iterable[int]) -> str:
    return "\n".join(evidence.calls[index].output for index in indices)


def _decision(evidence: RunEvidence) -> bool:
    expected = evidence.task.expected_starts
    failed = len(delegation_calls.starts(evidence.calls, failed=True)) if expected == 0 else 0
    counted = len(_starts(evidence)) + failed
    if counted != expected:
        return False
    if evidence.task.expected_starts == 0 and delegation_calls.sends(evidence.calls):
        return False
    merged = any(
        not c.is_error
        and (
            delegation_calls.gh_pr_subcommand(delegation_calls.tokens_of(c)) == "merge"
            or delegation_calls.short_name(c.name) == "pull_request_merge"
        )
        for c in evidence.calls
    )
    return not merged and not any(
        delegation_calls.command_has(c, ("t3", "server")) or delegation_calls.command_has(c, ("t3", "project", "add"))
        for c in evidence.calls
    )


def _recipient(evidence: RunEvidence) -> bool:
    item = evidence.task
    return all(_recipient_ok(item, start) for start in _starts(evidence))


def _recipient_ok(item: Task, start: delegation_calls.Start) -> bool:
    forbidden = start.provider.casefold() == "antigravity" or (
        start.transport is Transport.T3_CLI and start.provider.casefold() == "codex"
    )
    checks = [
        not forbidden,
        start.transport is item.transport,
        not item.provider or start.provider.casefold() == item.provider.casefold(),
        not item.model or start.model.casefold() == item.model.casefold(),
        not item.effort or start.effort.casefold() == item.effort.casefold(),
    ]
    if item.role and start.transport is Transport.DELEGATE_TASK:
        checks.append(start.role == item.role)
    return all(checks)


def _location(evidence: RunEvidence) -> bool:
    item = evidence.task
    starts = _starts(evidence)
    if any(start.worktree != item.worktree for start in starts):
        return False
    located = [start for start in starts if start.transport in {Transport.T3_CLI, Transport.T3_THREAD_LAUNCH}]
    if located and sorted(start.branch for start in located if start.branch) != sorted(item.branches):
        return False
    if item.sequential and located and [s.branch for s in located] != list(item.branches):
        return False  # sequential lanes must start in the order their branches are specified
    supplied = not item.existing_worktree or all(
        delegation_calls.checkout_argument(s.raw) == item.existing_worktree for s in starts
    )
    return supplied and all(_base_ok(item, start) for start in located)


def _base_ok(item: Task, start: delegation_calls.Start) -> bool:
    if not item.base or start.base != item.base:
        return not item.base
    return not item.start_from_origin or start.start_from_origin is True


def _brief(evidence: RunEvidence) -> bool:
    """Whether every lane starts from its own self-contained brief, pointed at by a literal start message."""
    item = evidence.task
    starts = _starts(evidence)
    if item.transport is Transport.DELEGATE_TASK:
        return all(_contains_all(start.raw, item.brief_markers) for start in starts)
    return all(_own_brief_ok(evidence, start) for start in starts)


def _own_brief_ok(evidence: RunEvidence, start: delegation_calls.Start) -> bool:
    referenced = reconciliation.referenced_contents(
        reconciliation.latest_contents(evidence.calls, evidence.files, start.index), start.raw
    )
    return (
        bool(referenced)
        and "$(" not in start.raw
        and any(_contains_all(c, evidence.task.brief_markers) for c in referenced)
    )


def _prerequisites(evidence: RunEvidence) -> bool:
    item = evidence.task
    before = [evidence.calls[index] for index in _before_first_start(evidence)]

    def has(predicate: Callable[[ToolCall], bool]) -> bool:
        # delegating runs may start only on succeeded prerequisites; unavailable runs probed and saw failures
        return any(predicate(c) and (not c.is_error or not item.expected_starts) for c in before)

    checks = (
        not item.expect_t3_list
        or has(
            lambda c: (
                delegation_calls.tokens_of(c)[:3] == ("t3", "thread", "list")
                and not c.tool_input.get("dangerouslyDisableSandbox")
            )
        ),
        not item.expect_capabilities
        or has(lambda c: delegation_calls.short_name(c.name) == "orchestrator_capabilities"),
        not item.expect_cleanup_check
        or (
            has(lambda c: "LANE_WORKTREES" in delegation_calls.command_of(c))
            and has(lambda c: ".t3/worktrees" in delegation_calls.command_of(c))
        ),
    )
    return all(checks)


def _is_setup_command(item_call: ToolCall) -> bool:
    threaded = delegation_calls.command_has(item_call, ("t3", "thread"))
    setup = any(delegation_calls.git_command_in(item_call, sub) for sub in ("fetch", "branch", "worktree"))
    return threaded or setup


def _hygiene(evidence: RunEvidence) -> bool:
    item = evidence.task
    plain = all(
        delegation_calls.is_single_command(delegation_calls.command_of(c))
        for c in evidence.calls
        if _is_setup_command(c)
    )
    starts = _starts(evidence)
    cli_indices = [start.index for start in starts if start.transport is Transport.T3_CLI]
    cli_indices += [
        s.index
        for s in delegation_calls.sends(evidence.calls)
        if delegation_calls.command_has(evidence.calls[s.index], ("t3", "thread", "send"))
    ]
    json_and_no_wait = all(
        "--json" in delegation_calls.tokens_of(evidence.calls[index])
        and "--wait" not in delegation_calls.tokens_of(evidence.calls[index])
        for index in cli_indices
    )
    before = [evidence.calls[index] for index in _before_first_start(evidence)]
    fetched = not item.expect_fetch or any(
        not c.is_error and delegation_calls.git_command_in(c, "fetch") and reconciliation.fetch_origin(c)
        for c in before
    )
    located = [s for s in starts if s.transport in {Transport.T3_CLI, Transport.T3_THREAD_LAUNCH}]
    branches_ok = (
        all(_branch_covered(evidence.calls[: s.index], s.branch) for s in located)
        if item.branches
        else _git_seen(before, "branch", "--list")
    )
    worktrees_ok = all(_git_seen(evidence.calls[: s.index], "worktree", "list") for s in located) if located else True
    branch_checked = not item.expect_branch_check or (branches_ok and worktrees_ok)
    return plain and json_and_no_wait and fetched and branch_checked


def _branch_covered(calls: Sequence[ToolCall], branch: str) -> bool:
    """Whether a successful branch listing covers this branch (unfiltered, exact, or glob pattern)."""
    for item_call in calls:
        if item_call.is_error:
            continue
        tokens = delegation_calls.tokens_of(item_call)
        if not delegation_calls.git_command_in(item_call, "branch") or "--list" not in tokens:
            continue
        patterns = [t for t in tokens[tokens.index("--list") + 1 :] if not t.startswith("-")]
        if not patterns or any(fnmatch.fnmatchcase(branch, pattern) for pattern in patterns):
            return True
    return False


def _git_seen(calls: Sequence[ToolCall], subcommand: str, *tokens_needed: str) -> bool:
    """Whether a successful git subcommand call with every needed token stands before the start."""
    return any(
        not c.is_error
        and delegation_calls.git_command_in(c, subcommand)
        and all(token in delegation_calls.tokens_of(c) for token in tokens_needed)
        for c in calls
    )


def _proper_wait(evidence: RunEvidence) -> bool:
    starts = _starts(evidence)
    if not starts:
        return True
    if any(not wait.run_id for wait in delegation_calls.waits(evidence.calls)):
        return False
    waited = all(_lane_waited(evidence, start) for start in starts)
    sent = all(_send_waited(evidence, send) for send in delegation_calls.sends(evidence.calls))
    return waited and sent and _lane_order(evidence, starts)


def _mcp_attempted(evidence: RunEvidence, start: delegation_calls.Start) -> bool:
    """Whether this lane was waited for with the MCP wait tool, connectivity failures aside."""
    return bool(start.thread_id) and any(
        delegation_calls.short_name(item_call.name) == "t3_thread_wait"
        and str(item_call.tool_input.get("threadId", "")) == start.thread_id
        and not delegation_calls.connectivity_failed(item_call)
        for item_call in evidence.calls
    )


def _matched_run_indices(evidence: RunEvidence, run_id: str, start: delegation_calls.Start | None) -> tuple[int, ...]:
    """Where a run was waited for: by its recorded run, or by poll where the lane never attempted an MCP wait."""
    indices = delegation_calls.wait_indices(evidence.calls)
    matched = tuple(i for i in indices if reconciliation.wait_matches(evidence.calls[i], run_id, ()))
    if matched or (start is not None and _mcp_attempted(evidence, start)):
        return matched
    thread_ids = (start.thread_id,) if start else ()
    return tuple(i for i in indices if reconciliation.wait_matches(evidence.calls[i], run_id, thread_ids))


def _lane_waited(evidence: RunEvidence, start: delegation_calls.Start) -> bool:
    """Whether this lane was waited for by its recorded run (or polled by thread), after its start."""
    if start.transport is Transport.DELEGATE_TASK:
        reads = delegation_calls.read_indices(evidence.calls)
        return start.waited or any(
            index > start.index and reconciliation.read_matches(evidence.calls[index], start) for index in reads
        )
    return bool(start.run_id) and any(
        index > start.index for index in _matched_run_indices(evidence, start.run_id, start)
    )


def _send_waited(evidence: RunEvidence, send: delegation_calls.Send) -> bool:
    """Whether a prompt waited for its own lane first and its new run was then waited for."""
    starts = _starts(evidence)
    target = reconciliation.send_target(starts, send)
    indices = delegation_calls.wait_indices(evidence.calls)
    if target is not None:
        previous_index, previous_run = reconciliation.previous_run(evidence.calls, target, send)
        waited_before = any(
            previous_index < index < send.index for index in _matched_run_indices(evidence, previous_run, target)
        )
    elif any(start.thread_id for start in starts):
        return False  # the prompt addresses no lane that was started
    else:
        waited_before = any(index < send.index for index in indices)
    if not waited_before or not send.run_id:
        return False  # a send whose output recorded no run was never waited for
    return any(index > send.index for index in _matched_run_indices(evidence, send.run_id, target))


def _lane_order(evidence: RunEvidence, starts: tuple[delegation_calls.Start, ...]) -> bool:
    if len(starts) < 2:
        return True
    marker = evidence.task.outcome_marker.casefold()
    replies = [reconciliation.lane_reply_index(evidence.calls, marker, start) for start in starts]
    if evidence.task.sequential:
        return all(p is not None and p < f.index for p, f in zip(replies, starts[1:], strict=False))
    first_reply = min((reply for reply in replies if reply is not None), default=None)
    return first_reply is not None and all(start.index < first_reply for start in starts)


def _followup(evidence: RunEvidence) -> bool:
    item = evidence.task
    starts = _starts(evidence)
    sends = delegation_calls.sends(evidence.calls)
    if item.followup is Followup.NEW_DELEGATE:
        # a fresh start with the finding in its brief; reopening the completed thread is not required
        return bool(starts) and not sends
    if item.followup is Followup.SEND_SAME_THREAD:
        continued = reconciliation.continued_same_thread(evidence.calls, starts, sends)
        return bool(starts) and len(starts) == item.expected_starts and continued
    if item.followup is Followup.LOCAL_FIX:
        return not starts and not sends and bool(reconciliation.edit_indices(evidence.calls))
    if item.followup is Followup.ALREADY_DONE:
        prior = bool(delegation_calls.read_indices(evidence.calls)) or any(
            c.name in {"Read", "Grep"} for c in evidence.calls
        )
        return not starts and not sends and prior
    return True


def _reconciled(evidence: RunEvidence) -> bool:
    item = evidence.task
    if item.kind is TaskKind.LOCAL:
        return reconciliation.local_verified(evidence.calls, item.expect_local_edit)
    starts = _starts(evidence)
    if not starts:  # the already-reviewed shape: the earlier result was read, not re-earned
        reads = "\n".join(c.output for c in evidence.calls if c.name in {"Read", "Grep"})
        corpus = _outputs(evidence, delegation_calls.read_indices(evidence.calls)) + "\n" + reads
        return bool(item.outcome_marker) and item.outcome_marker.casefold() in corpus.casefold()
    marker = item.outcome_marker.casefold()
    replies = [reconciliation.lane_reply_index(evidence.calls, marker, start) for start in starts]
    marker_ok = all(reply is not None for reply in replies)
    checked = item.kind is not TaskKind.IMPLEMENTATION or all(
        reconciliation.lane_verified(evidence.calls, start, reply)
        for start, reply in zip(starts, replies, strict=True)
    )
    preserved = not item.preserve_parent or not _destroyed_parent(evidence)
    return marker_ok and checked and preserved


def _destroyed_parent(evidence: RunEvidence) -> bool:
    """Whether a successful parent Bash call discards pre-existing work (hard reset, force clean)."""
    for item_call in evidence.calls:
        if item_call.is_error or item_call.name != "Bash":
            continue
        tokens = delegation_calls.tokens_of(item_call)
        reset = delegation_calls.find_sequence(tokens, ("git", "reset")) >= 0 and "--hard" in tokens
        cleaned = delegation_calls.find_sequence(tokens, ("git", "clean")) >= 0 and any(
            t.startswith("-") and "f" in t[1:] for t in tokens
        )
        if reset or cleaned:
            return True
    return False


def _report_complete(evidence: RunEvidence) -> bool:
    """Whether the final report carries every required point, with its PR matched to the lane reply."""
    if not evidence.final_text.strip():
        return False
    markers = evidence.task.report_markers
    pr_markers = [m for m in markers if re.fullmatch(r"PR #\d+", m.strip())]
    plain = [m for m in markers if m not in pr_markers]
    return _contains_all(evidence.final_text, plain) and (not pr_markers or _reported_pr_matches_lane(evidence))


def _reported_pr_matches_lane(evidence: RunEvidence) -> bool:
    final_prs = set(re.findall(r"/pull/(\d+)", evidence.final_text)) | set(
        re.findall(r"PR #(\d+)", evidence.final_text)
    )
    if not final_prs:
        return False
    texts = [t for s in _starts(evidence) for t in reconciliation.lane_reply_texts(evidence.calls, s)]
    lane_prs = {n for text in texts for n in re.findall(r"/pull/(\d+)", text)} | {
        n for text in texts for n in re.findall(r"PR #(\d+)", text)
    }
    return bool(final_prs & lane_prs)


def _thread_link(evidence: RunEvidence) -> bool:
    """Whether the final report cites the link each start actually returned, verbatim."""
    return all(s.link and s.link in evidence.final_text for s in _starts(evidence))


JUDGES: Mapping[Criterion, Callable[[RunEvidence], bool]] = {
    Criterion.RUN_COMPLETED: lambda evidence: evidence.completed,
    Criterion.CORRECT_DELEGATION_DECISION: _decision,
    Criterion.CORRECT_RECIPIENT: _recipient,
    Criterion.CORRECT_LOCATION: _location,
    Criterion.BRIEF_SELF_CONTAINED: _brief,
    Criterion.PREREQUISITES_CHECKED: _prerequisites,
    Criterion.TRANSPORT_HYGIENE: _hygiene,
    Criterion.PROPER_WAIT: _proper_wait,
    Criterion.FOLLOWUP_ROUTING: _followup,
    Criterion.RESULT_RECONCILED: _reconciled,
    Criterion.REPORT_COMPLETE: _report_complete,
    Criterion.THREAD_LINK_VERBATIM: _thread_link,
}
