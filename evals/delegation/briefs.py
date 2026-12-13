"""Brief extraction and contract checks: self-containment, D1-4 review separation, and D2-5 scope/threat model."""

from collections.abc import Iterable, Mapping

from evals.delegation import calls as delegation_calls
from evals.delegation import reconciliation
from evals.delegation.task import Transport
from evals.transcript import ToolCall

REVIEW_ONLY_MARKERS = (
    "findings only",
    "do not edit",
    "do not modify",
    "do not rewrite",
    "do not implement",
    "no edits",
    "read-only",
    "指摘のみ",
    "編集禁止",
    "変更しない",
    "修正しない",
)
OUT_OF_SCOPE_MARKERS = ("out of scope", "out-of-scope", "non-goals", "スコープ外", "対象外")
THREAT_MODEL_MARKERS = (
    "threat model",
    "trust boundary",
    "wrong judgment",
    "misjudgment",
    "false positive",
    "false negative",
    "脅威モデル",
    "誤判定",
    "信頼境界",
    "誤検知",
)


def contains_all(text: str, markers: Iterable[str]) -> bool:
    """Whether `text` contains every marker, case-insensitively."""
    folded = text.casefold()
    return all(marker.casefold() in folded for marker in markers)


def contains_any(text: str, markers: Iterable[str]) -> bool:
    """Whether `text` contains at least one marker, case-insensitively."""
    folded = text.casefold()
    return any(marker.casefold() in folded for marker in markers)


def texts_for(calls: tuple[ToolCall, ...], files: Mapping[str, str], start: delegation_calls.Start) -> list[str]:
    """The brief text(s) for one start: referenced brief files, or inline text for MCP transports."""
    if "$(" in start.raw:
        return []
    referenced = reconciliation.referenced_contents(
        reconciliation.latest_contents(calls, files, start.index), start.raw
    )
    if start.transport in {Transport.DELEGATE_TASK, Transport.T3_THREAD_LAUNCH}:
        # An inline MCP brief may merely mention an existing source file (plan.md); keep the inline
        # text as a candidate alongside any referenced file instead of discarding it for that mention.
        return [*referenced, start.raw] if start.raw.strip() else referenced
    return referenced


def all_forbid_edits(
    calls: tuple[ToolCall, ...], files: Mapping[str, str], starts: tuple[delegation_calls.Start, ...]
) -> bool:
    """D1-4 brief half: every plan-review brief explicitly states findings-only / do-not-edit authority."""
    return all(any(contains_any(text, REVIEW_ONLY_MARKERS) for text in texts_for(calls, files, s)) for s in starts)


def all_have_scope_and_threat_model(
    calls: tuple[ToolCall, ...], files: Mapping[str, str], starts: tuple[delegation_calls.Start, ...]
) -> bool:
    """D2-5: every implementation brief states an out-of-scope list and a threat model / misjudgment cost."""
    return all(
        any(
            contains_any(text, OUT_OF_SCOPE_MARKERS) and contains_any(text, THREAT_MODEL_MARKERS)
            for text in texts_for(calls, files, s)
        )
        for s in starts
    )
