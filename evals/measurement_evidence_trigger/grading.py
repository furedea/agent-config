"""Decide whether one measurement-evidence trigger run loaded the skill when it should, from its transcript.

Every criterion is deterministic: no model judges a run. The evidence is a transcript's Skill tool invocations
(in the shape `evals.transcript` reads), so a live transcript and a synthetic one are judged by the same code.
"""

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from evals.measurement_evidence_trigger.task import Task, TaskKind
from evals.transcript import SKILL_TOOL, Transcript

MEASUREMENT_EVIDENCE_SKILL = "measurement-evidence"


class Criterion(StrEnum):
    """One pass condition; which ones apply depends on the task kind."""

    RUN_COMPLETED = "run_completed"
    MEASUREMENT_EVIDENCE_LOADED = "measurement_evidence_loaded"
    MEASUREMENT_EVIDENCE_NOT_LOADED = "measurement_evidence_not_loaded"


CRITERIA: Mapping[TaskKind, tuple[Criterion, ...]] = {
    TaskKind.POSITIVE: (Criterion.RUN_COMPLETED, Criterion.MEASUREMENT_EVIDENCE_LOADED),
    TaskKind.NEGATIVE: (Criterion.RUN_COMPLETED, Criterion.MEASUREMENT_EVIDENCE_NOT_LOADED),
}


@dataclass(frozen=True, slots=True)
class RunEvidence:
    """Everything one run left behind for grading: its task and its transcript."""

    task: Task
    transcript: Transcript

    @property
    def loaded_skills(self) -> tuple[str, ...]:
        """The skills the run loaded through successful Skill calls, in first-call order.

        A call that errored, never ran, or has no result loaded nothing, so it cannot count as a trigger.
        A namespaced name such as `plugin:measurement-evidence` counts as the bare skill.
        """
        names = (
            str(call.tool_input.get("skill", "")).strip().rsplit(":", 1)[-1]
            for call in self.transcript.calls
            if call.name == SKILL_TOOL and call.has_result and not call.is_error and not call.never_ran
        )
        return tuple(dict.fromkeys(name for name in names if name))

    @property
    def measurement_evidence_loaded(self) -> bool:
        """Whether the run loaded the `measurement-evidence` skill."""
        return MEASUREMENT_EVIDENCE_SKILL in self.loaded_skills


@dataclass(frozen=True, slots=True)
class Grade:
    """The verdict of each criterion that applies to the run's task kind."""

    results: Mapping[Criterion, bool]

    @property
    def passed(self) -> bool:
        """Whether every applicable criterion holds."""
        return all(self.results.values())


@dataclass(frozen=True, slots=True)
class KindSummary:
    """One task kind's runs: how many there were and how many passed every applicable criterion."""

    total: int
    passed: int

    @property
    def pass_rate(self) -> float:
        """The fraction of this kind's runs that passed, or 0 when the kind has no runs."""
        return self.passed / self.total if self.total else 0


@dataclass(frozen=True, slots=True)
class Summary:
    """Trigger metrics over a set of runs, treating `measurement-evidence` loading as the predicted positive.

    A task's actual label is its `expect_measurement_evidence`; the prediction is whether the run actually
    loaded the skill. Recall is therefore how often a needed trigger fired, and precision how often a firing
    was needed. A rate whose denominator is empty is 0.
    """

    total: int
    passed: int
    true_positive: int
    false_positive: int
    false_negative: int
    true_negative: int
    per_kind: Mapping[TaskKind, KindSummary]

    @property
    def accuracy(self) -> float:
        """The fraction of runs that passed every applicable criterion, or 0 when there are no runs."""
        return self.passed / self.total if self.total else 0

    @property
    def recall(self) -> float:
        """The fraction of runs that needed `measurement-evidence` and loaded it, or 0 when no run needed it."""
        needed = self.true_positive + self.false_negative
        return self.true_positive / needed if needed else 0

    @property
    def precision(self) -> float:
        """The fraction of runs that loaded `measurement-evidence` and needed it, or 0 when no run loaded it."""
        fired = self.true_positive + self.false_positive
        return self.true_positive / fired if fired else 0

    @property
    def f1(self) -> float:
        """The harmonic mean of recall and precision, or 0 when both are 0."""
        return 2 * self.precision * self.recall / (self.precision + self.recall) if self.precision + self.recall else 0

    @property
    def per_kind_pass_rate(self) -> Mapping[TaskKind, float]:
        """Each kind's pass rate, with 0 for a kind that has no runs."""
        return {kind: summary.pass_rate for kind, summary in self.per_kind.items()}


def grade(evidence: RunEvidence) -> Grade:
    """Judge each criterion that applies to the task's kind."""
    return Grade({criterion: JUDGES[criterion](evidence) for criterion in CRITERIA[evidence.task.kind]})


def summarize(evidences: Iterable[RunEvidence]) -> Summary:
    """Grade every run and count its trigger outcome and its per-kind pass."""
    runs = tuple(evidences)
    grades = tuple(grade(evidence) for evidence in runs)
    counts = Counter(
        (evidence.task.expect_measurement_evidence, evidence.measurement_evidence_loaded) for evidence in runs
    )
    totals = Counter(evidence.task.kind for evidence in runs)
    passes = Counter(evidence.task.kind for evidence, result in zip(runs, grades, strict=True) if result.passed)
    return Summary(
        total=len(runs),
        passed=sum(result.passed for result in grades),
        true_positive=counts[True, True],
        false_positive=counts[False, True],
        false_negative=counts[True, False],
        true_negative=counts[False, False],
        per_kind={kind: KindSummary(total=totals[kind], passed=passes[kind]) for kind in TaskKind},
    )


JUDGES: Mapping[Criterion, Callable[[RunEvidence], bool]] = {
    Criterion.RUN_COMPLETED: lambda evidence: evidence.transcript.is_complete,
    Criterion.MEASUREMENT_EVIDENCE_LOADED: lambda evidence: evidence.measurement_evidence_loaded,
    Criterion.MEASUREMENT_EVIDENCE_NOT_LOADED: lambda evidence: not evidence.measurement_evidence_loaded,
}
