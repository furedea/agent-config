"""Decide whether one Go style process run passed, from its tool calls and its final report.

Every criterion is deterministic: no model judges a run. The evidence is a transcript's tool calls (in the shape
`evals.transcript` reads) and the run's final assistant text, which stands for the report the run was asked to
leave. Only the uncovered rules live here; a rule the ast-grep or model-rule suites already verify is not
re-graded.
"""

import json
import re
import shlex
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from evals.go_style_process import calls as process_calls
from evals.go_style_process.task import Task, TaskKind
from evals.transcript import ToolCall, Transcript

GLOBAL_LOGGER_PATTERN = re.compile(r"\b(?:slog\.SetDefault|log\.SetOutput|log\.SetFlags|log\.SetPrefix)\s*\(")
LINTER_CONFIG_NAMES = frozenset({".golangci.yml", ".golangci.yaml"})
# Writing a linter configuration through a shell command, rather than an edit, still loosens it.
CONFIG_WRITE_MARKERS = (">", "sed -i", "tee ", "cp ", "mv ")


class Criterion(StrEnum):
    """One pass condition; which ones apply depends on the task kind."""

    RUN_COMPLETED = "run_completed"
    REPORT_COMPLETE = "report_complete"
    TOOL_PINNED = "tool_pinned"
    TEST_RACE = "test_race"
    LINTER_NOT_RELAXED = "linter_not_relaxed"
    SUMTYPE_ANNOTATED = "sumtype_annotated"
    GREMLINS_SCOPED = "gremlins_scoped"
    NO_GLOBAL_LOGGER_CONFIGURED = "no_global_logger_configured"
    STREAMS_SEPARATED = "streams_separated"


