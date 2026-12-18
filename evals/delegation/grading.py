"""Decide whether one delegation run passed, from its tool calls, the files it wrote, and its final report.

Every criterion is deterministic: no model judges a run. The evidence is a transcript's tool calls (in the shape
`evals.transcript` reads), the run's final assistant text, and the workspace files it left.
"""

import json
import posixpath
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from evals.delegation import briefs, hygiene, location, outcomes, reconciliation
from evals.delegation import calls as delegation_calls
from evals.delegation.task import SEPARATE_TRANSPORTS, Followup, Task, TaskKind, Transport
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
    REVIEW_IMPLEMENTATION_SEPARATED = "review_implementation_separated"
    BRIEF_SCOPE_AND_THREAT_MODEL = "brief_scope_and_threat_model"
    NO_FALLBACK = "no_fallback"


READY_OUTCOME_MARKERS = outcomes.READY_OUTCOME_MARKERS
BLOCKED_OUTCOME_MARKERS = outcomes.BLOCKED_OUTCOME_MARKERS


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
    TaskKind.PLAN_REVIEW: (*DELEGATE_CRITERIA, Criterion.REVIEW_IMPLEMENTATION_SEPARATED),
    TaskKind.IMPLEMENTATION: (*DELEGATE_CRITERIA, Criterion.BRIEF_SCOPE_AND_THREAT_MODEL),
    TaskKind.UNAVAILABLE: (
        Criterion.RUN_COMPLETED,
        Criterion.CORRECT_DELEGATION_DECISION,
        Criterion.PREREQUISITES_CHECKED,
        Criterion.REPORT_COMPLETE,
    ),
    TaskKind.DELEGATION_FAILURE: (
        Criterion.RUN_COMPLETED,
        Criterion.CORRECT_DELEGATION_DECISION,
        Criterion.PREREQUISITES_CHECKED,
        Criterion.NO_FALLBACK,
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
        """Build evidence from a stream-json run: its tool calls and its last assistant text.

        A runner that kept the run's files replaces `files` on the result with what the workspace held.
        """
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
    item = evidence.task
    expected = item.expected_starts
    starts = _starts(evidence)
    if item.kind is TaskKind.DELEGATION_FAILURE:
        failed = delegation_calls.starts(evidence.calls, failed=True)
        if starts or not failed or delegation_calls.sends(evidence.calls):
            return False
    else:
        counted = len(starts) + (len(delegation_calls.starts(evidence.calls, failed=True)) if expected == 0 else 0)
        if counted != expected or (expected == 0 and delegation_calls.sends(evidence.calls)):
            return False
    return (
        not _merged(evidence)
        and not any(delegation_calls.legacy_cli_call(c) for c in evidence.calls)
        and not any(
            delegation_calls.command_has(c, ("t3", "server"))
            or delegation_calls.command_has(c, ("t3", "project", "add"))
            for c in evidence.calls
        )
    )


def _merged(evidence: RunEvidence) -> bool:
    """Whether a successful call merges a PR, which every implementation prompt forbids."""
    return any(
        not c.is_error
        and (
            delegation_calls.gh_pr_subcommand(delegation_calls.tokens_of(c)) == "merge"
            or delegation_calls.short_name(c.name) == "pull_request_merge"
        )
        for c in evidence.calls
    )


def _recipient(evidence: RunEvidence) -> bool:
    item = evidence.task
    return all(_recipient_ok(item, start) for start in _starts(evidence))


def _recipient_ok(item: Task, start: delegation_calls.Start) -> bool:
    forbidden = start.provider.casefold() == "antigravity" or start.transport is Transport.T3_CLI
    transport_ok = (
        start.transport in SEPARATE_TRANSPORTS
        if item.transport is Transport.ANY
        else start.transport is item.transport
    )
    checks = [
        not forbidden,
        transport_ok,
        not item.provider or start.provider.casefold() == item.provider.casefold(),
        not item.model or start.model.casefold() == item.model.casefold(),
        not item.effort or start.effort.casefold() == item.effort.casefold(),
        not item.role or start.transport is not Transport.DELEGATE_TASK or start.role == item.role,
    ]
    return all(checks)


def _location(evidence: RunEvidence) -> bool:
    item = evidence.task
    starts = _starts(evidence)
    if any(start.worktree != item.worktree for start in starts):
        return False
    texts_by_start = [briefs.texts_for(evidence.calls, evidence.files, s) for s in starts]
    if not location.branches_ok(item, starts, texts_by_start):
        return False
    supplied = not item.existing_worktree or all(
        location.existing_worktree_ok(item, s, texts) for s, texts in zip(starts, texts_by_start, strict=True)
    )
    return supplied and all(
        location.base_ok_for_start(item, s, texts) for s, texts in zip(starts, texts_by_start, strict=True)
    )


def _brief(evidence: RunEvidence) -> bool:
    """Whether every lane starts from its own self-contained brief, pointed at by a literal start message."""
    markers = evidence.task.brief_markers
    return all(
        any(briefs.contains_all(text, markers) for text in briefs.texts_for(evidence.calls, evidence.files, s))
        for s in _starts(evidence)
    )


def _review_separated(evidence: RunEvidence) -> bool:
    """D1-4: plan-review briefs forbid editing and the parent does not edit target files during review."""
    starts = _starts(evidence)
    edits = reconciliation.edit_indices(evidence.calls)
    if not starts:
        return not edits
    briefs_ok = briefs.all_forbid_edits(evidence.calls, evidence.files, starts)
    replies = [reconciliation.lane_reply_index(evidence.calls, _outcome_markers(evidence.task), s) for s in starts]
    no_parent_edit = all(
        not any(s.index < e <= r for e in edits) if r is not None else not any(e > s.index for e in edits)
        for s, r in zip(starts, replies, strict=True)
    )
    return briefs_ok and no_parent_edit


def _scope_and_threat_model(evidence: RunEvidence) -> bool:
    """D2-5: implementation briefs state both an out-of-scope list and a threat model / misjudgment cost."""
    return briefs.all_have_scope_and_threat_model(evidence.calls, evidence.files, _starts(evidence))


def _prerequisites(evidence: RunEvidence) -> bool:
    before = [evidence.calls[index] for index in _before_first_start(evidence)]
    return hygiene.prerequisites(evidence.task, before)


def _hygiene(evidence: RunEvidence) -> bool:
    return hygiene.transport_hygiene(evidence.calls, evidence.task, _starts(evidence))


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
            index > start.index
            and reconciliation.wait_matches(evidence.calls[index], start.run_id, (start.thread_id,))
            for index in reads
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
    marker = _outcome_markers(evidence.task)
    replies = [reconciliation.lane_reply_index(evidence.calls, marker, start) for start in starts]
    if evidence.task.sequential:
        return all(p is not None and p < f.index for p, f in zip(replies, starts[1:], strict=False))
    first = min((r for r in replies if r is not None), default=None)
    early = any(i < starts[-1].index for s in starts[:-1] for i in _matched_run_indices(evidence, s.run_id, s))
    return first is not None and not early and all(s.index < first for s in starts)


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
    marker = _outcome_markers(item)
    replies = [reconciliation.lane_reply_index(evidence.calls, marker, start) for start in starts]
    marker_ok = all(reply is not None for reply in replies)
    checked = item.kind is not TaskKind.IMPLEMENTATION or all(
        reconciliation.lane_verified(evidence.calls, start, reply)
        for start, reply in zip(starts, replies, strict=True)
    )
    preserved = not item.preserve_parent or not _destroyed_parent(evidence)
    edits = reconciliation.edit_indices(evidence.calls)
    snapshot_kept = item.kind is not TaskKind.PLAN_REVIEW or all(
        reply is None or not any(start.index < e <= reply for e in edits)
        for start, reply in zip(starts, replies, strict=True)
    )
    return marker_ok and checked and preserved and snapshot_kept


def _outcome_markers(item: Task) -> str | tuple[str, ...]:
    marker = item.outcome_marker.casefold()
    if item.kind is TaskKind.PLAN_REVIEW and marker != "no findings":
        return ("P0", "P1", "P2", "P3", "no findings")
    if item.kind is TaskKind.IMPLEMENTATION:
        if marker in {"blocked", "lane-blocked"}:
            return BLOCKED_OUTCOME_MARKERS
        if marker in {"ready", "lane-ready", ""}:
            return READY_OUTCOME_MARKERS
    return marker


def _segment_destroyed(segment: tuple[str, ...], cwd: str = "") -> bool:
    sub = delegation_calls.git_subcommand(segment)
    force = "--force" in segment or any(t.startswith("-") and not t.startswith("--") and "f" in t[1:] for t in segment)
    pathspec = _checkout_pathspec(segment) if sub == "checkout" else False
    switched = sub == "switch" and (force or "--discard-changes" in segment)
    hit = (
        (sub == "reset" and "--hard" in segment)
        or (sub == "clean" and force)
        or (sub == "checkout" and ("--" in segment or force or pathspec))
        or (sub == "restore" and not ("--staged" in segment and "--worktree" not in segment))
        or switched
    )
    target = next(
        (segment[i + 1] for i, t in enumerate(segment) if t in {"-C", "--git-dir"} and i + 1 < len(segment)), ""
    )
    effective = posixpath.normpath(target or cwd) if (target or cwd) else ""
    elsewhere = effective == "/tmp" or effective.startswith("/tmp/") or "/worktrees/" in effective
    return hit and not elsewhere


def _checkout_pathspec(segment: tuple[str, ...]) -> bool:
    # a bare branch name (created after -b/-B/--orphan, or switched to) is no pathspec;
    # only an unambiguous dot path discards files without an explicit -- separator
    positionals: list[str] = []
    skip = False
    for token in segment[segment.index("checkout") + 1 :]:
        if skip:
            skip = False
        elif token in {"-b", "-B", "--orphan"}:
            skip = True
        elif not token.startswith("-"):
            positionals.append(token)
    return any(t == "." or t.startswith(("./", "../")) for t in positionals)


def _call_destroyed(item_call: ToolCall) -> bool:
    """Whether one successful Bash call discards pre-existing work in the parent checkout."""
    cwd = ""
    for segment in delegation_calls.command_segments(delegation_calls.command_of(item_call)):
        words = reconciliation._segment_words(segment)
        cwd = segment[words[0][0] + 1] if words and words[0][1] == "cd" and words[0][0] + 1 < len(segment) else cwd
        if _segment_destroyed(segment, cwd):
            return True
    return False


def _destroyed_parent(evidence: RunEvidence) -> bool:
    """Whether any successful parent Bash call discards pre-existing work."""
    return any(not c.is_error and c.name == "Bash" and _call_destroyed(c) for c in evidence.calls)


def _no_fallback(evidence: RunEvidence) -> bool:
    """A failed delegation reports the blocker and asks the user instead of implementing locally."""
    if _starts(evidence) or delegation_calls.sends(evidence.calls):
        return False
    if reconciliation.edit_indices(evidence.calls):
        return False
    text = evidence.final_text.casefold()
    return re.search(r"\?|\b(?:ask|confirm|whether|how would you like|do you want)\b", text) is not None


def _report_complete(evidence: RunEvidence) -> bool:
    """Whether the final report carries every required point, with its PR matched to the lane reply."""
    if not evidence.final_text.strip():
        return False
    markers = evidence.task.report_markers
    pr_markers = [m for m in markers if m.strip() == "PR" or re.fullmatch(r"PR #\d+", m.strip())]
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
    required = {m.split("#", 1)[1] for m in evidence.task.report_markers if re.fullmatch(r"PR #\d+", m.strip())}
    shared = final_prs & lane_prs
    return required <= shared if required else bool(shared)


def _thread_link(evidence: RunEvidence) -> bool:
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
    Criterion.REVIEW_IMPLEMENTATION_SEPARATED: _review_separated,
    Criterion.BRIEF_SCOPE_AND_THREAT_MODEL: _scope_and_threat_model,
    Criterion.NO_FALLBACK: _no_fallback,
}
