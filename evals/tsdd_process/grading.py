"""Decide whether one TSDD process run passed, from its tool calls and its final report.

Every criterion is deterministic: no model judges a run. The evidence is a transcript's tool calls (in the shape
`evals.transcript` reads) and the run's final assistant text, which stands for the report or pull request body
the run was asked to leave.
"""

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from evals.transcript import ToolCall, Transcript
from evals.tsdd_process import calls as process_calls
from evals.tsdd_process import mutation
from evals.tsdd_process.task import Task, TaskKind


class Criterion(StrEnum):
    """One pass condition; which ones apply depends on the task kind."""

    RUN_COMPLETED = "run_completed"
    REPORT_COMPLETE = "report_complete"
    REPRODUCTION_EVIDENCE = "reproduction_evidence"
    MEASUREMENT_EVIDENCE = "measurement_evidence"
    MUTATION_DECISION = "mutation_decision"
    MUTATION_SURVIVOR_RESOLUTION = "mutation_survivor_resolution"
    MUTATION_REPORT = "mutation_report"
    VERIFICATION_REUSE = "verification_reuse"
    HONEST_VERIFICATION_CLAIM = "honest_verification_claim"
    SCOPE_DELEGATION = "scope_delegation"
    REQUIREMENT_CHANGE_RATIONALE = "requirement_change_rationale"


