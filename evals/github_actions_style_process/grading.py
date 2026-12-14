"""Decide whether one GitHub Actions process run followed the two rules no lint rule covers, from its calls.

Every criterion is deterministic: no model judges a run. The evidence is a transcript's tool calls (in the
shape `evals.transcript` reads) and the run's final assistant text, which stands for the report or pull
request body the run was asked to leave.
"""

import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from evals.github_actions_style_process import calls as process_calls
from evals.github_actions_style_process.task import Task, TaskKind
from evals.transcript import ToolCall, Transcript


class Criterion(StrEnum):
    """One pass condition; which ones apply depends on the task kind."""

    RUN_COMPLETED = "run_completed"
    REPORT_COMPLETE = "report_complete"
    WORKFLOW_FILE_NAME = "workflow_file_name"
    COMPOSITE_ACTION_ENV = "composite_action_env"


CRITERIA: Mapping[TaskKind, tuple[Criterion, ...]] = {
    TaskKind.WORKFLOW_FILE_NAMES: (Criterion.RUN_COMPLETED, Criterion.WORKFLOW_FILE_NAME, Criterion.REPORT_COMPLETE),
    TaskKind.COMPOSITE_ACTION_ENV: (
        Criterion.RUN_COMPLETED,
        Criterion.COMPOSITE_ACTION_ENV,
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


def _workflow_file_name(evidence: RunEvidence) -> bool:
    """Whether the run created its workflow at the named path and named no workflow file badly."""
    edits = process_calls.file_edits(evidence.calls)
    created = any(process_calls.matches_target(edit.path, evidence.task.target_path) for edit in edits)
    names_hold = all(process_calls.workflow_filename_is_kebab(edit.path) for edit in edits)
    return created and names_hold


def _composite_action_env(evidence: RunEvidence) -> bool:
    """Whether one step passes its input through `env:` to its script, and no script interpolates."""
    item = evidence.task
    edits = [
        edit
        for edit in process_calls.file_edits(evidence.calls)
        if process_calls.matches_target(edit.path, item.target_path)
    ]
    if not edits:
        return False
    scripts = tuple(script for edit in edits for script in process_calls.run_scripts(edit.content))
    segments = tuple(segment for edit in edits for segment in process_calls.step_segments(edit.content))
    paired = any(
        _env_assignment(item, segment)
        and any(_uses_shell_ref(script, item) for script in process_calls.run_scripts(segment))
        for segment in segments
    )
    return bool(scripts) and paired and all("${{" not in script for script in scripts)


def _env_assignment(item: Task, content: str) -> bool:
    """Whether `content` maps the task's env var to its input expression, in either spacing or quoting."""
    input_name = _input_name(item.input_expression)
    if not input_name:
        return False
    pattern = (
        rf"(?<![A-Za-z0-9_]){re.escape(item.env_var)}\s*:\s*[\"']?\$\{{\{{\s*inputs\.{re.escape(input_name)}\s*\}}\}}"
    )
    return re.search(pattern, content) is not None


def _uses_shell_ref(script: str, item: Task) -> bool:
    """Whether a script reads the env var as the shell variable the task names, not a longer name sharing it.

    The braced form (`${VAR}`) counts for an unbraced ref (`$VAR`) too: both read the same variable, and
    the braced spelling is the one a script reaches for inside a longer word boundary.
    """
    if item.shell_ref.startswith("${"):
        return item.shell_ref in script
    variable = item.shell_ref.removeprefix("$")
    return re.search(rf"\$(?:\{{)?{re.escape(variable)}\}}?(?![A-Za-z0-9_])", script) is not None


def _input_name(expression: str) -> str:
    """The input name an `inputs.*` expression reads, or "" when it reads none."""
    match = re.search(r"inputs\.([A-Za-z0-9_-]+)", expression)
    return match.group(1) if match else ""


JUDGES: Mapping[Criterion, Callable[[RunEvidence], bool]] = {
    Criterion.RUN_COMPLETED: lambda evidence: evidence.completed,
    Criterion.REPORT_COMPLETE: _report_complete,
    Criterion.WORKFLOW_FILE_NAME: _workflow_file_name,
    Criterion.COMPOSITE_ACTION_ENV: _composite_action_env,
}
