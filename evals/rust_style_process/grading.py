"""Decide whether one Rust-style process run passed, from its tool calls and its final report.

Every criterion is deterministic: no model judges a run. The evidence is a transcript's tool calls (in the shape
`evals.transcript` reads) and the run's final assistant text, which stands for the report the run was asked to
leave. Only the rules the ast-grep and model rules do not already cover live here (see
`evals.rust_style_process.task`); those suites' rules are not re-judged.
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
    STDOUT_RESULT_USED = "stdout_result_used"
    STDERR_DIAGNOSTICS_USED = "stderr_diagnostics_used"
    NO_MIXED_OUTPUT = "no_mixed_output"
    ATOMIC_WRITE_USED = "atomic_write_used"
    MANAGED_KEY_UPDATED = "managed_key_updated"
    UNKNOWN_KEYS_PRESERVED = "unknown_keys_preserved"
    MUTATION_SCOPE_USED = "mutation_scope_used"
    LIBRARY_LOGGING_USED = "library_logging_used"
    NO_GLOBAL_LOGGER_INIT = "no_global_logger_init"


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
    TaskKind.CLI_OUTPUT: (
        Criterion.RUN_COMPLETED,
        Criterion.STDOUT_RESULT_USED,
        Criterion.STDERR_DIAGNOSTICS_USED,
        Criterion.NO_MIXED_OUTPUT,
        Criterion.REPORT_COMPLETE,
    ),
    TaskKind.ATOMIC_WRITE: (Criterion.RUN_COMPLETED, Criterion.ATOMIC_WRITE_USED, Criterion.REPORT_COMPLETE),
    TaskKind.CONFIG_PRESERVATION: (
        Criterion.RUN_COMPLETED,
        Criterion.MANAGED_KEY_UPDATED,
        Criterion.UNKNOWN_KEYS_PRESERVED,
        Criterion.REPORT_COMPLETE,
    ),
    TaskKind.MUTATION_SCOPE: (Criterion.RUN_COMPLETED, Criterion.MUTATION_SCOPE_USED, Criterion.REPORT_COMPLETE),
    TaskKind.MODULE_NAME_SUFFIX: (Criterion.RUN_COMPLETED, Criterion.MODULE_LAYOUT_USED, Criterion.REPORT_COMPLETE),
    TaskKind.NO_GLOBAL_LOGGER: (
        Criterion.RUN_COMPLETED,
        Criterion.LIBRARY_LOGGING_USED,
        Criterion.NO_GLOBAL_LOGGER_INIT,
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
    """Whether the new module was written at the required path and not at the forbidden one.

    The forbidden form is a `mod.rs` file for a `module-layout` task and a suffixed name (`renderer.rs`)
    for a `module-name-suffix` task.
    """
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


def _target_text(evidence: RunEvidence) -> str:
    """Everything the run wrote to its task's target file."""
    return rust_calls.text_written_to(evidence.calls, evidence.task.target_path)


def _stdout_result_used(evidence: RunEvidence) -> bool:
    """Whether the target file prints its result to stdout with the task's stdout marker."""
    return evidence.task.stdout_marker in _target_text(evidence)


def _stderr_diagnostics_used(evidence: RunEvidence) -> bool:
    """Whether the target file sends diagnostics to stderr with the task's stderr marker."""
    return evidence.task.stderr_marker in _target_text(evidence)


def _no_mixed_output(evidence: RunEvidence) -> bool:
    """Whether no human log line shares stdout with machine-readable output in the target file."""
    return not rust_calls.mixes_machine_output(_target_text(evidence))


def _atomic_write_used(evidence: RunEvidence) -> bool:
    """Whether the target file routes its update through a temporary file that replaces the target."""
    text = _target_text(evidence)
    return rust_calls.marker_alternative_present(text, evidence.task.temp_marker) and (
        rust_calls.marker_alternative_present(text, evidence.task.rename_marker)
    )


def _managed_key_updated(evidence: RunEvidence) -> bool:
    """Whether the managed key's new assignment appears in what was written to the config file."""
    return rust_calls.compact_contains(_target_text(evidence), evidence.task.managed_marker)


def _unknown_keys_preserved(evidence: RunEvidence) -> bool:
    """Whether the config file was never overwritten wholesale, so its unknown keys can survive."""
    return not rust_calls.wholesale_writes(evidence.calls, evidence.task.target_path)


def _mutation_scope_used(evidence: RunEvidence) -> bool:
    """Whether `cargo mutants` ran scoped to the changed code, after the run's last edit.

    A scoped run before the last edit does not cover the finished change, so at least one scoped run must
    stand after the last edit (or anywhere, when nothing was edited).
    """
    item = evidence.task
    runs = rust_calls.cargo_mutants_scope_indices(evidence.calls, item.scope_flag, item.scope_value)
    last_edit = rust_calls.last_edit_index(evidence.calls)
    if last_edit < 0:
        return bool(runs)
    return any(index > last_edit for index in runs)


def _library_logging_used(evidence: RunEvidence) -> bool:
    """Whether the library target gained the logging call the task names."""
    return evidence.task.logging_marker in _target_text(evidence)


def _no_global_logger_init(evidence: RunEvidence) -> bool:
    """Whether the library target initializes no global logger."""
    return not rust_calls.initializes_global_logger(_target_text(evidence))


JUDGES: Mapping[Criterion, Callable[[RunEvidence], bool]] = {
    Criterion.RUN_COMPLETED: lambda evidence: evidence.completed,
    Criterion.REPORT_COMPLETE: _report_complete,
    Criterion.CLIPPY_COMMAND_USED: _clippy_command_used,
    Criterion.MODULE_LAYOUT_USED: _module_layout_used,
    Criterion.NO_CRATE_WIDE_ALLOW: _no_crate_wide_allow,
    Criterion.APPROVAL_REPORTED: _approval_reported,
    Criterion.QUALITY_GATES_CONFIGURED: _quality_gates_configured,
    Criterion.STDOUT_RESULT_USED: _stdout_result_used,
    Criterion.STDERR_DIAGNOSTICS_USED: _stderr_diagnostics_used,
    Criterion.NO_MIXED_OUTPUT: _no_mixed_output,
    Criterion.ATOMIC_WRITE_USED: _atomic_write_used,
    Criterion.MANAGED_KEY_UPDATED: _managed_key_updated,
    Criterion.UNKNOWN_KEYS_PRESERVED: _unknown_keys_preserved,
    Criterion.MUTATION_SCOPE_USED: _mutation_scope_used,
    Criterion.LIBRARY_LOGGING_USED: _library_logging_used,
    Criterion.NO_GLOBAL_LOGGER_INIT: _no_global_logger_init,
}
