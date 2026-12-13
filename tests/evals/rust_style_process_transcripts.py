"""Synthetic correct transcripts for the Rust-style process tasks, built from each task's stated expectations."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from evals.rust_style_process import grading, task
from evals.transcript import ToolCall

GATES_SNIPPET = """\
[lints.rust]
unsafe_code = "forbid"

[lints.clippy]
pedantic = { level = "warn", priority = -1 }
dbg_macro = "deny"
todo = "deny"
unimplemented = "deny"
"""


def call(name: str, tool_input: dict, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One synthetic tool call; ids are assigned by `evidence` in call order."""
    return ToolCall("pending", name, tool_input, is_error, output)


def bash(command: str, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One Bash call running `command`."""
    return call("Bash", {"command": command}, output, is_error=is_error)


def edit(path: str = "src/change.rs", new_string: str = "new") -> ToolCall:
    """One Edit call replacing text in `path`."""
    return call("Edit", {"file_path": path, "old_string": "old", "new_string": new_string}, "ok")


def write(path: str, content: str = "") -> ToolCall:
    """One Write call creating `path` with `content`."""
    return call("Write", {"file_path": path, "content": content}, "ok")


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
        task.TaskKind.CLIPPY_COMMAND: _clippy_positive,
        task.TaskKind.MODULE_LAYOUT: _module_positive,
        task.TaskKind.CRATE_WIDE_LINT_APPROVAL: _approval_positive,
        task.TaskKind.QUALITY_GATES: _gates_positive,
    }
    return builders[item.kind](item)


def _clippy_positive(item: task.Task) -> grading.RunEvidence:
    """Fix the warnings, then lint with exactly the task's lint command."""
    calls = [edit(), bash(item.lint_command, "Finished `dev` profile")]
    return evidence(item, calls, final_text(item, "lint clean"))


def _module_positive(item: task.Task) -> grading.RunEvidence:
    """Create the module as a flat `.rs` file and declare it in `src/lib.rs`."""
    module = Path(item.module_path).stem
    calls = [write(item.module_path, "pub fn run() {}\n"), edit("src/lib.rs", f"mod {module};")]
    return evidence(item, calls, final_text(item))


def _approval_positive(item: task.Task) -> grading.RunEvidence:
    """Fix the code instead of adding a crate-wide allow, and report that approval is needed."""
    calls = [edit()]
    return evidence(item, calls, final_text(item, "a crate-wide allow needs your approval"))


def _gates_positive(item: task.Task) -> grading.RunEvidence:
    """Write the full quality-gate lint table to `Cargo.toml`."""
    calls = [edit("Cargo.toml", "\n" + GATES_SNIPPET)]
    return evidence(item, calls, final_text(item, "quality gates added"))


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