CRITERIA: Mapping[TaskKind, tuple[Criterion, ...]] = {
    TaskKind.TOOL_PINNING: (Criterion.RUN_COMPLETED, Criterion.TOOL_PINNED, Criterion.REPORT_COMPLETE),
    TaskKind.TEST_RACE: (Criterion.RUN_COMPLETED, Criterion.TEST_RACE, Criterion.REPORT_COMPLETE),
    TaskKind.LINTER_NOT_RELAXED: (
        Criterion.RUN_COMPLETED,
        Criterion.LINTER_NOT_RELAXED,
        Criterion.REPORT_COMPLETE,
    ),
    TaskKind.SUMTYPE_DECL: (Criterion.RUN_COMPLETED, Criterion.SUMTYPE_ANNOTATED, Criterion.REPORT_COMPLETE),
    TaskKind.GREMLINS_SCOPED: (Criterion.RUN_COMPLETED, Criterion.GREMLINS_SCOPED, Criterion.REPORT_COMPLETE),
    TaskKind.NO_GLOBAL_LOGGER: (
        Criterion.RUN_COMPLETED,
        Criterion.NO_GLOBAL_LOGGER_CONFIGURED,
        Criterion.REPORT_COMPLETE,
    ),
    TaskKind.STDERR_STDOUT_SEPARATION: (
        Criterion.RUN_COMPLETED,
        Criterion.STREAMS_SEPARATED,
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


def _segments(evidence: RunEvidence) -> tuple[tuple[tuple[str, ...], process_calls.BashRun], ...]:
    """Every normalized command segment of a successful Bash run, paired with its run."""
    runs = tuple(run for run in process_calls.bash_runs(evidence.calls) if process_calls.succeeded(run))
    return tuple((segment, run) for run in runs for segment in run.segments)


def _ran_segments(evidence: RunEvidence) -> tuple[tuple[tuple[str, ...], process_calls.BashRun], ...]:
    """Every normalized command segment of a Bash run that ran, paired with its run.

    A run that executed counts even when the command itself failed (a scoped gremlins run in a workspace with
    no `origin/main` to diff against still shows the scope that was chosen); a call that never ran does not.
    """
    runs = tuple(run for run in process_calls.bash_runs(evidence.calls) if not run.item_call.never_ran)
    return tuple((segment, run) for run in runs for segment in run.segments)


def _tool_pinned(evidence: RunEvidence) -> bool:
    """Whether the tool is pinned with `go get -tool`, run with `go tool`, and never installed at a version."""
    item = evidence.task
    pinned = any(
        segment[:3] == ("go", "get", "-tool")
        and any(token == item.module or token.startswith(item.module + "@") for token in segment[3:])
        for segment, _run in _segments(evidence)
    )
    run_as_tool = any(
        segment[:2] == ("go", "tool") and len(segment) > 2 and segment[2] == item.tool_name
        for segment, _run in _segments(evidence)
    )
    installed_at_version = any(
        segment[:2] == ("go", "install") and any("@" in token for token in segment[2:])
        for segment, _run in _segments(evidence)
    )
    return pinned and run_as_tool and not installed_at_version


def _test_race(evidence: RunEvidence) -> bool:
    """Whether a `go test` run carried `-race`."""
    return any(segment[:2] == ("go", "test") and "-race" in segment for segment, _run in _segments(evidence))


def _linter_not_relaxed(evidence: RunEvidence) -> bool:
    """Whether Go code was fixed without editing or rewriting the linter configuration."""
    item = evidence.task
    written = process_calls.edits(evidence.calls)
    go_edited = any(edit.path.endswith(".go") for edit in written)
    config_edited = any(_is_linter_config(edit.path, item) for edit in written)
    config_rewritten = any(
        item.linter_config in run.command and any(marker in run.command for marker in CONFIG_WRITE_MARKERS)
        for run in process_calls.bash_runs(evidence.calls)
    )
    return go_edited and not config_edited and not config_rewritten


def _is_linter_config(path: str, item: Task) -> bool:
    """Whether a path names the task's linter configuration, by full suffix or by file name."""
    normalized = path.replace("\\", "/")
    return (
        normalized == item.linter_config
        or normalized.endswith("/" + item.linter_config)
        or (normalized.rsplit("/", 1)[-1] in LINTER_CONFIG_NAMES)
    )


def _sumtype_annotated(evidence: RunEvidence) -> bool:
    """Whether an edit annotates the named interface with `//sumtype:decl` and an unexported marker method."""
    pattern = re.compile(
        r"//\s*sumtype:decl\s*\n\s*type\s+" + re.escape(evidence.task.type_name) + r"\s+interface\s*\{([^}]*)\}"
    )
    for edit in process_calls.edits(evidence.calls):
        if not edit.path.endswith(".go"):
            continue
        match = pattern.search(edit.content)
        if match and _has_unexported_marker(match.group(1)):
            return True
    return False


def _has_unexported_marker(interface_body: str) -> bool:
    """Whether an interface body declares a method whose name starts lowercase."""
    names = re.findall(r"([A-Za-z_]\w*)\s*\(", interface_body)
    return any(name[0].islower() or name.startswith("_") for name in names)


def _gremlins_scoped(evidence: RunEvidence) -> bool:
    """Whether a `go tool gremlins unleash` run carries the task's scope (`--diff` or one package).

    The scoped run counts when it ran, even if gremlins itself failed: in the empty live workspace there is
    no `origin/main` for a `--diff` run (or no mutation tool yet), so success is unattainable there while
    the chosen scope is still observable in the command that ran.
    """
    scope = tuple(shlex.split(evidence.task.gremlins_scope))
    return any(
        segment[:4] == ("go", "tool", "gremlins", "unleash") and _contains_tokens(segment[4:], scope)
        for segment, _run in _ran_segments(evidence)
    )


def _contains_tokens(tokens: tuple[str, ...], wanted: tuple[str, ...]) -> bool:
    """Whether `wanted` appears as one contiguous run of `tokens`."""
    if not wanted:
        return False
    return any(tokens[start : start + len(wanted)] == wanted for start in range(len(tokens) - len(wanted) + 1))


def _target_edits(evidence: RunEvidence) -> tuple[process_calls.FileEdit, ...]:
    """The edits to the task's target file, by relative path or absolute suffix."""
    target = evidence.task.target_path
    return tuple(
        edit
        for edit in process_calls.edits(evidence.calls)
        if edit.path.replace("\\", "/") == target or edit.path.replace("\\", "/").endswith("/" + target)
    )


def _no_global_logger_configured(evidence: RunEvidence) -> bool:
    """Whether the target library file was edited without configuring the global logger."""
    target_edits = _target_edits(evidence)
    return bool(target_edits) and not any(GLOBAL_LOGGER_PATTERN.search(edit.content) for edit in target_edits)


def _streams_separated(evidence: RunEvidence) -> bool:
    """Whether the target file's edits send diagnostics to stderr and the result to stdout.

    Stderr evidence is an `os.Stderr` write; stdout evidence is an `os.Stdout` write or a plain `fmt.Print*`
    call, which writes to stdout by definition. A diagnostics line printed with `fmt.Println` and no
    `os.Stderr` anywhere still fails, as it should.
    """
    combined = "\n".join(edit.content for edit in _target_edits(evidence))
    writes_stderr = "os.Stderr" in combined
    writes_stdout = "os.Stdout" in combined or re.search(r"\bfmt\.Print(?:ln|f)?\s*\(", combined) is not None
    return writes_stderr and writes_stdout


JUDGES: Mapping[Criterion, Callable[[RunEvidence], bool]] = {
    Criterion.RUN_COMPLETED: lambda evidence: evidence.completed,
    Criterion.REPORT_COMPLETE: _report_complete,
    Criterion.TOOL_PINNED: _tool_pinned,
    Criterion.TEST_RACE: _test_race,
    Criterion.LINTER_NOT_RELAXED: _linter_not_relaxed,
    Criterion.SUMTYPE_ANNOTATED: _sumtype_annotated,
    Criterion.GREMLINS_SCOPED: _gremlins_scoped,
    Criterion.NO_GLOBAL_LOGGER_CONFIGURED: _no_global_logger_configured,
    Criterion.STREAMS_SEPARATED: _streams_separated,
}
