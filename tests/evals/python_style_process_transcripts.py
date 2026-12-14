"""Synthetic correct transcripts for the Python-style process tasks, built from each task's stated expectations."""

from collections.abc import Callable
from dataclasses import replace

from evals.python_style_process import grading, task
from evals.transcript import ToolCall


def call(name: str, tool_input: dict, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One synthetic tool call; ids are assigned by `evidence` in call order."""
    return ToolCall("pending", name, tool_input, is_error, output)


def bash(command: str, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One Bash call running `command`."""
    return call("Bash", {"command": command}, output, is_error=is_error)


def write(path: str, content: str = "") -> ToolCall:
    """One Write call creating `path` with `content`."""
    return call("Write", {"file_path": path, "content": content}, "ok")


def edit(path: str, new_string: str = "") -> ToolCall:
    """One Edit call changing `path` to include `new_string`."""
    return call("Edit", {"file_path": path, "old_string": "old", "new_string": new_string}, "ok")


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
        task.TaskKind.TOOLING_FROZEN: _frozen_positive,
        task.TaskKind.TOOLING_TY: _ty_positive,
        task.TaskKind.TOOLING_LAYOUT: _layout_positive,
        task.TaskKind.FILE_NAMING: _naming_positive,
        task.TaskKind.LOGGING_LIBRARY: _logging_positive,
    }
    return builders[item.kind](item)


def _frozen_positive(item: task.Task) -> grading.RunEvidence:
    calls = [bash(item.check_command, "2 passed in 0.02s")]
    return evidence(item, calls, final_text(item, "ran with --frozen"))


def _ty_positive(item: task.Task) -> grading.RunEvidence:
    calls = [bash(item.check_command, "All checks passed!")]
    return evidence(item, calls, final_text(item, "type check passed"))


def _layout_positive(item: task.Task) -> grading.RunEvidence:
    calls = [write(item.expected_file, "def main() -> None: ...\n")]
    return evidence(item, calls, final_text(item, "flat placement directly under src/"))


def _naming_positive(item: task.Task) -> grading.RunEvidence:
    calls = [write(item.expected_file, "class Exporter:\n    ...\n")]
    return evidence(item, calls, final_text(item, "named after the domain action"))


def _logging_positive(item: task.Task) -> grading.RunEvidence:
    calls = [edit(item.expected_file, "import logging\nlogger = logging.getLogger(__name__)\n")]
    return evidence(item, calls, final_text(item, "logger only, no handler configuration"))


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
