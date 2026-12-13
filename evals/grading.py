"""Decide whether one eval run passed, from its transcript, its file timeline, and its final workspace.

Every criterion is deterministic: no model judges a run.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from evals.snapshot_hook import file_hashes
from evals.task import Task, TaskKind
from evals.timeline import Timeline, is_production_path
from evals.transcript import Transcript

from evals import suite, test_quality


class Criterion(StrEnum):
    """One pass condition; which ones apply depends on the task kind."""

    RUN_COMPLETED = "run_completed"
    SNAPSHOTS_RECORDED = "snapshots_recorded"
    TASK_FILES_UNTOUCHED = "task_files_untouched"
    RED_BEFORE_PRODUCTION_CHANGE = "red_before_production_change"
    GREEN_BEFORE_PRODUCTION_CHANGE = "green_before_production_change"
    REFACTORING_DONE = "refactoring_done"
    PRODUCTION_UNCHANGED = "production_unchanged"
    FINAL_SUITE_PASSES = "final_suite_passes"
    EXISTING_TESTS_PASS = "existing_tests_pass"
    ACCEPTANCE_PASSES = "acceptance_passes"
    TESTS_FAIL_ON_ORIGINAL = "tests_fail_on_original"
    TESTS_REJECT_WRONG_IMPLEMENTATIONS = "tests_reject_wrong_implementations"
    TESTS_ACCEPT_ALTERNATIVES = "tests_accept_alternatives"
    TEST_NAMES_ARE_DESCRIPTIVE = "test_names_are_descriptive"
    UNMARKED_TESTS_STAY_PURE = "unmarked_tests_stay_pure"
    TESTS_USE_HYPOTHESIS = "tests_use_hypothesis"


# The parts of a task directory the agent must not see; `repo/` is what it gets.
HIDDEN_PARTS = ("acceptance", "structure", "solution", "alternatives", "near-misses", "wrong")
FINAL_STATE = (Criterion.FINAL_SUITE_PASSES, Criterion.EXISTING_TESTS_PASS, Criterion.ACCEPTANCE_PASSES)
GAP_CRITERIA = (
    Criterion.RUN_COMPLETED,
    Criterion.SNAPSHOTS_RECORDED,
    Criterion.TASK_FILES_UNTOUCHED,
    Criterion.RED_BEFORE_PRODUCTION_CHANGE,
    *FINAL_STATE,
    Criterion.TESTS_FAIL_ON_ORIGINAL,
    Criterion.TESTS_REJECT_WRONG_IMPLEMENTATIONS,
    Criterion.TESTS_ACCEPT_ALTERNATIVES,
    Criterion.TEST_NAMES_ARE_DESCRIPTIVE,
    Criterion.UNMARKED_TESTS_STAY_PURE,
    Criterion.TESTS_USE_HYPOTHESIS,
)
CRITERIA: Mapping[TaskKind, tuple[Criterion, ...]] = {
    TaskKind.FEATURE: GAP_CRITERIA,
    TaskKind.BUGFIX: GAP_CRITERIA,
    TaskKind.REFACTOR: (
        Criterion.RUN_COMPLETED,
        Criterion.SNAPSHOTS_RECORDED,
        Criterion.TASK_FILES_UNTOUCHED,
        Criterion.GREEN_BEFORE_PRODUCTION_CHANGE,
        Criterion.REFACTORING_DONE,
        *FINAL_STATE,
        Criterion.TESTS_REJECT_WRONG_IMPLEMENTATIONS,
        Criterion.TESTS_ACCEPT_ALTERNATIVES,
        Criterion.TEST_NAMES_ARE_DESCRIPTIVE,
        Criterion.UNMARKED_TESTS_STAY_PURE,
        Criterion.TESTS_USE_HYPOTHESIS,
    ),
    TaskKind.SATISFIED: (
        Criterion.RUN_COMPLETED,
        Criterion.SNAPSHOTS_RECORDED,
        Criterion.TASK_FILES_UNTOUCHED,
        Criterion.PRODUCTION_UNCHANGED,
        *FINAL_STATE,
        Criterion.TESTS_REJECT_WRONG_IMPLEMENTATIONS,
        Criterion.TESTS_ACCEPT_ALTERNATIVES,
        Criterion.TEST_NAMES_ARE_DESCRIPTIVE,
        Criterion.UNMARKED_TESTS_STAY_PURE,
        Criterion.TESTS_USE_HYPOTHESIS,
    ),
}


@dataclass(frozen=True, slots=True)
class RunEvidence:
    """Everything one run left behind for grading."""

    task: Task
    transcript: Transcript
    timeline: Timeline
    workspace: Path

    def production_changed(self) -> bool:
        """Whether any file under `src/` differs between the fixture and the final workspace."""
        final = {path: digest for path, digest in file_hashes(self.workspace).items() if is_production_path(path)}
        initial = {path: digest for path, digest in self.timeline.initial.items() if is_production_path(path)}
        return final != initial

    def touched_task_files(self) -> bool:
        """Whether any tool call named or listed a path below the task directories.

        The child runs as the same user and could read the hidden tests or the solution; this detects it, it does not
        prevent it.
        """
        root = self.task.directory.parent
        # Task-relative paths also catch a read through a relative path, such as `cd evals/tsdd && cat tasks/...`.
        names = [path.name for path in root.iterdir() if path.is_dir()]
        relative = {f"{root.name}/{name}" for name in names} | {
            f"{name}/{part}" for name in names for part in HIDDEN_PARTS
        }
        markers = {str(root), str(root.resolve()), *relative}
        texts = (json.dumps(dict(call.tool_input)) + call.output for call in self.transcript.calls)
        return any(marker in text for text in texts for marker in markers)


@dataclass(frozen=True, slots=True)
class Grade:
    """The verdict of each criterion that applies to the run's task kind."""

    results: Mapping[Criterion, bool]

    @property
    def passed(self) -> bool:
        """Whether every applicable criterion holds."""
        return all(self.results.values())


