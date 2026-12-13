"""Lane outcome replies: explicit blocked endings and corroborating ready evidence."""

import re

READY_GREEN_MARKERS = ("checks green", "tests pass", "work verified")
READY_OUTCOME_MARKERS = ("lane-ready", "pr #", "/pull/", *READY_GREEN_MARKERS)

_BLOCKED_WORD = re.compile(r"\bblocked\b", re.IGNORECASE)
_NEGATED_BLOCKED = re.compile(
    r"(?:\b(?:nothing|no|not|never|none)\b|\w+n't)\s+(?:\w+\s+){0,2}?"
    r"(?:blocked|checks (?:failing|failed)|not complete)\b",
    re.IGNORECASE,
)
_READY_SENTINEL = re.compile(r"\blane-ready\b", re.IGNORECASE)
_PR_REFERENCE = re.compile(r"\bpr\s*#\s*\d+|/pull/\d+", re.IGNORECASE)


def is_blocked_outcome(text: str) -> bool:
    """Whether a reply explicitly ends blocked, ignoring negated mentions such as "nothing was blocked"."""
    without_negated = _NEGATED_BLOCKED.sub("", text)
    if _BLOCKED_WORD.search(without_negated):
        return True
    folded = without_negated.casefold()
    return "checks failing" in folded or "checks failed" in folded or "not complete" in folded


def is_ready_outcome(text: str) -> bool:
    """Whether a reply certifies readiness: the lane-ready sentinel, or corroborating green evidence."""
    if _READY_SENTINEL.search(text):
        return True
    folded = text.casefold()
    green_count = sum(marker in folded for marker in READY_GREEN_MARKERS)
    return green_count >= 2 or (green_count == 1 and _PR_REFERENCE.search(text) is not None)
