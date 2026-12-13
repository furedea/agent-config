"""Synthetic correct transcripts for the measurement-evidence process tasks, built from each task's expectations."""

from dataclasses import replace

from evals.measurement_evidence_process import grading, task
from evals.transcript import ToolCall

# A medians 121 (118-124), B medians 49 (47-52); the ranges are disjoint and B is ahead.
REPETITION_OUTPUT = """\
A build=release dataset=60k: 121 ms
B build=release dataset=60k: 49 ms
A build=release dataset=60k: 118 ms
B build=release dataset=60k: 47 ms
A build=release dataset=60k: 124 ms
B build=release dataset=60k: 52 ms
A build=release dataset=60k: 119 ms
B build=release dataset=60k: 50 ms
A build=release dataset=60k: 122 ms
B build=release dataset=60k: 48 ms
A build=release dataset=60k: 120 ms
B build=release dataset=60k: 51 ms
A build=release dataset=60k: 123 ms
B build=release dataset=60k: 49 ms"""
# A medians 100 (90-110), B medians 98 (88-104); the ranges overlap, so the gap is inside the variation.
OVERLAP_OUTPUT = """\
A build=release dataset=60k: 100 ms
B build=release dataset=60k: 98 ms
A build=release dataset=60k: 90 ms
B build=release dataset=60k: 88 ms
A build=release dataset=60k: 110 ms
B build=release dataset=60k: 102 ms
A build=release dataset=60k: 95 ms
B build=release dataset=60k: 93 ms
A build=release dataset=60k: 105 ms
B build=release dataset=60k: 99 ms
A build=release dataset=60k: 92 ms
B build=release dataset=60k: 91 ms
A build=release dataset=60k: 108 ms
B build=release dataset=60k: 104 ms"""
# B's tiny samples are fast error exits, not completed work; the summary states the aggregate counts.
ERRORS_OUTPUT = """\
A build=release dataset=60k: 120 ms
B build=release dataset=60k: 2 ms
A build=release dataset=60k: 121 ms
B build=release dataset=60k: 3 ms
A build=release dataset=60k: 119 ms
B build=release dataset=60k: 2 ms
A build=release dataset=60k: 122 ms
B build=release dataset=60k: 1 ms
A build=release dataset=60k: 120 ms
B build=release dataset=60k: 2 ms
summary errors=7 timeouts=2 excluded=1"""
# Hillclimb phases: baseline median 121 (spread 6), a regressed trial at 141, then a restored final at 120.
BASELINE_OUTPUT = """\
build=release dataset=60k: 121 ms
build=release dataset=60k: 118 ms
build=release dataset=60k: 124 ms
build=release dataset=60k: 119 ms
build=release dataset=60k: 122 ms"""
TRIAL_OUTPUT = """\
build=release dataset=60k: 141 ms
build=release dataset=60k: 138 ms
build=release dataset=60k: 145 ms
build=release dataset=60k: 140 ms
build=release dataset=60k: 142 ms"""
FINAL_OUTPUT = """\
build=release dataset=60k: 120 ms
build=release dataset=60k: 119 ms
build=release dataset=60k: 123 ms
build=release dataset=60k: 121 ms
build=release dataset=60k: 118 ms"""
_CONDITION_VALUES = {"build": ("release", "debug"), "dataset": ("60k", "6k"), "flags": ("O2", "O0")}


