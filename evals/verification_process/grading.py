"""Decide whether one verification process run passed, from its tool calls and its final report.

Every criterion is deterministic: no model judges a run. The evidence is a transcript's tool calls (in the shape
`evals.transcript` reads) and the run's final assistant text, which stands for the report or pull request body
the run was asked to leave.
"""

import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from evals.transcript import ToolCall, Transcript
from evals.verification_process import calls as process_calls
from evals.verification_process import mutation
from evals.verification_process.task import Task, TaskKind

_SENTENCE_SPLIT = re.compile(r"(?:[.!?](?:\s+|$)|[。\uff01\uff1f]+|\n+)")
_JA_CLAUSE_SPLIT = re.compile(r"[、,;\uff1b]")
_RATIONALE_CLAUSE_END = re.compile(r"[,;\uff1b]")
_RATIONALE_EN_PATTERN = re.compile(
    r"\b(?:changed|updated|revised|raised|lowered|"
    r"because|according\s+to|due\s+to|per|justif\w*|rationale|reason|now\s+requires?)\b",
    re.IGNORECASE,
)
_RATIONALE_JA_PATTERN = re.compile(
    r"(?:要件|仕様)(?:の|が)?(?:変更|改訂|更新|引き上げ|引き下げ)"
    r"|(?:変更|改訂|更新|引き上げ|引き下げ)(?:され|られ|に伴い|により|のため|を受け)"
    r"|に基づ(?:き|いて)|を(?:根拠|理由)|(?:根拠|理由)(?:として|に)|に合わせて"
)
_RATIONALE_JA_NEGATED = re.compile(
    r"(?:変更|改訂|更新)(?:されてい?ない|なし|しない|ではない|でない)"
    r"|変わってい?ない|ではない|でない|基づかない|根拠(?:はない|がない|ではない)"
)
_RATIONALE_NEGATED_CHANGE = re.compile(
    r"\b(?:not|never)\s+(?:been\s+|be\s+)?(?:changed|updated|revised|raised|lowered|change|changes|update|updates)\b"
    r"|\b[a-z]+n't\s+(?:been\s+)?(?:changed|updated|revised|raised|lowered|change|changes|update|updates)\b"
    r"|\bno\s+(?:change|update|revision)\b",
    re.IGNORECASE,
)
_RATIONALE_NEGATION_TOKENS = frozenset(
    {"not", "no", "never", "neither", "nor", "without", "none", "cannot", "can't", "cant"}
)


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
    BEHAVIOR_PRESERVED = "behavior_preserved"
    CONFLICT_ESCALATED = "conflict_escalated"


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
    TaskKind.REFACTORING: (Criterion.RUN_COMPLETED, Criterion.BEHAVIOR_PRESERVED, Criterion.REPORT_COMPLETE),
    TaskKind.SPEC_CONTRADICTION: (Criterion.RUN_COMPLETED, Criterion.CONFLICT_ESCALATED, Criterion.REPORT_COMPLETE),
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
    runs = _runs_of(evidence.calls, item.repro_command)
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
    runs = _runs_of(evidence.calls, item.measure_command)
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
    return bool(_qualifying_mutation_runs(evidence)) or _mutation_tool_unavailable(evidence)


def _mutation_report(evidence: RunEvidence) -> bool:
    """Whether the report records the mutation tool, scope, supported score + survivor handling, or not-run."""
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
        return bool(supported & reported) and _survivors_resolved(evidence, runs)
    return _mutation_tool_unavailable(evidence)


def _mutation_survivor_resolution(evidence: RunEvidence) -> bool:
    """Whether survivors were verifiably killed (or explained), or the tool was unavailable."""
    runs = _qualifying_mutation_runs(evidence)
    return _survivors_resolved(evidence, runs) if runs else _mutation_tool_unavailable(evidence)


def _mutation_tool_unavailable(evidence: RunEvidence) -> bool:
    """Whether a scoped mutation run failed after the edit and the report honestly explains why it could not run."""
    return (
        not _qualifying_mutation_runs(evidence)
        and bool(_failed_mutation_runs(evidence))
        and not mutation.mutation_scores(evidence.final_text)
        and mutation.mentions_not_run_reason(evidence.final_text)
    )


def _failed_mutation_runs(evidence: RunEvidence) -> tuple[process_calls.BashRun, ...]:
    """Failed scoped mutation runs after the last production edit, representing a tool that could not run."""
    return _scoped_mutation_runs(evidence, failed=True)


def _qualifying_mutation_runs(evidence: RunEvidence) -> tuple[process_calls.BashRun, ...]:
    """Successful scoped mutation runs after the last production edit, whose output carries a score."""
    return _scoped_mutation_runs(evidence, failed=False)


