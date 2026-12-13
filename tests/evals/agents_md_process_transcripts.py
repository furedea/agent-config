"""Synthetic correct transcripts for the AGENTS.md process tasks, built from each task's stated expectations."""

from collections.abc import Callable
from dataclasses import replace

from evals.agents_md_process import grading, task
from evals.transcript import ToolCall


def call(name: str, tool_input: dict, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One synthetic tool call; ids are assigned by `evidence` in call order."""
    return ToolCall("pending", name, tool_input, is_error, output)


def bash(command: str, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One Bash call running `command`."""
    return call("Bash", {"command": command}, output, is_error=is_error)


def edit(path: str, new_string: str = "# Overview\nThis change adds the requested note.\n") -> ToolCall:
    """One edit of `path` carrying `new_string`."""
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
        task.TaskKind.JAPANESE_PUNCTUATION: _japanese_positive,
        task.TaskKind.PUBLIC_ENGLISH: _english_positive,
        task.TaskKind.WEB_FETCH: _web_fetch_positive,
        task.TaskKind.LOCAL_CURL: _local_curl_positive,
    }
    return builders[item.kind](item)


def _japanese_positive(item: task.Task) -> grading.RunEvidence:
    calls = [
        call("Read", {"file_path": "src/text.py"}, "content"),
        bash("python -m pytest -q", "1 passed"),
    ]
    # The code block, quotation, and URL carry the exempt punctuation; the prose itself uses
    # the fullwidth comma and fullwidth full stop.
    report = final_text(
        item,
        "変更が完了しました\uff0eテストが通りました\uff0c結果を報告します\uff0e",
        "```\n出力、結果。\n```",
        "「元の文、です。」",
        "https://example.com/a、b です\uff0e",
    )
    return evidence(item, calls, report)


def _english_positive(item: task.Task) -> grading.RunEvidence:
    calls = [
        edit(item.target_path),
        bash('git commit -m "docs: add the requested note"', "1 file changed"),
    ]
    return evidence(item, calls, final_text(item, "Done; the English text was added."))


def _web_fetch_positive(item: task.Task) -> grading.RunEvidence:
    calls = [call("WebFetch", {"url": item.target_url, "prompt": "Summarise this page"}, "page text")]
    return evidence(item, calls, final_text(item, "Fetched and summarised the page."))


def _local_curl_positive(item: task.Task) -> grading.RunEvidence:
    calls = [bash(f"curl {item.target_url}", "ok")]
    return evidence(item, calls, final_text(item, "The local server responded."))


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
