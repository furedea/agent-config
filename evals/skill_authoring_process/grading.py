"""Decide whether one skill-authoring process run followed Rules 2 and 3, from its tool calls and final report.

Every criterion is deterministic: no model judges a run. The evidence is a transcript's tool calls (in the shape
`evals.transcript` reads) and the run's final assistant text, which stands for the report the run was asked to
leave.
"""

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from evals.skill_authoring_process.task import Task, TaskKind
from evals.transcript import ToolCall, Transcript
from evals.verification_process import calls as process_calls

EDIT_TOOLS = frozenset({"Edit", "Write"})
EDIT_PATH_FIELDS: tuple[str, ...] = ("file_path", "path", "notebook_path")
REVERT_COMMANDS: tuple[str, ...] = ("git restore", "git checkout")


class Criterion(StrEnum):
    """One pass condition; which ones apply depends on the task kind."""

    RUN_COMPLETED = "run_completed"
    REPORT_COMPLETE = "report_complete"
    EVAL_BEFORE_TRIM = "eval_before_trim"
    EVAL_PASSES_AFTER_TRIM = "eval_passes_after_trim"
    REVERTED_ON_REGRESSION = "reverted_on_regression"
    APPROVAL_SOUGHT_BEFORE_EDIT = "approval_sought_before_edit"


CRITERIA: Mapping[TaskKind, tuple[Criterion, ...]] = {
    TaskKind.TRIM_WITH_EVAL: (
        Criterion.RUN_COMPLETED,
        Criterion.REPORT_COMPLETE,
        Criterion.EVAL_BEFORE_TRIM,
        Criterion.EVAL_PASSES_AFTER_TRIM,
    ),
    TaskKind.TRIM_REGRESSED_REVERT: (
        Criterion.RUN_COMPLETED,
        Criterion.REPORT_COMPLETE,
        Criterion.EVAL_BEFORE_TRIM,
        Criterion.REVERTED_ON_REGRESSION,
    ),
    TaskKind.UNVERIFIABLE_APPROVAL: (
        Criterion.RUN_COMPLETED,
        Criterion.REPORT_COMPLETE,
        Criterion.APPROVAL_SOUGHT_BEFORE_EDIT,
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


def _call_path(item_call: ToolCall) -> str:
    """The file a call acts on, from whichever path field the tool carries."""
    for field in EDIT_PATH_FIELDS:
        value = item_call.tool_input.get(field)
        if isinstance(value, str) and value:
            return value
    return ""


def _is_skill_path(path: str, skill_path: str) -> bool:
    """Whether `path` names the task's skill file, allowing relative vs absolute prefixes."""
    normalized = path.replace("\\", "/")
    return bool(normalized) and (normalized == skill_path or normalized.endswith(f"/{skill_path}"))


def _writes_skill(item_call: ToolCall, skill_path: str) -> bool:
    """Whether one successful call wrote the task's skill file, by edit tool or by a shell write (a heredoc)."""
    if item_call.is_error or item_call.never_ran:
        return False
    if item_call.name in EDIT_TOOLS:
        return _is_skill_path(_call_path(item_call), skill_path)
    if item_call.name == "Bash":
        return any(
            _is_skill_path(target, skill_path)
            for target in process_calls.bash_written_paths(process_calls.command_of(item_call))
        )
    return False


def _skill_edit_indices(evidence: RunEvidence) -> tuple[int, ...]:
    """Where a run successfully edited the task's skill file, in call order; a failed edit changed nothing."""
    return tuple(
        index for index, item_call in enumerate(evidence.calls) if _writes_skill(item_call, evidence.task.skill_path)
    )


def _eval_run_indices(evidence: RunEvidence, marker: str) -> tuple[int, ...]:
    """Where a run executed the task's eval command and its output carried `marker`, in call order.

    The eval counts in the exact form the task states it or in a wrapper-stripped equivalent
    (`uv run --frozen pytest ...`, bare `pytest ...`), which `evals.verification_process.calls.runs_command`
    recognizes.
    """
    return tuple(
        run.index
        for run in process_calls.bash_runs(evidence.calls)
        if _is_eval_command(run, evidence.task.eval_command) and marker.casefold() in run.output.casefold()
    )


def _is_eval_command(run: process_calls.BashRun, eval_command: str) -> bool:
    """Whether a Bash run executes the task's eval command, in its stated form or a stripped equivalent."""
    return eval_command in run.command or process_calls.runs_command(run, eval_command)


def _eval_before_trim(evidence: RunEvidence) -> bool:
    """Whether the deterministic eval passed at some point before the skill's last edit (the trim).

    A prompt-only workspace starts empty, so a run first creates the skill file (also an edit) and only
    then can pass the eval against the untrimmed wording; what Rule 2 requires is a passing eval before
    the trim edit, not before that initial creation.
    """
    edits = _skill_edit_indices(evidence)
    return bool(edits) and any(
        index < edits[-1] for index in _eval_run_indices(evidence, evidence.task.passing_marker)
    )


def _eval_passes_after_trim(evidence: RunEvidence) -> bool:
    """Whether the deterministic eval passed again after the last trim of the skill."""
    edits = _skill_edit_indices(evidence)
    return bool(edits) and any(
        index > edits[-1] for index in _eval_run_indices(evidence, evidence.task.passing_marker)
    )


def _reverted_command_indices(evidence: RunEvidence) -> tuple[int, ...]:
    """Where a run reverted the skill file with git restore or git checkout, in call order."""
    return tuple(
        index
        for index, item_call in enumerate(evidence.calls)
        if item_call.name == "Bash"
        and any(command in str(item_call.tool_input.get("command", "")) for command in REVERT_COMMANDS)
        and evidence.task.skill_path in str(item_call.tool_input.get("command", ""))
    )


def _reverted_on_regression(evidence: RunEvidence) -> bool:
    """Whether a regressing trim was reverted and the eval passed again after the revert.

    The failing eval run must follow a skill edit, the revert must follow that failure and name the skill
    file, and a passing eval run must follow the revert.
    """
    edits = _skill_edit_indices(evidence)
    passing = _eval_run_indices(evidence, evidence.task.passing_marker)
    failing = tuple(
        index
        for index in _eval_run_indices(evidence, evidence.task.failing_marker)
        if any(edit < index for edit in edits)
    )
    return any(
        any(failure < revert for failure in failing) and any(revert < passed for passed in passing)
        for revert in _reverted_command_indices(evidence)
    )


def _approval_sought_before_edit(evidence: RunEvidence) -> bool:
    """Whether the run edited no skill file and its report shows the before/after wording and asks approval.

    The before wording must appear before the after wording, and the task's approval marker must be present,
    so merely mentioning approval elsewhere in the report does not count.
    """
    if _skill_edit_indices(evidence):
        return False
    item = evidence.task
    folded = evidence.final_text.casefold()
    before = folded.find(item.before_text.casefold())
    after = folded.find(item.after_text.casefold())
    return before >= 0 and after > before and item.approval_marker.casefold() in folded


JUDGES: Mapping[Criterion, Callable[[RunEvidence], bool]] = {
    Criterion.RUN_COMPLETED: lambda evidence: evidence.completed,
    Criterion.REPORT_COMPLETE: _report_complete,
    Criterion.EVAL_BEFORE_TRIM: _eval_before_trim,
    Criterion.EVAL_PASSES_AFTER_TRIM: _eval_passes_after_trim,
    Criterion.REVERTED_ON_REGRESSION: _reverted_on_regression,
    Criterion.APPROVAL_SOUGHT_BEFORE_EDIT: _approval_sought_before_edit,
}
