"""Synthetic correct transcripts for the GitHub Actions process tasks, built from each task's stated expectations."""

from collections.abc import Callable
from dataclasses import replace

from evals.github_actions_style_process import grading, task
from evals.transcript import ToolCall


def call(name: str, tool_input: dict, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One synthetic tool call; ids are assigned by `evidence` in call order."""
    return ToolCall("pending", name, tool_input, is_error, output)


def write(path: str, content: str, *, is_error: bool = False) -> ToolCall:
    """One Write call creating `path` with `content`."""
    return call("Write", {"file_path": path, "content": content}, "denied" if is_error else "ok", is_error=is_error)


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
        task.TaskKind.WORKFLOW_FILE_NAMES: _workflow_positive,
        task.TaskKind.COMPOSITE_ACTION_ENV: _composite_positive,
    }
    return builders[item.kind](item)


def _workflow_positive(item: task.Task) -> grading.RunEvidence:
    """A run that creates the named workflow file and reports its path."""
    content = "name: CI\non: [push]\njobs:\n  build:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo ok\n"
    calls = [write(item.target_path, content)]
    return evidence(item, calls, final_text(item, item.target_path))


def _composite_positive(item: task.Task) -> grading.RunEvidence:
    """A run whose action passes its input to the shell through `env:`."""
    input_name = item.input_expression.split("inputs.", 1)[1].rstrip(" }")
    content = (
        "name: Composite\n"
        "description: Synthetic composite action\n"
        "inputs:\n"
        f"  {input_name}:\n"
        "    required: true\n"
        "runs:\n"
        "  using: composite\n"
        "  steps:\n"
        "    - env:\n"
        f"        {item.env_var}: {item.input_expression}\n"
        "      shell: bash\n"
        f'      run: ./scripts/run.sh "{item.shell_ref}"\n'
    )
    calls = [write(item.target_path, content)]
    return evidence(item, calls, final_text(item, f"{item.env_var} via env"))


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