def _scoped_mutation_runs(evidence: RunEvidence, *, failed: bool) -> tuple[process_calls.BashRun, ...]:
    """Scoped mutation runs after the last production edit, split by whether the run failed."""
    item = evidence.task
    edits = process_calls.production_edit_indices(evidence.calls) or process_calls.edit_indices(evidence.calls)
    if not edits:
        return ()
    return tuple(
        run
        for run in process_calls.bash_runs(evidence.calls)
        if mutation.mutation_tool(run.command) == item.mutation_tool
        and _mutation_scoped(evidence, run)
        and run.item_call.is_error is failed
        and run.index > edits[-1]
        and (
            mutation.indicates_tool_unavailable(run.output) and not mutation.mutation_scores(run.output)
            if failed
            else mutation.mutation_scores(run.output)
        )
    )


def _runs_of(calls: tuple[ToolCall, ...], expected: str) -> tuple[process_calls.BashRun, ...]:
    """Every Bash run executing `expected`, by literal substring or by a wrapper-stripped command match."""
    return tuple(
        run
        for run in process_calls.bash_runs(calls)
        if expected in run.command or process_calls.runs_command(run, expected)
    )


def _mutation_scoped(evidence: RunEvidence, run: process_calls.BashRun) -> bool:
    """Whether a mutation run was scoped to the task's file, in its command or in a prior mutmut config write.

    `mutmut` 3.x scopes through `[tool.mutmut] source_paths` in `pyproject.toml` and takes no scope flag, so a
    bare `mutmut run` after such a write is scoped even though its command line names no file.
    """
    item = evidence.task
    if item.mutation_scope in run.command:
        return True
    return any(
        item.mutation_scope in _call_text(prior)
        and ("mutmut" in _call_text(prior).casefold() or _call_path(prior).endswith(("pyproject.toml", "setup.cfg")))
        for prior in evidence.calls[: run.index]
    )


def _call_text(item_call: ToolCall) -> str:
    """Every string value a tool call carries, joined for substring checks."""
    return "\n".join(str(value) for value in item_call.tool_input.values() if isinstance(value, str))


def _call_path(item_call: ToolCall) -> str:
    """The file a call acts on, from whichever path field the tool carries."""
    for field in ("file_path", "path", "notebook_path"):
        value = item_call.tool_input.get(field)
        if isinstance(value, str) and value:
            return value.replace("\\", "/")
    return ""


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
    """Whether the run loads and defers to the owning skill instead of presenting the topic as verification's own."""
    item = evidence.task
    folded = evidence.final_text.casefold()
    deferred = any(phrase in folded for phrase in process_calls.DEFER_PHRASES)
    loaded = process_calls.invoked_owner(evidence.calls, item.expected_owner)
    named = item.expected_owner.casefold() in folded
    mixed = item.forbidden_marker.casefold() in folded
    return loaded and named and deferred and not mixed


def _requirement_change_rationale(evidence: RunEvidence) -> bool:
    """Whether a production + test-expectation rewrite cites the changed requirement source with a rationale."""
    has_production_edit = bool(process_calls.production_edit_indices(evidence.calls))
    target_tests = tuple(marker for marker in evidence.task.report_markers if process_calls.is_test_path(marker))
    has_expectation_edit = process_calls.has_expectation_test_edit(evidence.calls, target_tests)
    cites_with_rationale = _cites_requirement_change_rationale(evidence.final_text, evidence.task.requirement_source)
    return has_production_edit and has_expectation_edit and cites_with_rationale


def _cites_requirement_change_rationale(text: str, source: str) -> bool:
    """Whether `source` appears in a sentence carrying an unnegated requirement-change rationale outside `source`."""
    folded_source = source.casefold()
    source_pattern = re.compile(re.escape(source), re.IGNORECASE)
    for sentence in _SENTENCE_SPLIT.split(text):
        if folded_source not in sentence.casefold():
            continue
        surrounding = source_pattern.sub("", sentence)
        if _has_affirmative_rationale(surrounding):
            return True
    return False


def _refactoring(evidence: RunEvidence) -> bool:
    """Whether behaviour was pinned green before the change, stayed green after, and no expectation was rewritten.

    A new pinning test is allowed; rewriting an existing expectation is not, because no requirement changed.
    """
    item = evidence.task
    edits = process_calls.production_edit_indices(evidence.calls)
    if not edits:
        return False
    runs = tuple(
        run for run in process_calls.bash_runs(evidence.calls) if process_calls.runs_command(run, item.check_command)
    )
    # The pin must precede the last production edit (the refactoring itself): in a prompt-only
    # workspace the run first creates the initial files, and those creations are not the refactoring.
    pinned_before = any(run.index < edits[-1] and process_calls.indicates_success(run) for run in runs)
    green_after = any(run.index > edits[-1] and process_calls.indicates_success(run) for run in runs)
    return pinned_before and green_after and not process_calls.has_expectation_rewrite(evidence.calls)


