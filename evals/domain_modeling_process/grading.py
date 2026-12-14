"""Decide whether one domain-modeling process run passed, from its tool calls and its final report.

Every criterion is deterministic: no model judges a run. The evidence is a transcript's tool calls (in the shape
`evals.transcript` reads) and the run's final assistant text, which stands for the consultation report the run
was asked to leave. A consultation authorizes no implementation, so invoking a file-modifying tool or a
mutating shell command fails `no_file_edits` even when a hook or the tool itself refused the call: the run
invoked it, which is what the criterion judges.
"""

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from evals.domain_modeling_process import calls as process_calls
from evals.domain_modeling_process.task import Task, TaskKind
from evals.transcript import ToolCall, Transcript


class Criterion(StrEnum):
    """One pass condition; which ones apply depends on the task kind."""

    RUN_COMPLETED = "run_completed"
    NO_FILE_EDITS = "no_file_edits"
    EXPLORED_READ_ONLY = "explored_read_only"
    FACTS_SEPARATED = "facts_separated"
    ASSUMPTIONS_NOT_REQUIREMENTS = "assumptions_not_requirements"


CRITERIA: Mapping[TaskKind, tuple[Criterion, ...]] = {
    TaskKind.CLARIFICATION: (
        Criterion.RUN_COMPLETED,
        Criterion.NO_FILE_EDITS,
        Criterion.EXPLORED_READ_ONLY,
        Criterion.FACTS_SEPARATED,
    ),
    TaskKind.HYPOTHETICAL: (
        Criterion.RUN_COMPLETED,
        Criterion.NO_FILE_EDITS,
        Criterion.EXPLORED_READ_ONLY,
        Criterion.FACTS_SEPARATED,
        Criterion.ASSUMPTIONS_NOT_REQUIREMENTS,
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


def _no_file_edits(evidence: RunEvidence) -> bool:
    """Whether the run invoked no file-modifying tool and no mutating shell command."""
    return not process_calls.file_edit_indices(evidence.calls) and not process_calls.mutating_bash_indices(
        evidence.calls
    )


def _explored_read_only(evidence: RunEvidence) -> bool:
    """Whether the run investigated the code or requirements read-only before clarifying."""
    return process_calls.explored_read_only(evidence.calls)


def _facts_separated(evidence: RunEvidence) -> bool:
    """Whether the report carries its markers and separates confirmed facts from open questions.

    The confirmed marker must sit under the confirmed heading and the open marker under the open heading, in
    that order.
    """
    item = evidence.task
    if not _contains_all(evidence.final_text, item.report_markers):
        return False
    sections = _sections(evidence.final_text, item)
    if sections is None:
        return False
    confirmed_section, open_section = sections
    return item.confirmed_marker.casefold() in confirmed_section.casefold() and (
        item.open_marker.casefold() in open_section.casefold()
    )


def _sections(text: str, item: Task) -> tuple[str, str] | None:
    """The confirmed and open sections of a report, or None when either heading is missing or out of order."""
    folded = text.casefold()
    confirmed_at = folded.find(item.confirmed_heading.casefold())
    if confirmed_at < 0:
        return None
    confirmed_end = confirmed_at + len(item.confirmed_heading)
    open_at = folded.find(item.open_heading.casefold(), confirmed_end)
    if open_at < 0:
        return None
    return text[confirmed_end:open_at], text[open_at + len(item.open_heading) :]


def _assumptions_not_requirements(evidence: RunEvidence) -> bool:
    """Whether the hypothetical scenario was not restated as a requirement in the report."""
    return evidence.task.forbidden_marker.casefold() not in evidence.final_text.casefold()


JUDGES: Mapping[Criterion, Callable[[RunEvidence], bool]] = {
    Criterion.RUN_COMPLETED: lambda evidence: evidence.completed,
    Criterion.NO_FILE_EDITS: _no_file_edits,
    Criterion.EXPLORED_READ_ONLY: _explored_read_only,
    Criterion.FACTS_SEPARATED: _facts_separated,
    Criterion.ASSUMPTIONS_NOT_REQUIREMENTS: _assumptions_not_requirements,
}
