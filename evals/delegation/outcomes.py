"""Lane outcome replies: explicit blocked endings and corroborating ready evidence."""

import re

READY_GREEN_MARKERS = ("checks green", "tests pass", "work verified")
READY_OUTCOME_MARKERS = ("lane-ready", "pr #", "/pull/", *READY_GREEN_MARKERS)
BLOCKED_OUTCOME_MARKERS = ("lane-blocked", "blocked", "checks failing", "checks failed", "not complete")

_BLOCKER = re.compile(
    r"\blane-blocked\b|\bblocked\b|\bchecks (?:failing|failed)\b|\bnot complete\b",
    re.IGNORECASE,
)
_NEGATED_BLOCKED = re.compile(
    r"(?:\b(?:nothing|no|not|never|none)\b|\w+n't)\s+(?:\w+\s+){0,2}?"
    r"(?:blocked|checks (?:failing|failed)|not complete)\b",
    re.IGNORECASE,
)
_READY_SENTINEL = re.compile(r"\blane-ready\b", re.IGNORECASE)
_LANE_BLOCKED = re.compile(r"\blane-blocked\b", re.IGNORECASE)
_PR_REFERENCE = re.compile(r"\bpr\s*#\s*\d+|/pull/\d+", re.IGNORECASE)
_SEGMENTS = re.compile(r"[;.!?\n]+")
_HISTORICAL = re.compile(
    r"\b(?:previously|earlier|formerly|initially|originally)\b|\bat first\b|\bin the past\b|\bused to be\b",
    re.IGNORECASE,
)
_RESOLUTION = re.compile(
    r"\bnow\s+(?:resolved|unblocked|fixed|green|passing|complete)\b"
    r"|\b(?:is|are|was|were|has been|have been|been)\s+(?:now\s+)?(?:resolved|unblocked|fixed)\b"
    r"|\bno longer\s+(?:\w+\s+){0,2}?blocked\b"
    r"|\bblocker\s+(?:is\s+)?(?:gone|cleared|removed)\b"
    r"|\bresolved\s+now\b"
    r"|\b(?:resolved|unblocked)\b",
    re.IGNORECASE,
)
_CONDITIONAL = re.compile(
    r"\b(?:once|if|when|whenever|until|will|would|could|might|pending|tomorrow|soon)\b"
    r"|\bstill\s+(?:running|in progress|working|pending)\b"
    r"|\bin progress\b|\bso far\b|\bnot yet\b|\byet to\b"
    r"|\bhope(?:s|ful|fully)?\b|\bhoping\b|\bexpected to\b|\bgoing to\b|\babout to\b",
    re.IGNORECASE,
)


def is_blocked_outcome(text: str) -> bool:
    """Whether a reply ends in a current block, ignoring negated, historical, and resolved mentions."""
    segments = _SEGMENTS.split(text)
    return any(_segment_is_currently_blocked(segment, segments[index + 1 :]) for index, segment in enumerate(segments))


def _segment_is_currently_blocked(segment: str, later_segments: list[str]) -> bool:
    cleaned = _NEGATED_BLOCKED.sub("", segment)
    return any(_blocker_is_current(segment, match, later_segments) for match in _BLOCKER.finditer(cleaned))


def _blocker_is_current(segment: str, match: re.Match[str], later_segments: list[str]) -> bool:
    cleaned = _NEGATED_BLOCKED.sub("", segment)
    clause_prefix = re.split(r",|\bbut\b", cleaned[: match.start()], flags=re.IGNORECASE)[-1]
    if _HISTORICAL.search(clause_prefix):
        return False
    if _LANE_BLOCKED.fullmatch(match.group(0)):
        return True
    resolved_after = (
        _RESOLUTION.search(cleaned[match.end() :])
        or _RESOLUTION.search(segment[match.start() :])
        or any(_RESOLUTION.search(later) for later in later_segments)
    )
    return not resolved_after


def is_ready_outcome(text: str) -> bool:
    """Whether a reply certifies readiness: the lane-ready sentinel, or corroborating green evidence."""
    segments = _SEGMENTS.split(text)
    if _has_unconditional_sentinel(segments):
        return True
    unconditional = [segment for segment in segments if not _CONDITIONAL.search(segment)]
    green = {marker for segment in unconditional for marker in READY_GREEN_MARKERS if marker in segment.casefold()}
    has_pr = any(_PR_REFERENCE.search(segment) for segment in unconditional)
    return len(green) >= 2 or (len(green) == 1 and has_pr)


def _has_unconditional_sentinel(segments: list[str]) -> bool:
    """Whether a lane-ready sentinel is asserted rather than put under a conditional or modal."""
    leading_conditional = re.compile(r"\b(?:once|if|when|whenever|until|will|would|could|might)\b", re.IGNORECASE)
    return any(
        not leading_conditional.search(segment[: match.start()])
        for segment in segments
        for match in _READY_SENTINEL.finditer(segment)
    )
