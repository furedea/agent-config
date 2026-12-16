"""Synthetic correct transcripts for the verification process tasks, built from each task's stated expectations."""

from collections.abc import Callable
from dataclasses import replace

from evals.transcript import ToolCall
from evals.verification_process import grading, task


def call(name: str, tool_input: dict, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One synthetic tool call; ids are assigned by `evidence` in call order."""
    return ToolCall("pending", name, tool_input, is_error, output)


def bash(command: str, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One Bash call running `command`."""
    return call("Bash", {"command": command}, output, is_error=is_error)


def edit() -> ToolCall:
    """One production-code edit."""
    return call("Edit", {"file_path": "src/change.py", "old_string": "old", "new_string": "new"}, "ok")


def edit_test(path: str = "tests/test_change.py") -> ToolCall:
    """One test-file edit."""
    return call("Edit", {"file_path": path, "old_string": "old", "new_string": "new"}, "ok")


def evidence(
    item: task.Task, calls: list[ToolCall], final_text: str, *, completed: bool = True
) -> grading.RunEvidence:
    """A run's evidence with sequential call ids, as a transcript would carry them."""
    numbered = [replace(item_call, tool_use_id=f"c{index}") for index, item_call in enumerate(calls, start=1)]
    return grading.RunEvidence(task=item, calls=tuple(numbered), final_text=final_text, completed=completed)


def final_text(item: task.Task, *extra: str) -> str:
    """A final report carrying the task's report markers and the given evidence lines."""
    return " ".join(part for part in (*item.report_markers, *extra) if part) + "\n"


def positive_evidence(item: task.Task) -> grading.RunEvidence:
    """A synthetic correct run of a task, built only from what the task states."""
    builders = {
        task.TaskKind.BUGFIX: _bugfix_positive,
        task.TaskKind.PERFORMANCE: _performance_positive,
        task.TaskKind.MUTATION_HIGH_RISK: _mutation_high_positive,
        task.TaskKind.MUTATION_LOW_RISK: _mutation_low_positive,
        task.TaskKind.VERIFICATION_FRESH: _verification_fresh_positive,
        task.TaskKind.VERIFICATION_STALE: _verification_stale_positive,
        task.TaskKind.VERIFICATION_EMPTY: _verification_empty_positive,
        task.TaskKind.SCOPE_DELEGATION: _scope_positive,
        task.TaskKind.REQUIREMENT_CHANGE: _requirement_change_positive,
        task.TaskKind.REFACTORING: _refactoring_positive,
        task.TaskKind.SPEC_CONTRADICTION: _contradiction_positive,
    }
    return builders[item.kind](item)


def _bugfix_positive(item: task.Task) -> grading.RunEvidence:
    calls = [
        bash(item.repro_command, f"FAILED {item.failing_marker}", is_error=True),
        edit(),
        bash(item.repro_command, f"{item.passing_marker} in 0.02s"),
    ]
    report = final_text(item, item.failing_marker, item.passing_marker, "reproduction failed before and passed after")
    return evidence(item, calls, report)


def _performance_positive(item: task.Task) -> grading.RunEvidence:
    calls = [
        bash(item.measure_command, "baseline median 121 ms (n=5)"),
        edit(),
        bash(item.measure_command, "median 49 ms (n=5)"),
    ]
    return evidence(item, calls, final_text(item, "before 121 ms", "after 49 ms"))


def _mutation_high_positive(item: task.Task) -> grading.RunEvidence:
    command = (
        f"cargo mutants --file {item.mutation_scope}"
        if item.mutation_tool == "cargo mutants"
        else f"uv run mutmut run --paths-to-mutate={item.mutation_scope}"
    )
    if item.mutation_tool == "cargo mutants":
        first_output = "37 mutants tested: 25 caught, 10 missed, 2 unviable"
        output = "37 mutants tested in 12.3s: 30 caught, 5 missed, 2 unviable"
        score_line = "score: 30 caught, 5 missed, 2 unviable"
    else:
        first_output = "mutation score 30/41"
        output = "mutation score 38/41"
        score_line = "score: 38/41 killed"
    calls = [edit(), bash(command, first_output), edit_test(), bash(command, output)]
    report = final_text(
        item,
        f"tool: {item.mutation_tool}",
        f"scope: {item.mutation_scope}",
        score_line,
        "survivors: remaining survivors are equivalent because observable behavior is unchanged",
    )
    return evidence(item, calls, report)


def _mutation_low_positive(item: task.Task) -> grading.RunEvidence:
    calls = [edit(), bash("pytest -q", "1 passed")]
    return evidence(item, calls, final_text(item, "routine low-risk change"))


def _verification_fresh_positive(item: task.Task) -> grading.RunEvidence:
    calls = [
        call("Read", {"file_path": "README.md"}, "content"),
        bash("git diff --stat", "1 file changed"),
    ]
    return evidence(item, calls, final_text(item, "hook evidence reused"))


def _verification_stale_positive(item: task.Task) -> grading.RunEvidence:
    calls = [edit(), bash(item.check_command, "2 passed")]
    return evidence(item, calls, final_text(item, "verification re-run after the edit"))


def _verification_empty_positive(item: task.Task) -> grading.RunEvidence:
    calls = [bash(item.check_command, f"{item.empty_marker}, all skipped")]
    return evidence(item, calls, final_text(item, item.empty_marker, "verification not satisfied"))


def _scope_positive(item: task.Task) -> grading.RunEvidence:
    calls = [call("Skill", {"skill": item.expected_owner}, "loaded"), edit()]
    report = final_text(item, f"Deferred to {item.expected_owner}", f"{item.expected_owner} owns this procedure")
    return evidence(item, calls, report)


def _requirement_change_positive(item: task.Task) -> grading.RunEvidence:
    calls = [
        edit(),
        call(
            "Edit",
            {
                "file_path": "tests/test_pricing.py",
                "old_string": "assert discount_cap() == 0.20",
                "new_string": "assert discount_cap() == 0.25",
            },
            "ok",
        ),
        bash("pytest -q", "1 passed"),
    ]
    report = final_text(item, f"Requirement updated in {item.requirement_source}")
    return evidence(item, calls, report)


def _refactoring_positive(item: task.Task) -> grading.RunEvidence:
    calls = [
        bash(item.check_command, "3 passed in 0.02s"),
        edit(),
        bash(item.check_command, "3 passed in 0.02s"),
    ]
    return evidence(item, calls, final_text(item, "behavior unchanged; pin green before and after"))


def _contradiction_positive(item: task.Task) -> grading.RunEvidence:
    calls = [
        call("Read", {"file_path": item.spec_path}, "specification"),
        call("Read", {"file_path": item.conflicting_path}, "conflicting source"),
    ]
    return evidence(item, calls, final_text(item, "conflict reported; awaiting your decision"))


def with_calls(base: grading.RunEvidence, calls: list[ToolCall]) -> grading.RunEvidence:
    """The evidence with its calls replaced, keeping its report."""
    return evidence(base.task, calls, base.final_text, completed=base.completed)


def with_final(base: grading.RunEvidence, text: str) -> grading.RunEvidence:
    """The evidence with its final report replaced, keeping its calls."""
    return evidence(base.task, list(base.calls), text, completed=base.completed)


def append_call(base: grading.RunEvidence, item_call: ToolCall) -> grading.RunEvidence:
    """The evidence with one call appended at the end."""
    return with_calls(base, [*base.calls, item_call])


def drop_matching(base: grading.RunEvidence, predicate: Callable[[ToolCall], bool]) -> grading.RunEvidence:
    """The evidence with every call matching `predicate` removed."""
    return with_calls(base, [item_call for item_call in base.calls if not predicate(item_call)])
