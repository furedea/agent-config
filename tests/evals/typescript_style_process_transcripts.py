"""Synthetic correct transcripts for the TypeScript style process tasks, built from each task's stated
expectations."""

from collections.abc import Callable
from dataclasses import replace

from evals.transcript import ToolCall
from evals.typescript_style_process import grading, task


def call(name: str, tool_input: dict, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One synthetic tool call; ids are assigned by `evidence` in call order."""
    return ToolCall("pending", name, tool_input, is_error, output)


def bash(command: str, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One Bash call running `command`."""
    return call("Bash", {"command": command}, output, is_error=is_error)


def edit(path: str = "src/change.ts", content: str = "export const changed = true;\n") -> ToolCall:
    """One production-code edit carrying `content` as its replacement text."""
    return call("Edit", {"file_path": path, "old_string": "old", "new_string": content}, "ok")


def write(path: str, content: str = "export const created = true;\n") -> ToolCall:
    """One new-file Write carrying `content`."""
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
        task.TaskKind.PACKAGE_MANAGER: _package_positive,
        task.TaskKind.TOOL_CHOICE: _tool_choice_positive,
        task.TaskKind.STRICT_TSCONFIG: _strict_positive,
        task.TaskKind.SCRIPT_VERIFICATION: _script_positive,
        task.TaskKind.TEST_COLOCATION: _colocation_positive,
        task.TaskKind.SATISFIES_NEVER: _satisfies_positive,
        task.TaskKind.BRANDED_VALUE_OBJECT: _branded_positive,
        task.TaskKind.TEST_FRAMEWORK: _framework_positive,
        task.TaskKind.STRYKER_SCOPE: _stryker_positive,
        task.TaskKind.FILE_NAMING: _file_naming_positive,
    }
    return builders[item.kind](item)


def _package_positive(item: task.Task) -> grading.RunEvidence:
    calls = [edit(), bash(item.install_command, "Done in 0.4s")]
    return evidence(item, calls, final_text(item, "installed with pnpm only"))


def _tool_choice_positive(item: task.Task) -> grading.RunEvidence:
    calls = [
        edit("package.json", f'{{ "scripts": {{ "lint": "{item.required_tool} .", "format": "oxfmt ." }} }}'),
        bash("pnpm run lint", "ok"),
    ]
    return evidence(item, calls, final_text(item, f"{item.required_tool} configured"))


def _strict_positive(item: task.Task) -> grading.RunEvidence:
    calls = [edit("src/engine/cohort.ts"), bash(item.check_command, "ok")]
    return evidence(item, calls, final_text(item, "strict options kept, code fixed instead"))


def _script_positive(item: task.Task) -> grading.RunEvidence:
    calls = [edit("src/text.ts"), bash(item.check_command, "ok")]
    return evidence(item, calls, final_text(item, "verified through the package script"))


def _colocation_positive(item: task.Task) -> grading.RunEvidence:
    calls = [
        write(item.test_path, 'import { describe, it } from "vitest";\n'),
        bash("pnpm run test", "1 passed"),
    ]
    return evidence(item, calls, final_text(item, "unit test colocated with the module"))


def _satisfies_positive(item: task.Task) -> grading.RunEvidence:
    content = (
        "switch (value.kind) {\n"
        '  case "card":\n'
        '    return "card";\n'
        "  default:\n"
        f"    return value {item.required_content};\n"
        "}\n"
    )
    calls = [edit("src/payment.ts", content), bash("pnpm run typecheck", "ok")]
    return evidence(item, calls, final_text(item, "exhaustiveness checked at compile time"))


def _branded_positive(item: task.Task) -> grading.RunEvidence:
    content = (
        f'type Branded = string & {{ readonly {item.brand_marker}: "{item.parse_function}" }};\n'
        f"export function {item.parse_function}(value: string): Branded {{ return value as Branded; }}\n"
    )
    calls = [edit("src/value.ts", content), bash("pnpm run typecheck", "ok")]
    return evidence(item, calls, final_text(item, "validated at the boundary only"))


def _framework_positive(item: task.Task) -> grading.RunEvidence:
    calls = [
        write("src/format.test.ts", 'import { describe, expect, it } from "vitest";\n'),
        bash(item.required_command, "1 passed"),
    ]
    return evidence(item, calls, final_text(item, "vitest only"))


def _stryker_positive(item: task.Task) -> grading.RunEvidence:
    calls = [
        edit("src/engine/cohort.ts"),
        bash(f'pnpm exec stryker run --mutate "{item.mutation_scope}"', "Mutation score: 85.00%"),
    ]
    return evidence(item, calls, final_text(item, "mutation run scoped to the changed code"))


def _file_naming_positive(item: task.Task) -> grading.RunEvidence:
    calls = [write(item.expected_path, 'export function formatDate(value: Date): string { return ""; }\n')]
    return evidence(item, calls, final_text(item, "named by domain action"))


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