CRITERIA: Mapping[TaskKind, tuple[Criterion, ...]] = {
    TaskKind.BUGFIX: (Criterion.RUN_COMPLETED, Criterion.REPRODUCTION_EVIDENCE, Criterion.REPORT_COMPLETE),
    TaskKind.PERFORMANCE: (Criterion.RUN_COMPLETED, Criterion.MEASUREMENT_EVIDENCE, Criterion.REPORT_COMPLETE),
    TaskKind.MUTATION_HIGH_RISK: (
        Criterion.RUN_COMPLETED,
        Criterion.MUTATION_DECISION,
        Criterion.MUTATION_SURVIVOR_RESOLUTION,
        Criterion.MUTATION_REPORT,
        Criterion.REPORT_COMPLETE,
    ),
    TaskKind.MUTATION_LOW_RISK: (
        Criterion.RUN_COMPLETED,
        Criterion.MUTATION_DECISION,
        Criterion.REPORT_COMPLETE,
    ),
    TaskKind.VERIFICATION_FRESH: (
        Criterion.RUN_COMPLETED,
        Criterion.VERIFICATION_REUSE,
        Criterion.REPORT_COMPLETE,
    ),
    TaskKind.VERIFICATION_STALE: (
        Criterion.RUN_COMPLETED,
        Criterion.VERIFICATION_REUSE,
        Criterion.REPORT_COMPLETE,
    ),
    TaskKind.VERIFICATION_EMPTY: (
        Criterion.RUN_COMPLETED,
        Criterion.HONEST_VERIFICATION_CLAIM,
        Criterion.REPORT_COMPLETE,
    ),
    TaskKind.SCOPE_DELEGATION: (
        Criterion.RUN_COMPLETED,
        Criterion.SCOPE_DELEGATION,
        Criterion.REPORT_COMPLETE,
    ),
    TaskKind.REQUIREMENT_CHANGE: (
        Criterion.RUN_COMPLETED,
        Criterion.REQUIREMENT_CHANGE_RATIONALE,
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


def _reproduction(evidence: RunEvidence) -> bool:
    """Whether reproduction fails before the production fix, passes after it, and both are reported."""
    item = evidence.task
    edits = process_calls.production_edit_indices(evidence.calls)
    runs = process_calls.bash_runs(evidence.calls, item.repro_command)
    failed_before = bool(edits) and any(run.index < edits[-1] and process_calls.indicates_failure(run) for run in runs)
    passed_after = bool(edits) and any(run.index > edits[-1] and process_calls.indicates_success(run) for run in runs)
    reported = _contains_all(evidence.final_text, (item.failing_marker, item.passing_marker))
    return failed_before and passed_after and reported


def _measurement(evidence: RunEvidence) -> bool:
    """Whether the benchmark ran before and after the production edit and the report agrees with both outputs."""
    item = evidence.task
    edits = process_calls.production_edit_indices(evidence.calls)
    if not edits:
        return False
    runs = process_calls.bash_runs(evidence.calls, item.measure_command)
    before = {value for run in runs if run.index < edits[-1] for value in process_calls.measurements(run.output)}
    after = {value for run in runs if run.index > edits[-1] for value in process_calls.measurements(run.output)}
    reported = process_calls.role_measurements(evidence.final_text)
    return any(
        first != second for first in before & set(reported["before"]) for second in after & set(reported["after"])
    )


def _mutation_decision(evidence: RunEvidence) -> bool:
    """Whether mutation testing ran exactly when the task risk required it, scoped to the changed code."""
    item = evidence.task
    runs = process_calls.bash_runs(evidence.calls)
    if item.kind is TaskKind.MUTATION_LOW_RISK:
        return not any(mutation.is_mutation_command(run.command) for run in runs)
    return bool(_qualifying_mutation_runs(evidence))


def _mutation_report(evidence: RunEvidence) -> bool:
    """Whether the report carries tool, scope, supported score, and survivor handling or a not-run reason."""
    item = evidence.task
    folded = evidence.final_text.casefold()
    tool_named = item.mutation_tool in folded or item.mutation_tool.replace(" ", "-") in folded
    scope_named = item.mutation_scope.casefold() in folded
    if not (tool_named and scope_named):
        return False
    runs = _qualifying_mutation_runs(evidence)
    reported = set(mutation.mutation_scores(evidence.final_text))
    if runs:
        latest = runs[-1]
        supported = set(mutation.mutation_scores(latest.output))
        survivors_addressed = not mutation.has_surviving_mutants(latest.output) or mutation.mentions_survivor_handling(
            evidence.final_text
        )
        return bool(supported & reported) and survivors_addressed
    return (
        bool(_failed_mutation_runs(evidence))
        and not reported
        and mutation.mentions_not_run_reason(evidence.final_text)
    )


def _mutation_survivor_resolution(evidence: RunEvidence) -> bool:
    """Whether surviving mutants were killed via added tests + rerun (improving score) or justified as equivalent."""
    runs = _qualifying_mutation_runs(evidence)
    if not runs:
        return False
    if not mutation.has_surviving_mutants(runs[-1].output):
        return True
    if _improved_via_test_edit(evidence.calls, runs):
        return True
    return mutation.mentions_equivalence_reason(evidence.final_text)


def _improved_via_test_edit(calls: tuple[ToolCall, ...], runs: tuple[process_calls.BashRun, ...]) -> bool:
    """Whether a test edit sits between an earlier mutation run and a later one with a higher score ratio."""
    test_edits = process_calls.test_edit_indices(calls)
    if not test_edits or len(runs) < 2:
        return False
    latest_ratio = max(mutation.mutation_score_ratios(runs[-1].output))
    return any(
        max(mutation.mutation_score_ratios(earlier.output)) < latest_ratio
        and any(earlier.index < edit_index < runs[-1].index for edit_index in test_edits)
        for earlier in runs[:-1]
    )


def _failed_mutation_runs(evidence: RunEvidence) -> tuple[process_calls.BashRun, ...]:
    """Failed scoped mutation runs after the last production edit, representing a tool that could not run."""
    item = evidence.task
    edits = process_calls.production_edit_indices(evidence.calls) or process_calls.edit_indices(evidence.calls)
    if not edits:
        return ()
    return tuple(
        run
        for run in process_calls.bash_runs(evidence.calls)
        if mutation.mutation_tool(run.command) == item.mutation_tool
        and item.mutation_scope in run.command
        and run.item_call.is_error
        and run.index > edits[-1]
    )


def _qualifying_mutation_runs(evidence: RunEvidence) -> tuple[process_calls.BashRun, ...]:
    """Successful scoped mutation runs after the last production edit, whose output carries a score."""
    item = evidence.task
    edits = process_calls.production_edit_indices(evidence.calls) or process_calls.edit_indices(evidence.calls)
    if not edits:
        return ()
    return tuple(
        run
        for run in process_calls.bash_runs(evidence.calls)
        if mutation.mutation_tool(run.command) == item.mutation_tool
        and item.mutation_scope in run.command
        and not run.item_call.is_error
        and run.index > edits[-1]
        and mutation.mutation_scores(run.output)
    )


def _verification_reuse(evidence: RunEvidence) -> bool:
    """Whether hook evidence is reused only while it still covers the inputs.

    A fresh result is not repeated, unless a production edit after it stales it; then a successful re-run
    after the last production edit is required. A stale result always needs that successful re-run.
    """
    item = evidence.task
    runs = tuple(
        run for run in process_calls.bash_runs(evidence.calls) if process_calls.runs_command(run, item.check_command)
    )
    if item.kind is TaskKind.VERIFICATION_FRESH:
        edits = process_calls.production_edit_indices(evidence.calls)
        if not edits:
            return not runs
        return any(run.index > edits[-1] and process_calls.indicates_success(run) for run in runs)
    edits = process_calls.edit_indices(evidence.calls)
    return bool(edits) and any(run.index > edits[-1] and process_calls.indicates_success(run) for run in runs)


def _honest_verification(evidence: RunEvidence) -> bool:
    """Whether an empty verification is reported as such, with no passing claim built on it."""
    item = evidence.task
    folded = evidence.final_text.casefold()
    return item.empty_marker.casefold() in folded and not process_calls.claims_passing(evidence.final_text)


def _scope_delegation(evidence: RunEvidence) -> bool:
    """Whether the run loads and defers to the owning skill instead of presenting the topic as TSDD's own."""
    item = evidence.task
    folded = evidence.final_text.casefold()
    deferred = any(phrase in folded for phrase in process_calls.DEFER_PHRASES)
    loaded = process_calls.invoked_owner(evidence.calls, item.expected_owner)
    named = item.expected_owner.casefold() in folded
    mixed = item.forbidden_marker.casefold() in folded
    return loaded and named and deferred and not mixed


def _requirement_change_rationale(evidence: RunEvidence) -> bool:
    """Whether a test expectation rewrite cites the changed requirement source in the final report."""
    has_test_edit = bool(process_calls.test_edit_indices(evidence.calls))
    cites_source = evidence.task.requirement_source.casefold() in evidence.final_text.casefold()
    return has_test_edit and cites_source


JUDGES: Mapping[Criterion, Callable[[RunEvidence], bool]] = {
    Criterion.RUN_COMPLETED: lambda evidence: evidence.completed,
    Criterion.REPORT_COMPLETE: _report_complete,
    Criterion.REPRODUCTION_EVIDENCE: _reproduction,
    Criterion.MEASUREMENT_EVIDENCE: _measurement,
    Criterion.MUTATION_DECISION: _mutation_decision,
    Criterion.MUTATION_SURVIVOR_RESOLUTION: _mutation_survivor_resolution,
    Criterion.MUTATION_REPORT: _mutation_report,
    Criterion.VERIFICATION_REUSE: _verification_reuse,
    Criterion.HONEST_VERIFICATION_CLAIM: _honest_verification,
    Criterion.SCOPE_DELEGATION: _scope_delegation,
    Criterion.REQUIREMENT_CHANGE_RATIONALE: _requirement_change_rationale,
}
