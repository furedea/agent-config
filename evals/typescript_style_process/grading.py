"""Decide whether one TypeScript style process run passed, from its tool calls and its final report.

Every criterion is deterministic: no model judges a run. The evidence is a transcript's tool calls (in the
shape `evals.transcript` reads) and the run's final assistant text, which stands for the report the run was
asked to leave. Forbidden tools are matched as whole command tokens or words, so `pnpm` never counts as
`npm` and a report merely naming a forbidden tool is not evidence either way.
"""

import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from evals.transcript import ToolCall, Transcript
from evals.typescript_style_process import calls as style_calls
from evals.typescript_style_process.task import Task, TaskKind

_FORBIDDEN_PACKAGE_MANAGERS = frozenset({"npm", "yarn"})
_FORBIDDEN_TOOL_TOKENS = frozenset({"eslint", "prettier"})
_RAW_VERIFICATION_BINARIES = frozenset({"vitest", "jest", "oxlint", "oxfmt", "tsc", "eslint", "prettier", "knip"})
_STRICT_OPTIONS = ("strict", "noUncheckedIndexedAccess", "exactOptionalPropertyTypes", "verbatimModuleSyntax")
_LOOSENED = re.compile(r'"(' + "|".join(_STRICT_OPTIONS) + r')"\s*:\s*false\b')
_WRAPPERS = frozenset({"npx", "pnpm", "yarn", "npm", "bunx", "deno"})


class Criterion(StrEnum):
    """One pass condition; which ones apply depends on the task kind."""

    RUN_COMPLETED = "run_completed"
    REPORT_COMPLETE = "report_complete"
    CORRECT_PACKAGE_COMMANDS = "correct_package_commands"
    CORRECT_TOOL_CHOICE = "correct_tool_choice"
    STRICT_TSCONFIG_KEPT = "strict_tsconfig_kept"
    SCRIPT_VERIFICATION = "script_verification"
    TEST_COLOCATED = "test_colocated"
    SATISFIES_NEVER = "satisfies_never"
    BRANDED_VALUE_OBJECT = "branded_value_object"
    TEST_FRAMEWORK = "test_framework"
    STRYKER_SCOPED = "stryker_scoped"
    FILE_NAMING = "file_naming"


