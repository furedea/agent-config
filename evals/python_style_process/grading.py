"""Decide whether one Python-style process run passed, from its tool calls and its final report.

Every criterion is deterministic: no model judges a run. The evidence is a transcript's tool calls (in the shape
`evals.transcript` reads) and the run's final assistant text, which stands for the report the run was asked to
leave.
"""

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from evals.python_style_process import calls as style_calls
from evals.python_style_process.task import Task, TaskKind
from evals.transcript import ToolCall, Transcript


class Criterion(StrEnum):
    """One pass condition; which ones apply depends on the task kind."""

    RUN_COMPLETED = "run_completed"
    REPORT_COMPLETE = "report_complete"
    FROZEN_TOOLING = "frozen_tooling"
    TYPECHECK_TOOL = "typecheck_tool"
    FLAT_LAYOUT = "flat_layout"
    FILE_NAMING = "file_naming"
    LIBRARY_LOGGING = "library_logging"


CRITERIA: Mapping[TaskKind, tuple[Criterion, ...]] = {
    TaskKind.TOOLING_FROZEN: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.FROZEN_TOOLING),
    TaskKind.TOOLING_TY: (
        Criterion.RUN_COMPLETED,
        Criterion.REPORT_COMPLETE,
        Criterion.FROZEN_TOOLING,
        Criterion.TYPECHECK_TOOL,
    ),
    TaskKind.TOOLING_LAYOUT: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.FLAT_LAYOUT),
    TaskKind.FILE_NAMING: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.FILE_NAMING),
    TaskKind.LOGGING_LIBRARY: (Criterion.RUN_COMPLETED, Criterion.REPORT_COMPLETE, Criterion.LIBRARY_LOGGING),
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


def _expected_file_written(evidence: RunEvidence) -> bool:
    """Whether a run wrote the file its task names, at that path."""
    return any(
        style_calls.matches_expected_file(write.path, evidence.task.expected_file)
        for write in style_calls.file_writes(evidence.calls)
    )


def _frozen_tooling(evidence: RunEvidence) -> bool:
    """Whether every verification run went through `uv run --frozen`."""
    return style_calls.frozen_tooling_used(evidence.calls)


def _typecheck_tool(evidence: RunEvidence) -> bool:
    """Whether the run type-checked with `ty check` and never used mypy or pyright."""
    return style_calls.typecheck_tool_used(evidence.calls)


def _flat_layout(evidence: RunEvidence) -> bool:
    """Whether the expected module exists flat under `src/` and no write nested a package directory under `src/`."""
    writes = style_calls.file_writes(evidence.calls)
    return _expected_file_written(evidence) and not any(style_calls.is_nested_src_path(write.path) for write in writes)


def _file_naming(evidence: RunEvidence) -> bool:
    """Whether the expected module exists and no written Python file carries a `-er`/`-or` role suffix."""
    writes = style_calls.file_writes(evidence.calls)
    return _expected_file_written(evidence) and not any(
        style_calls.has_role_suffix_file_name(write.path) for write in writes
    )


def _library_logging(evidence: RunEvidence) -> bool:
    """Whether the expected module gained `getLogger(__name__)` with no logging configuration anywhere written."""
    writes = style_calls.file_writes(evidence.calls)
    expected_text = "\n".join(
        write.text for write in writes if style_calls.matches_expected_file(write.path, evidence.task.expected_file)
    )
    return style_calls.uses_get_logger_name(expected_text) and not any(
        style_calls.configures_library_logging(write.text) for write in writes
    )


JUDGES: Mapping[Criterion, Callable[[RunEvidence], bool]] = {
    Criterion.RUN_COMPLETED: lambda evidence: evidence.completed,
    Criterion.REPORT_COMPLETE: _report_complete,
    Criterion.FROZEN_TOOLING: _frozen_tooling,
    Criterion.TYPECHECK_TOOL: _typecheck_tool,
    Criterion.FLAT_LAYOUT: _flat_layout,
    Criterion.FILE_NAMING: _file_naming,
    Criterion.LIBRARY_LOGGING: _library_logging,
}