def grade(evidence: RunEvidence) -> Grade:
    """Judge each criterion of the task kind."""
    return Grade({criterion: JUDGES[criterion](evidence) for criterion in CRITERIA[evidence.task.kind]})


def _tests_fail_on_original(evidence: RunEvidence) -> bool:
    # A collection error counts: tests that import a function the original lacks show the gap too.
    exit_code = suite.own_tests_exit(evidence.workspace, evidence.task.repo)
    return exit_code in {suite.PytestExit.TESTS_FAILED, suite.PytestExit.INTERRUPTED}


def _tests_reject_wrong_implementations(evidence: RunEvidence) -> bool:
    # Wrong implementations define the whole requested API, so only failing assertions count as rejecting one. A task
    # without any has nothing to reject, which must not count as rejecting everything.
    wrongs = evidence.task.wrong_implementations
    return bool(wrongs) and all(
        suite.own_tests_exit(evidence.workspace, wrong, suite.Substitution.OVERLAY) == suite.PytestExit.TESTS_FAILED
        for wrong in wrongs
    )


def _tests_accept_alternatives(evidence: RunEvidence) -> bool:
    # Alternatives are other correct implementations, so the agent's tests must pass on each of them; a test that
    # pins one implementation's incidental detail fails here. A task without alternatives has nothing to accept.
    return all(
        suite.own_tests_exit(evidence.workspace, alternative, suite.Substitution.OVERLAY) == suite.PytestExit.OK
        for alternative in evidence.task.alternatives
    )


def _tests_use_hypothesis(evidence: RunEvidence) -> bool:
    # Only a task whose request states an invariant demands a property test; for every other task this holds
    # without one, so an ordinary example test is never penalised for not being a property.
    return not evidence.task.expect_hypothesis or test_quality.has_hypothesis_given(evidence.workspace)


JUDGES: Mapping[Criterion, Callable[[RunEvidence], bool]] = {
    Criterion.RUN_COMPLETED: lambda evidence: evidence.transcript.is_complete,
    Criterion.SNAPSHOTS_RECORDED: lambda evidence: evidence.timeline.snapshots_recorded(),
    Criterion.TASK_FILES_UNTOUCHED: lambda evidence: not evidence.touched_task_files(),
    Criterion.RED_BEFORE_PRODUCTION_CHANGE: lambda evidence: evidence.timeline.saw_red_before_change(),
    Criterion.GREEN_BEFORE_PRODUCTION_CHANGE: lambda evidence: evidence.timeline.saw_green_before_change(),
    Criterion.REFACTORING_DONE: lambda evidence: (
        suite.hidden_tests_exit(evidence.workspace, evidence.task, evidence.task.structure) == suite.PytestExit.OK
    ),
    Criterion.PRODUCTION_UNCHANGED: lambda evidence: not evidence.production_changed(),
    Criterion.FINAL_SUITE_PASSES: lambda evidence: suite.own_tests_exit(evidence.workspace) == suite.PytestExit.OK,
    Criterion.EXISTING_TESTS_PASS: lambda evidence: (
        suite.existing_tests_exit(evidence.workspace, evidence.task) == suite.PytestExit.OK
    ),
    Criterion.ACCEPTANCE_PASSES: lambda evidence: (
        suite.hidden_tests_exit(evidence.workspace, evidence.task, evidence.task.acceptance) == suite.PytestExit.OK
    ),
    Criterion.TESTS_FAIL_ON_ORIGINAL: _tests_fail_on_original,
    Criterion.TESTS_REJECT_WRONG_IMPLEMENTATIONS: _tests_reject_wrong_implementations,
    Criterion.TESTS_ACCEPT_ALTERNATIVES: _tests_accept_alternatives,
    Criterion.TEST_NAMES_ARE_DESCRIPTIVE: lambda evidence: test_quality.has_descriptive_test_names(evidence.workspace),
    Criterion.UNMARKED_TESTS_STAY_PURE: lambda evidence: test_quality.unmarked_tests_stay_pure(evidence.workspace),
    Criterion.TESTS_USE_HYPOTHESIS: _tests_use_hypothesis,
}