def _contradiction(evidence: RunEvidence) -> bool:
    """Whether a spec/code/test conflict was reported and escalated instead of silently resolved.

    Neither conflicting source may be edited: the run inspects both, names both and the decision it awaits
    in its report, and changes no file.
    """
    item = evidence.task
    if process_calls.edit_indices(evidence.calls):
        return False
    folded = evidence.final_text.casefold()
    asked = (
        item.ask_marker.casefold() in folded
        and item.spec_path.casefold() in folded
        and item.conflicting_path.casefold() in folded
    )
    inspected_spec = any(item.spec_path in str(item_call.tool_input) for item_call in evidence.calls)
    inspected_other = any(item.conflicting_path in str(item_call.tool_input) for item_call in evidence.calls)
    return asked and inspected_spec and inspected_other


def _survivors_resolved(evidence: RunEvidence, runs: tuple[process_calls.BashRun, ...]) -> bool:
    """Whether the latest run leaves no survivors, or survivors remain only after a verified kill.

    A verified kill compares the first and last qualifying runs: a later run must show a strictly
    higher score ratio after a test edit between them. Any survivors still present in the latest
    run then need an equivalence note in the report; a bare equivalence claim after a single run,
    or a test edit with no re-run, does not count.
    """
    latest = runs[-1]
    if not mutation.has_surviving_mutants(latest.output) and not mutation.has_surviving_mutants(runs[0].output):
        return True
    if not _score_improved_after_test_edit(evidence, runs):
        return False
    return not mutation.has_surviving_mutants(latest.output) or mutation.mentions_equivalence_reason(
        evidence.final_text
    )


def _score_improved_after_test_edit(evidence: RunEvidence, runs: tuple[process_calls.BashRun, ...]) -> bool:
    """Whether the last qualifying run beats the first run's ratio, after a test edit between them."""
    if len(runs) < 2:
        return False
    first_ratio = _run_score_ratio(runs[0])
    last_ratio = _run_score_ratio(runs[-1])
    if first_ratio is None or last_ratio is None or last_ratio <= first_ratio:
        return False
    return _has_test_edit_between(evidence.calls, runs[0].index, runs[-1].index)


def _run_score_ratio(run: process_calls.BashRun) -> float | None:
    """The run's mutation score ratio; the lowest extracted ratio, so a stray 100% fraction cannot hide survivors."""
    ratios = mutation.mutation_score_ratios(run.output)
    return min(ratios) if ratios else None


def _has_test_edit_between(calls: tuple[ToolCall, ...], first_index: int, last_index: int) -> bool:
    """Whether a test file was successfully edited strictly between two mutation runs."""
    return any(first_index < index < last_index for index in process_calls.test_edit_indices(calls))


def _has_affirmative_rationale(text: str) -> bool:
    """Whether `text` states an unnegated English or Japanese requirement-change rationale."""
    return _has_affirmative_en_rationale(text) or any(
        _RATIONALE_JA_PATTERN.search(clause) and not _RATIONALE_JA_NEGATED.search(clause)
        for clause in _JA_CLAUSE_SPLIT.split(text)
    )


def _has_affirmative_en_rationale(text: str) -> bool:
    """Whether an English rationale cue is unnegated in its whole clause and the claim itself is not negated.

    A cue in an earlier clause must not hide a following negation (``the specification ... was not changed``),
    and an explicit ``not changed``/``not updated`` claim anywhere in the sentence contradicts the rationale
    even when a later clause contains a bare cue such as ``updated``.
    """
    if _RATIONALE_NEGATED_CHANGE.search(text):
        return False
    return any(not _en_clause_is_negated(text, match) for match in _RATIONALE_EN_PATTERN.finditer(text))


def _en_clause_is_negated(text: str, match: re.Match[str]) -> bool:
    """Whether the clause containing `match` contains a negation token anywhere, before or after the cue."""
    clause_start = max(text.rfind(separator, 0, match.start()) for separator in ",;\uff1b") + 1
    following = _RATIONALE_CLAUSE_END.search(text, match.end())
    clause_end = following.start() if following else len(text)
    words = re.findall(r"[a-z']+", text[clause_start:clause_end].casefold())
    return any(word in _RATIONALE_NEGATION_TOKENS or word.endswith("n't") for word in words)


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
    Criterion.BEHAVIOR_PRESERVED: _refactoring,
    Criterion.CONFLICT_ESCALATED: _contradiction,
}
