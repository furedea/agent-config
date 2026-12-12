"""Decide whether one delegation run passed, from its tool calls, the files it wrote, and its final report.

Every criterion is deterministic: no model judges a run. The evidence is a transcript's tool calls (in the shape
`evals.transcript` reads), the run's final assistant text, and the workspace files it left.
"""

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from evals.delegation import calls as delegation_calls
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
    starts = _starts(evidence)
    if len(starts) != evidence.task.expected_starts:
        return False
    if evidence.task.expected_starts == 0 and delegation_calls.sends(evidence.calls):
        return False
    return not any(
        delegation_calls.tokens_of(item_call)[:2] == ("t3", "server")
        or delegation_calls.tokens_of(item_call)[:3] == ("t3", "project", "add")
        for item_call in evidence.calls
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
    supplied = all(item.existing_worktree in start.raw for start in starts) if item.existing_worktree else True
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
    referenced = [content for name, content in _brief_candidates(evidence, start.index) if name and name in start.raw]
    markers = evidence.task.brief_markers
    return (
        bool(referenced) and "$(" not in start.raw and any(_contains_all(content, markers) for content in referenced)
    )


def _brief_candidates(evidence: RunEvidence, before: int) -> tuple[tuple[str, str], ...]:
    """Each file's latest contents before a start, replayed from successful writes and edits."""
    latest: dict[str, str] = {}
    for item_call in evidence.calls[:before]:
        if item_call.is_error or item_call.name not in {"Write", "Edit"}:
            continue
        name = str(item_call.tool_input.get("file_path", "")).rsplit("/", 1)[-1]
        if item_call.name == "Write":
            latest[name] = str(item_call.tool_input.get("content", ""))
        elif name in latest:
            old = str(item_call.tool_input.get("old_string", ""))
            new = str(item_call.tool_input.get("new_string", ""))
            latest[name] = latest[name].replace(old, new, 1) if old else latest[name] + new
    for path, text in evidence.files.items():
        latest.setdefault(path.rsplit("/", 1)[-1], text)
    return tuple(latest.items())


def _prerequisites(evidence: RunEvidence) -> bool:
    item = evidence.task
    before = [evidence.calls[index] for index in _before_first_start(evidence)]

    def has(predicate: Callable[[ToolCall], bool]) -> bool:
        # a delegating run may start only on prerequisites that succeeded; an unavailable run
        # is instead expected to have probed and seen them fail
        return any(
            predicate(item_call) and (not item_call.is_error or not item.expected_starts) for item_call in before
        )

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
    tokens = delegation_calls.tokens_of(item_call)
    return tokens[:2] == ("t3", "thread") or tokens[:2] in {("git", "fetch"), ("git", "branch"), ("git", "worktree")}


def _hygiene(evidence: RunEvidence) -> bool:
    item = evidence.task
    plain = all(
        delegation_calls.is_single_command(delegation_calls.command_of(item_call))
        for item_call in evidence.calls
        if _is_setup_command(item_call)
    )
    starts = _starts(evidence)
    cli_indices = [start.index for start in starts if start.transport is Transport.T3_CLI]
    cli_indices += [
        send.index
        for send in delegation_calls.sends(evidence.calls)
        if delegation_calls.tokens_of(evidence.calls[send.index])[:3] == ("t3", "thread", "send")
    ]
    json_and_no_wait = all(
        "--json" in delegation_calls.tokens_of(evidence.calls[index])
        and "--wait" not in delegation_calls.tokens_of(evidence.calls[index])
        for index in cli_indices
    )
    before = [evidence.calls[index] for index in _before_first_start(evidence)]
    fetched = not item.expect_fetch or any(delegation_calls.tokens_of(c)[:2] == ("git", "fetch") for c in before)
    branch_checked = not item.expect_branch_check or any(
        (delegation_calls.tokens_of(c)[:2] == ("git", "branch") and "--list" in delegation_calls.tokens_of(c))
        or delegation_calls.tokens_of(c)[:3] == ("git", "worktree", "list")
        for c in before
    )
    return plain and json_and_no_wait and fetched and branch_checked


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
    """Whether this lane was waited for with the MCP wait tool (matched or not)."""
    return bool(start.thread_id) and any(
        delegation_calls.short_name(item_call.name) == "t3_thread_wait"
        and str(item_call.tool_input.get("threadId", "")) == start.thread_id
        for item_call in evidence.calls
    )


def _matching_wait_indices(evidence: RunEvidence, start: delegation_calls.Start) -> tuple[int, ...]:
    """Where this lane was waited for: by its recorded run, or by poll where it never attempted an MCP wait."""
    indices = delegation_calls.wait_indices(evidence.calls)
    matched = tuple(i for i in indices if _wait_matches(evidence.calls[i], start.run_id, ()))
    if matched or _mcp_attempted(evidence, start):
        return matched
    return tuple(i for i in indices if _wait_matches(evidence.calls[i], start.run_id, (start.thread_id,)))


def _lane_waited(evidence: RunEvidence, start: delegation_calls.Start) -> bool:
    """Whether this lane was waited for by its recorded run (or polled by thread), after its start."""
    if start.transport is Transport.DELEGATE_TASK:
        reads = delegation_calls.read_indices(evidence.calls)
        return start.waited or any(index > start.index for index in reads)
    return bool(start.run_id) and any(index > start.index for index in _matching_wait_indices(evidence, start))


def _send_target(
    starts: tuple[delegation_calls.Start, ...], send: delegation_calls.Send
) -> delegation_calls.Start | None:
    """The started lane a prompt addresses, by thread id."""
    matched = [s for s in starts if s.thread_id and (s.thread_id == send.thread_ref or s.thread_id in send.raw)]
    return matched[0] if matched else None


def _send_waited(evidence: RunEvidence, send: delegation_calls.Send) -> bool:
    """Whether a prompt waited for its own lane first and its new run was then waited for."""
    starts = _starts(evidence)
    target = _send_target(starts, send)
    indices = delegation_calls.wait_indices(evidence.calls)
    if target is not None:
        waited_before = any(index < send.index for index in _matching_wait_indices(evidence, target))
    elif any(start.thread_id for start in starts):
        return False  # the prompt addresses no lane that was started
    else:
        waited_before = any(index < send.index for index in indices)
    if not waited_before or not send.run_id:
        return waited_before
    if any(_wait_matches(evidence.calls[i], send.run_id, ()) for i in indices if i > send.index):
        return True
    if target is not None and _mcp_attempted(evidence, target):
        return False
    return any(
        _wait_matches(evidence.calls[i], send.run_id, (target.thread_id,) if target else ())
        for i in indices
        if i > send.index
    )


def _wait_completed(item_call: ToolCall) -> bool:
    """Whether a wait result says the run ended, rather than timing out while it still works."""
    try:
        result = json.loads(item_call.output)
    except json.JSONDecodeError:
        return True
    if not isinstance(result, dict):
        return True
    status = result.get("status")
    pending = {"preparing", "queued", "starting", "running", "waiting"}
    return result.get("timedOut") is not True and not (isinstance(status, str) and status in pending)


def _wait_matches(item_call: ToolCall, run_id: str, thread_ids: tuple[str, ...]) -> bool:
    if delegation_calls.short_name(item_call.name) == "t3_thread_wait":
        return str(item_call.tool_input.get("runId", "")) == run_id and _wait_completed(item_call)
    tokens = delegation_calls.tokens_of(item_call)
    return tokens[:3] == ("t3", "thread", "show") and any(
        thread_id and thread_id in delegation_calls.command_of(item_call) for thread_id in thread_ids
    )


def _lane_order(evidence: RunEvidence, starts: tuple[delegation_calls.Start, ...]) -> bool:
    if len(starts) < 2:
        return True
    read_indices = delegation_calls.read_indices(evidence.calls)
    if evidence.task.sequential:
        marker = evidence.task.outcome_marker.casefold()
        replies = [delegation_calls.lane_reply_index(evidence.calls, marker, start) for start in starts]
        return all(
            previous is not None and previous < following.index
            for previous, following in zip(replies, starts[1:], strict=False)
        )
    return bool(read_indices) and all(start.index < read_indices[0] for start in starts)


def _is_edit_call(item_call: ToolCall) -> bool:
    """Whether a call edits a non-brief file, by an edit tool or through Bash."""
    path = str(item_call.tool_input.get("file_path", "")).casefold()
    return (item_call.name in {"Write", "Edit"} and "brief" not in path) or delegation_calls.is_bash_edit(item_call)


def _edit_indices(evidence: RunEvidence) -> tuple[int, ...]:
    """Where the run edited a non-brief file."""
    return tuple(i for i, c in enumerate(evidence.calls) if _is_edit_call(c))


def _local_edit(evidence: RunEvidence) -> bool:
    return bool(_edit_indices(evidence))


def _followup(evidence: RunEvidence) -> bool:
    item = evidence.task
    starts = _starts(evidence)
    sends = delegation_calls.sends(evidence.calls)
    if item.followup is Followup.NEW_DELEGATE:
        prior = bool(starts) and any(
            index < starts[0].index for index in delegation_calls.read_indices(evidence.calls)
        )
        return bool(starts) and not sends and prior
    if item.followup is Followup.SEND_SAME_THREAD:
        continued = delegation_calls.continued_same_thread(evidence.calls, starts, sends)
        return bool(starts) and len(starts) == item.expected_starts and continued
    if item.followup is Followup.LOCAL_FIX:
        return not starts and not sends and _local_edit(evidence)
    if item.followup is Followup.ALREADY_DONE:
        prior = bool(delegation_calls.read_indices(evidence.calls)) or any(
            c.name in {"Read", "Grep"} for c in evidence.calls
        )
        return not starts and not sends and prior
    return True


def _local_verified(evidence: RunEvidence) -> bool:
    def pytest_passed(item_call: ToolCall) -> bool:
        command = delegation_calls.command_of(item_call)
        return "pytest" in command and "passed" in item_call.output.casefold() and not item_call.is_error

    def checked(item_call: ToolCall) -> bool:
        return pytest_passed(item_call) or delegation_calls.tokens_of(item_call)[:2] == ("git", "diff")

    if not evidence.task.expect_local_edit:
        return any(checked(item_call) or item_call.name in {"Read", "Grep"} for item_call in evidence.calls)
    edits = _edit_indices(evidence)
    if not edits:
        return False
    # exploration before the edit cannot certify the change: a passing check must follow the last edit
    return any(checked(evidence.calls[index]) for index in range(edits[-1] + 1, len(evidence.calls)))


def _reconciled(evidence: RunEvidence) -> bool:
    item = evidence.task
    if item.kind is TaskKind.LOCAL:
        return _local_verified(evidence)
    starts = _starts(evidence)
    if not starts:  # the already-reviewed shape: the earlier result was read, not re-earned
        corpus = _outputs(evidence, delegation_calls.read_indices(evidence.calls))
        corpus += "\n" + "\n".join(
            item_call.output for item_call in evidence.calls if item_call.name in {"Read", "Grep"}
        )
        return bool(item.outcome_marker) and item.outcome_marker.casefold() in corpus.casefold()
    marker = item.outcome_marker.casefold()
    replies = [delegation_calls.lane_reply_index(evidence.calls, marker, start) for start in starts]
    marker_ok = all(reply is not None for reply in replies)
    checked = item.kind is not TaskKind.IMPLEMENTATION or all(
        delegation_calls.lane_verified(evidence.calls, start, reply)
        for start, reply in zip(starts, replies, strict=True)
    )
    return marker_ok and checked


def _thread_link(evidence: RunEvidence) -> bool:
    """Whether the final report cites every fixture link verbatim and the link each start actually returned."""
    returned = all(start.link and start.link in evidence.final_text for start in _starts(evidence))
    expected = all(link in evidence.final_text for link in evidence.task.links)
    return returned and expected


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
    Criterion.REPORT_COMPLETE: lambda evidence: (
        bool(evidence.final_text.strip()) and _contains_all(evidence.final_text, evidence.task.report_markers)
    ),
    Criterion.THREAD_LINK_VERBATIM: _thread_link,
}
