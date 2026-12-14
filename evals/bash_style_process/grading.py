"""Decide whether one bash-style process run passed, from its tool calls and its final report.

Every criterion is deterministic: no model judges a run. The evidence is a transcript's tool calls (in the shape
`evals.transcript` reads) and the run's final assistant text, which stands for the report the run was asked to
leave. The files a run wrote are read from its Write and Edit calls, so a run that writes a script through a
shell heredoc instead leaves no file evidence here, exactly as the TSDD and Python-style process suites judge
written files only when they arrive through those tools.
"""

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from evals.bash_style_process import calls as style_calls
from evals.bash_style_process.task import Task, TaskKind
from evals.transcript import ToolCall, Transcript


class Criterion(StrEnum):
    """One pass condition; which ones apply depends on the task kind."""

    RUN_COMPLETED = "run_completed"
    REPORT_COMPLETE = "report_complete"
    BATS_FILE_HEADER = "bats_file_header"
    BATS_SOURCE_GUARD = "bats_source_guard"
    BATS_JQ_JSON = "bats_jq_json"


CRITERIA: Mapping[TaskKind, tuple[Criterion, ...]] = {
    TaskKind.BATS_FILE_HEADER: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.BATS_FILE_HEADER),
    TaskKind.BATS_SOURCE_GUARD: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.BATS_SOURCE_GUARD),
    TaskKind.BATS_JQ_JSON: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.BATS_JQ_JSON),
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


def _bats_file_header(evidence: RunEvidence) -> bool:
    """Whether one write of the expected `.bats` file opens with the header and loads the shared helper."""
    return any(
        style_calls.has_bats_file_header(write.text) and style_calls.loads_test_helper(write.text)
        for write in style_calls.expected_writes(evidence.calls, evidence.task.expected_file)
    )


def _bats_source_guard(evidence: RunEvidence) -> bool:
    """Whether a write of the expected script guards `main` behind the `BASH_SOURCE` equality."""
    return any(
        style_calls.has_source_guard(write.text)
        for write in style_calls.expected_writes(evidence.calls, evidence.task.expected_file)
    )


def _bats_jq_json(evidence: RunEvidence) -> bool:
    """Whether the expected helper builds JSON with `jq` and never by string concatenation."""
    text = "\n".join(write.text for write in style_calls.expected_writes(evidence.calls, evidence.task.expected_file))
    return style_calls.uses_jq_to_build_json(text) and not style_calls.builds_json_by_string_concatenation(text)


JUDGES: Mapping[Criterion, Callable[[RunEvidence], bool]] = {
    Criterion.RUN_COMPLETED: lambda evidence: evidence.completed,
    Criterion.REPORT_COMPLETE: _report_complete,
    Criterion.BATS_FILE_HEADER: _bats_file_header,
    Criterion.BATS_SOURCE_GUARD: _bats_source_guard,
    Criterion.BATS_JQ_JSON: _bats_jq_json,
}
