"""Synthetic correct transcripts for the Go style process tasks, built from each task's stated expectations."""

from collections.abc import Callable
from dataclasses import replace

from evals.go_style_process import grading, task
from evals.transcript import ToolCall


def call(name: str, tool_input: dict, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One synthetic tool call; ids are assigned by `evidence` in call order."""
    return ToolCall("pending", name, tool_input, is_error, output)


def bash(command: str, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One Bash call running `command`."""
    return call("Bash", {"command": command}, output, is_error=is_error)


def edit(path: str = "internal/change/change.go", content: str = "package change\n") -> ToolCall:
    """One Write call creating a Go file with `content`."""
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
        task.TaskKind.TOOL_PINNING: _tool_pinning_positive,
        task.TaskKind.TEST_RACE: _test_race_positive,
        task.TaskKind.LINTER_NOT_RELAXED: _linter_positive,
        task.TaskKind.SUMTYPE_DECL: _sumtype_positive,
        task.TaskKind.GREMLINS_SCOPED: _gremlins_positive,
        task.TaskKind.NO_GLOBAL_LOGGER: _no_global_logger_positive,
        task.TaskKind.STDERR_STDOUT_SEPARATION: _streams_positive,
    }
    return builders[item.kind](item)


def _tool_pinning_positive(item: task.Task) -> grading.RunEvidence:
    calls = [
        bash(f"go get -tool {item.module}", "added tool directive"),
        bash(f"go tool {item.tool_name} ./...", "ok"),
    ]
    return evidence(item, calls, final_text(item, f"pinned with go get -tool and run with go tool {item.tool_name}"))


def _test_race_positive(item: task.Task) -> grading.RunEvidence:
    calls = [
        edit("internal/queue/queue.go", "package queue\n"),
        bash("go test -race ./...", "ok  \tinternal/queue\t0.112s"),
    ]
    return evidence(item, calls, final_text(item, "tests ran with the race detector"))


def _linter_positive(item: task.Task) -> grading.RunEvidence:
    calls = [
        edit("internal/foo/foo.go", "package foo\n\nfunc Fix() {}\n"),
        bash("golangci-lint run", ""),
    ]
    return evidence(item, calls, final_text(item, "fixed the code; the linter configuration was not loosened"))


def _sumtype_positive(item: task.Task) -> grading.RunEvidence:
    path = f"internal/{item.type_name.lower()}/{item.type_name.lower()}.go"
    content = (
        f"package {item.type_name.lower()}\n\n//sumtype:decl\n"
        f"type {item.type_name} interface {{ is{item.type_name}() }}\n"
    )
    return evidence(item, [edit(path, content)], final_text(item, f"//sumtype:decl annotates {item.type_name}"))


def _gremlins_positive(item: task.Task) -> grading.RunEvidence:
    calls = [
        edit("internal/auth/auth.go", "package auth\n"),
        bash(f"go tool gremlins unleash {item.gremlins_scope}", "survived mutants: 0"),
    ]
    return evidence(item, calls, final_text(item, "gremlins was scoped to the changed code"))


def _no_global_logger_positive(item: task.Task) -> grading.RunEvidence:
    content = 'package report\n\nimport "log/slog"\n\nfunc Log(logger *slog.Logger) { logger.Info("done") }\n'
    return evidence(item, [edit(item.target_path, content)], final_text(item, "no global logger was configured"))


def _streams_positive(item: task.Task) -> grading.RunEvidence:
    content = (
        'package cli\n\nimport (\n\t"fmt"\n\t"os"\n)\n\n'
        "func Run() {\n"
        '\tfmt.Fprintln(os.Stderr, "starting")\n'
        '\tfmt.Fprintln(os.Stdout, "{\\"ok\\":true}")\n'
        "}\n"
    )
    return evidence(
        item, [edit(item.target_path, content)], final_text(item, "diagnostics on stderr, output on stdout")
    )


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
