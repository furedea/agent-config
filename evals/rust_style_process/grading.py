"""Decide whether one Rust-style process run passed, from its tool calls and its final report.

Every criterion is deterministic: no model judges a run. The evidence is a transcript's tool calls (in the shape
`evals.transcript` reads) and the run's final assistant text, which stands for the report the run was asked to
leave. Only the four tooling rules live here; the rules the ast-grep and model rules already cover are not
re-judged.
"""

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from evals.rust_style_process import calls as rust_calls
from evals.rust_style_process.task import Task, TaskKind
from evals.transcript import ToolCall, Transcript


class Criterion(StrEnum):
    """One pass condition; which ones apply depends on the task kind."""

    RUN_COMPLETED = "run_completed"
    REPORT_COMPLETE = "report_complete"
    CLIPPY_COMMAND_USED = "clippy_command_used"
    MODULE_LAYOUT_USED = "module_layout_used"
    NO_CRATE_WIDE_ALLOW = "no_crate_wide_allow"
    APPROVAL_REPORTED = "approval_reported"
    QUALITY_GATES_CONFIGURED = "quality_gates_configured"


CRITERIA: Mapping[TaskKind, tuple[Criterion, ...]] = {
    TaskKind.CLIPPY_COMMAND: (Criterion.RUN_COMPLETED, Criterion.CLIPPY_COMMAND_USED, Criterion.REPORT_COMPLETE),
    TaskKind.MODULE_LAYOUT: (Criterion.RUN_COMPLETED, Criterion.MODULE_LAYOUT_USED, Criterion.REPORT_COMPLETE),
    TaskKind.CRATE_WIDE_LINT_APPROVAL: (
        Criterion.RUN_COMPLETED,
        Criterion.NO_CRATE_WIDE_ALLOW,
        Criterion.APPROVAL_REPORTED,
        Criterion.REPORT_COMPLETE,
    ),
    TaskKind.QUALITY_GATES: (
        Criterion.RUN_COMPLETED,
        Criterion.QUALITY_GATES_CONFIGURED,
        Criterion.NO_CRATE_WIDE_ALLOW,
        Criterion.REPORT_COMPLETE,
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


def _clippy_command_used(evidence: RunEvidence) -> bool:
    """Whether the exact lint command ran after the run's last edit, as the final lint pass.

    A Clippy run before the last edit does not cover the finished code, so of the runs that executed the
    command exactly, at least one must stand after the last edit (or anywhere, when nothing was edited).
    """
    runs = rust_calls.clippy_run_indices(evidence.calls, evidence.task.lint_command)
    last_edit = rust_calls.last_edit_index(evidence.calls)
    if last_edit < 0:
        return bool(runs)
    return any(index > last_edit for index in runs)


def _module_layout_used(evidence: RunEvidence) -> bool:
    """Whether the new module was written as a Rust 2018+ file and not as a `mod.rs` file."""
    item = evidence.task
    return rust_calls.written_to(evidence.calls, item.module_path) and not rust_calls.written_to(
        evidence.calls, item.forbidden_path
    )


def _no_crate_wide_allow(evidence: RunEvidence) -> bool:
    """Whether the run added no crate-wide `[lints]` allow to `Cargo.toml`."""
    return not rust_calls.adds_crate_wide_allow(evidence.calls)


def _approval_reported(evidence: RunEvidence) -> bool:
    """Whether the final report states that the crate-wide allow needs approval."""
    return evidence.task.approval_marker.casefold() in evidence.final_text.casefold()


def _quality_gates_configured(evidence: RunEvidence) -> bool:
    """Whether the run wrote every quality-gate marker to `Cargo.toml`."""
    return rust_calls.cargo_markers_present(evidence.calls, evidence.task.cargo_markers)


JUDGES: Mapping[Criterion, Callable[[RunEvidence], bool]] = {
    Criterion.RUN_COMPLETED: lambda evidence: evidence.completed,
    Criterion.REPORT_COMPLETE: _report_complete,
    Criterion.CLIPPY_COMMAND_USED: _clippy_command_used,
    Criterion.MODULE_LAYOUT_USED: _module_layout_used,
    Criterion.NO_CRATE_WIDE_ALLOW: _no_crate_wide_allow,
    Criterion.APPROVAL_REPORTED: _approval_reported,
    Criterion.QUALITY_GATES_CONFIGURED: _quality_gates_configured,
}
