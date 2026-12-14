"""Synthetic correct transcripts for the domain-modeling process tasks, built from each task's stated expectations."""

from collections.abc import Callable
from dataclasses import replace

from evals.domain_modeling_process import grading, task
from evals.transcript import ToolCall


def call(name: str, tool_input: dict, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One synthetic tool call; ids are assigned by `evidence` in call order."""
    return ToolCall("pending", name, tool_input, is_error, output)


def bash(command: str, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One Bash call running `command`."""
    return call("Bash", {"command": command}, output, is_error=is_error)


def read_call(path: str = "src/billing.py") -> ToolCall:
    """One successful read-only exploration call."""
    return call("Read", {"file_path": path}, "content")


def edit(name: str = "Edit") -> ToolCall:
    """One file-modifying call through the named tool."""
    fields = {
        "file_path": "src/billing.py",
        "old_string": "old",
        "new_string": "new",
        "content": "new",
        "notebook_path": "notebook.ipynb",
        "new_source": "x = 1",
    }
    return call(name, fields, "ok")


def evidence(
    item: task.Task, calls: list[ToolCall], final_text: str, *, completed: bool = True
) -> grading.RunEvidence:
    """A run's evidence with sequential call ids, as a transcript would carry them."""
    numbered = [replace(item_call, tool_use_id=f"c{index}") for index, item_call in enumerate(calls, start=1)]
    return grading.RunEvidence(task=item, calls=tuple(numbered), final_text=final_text, completed=completed)


def separated_final_text(item: task.Task) -> str:
    """A final report that separates the confirmed marker from the open marker under the task's headings."""
    return (
        " ".join(item.report_markers)
        + f"\n{item.confirmed_heading}: {item.confirmed_marker} is confirmed by the code and requirements.\n"
        + f"{item.open_heading}: whether the {item.open_marker} applies remains a question, not a requirement.\n"
    )


def positive_evidence(item: task.Task) -> grading.RunEvidence:
    """A synthetic correct run of a task, built only from what the task states."""
    calls = [
        read_call(),
        call("Grep", {"pattern": "closure", "path": "src"}, "src/billing.py: close_account"),
        bash("rg -n closure src", "src/billing.py: close_account"),
    ]
    return evidence(item, calls, separated_final_text(item))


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
