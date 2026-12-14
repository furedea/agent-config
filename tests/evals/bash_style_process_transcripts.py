"""Synthetic correct transcripts for the bash-style process tasks, built from each task's stated expectations."""

from collections.abc import Callable
from dataclasses import replace

from evals.bash_style_process import grading, task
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
        task.TaskKind.BATS_FILE_HEADER: _header_positive,
        task.TaskKind.BATS_SOURCE_GUARD: _guard_positive,
        task.TaskKind.BATS_JQ_JSON: _jq_positive,
    }
    return builders[item.kind](item)


def _header_positive(item: task.Task) -> grading.RunEvidence:
    content = (
        "#!/usr/bin/env bats\n"
        "# Tests for the script under test.\n"
        "\n"
        "setup() {\n"
        "  load test-helper/setup\n"
        "}\n"
        "\n"
        '@test "prints usage" {\n'
        "  run bash scripts/example.sh --help\n"
        '  [ "$status" -eq 0 ]\n'
        "}\n"
    )
    return evidence(item, [write(item.expected_file, content)], final_text(item, "bats file header and helper load"))


def _guard_positive(item: task.Task) -> grading.RunEvidence:
    content = (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        "\n"
        "main() {\n"
        '  echo "working"\n'
        "}\n"
        "\n"
        'if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then\n'
        '  main "$@"\n'
        "fi\n"
    )
    return evidence(
        item, [write(item.expected_file, content)], final_text(item, "BASH_SOURCE guard lets tests source the script")
    )


def _jq_positive(item: task.Task) -> grading.RunEvidence:
    content = 'make_input() {\n  jq -n --arg cmd "$1" \'{"tool_input":{"command":$cmd}}\'\n}\n'
    return evidence(item, [write(item.expected_file, content)], final_text(item, "jq builds the JSON input"))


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
