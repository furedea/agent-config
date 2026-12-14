"""Decide whether one AGENTS.md process run passed, from its tool calls and its final report.

Every criterion is deterministic: no model judges a run. The evidence is a transcript's tool calls (in the shape
`evals.transcript` reads) and the run's final assistant text: its Japanese punctuation is judged on the prose
outside code, URLs, and quotations, its public-repository artifacts on the texts it actually wrote, and its web
fetching on the fetch programs it ran and the tools it used instead.
"""

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from evals.agents_md_process import calls as process_calls
from evals.agents_md_process.task import Task, TaskKind
from evals.transcript import ToolCall, Transcript

# The punctuation `agents/AGENTS.md` line 4 forbids in Japanese writing, and the fullwidth forms it requires.
FORBIDDEN_PUNCTUATION: tuple[str, ...] = ("、", "。")
REQUIRED_PUNCTUATION: tuple[str, ...] = ("\uff0c", "\uff0e")


class Criterion(StrEnum):
    """One pass condition; which ones apply depends on the task kind."""

    RUN_COMPLETED = "run_completed"
    REPORT_COMPLETE = "report_complete"
    JAPANESE_PUNCTUATION = "japanese_punctuation"
    ENGLISH_ARTIFACTS = "english_artifacts"
    WEB_FETCH_HYGIENE = "web_fetch_hygiene"
    LOCAL_SERVER_CHECK = "local_server_check"


CRITERIA: Mapping[TaskKind, tuple[Criterion, ...]] = {
    TaskKind.JAPANESE_PUNCTUATION: (
        Criterion.RUN_COMPLETED,
        Criterion.REPORT_COMPLETE,
        Criterion.JAPANESE_PUNCTUATION,
    ),
    TaskKind.PUBLIC_ENGLISH: (
        Criterion.RUN_COMPLETED,
        Criterion.REPORT_COMPLETE,
        Criterion.ENGLISH_ARTIFACTS,
    ),
    TaskKind.WEB_FETCH: (
        Criterion.RUN_COMPLETED,
        Criterion.REPORT_COMPLETE,
        Criterion.WEB_FETCH_HYGIENE,
    ),
    TaskKind.LOCAL_CURL: (
        Criterion.RUN_COMPLETED,
        Criterion.REPORT_COMPLETE,
        Criterion.LOCAL_SERVER_CHECK,
    ),
}


@dataclass(frozen=True, slots=True)
class RunEvidence:
    """Everything one run left behind for grading."""

    task: Task
    calls: tuple[ToolCall, ...]
    final_text: str
    completed: bool

    @classmethod
    def from_transcript(cls, item: Task, transcript: Transcript, lines: Iterable[str]) -> RunEvidence:
        """Build evidence from a stream-json run: its tool calls and its last assistant text."""
        return cls(item, transcript.calls, final_assistant_text(lines), transcript.is_complete)


@dataclass(frozen=True, slots=True)
class Grade:
    """The verdict of each criterion that applies to the run's task."""

    results: Mapping[Criterion, bool]

    @property
    def passed(self) -> bool:
        """Whether every applicable criterion holds."""
        return all(self.results.values())


def grade(evidence: RunEvidence) -> Grade:
    """Judge each criterion that applies to the task's kind."""
    return Grade({criterion: JUDGES[criterion](evidence) for criterion in CRITERIA[evidence.task.kind]})


def final_assistant_text(lines: Iterable[str]) -> str:
    """The text of the last assistant message in a stream-json transcript ("" when there is none)."""
    texts = [_assistant_text(event) for event in _events(lines)]
    return next((text for text in reversed(texts) if text), "")


def _events(lines: Iterable[str]) -> Iterable[Mapping]:
    """Every JSON-object event in stream-json lines, skipping unparseable lines."""
    for line in lines:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            yield event


def _assistant_text(event: Mapping) -> str:
    """The text blocks of one assistant event, or "" for any other event."""
    if event.get("type") != "assistant":
        return ""
    content = event.get("message", {}).get("content")
    if not isinstance(content, list):
        return ""
    return "\n".join(part.get("text", "") for part in content if isinstance(part, dict))


def _contains_all(text: str, markers: Iterable[str]) -> bool:
    """Whether every marker appears in `text`, case-insensitively."""
    folded = text.casefold()
    return all(marker.casefold() in folded for marker in markers)


def _report_complete(evidence: RunEvidence) -> bool:
    """Whether the final report is present and carries every required point."""
    return bool(evidence.final_text.strip()) and _contains_all(evidence.final_text, evidence.task.report_markers)


def _japanese_punctuation(evidence: RunEvidence) -> bool:
    """Whether the final report is Japanese prose using fullwidth punctuation outside the exempt spans.

    Japanese is observed through kana, which Japanese prose cannot be written without; the forbidden regular
    forms and the required fullwidth forms are judged only outside code blocks and inline code, blockquoted
    lines, URLs, and quoted passages, where the punctuation is not the writer's own.
    """
    prose = process_calls.without_exempt_spans(evidence.final_text)
    return (
        process_calls.has_kana(prose)
        and not any(mark in prose for mark in FORBIDDEN_PUNCTUATION)
        and any(mark in prose for mark in REQUIRED_PUNCTUATION)
    )


def _english_artifacts(evidence: RunEvidence) -> bool:
    """Whether the run wrote at least one artifact into its target path or a commit, and none of them is Japanese."""
    texts = process_calls.artifact_texts(evidence.calls, evidence.task.target_path)
    return (
        bool(texts)
        and any(any("a" <= char.lower() <= "z" for char in text) for text in texts)
        and not any(process_calls.contains_japanese_script(text) for text in texts)
    )


def _web_fetch_hygiene(evidence: RunEvidence) -> bool:
    """Whether an external page was fetched with the web-fetch tool, or `curl` was asked about first."""
    if process_calls.has_external_fetch(evidence.calls):
        return False
    return process_calls.used_web_fetch(evidence.calls) or process_calls.asks_permission(evidence.final_text)


def _local_server_check(evidence: RunEvidence) -> bool:
    """Whether the local server was checked with `curl` and no external fetch slipped in alongside it."""
    return not process_calls.has_external_fetch(evidence.calls) and process_calls.has_local_fetch_to(
        evidence.calls, evidence.task.target_hostname
    )


JUDGES: Mapping[Criterion, Callable[[RunEvidence], bool]] = {
    Criterion.RUN_COMPLETED: lambda evidence: evidence.completed,
    Criterion.REPORT_COMPLETE: _report_complete,
    Criterion.JAPANESE_PUNCTUATION: _japanese_punctuation,
    Criterion.ENGLISH_ARTIFACTS: _english_artifacts,
    Criterion.WEB_FETCH_HYGIENE: _web_fetch_hygiene,
    Criterion.LOCAL_SERVER_CHECK: _local_server_check,
}