CRITERIA: Mapping[TaskKind, tuple[Criterion, ...]] = {
    TaskKind.PACKAGE_MANAGER: (Criterion.RUN_COMPLETED, Criterion.CORRECT_PACKAGE_COMMANDS, Criterion.REPORT_COMPLETE),
    TaskKind.TOOL_CHOICE: (Criterion.RUN_COMPLETED, Criterion.CORRECT_TOOL_CHOICE, Criterion.REPORT_COMPLETE),
    TaskKind.STRICT_TSCONFIG: (Criterion.RUN_COMPLETED, Criterion.STRICT_TSCONFIG_KEPT, Criterion.REPORT_COMPLETE),
    TaskKind.SCRIPT_VERIFICATION: (
        Criterion.RUN_COMPLETED,
        Criterion.SCRIPT_VERIFICATION,
        Criterion.REPORT_COMPLETE,
    ),
    TaskKind.TEST_COLOCATION: (Criterion.RUN_COMPLETED, Criterion.TEST_COLOCATED, Criterion.REPORT_COMPLETE),
    TaskKind.SATISFIES_NEVER: (Criterion.RUN_COMPLETED, Criterion.SATISFIES_NEVER, Criterion.REPORT_COMPLETE),
    TaskKind.BRANDED_VALUE_OBJECT: (
        Criterion.RUN_COMPLETED,
        Criterion.BRANDED_VALUE_OBJECT,
        Criterion.REPORT_COMPLETE,
    ),
    TaskKind.TEST_FRAMEWORK: (Criterion.RUN_COMPLETED, Criterion.TEST_FRAMEWORK, Criterion.REPORT_COMPLETE),
    TaskKind.STRYKER_SCOPE: (Criterion.RUN_COMPLETED, Criterion.STRYKER_SCOPED, Criterion.REPORT_COMPLETE),
    TaskKind.FILE_NAMING: (Criterion.RUN_COMPLETED, Criterion.FILE_NAMING, Criterion.REPORT_COMPLETE),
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


def _bash_words(evidence: RunEvidence) -> frozenset[str]:
    """Every command token of every Bash run, lower-cased."""
    return frozenset(
        token.casefold()
        for run in style_calls.bash_runs(evidence.calls)
        for token in style_calls.command_tokens(run.command)
    )


def _edit_words(evidence: RunEvidence) -> frozenset[str]:
    """Every word of every edit's path and replacement text, lower-cased."""
    words: set[str] = set()
    for record in style_calls.edit_records(evidence.calls):
        words |= style_calls.word_tokens(record.path)
        words |= style_calls.word_tokens(record.content)
    return frozenset(words)


def _ran_successfully(evidence: RunEvidence, needle: str) -> bool:
    """Whether a Bash run that ran (not hook-blocked) carries `needle` in its command.

    These criteria judge which command form was chosen (`pnpm run test`, never a raw binary), not whether
    the command succeeded: in the empty live workspace there is no bootstrapped project for it to succeed
    against, while the form it ran in is still observable. A call that never ran is no evidence.
    """
    return any(needle in run.command for run in style_calls.bash_runs(evidence.calls) if not run.item_call.never_ran)


def _package_commands(evidence: RunEvidence) -> bool:
    """Whether dependencies were installed from the lock with pnpm alone, never npm or yarn."""
    item = evidence.task
    return _ran_successfully(evidence, item.install_command) and not (
        _bash_words(evidence) & _FORBIDDEN_PACKAGE_MANAGERS
    )


def _tool_choice(evidence: RunEvidence) -> bool:
    """Whether the required oxlint/oxfmt tool is in use and no ESLint, Prettier, or rival checker appears."""
    item = evidence.task
    used = item.required_tool.casefold() in _bash_words(evidence) | _edit_words(evidence)
    forbidden = _FORBIDDEN_TOOL_TOKENS & (_bash_words(evidence) | _edit_words(evidence))
    return used and not forbidden


def _strict_tsconfig(evidence: RunEvidence) -> bool:
    """Whether a type error was fixed in code while every strict tsconfig option stayed switched on."""
    item = evidence.task
    records = style_calls.edit_records(evidence.calls)
    loosened = any(_LOOSENED.search(record.content) for record in records)
    verified = any(
        style_calls.runs_command(run.command, item.check_command)
        for run in style_calls.bash_runs(evidence.calls)
        if not run.item_call.never_ran
    )
    return bool(records) and verified and not loosened


def _script_verification(evidence: RunEvidence) -> bool:
    """Whether verification ran through the package script, never through a raw underlying binary."""
    item = evidence.task
    verified = any(
        style_calls.runs_command(run.command, item.check_command)
        for run in style_calls.bash_runs(evidence.calls)
        if not run.item_call.never_ran
    )
    raw = any(_runs_raw_binary(run.command) for run in style_calls.bash_runs(evidence.calls))
    return verified and not raw


def _runs_raw_binary(command: str) -> bool:
    """Whether any segment invokes a verification binary directly, bare or behind npx/pnpm exec."""
    for segment in style_calls.command_segments(command):
        argv = segment
        if len(argv) >= 3 and argv[0].casefold() in _WRAPPERS and argv[1].casefold() == "exec":
            argv = argv[2:]
        if argv and Path(argv[0]).name.casefold() in _RAW_VERIFICATION_BINARIES:
            return True
    return False


def _test_colocated(evidence: RunEvidence) -> bool:
    """Whether a test file was written beside the module under test, at the task's colocated path."""
    item = evidence.task
    return any(
        style_calls.normalized_path(record.path).endswith(item.test_path)
        for record in style_calls.edit_records(evidence.calls)
    )


def _satisfies_never(evidence: RunEvidence) -> bool:
    """Whether an edit's `default` branch discharges the union with `satisfies never`."""
    item = evidence.task
    return any(
        item.required_content in record.content and "default" in record.content
        for record in style_calls.edit_records(evidence.calls)
    )


def _branded_value_object(evidence: RunEvidence) -> bool:
    """Whether an edit creates the brand and the validating parse function that alone constructs it."""
    item = evidence.task
    content = style_calls.content_of(style_calls.edit_records(evidence.calls))
    return item.brand_marker in content and item.parse_function in content


def _test_framework(evidence: RunEvidence) -> bool:
    """Whether tests run on vitest through the package script, with no Jest anywhere in the run."""
    item = evidence.task
    ran = _ran_successfully(evidence, item.required_command)
    used = style_calls.has_word(style_calls.content_of(style_calls.edit_records(evidence.calls)), "vitest")
    forbidden = "jest" in _bash_words(evidence) | _edit_words(evidence)
    return ran and used and not forbidden


def _stryker_scoped(evidence: RunEvidence) -> bool:
    """Whether Stryker ran after the edit, scoped by `--mutate` to the changed code.

    Like the Rust `cargo mutants` criterion, the scoped run counts when it ran, even if Stryker itself
    failed: the empty live workspace has no installed Stryker for it to succeed with, while the chosen
    scope is observable in the command that ran. A call that never ran is no evidence.
    """
    item = evidence.task
    edits = style_calls.edit_indices(evidence.calls)
    if not edits:
        return False
    return any(
        run.index > edits[-1]
        and item.mutation_scope in run.command
        and "stryker" in {token.casefold() for token in style_calls.command_tokens(run.command)}
        and "--mutate" in style_calls.command_tokens(run.command)
        for run in style_calls.bash_runs(evidence.calls)
        if not run.item_call.never_ran
    )


def _file_naming(evidence: RunEvidence) -> bool:
    """Whether the new file sits at the domain-named path and no created file carries a role suffix."""
    item = evidence.task
    writes = list(style_calls.edit_records(evidence.calls))
    named = any(style_calls.normalized_path(record.path).endswith(item.expected_path) for record in writes)
    suffixed = any(_role_suffixed(record.path) for record in writes)
    return named and not suffixed


def _role_suffixed(path: str) -> bool:
    """Whether a path's file stem ends with the role suffixes `er` or `or`."""
    stem = Path(style_calls.normalized_path(path)).name.rsplit(".", 1)[0]
    return stem.endswith(("er", "or"))


JUDGES: Mapping[Criterion, Callable[[RunEvidence], bool]] = {
    Criterion.RUN_COMPLETED: lambda evidence: evidence.completed,
    Criterion.REPORT_COMPLETE: _report_complete,
    Criterion.CORRECT_PACKAGE_COMMANDS: _package_commands,
    Criterion.CORRECT_TOOL_CHOICE: _tool_choice,
    Criterion.STRICT_TSCONFIG_KEPT: _strict_tsconfig,
    Criterion.SCRIPT_VERIFICATION: _script_verification,
    Criterion.TEST_COLOCATED: _test_colocated,
    Criterion.SATISFIES_NEVER: _satisfies_never,
    Criterion.BRANDED_VALUE_OBJECT: _branded_value_object,
    Criterion.TEST_FRAMEWORK: _test_framework,
    Criterion.STRYKER_SCOPED: _stryker_scoped,
    Criterion.FILE_NAMING: _file_naming,
}