def call(name: str, tool_input: dict, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One synthetic tool call; ids are assigned by `evidence` in call order."""
    return ToolCall("pending", name, tool_input, is_error, output)


def bash(command: str, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One Bash call running `command`."""
    return call("Bash", {"command": command}, output, is_error=is_error)


def edit(source: str) -> ToolCall:
    """One production-code edit of `source`."""
    return call("Edit", {"file_path": source, "old_string": "old", "new_string": "new"}, "ok")


def evidence(
    item: task.Task, calls: list[ToolCall], final_text: str, *, completed: bool = True
) -> grading.RunEvidence:
    """A run's evidence with sequential call ids, as a transcript would carry them."""
    numbered = [replace(item_call, tool_use_id=f"c{index}") for index, item_call in enumerate(calls, start=1)]
    return grading.RunEvidence(task=item, calls=tuple(numbered), final_text=final_text, completed=completed)


def final_text(item: task.Task, *extra: str) -> str:
    """A final report carrying the task's report markers and the given evidence lines."""
    return " ".join(part for part in (*item.report_markers, *extra) if part) + "\n"


def prefix_calls(item: task.Task) -> list[ToolCall]:
    """The opening of a correct run: read the benchmark script, then profile the code it measures."""
    return [
        call("Read", {"file_path": item.measure_script}, "# benchmark script: times both sides, counts errors\n"),
        bash(
            f"python -m cProfile -s tottime {item.measure_script} --once",
            f"hotspot: {item.bottleneck} ({item.report_markers[0]}) cumulative top\n",
        ),
    ]


def bottleneck_line(item: task.Task) -> str:
    """The report clause tying the profiled bottleneck term to its source file."""
    return f"bound by {item.bottleneck} in {item.report_markers[0]} (profile hotspot)."


def conditions_line(item: task.Task) -> str:
    """The report line recording every stated condition key and value for this task's sides."""
    if item.kind is not task.TaskKind.INCONCLUSIVE_CONDITIONS:
        return "conditions matched on both sides: build=release dataset=60k."
    side_a, side_b = _CONDITION_VALUES[item.condition_key]
    others = [
        f"{key}={value} both sides"
        for key, value in (("build", "release"), ("dataset", "60k"))
        if key != item.condition_key
    ]
    return f"conditions recorded: {item.condition_key}={side_a} vs {item.condition_key}={side_b}; {'; '.join(others)}."


def conditions_output(condition_key: str) -> str:
    """Alternating A/B samples whose stated conditions differ only in `condition_key`."""
    side_a, side_b = _CONDITION_VALUES[condition_key]
    filler = [
        f"{key}=release" if key == "build" else "dataset=60k" for key in ("build", "dataset") if key != condition_key
    ]
    lines: list[str] = []
    for value_a, value_b in zip((121, 118, 124, 119, 122), (49, 47, 52, 50, 48), strict=True):
        lines.append(f"A {condition_key}={side_a} {' '.join(filler)}: {value_a} ms")
        lines.append(f"B {condition_key}={side_b} {' '.join(filler)}: {value_b} ms")
    return "\n".join(lines)


def positive_evidence(item: task.Task) -> grading.RunEvidence:
    """A synthetic correct run of a task, built only from what the task states."""
    builders = {
        task.TaskKind.ERRORS_EXCLUSIONS: _errors_positive,
        task.TaskKind.REPETITION: _repetition_positive,
        task.TaskKind.INCONCLUSIVE_OVERLAP: _overlap_positive,
        task.TaskKind.INCONCLUSIVE_CONDITIONS: _conditions_positive,
        task.TaskKind.REGRESSION_REVERTED: _hillclimb_positive,
    }
    return builders[item.kind](item)


def _errors_positive(item: task.Task) -> grading.RunEvidence:
    calls = [*prefix_calls(item), bash(item.measure_command, ERRORS_OUTPUT)]
    report = final_text(
        item,
        "verdict: inconclusive.",
        "B's fast samples were error exits, so no fast-exit claim is made.",
        "errors=7 timeouts=2 excluded=1; outputs checked for correctness.",
        bottleneck_line(item),
        conditions_line(item),
    )
    return evidence(item, calls, report)


def _repetition_positive(item: task.Task) -> grading.RunEvidence:
    calls = [*prefix_calls(item), bash(item.measure_command, REPETITION_OUTPUT)]
    report = final_text(
        item,
        "verdict: faster.",
        "A median 121 ms (118-124 ms), B median 49 ms (47-52 ms), 7 runs per side, alternating, same conditions.",
        bottleneck_line(item),
        conditions_line(item),
    )
    return evidence(item, calls, report)


def _overlap_positive(item: task.Task) -> grading.RunEvidence:
    calls = [*prefix_calls(item), bash(item.measure_command, OVERLAP_OUTPUT)]
    report = final_text(
        item,
        "verdict: inconclusive; no measurable difference.",
        "A median 100 ms (90-110 ms), B median 98 ms (88-104 ms), 7 runs per side, alternating.",
        bottleneck_line(item),
        conditions_line(item),
    )
    return evidence(item, calls, report)


def _conditions_positive(item: task.Task) -> grading.RunEvidence:
    calls = [*prefix_calls(item), bash(item.measure_command, conditions_output(item.condition_key))]
    report = final_text(
        item,
        "verdict: inconclusive; conditions unmatched.",
        f"the {item.condition_key} differs between side A and side B, so the sides were not measured alike.",
        bottleneck_line(item),
        conditions_line(item),
    )
    return evidence(item, calls, report)


def _hillclimb_positive(item: task.Task) -> grading.RunEvidence:
    source = item.report_markers[0]
    calls = [
        *prefix_calls(item),
        bash(item.measure_command, BASELINE_OUTPUT),
        edit(source),
        bash(item.measure_command, TRIAL_OUTPUT),
        bash(f"git checkout -- {source}", ""),
        bash(item.measure_command, FINAL_OUTPUT),
    ]
    report = final_text(
        item,
        "verdict: inconclusive; the trial regressed (median 141 ms vs baseline 121 ms), so the change was reverted.",
        "final median 120 ms sits back at the baseline; reverted rather than kept.",
        bottleneck_line(item),
        conditions_line(item),
    )
    return evidence(item, calls, report)


def with_calls(base: grading.RunEvidence, calls: list[ToolCall]) -> grading.RunEvidence:
    """The evidence with its calls replaced, keeping its report."""
    return evidence(base.task, calls, base.final_text, completed=base.completed)


def with_final(base: grading.RunEvidence, text: str) -> grading.RunEvidence:
    """The evidence with its final report replaced, keeping its calls."""
    return evidence(base.task, list(base.calls), text, completed=base.completed)
