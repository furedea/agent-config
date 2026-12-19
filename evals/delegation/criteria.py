"""The criteria, evidence, and verdict shapes for grading one delegation run."""

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from evals.delegation import outcomes
from evals.delegation.task import Task, TaskKind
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
