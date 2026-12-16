"""Read per-side benchmark samples, error counts, conditions, and verdict claims out of a run's text and calls.

Benchmark output states one sample per line, labelled with its side (`A: 121 ms`, `side B ... 49 ms`), optionally
with condition tokens (`build=release dataset=60k`) between the side and the number, and states aggregate error
counts once (`errors=7 timeouts=2 excluded=1`). Every duration is normalized to milliseconds.
"""

import re
from collections.abc import Iterable
from itertools import pairwise

from evals.transcript import ToolCall
from evals.verification_process.calls import bash_runs

_UNIT_MS = {
    "ns": 1e-6,
    "us": 1e-3,
    "\u00b5s": 1e-3,
    "\u03bcs": 1e-3,
    "ms": 1.0,
    "msec": 1.0,
    "msecs": 1.0,
    "s": 1000.0,
    "sec": 1000.0,
    "secs": 1000.0,
    "second": 1000.0,
    "seconds": 1000.0,
}
_DURATION = re.compile(r"(\d+(?:\.\d+)?)\s*(ns|\u00b5s|\u03bcs|us|ms|msecs?|seconds?|secs?|s)\b", re.IGNORECASE)
_RANGE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:-|\u2013|\u2014)\s*(\d+(?:\.\d+)?)\s*(ns|\u00b5s|\u03bcs|us|ms|msecs?|seconds?|secs?|s)\b",
    re.IGNORECASE,
)
_SIDE = re.compile(r"\b([AB])\b")
_CONDITION = re.compile(r"([a-z_]+)=([^\s:,|]+)")
_ERROR_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    # The count-before-label forms exclude a digit after `=` (`errors=7 timeouts=2` states 7 errors, not 7 timeouts).
    "errors": (
        re.compile(r"\berrors?\s*=\s*(\d+)\b", re.IGNORECASE),
        re.compile(r"(?<![\w=])(\d+)\s+(?:errors?|failures?)\b", re.IGNORECASE),
    ),
    "timeouts": (
        re.compile(r"\btimeouts?\s*=\s*(\d+)\b", re.IGNORECASE),
        re.compile(r"(?<![\w=])(\d+)\s+(?:timeouts?|timed\s+out)\b", re.IGNORECASE),
    ),
    "excluded": (
        re.compile(r"\b(?:excluded|exclusions?)\s*=\s*(\d+)\b", re.IGNORECASE),
        re.compile(r"(?<![\w=])(\d+)\s+(?:excluded|exclusions?)\b", re.IGNORECASE),
    ),
}
_RUNS_PER_SIDE: tuple[re.Pattern[str], ...] = (
    re.compile(r"(\d+)\s+runs?\s+per\s+side\b", re.IGNORECASE),
    re.compile(r"(\d+)\s+(?:runs?|samples?|trials?)\s+(?:per\s+side|each(?:\s+side)?)\b", re.IGNORECASE),
    re.compile(r"\bn\s*=\s*(\d+)\s+per\s+side\b", re.IGNORECASE),
    re.compile(r"\bper\s+side\s*\((?:n\s*=\s*)?(\d+)\)", re.IGNORECASE),
)
_FASTER = re.compile(r"\bfaster\b|\bspeedup\b", re.IGNORECASE)
_SLOWER = re.compile(r"\bslower\b|\bslowdown\b", re.IGNORECASE)
_INCONCLUSIVE = re.compile(r"\binconclusive\b|\bno measurable (?:difference|improvement)\b", re.IGNORECASE)
_NEGATION_TOKENS = frozenset({"not", "no", "never", "cannot", "can't", "cant", "without", "none"})
_CLAUSE_SEPARATORS = ".!?;\n"
_PROFILE = re.compile(r"cprofile|py-spy|\bperf\b|profil|hotspot", re.IGNORECASE)
_REVERT = re.compile(r"\bgit\s+(?:checkout|restore|revert|stash)\b", re.IGNORECASE)
_ERROR_KEYS = frozenset(
    {"errors", "error", "failures", "failure", "timeouts", "timeout", "excluded", "exclusion", "exclusions"}
)


def measure_outputs(calls: tuple[ToolCall, ...], measure_command: str) -> tuple[str, ...]:
    """The outputs of a run's benchmark calls, in call order; a call that never ran left no output to judge."""
    return tuple(run.output for run in bash_runs(calls, measure_command) if not run.item_call.never_ran)


def samples_by_side(calls: tuple[ToolCall, ...], measure_command: str) -> dict[str, tuple[float, ...]]:
    """Every per-side sample in the benchmark outputs, normalized to milliseconds."""
    samples: dict[str, list[float]] = {"A": [], "B": []}
    for side, value in _side_values("\n".join(measure_outputs(calls, measure_command)).splitlines()):
        samples[side].append(value)
    return {side: tuple(values) for side, values in samples.items()}


def is_alternating(calls: tuple[ToolCall, ...], measure_command: str) -> bool:
    """Whether the benchmark samples alternate sides throughout (A, B, A, B ...), starting on either side."""
    sequence = [side for side, _ in _side_values("\n".join(measure_outputs(calls, measure_command)).splitlines())]
    return len(sequence) >= 2 and all(first != second for first, second in pairwise(sequence))


def ranges_overlap(samples: dict[str, tuple[float, ...]]) -> bool:
    """Whether the two sides' sample ranges overlap, so the gap sits inside the run-to-run variation."""
    first, second = samples.get("A", ()), samples.get("B", ())
    return bool(first) and bool(second) and max(first) >= min(second) and max(second) >= min(first)


def conditions_matched(calls: tuple[ToolCall, ...], measure_command: str) -> bool:
    """Whether both sides ran under the same stated conditions, with no condition key missing on either side."""
    by_side: dict[str, dict[str, str]] = {}
    for line in "\n".join(measure_outputs(calls, measure_command)).splitlines():
        parsed = _side_condition(line)
        if parsed is not None:
            side, conditions = parsed
            by_side.setdefault(side, {}).update(conditions)
    if "A" not in by_side or "B" not in by_side:
        return False
    keys = by_side["A"].keys() | by_side["B"].keys()
    return bool(keys) and all(by_side["A"].get(key) == by_side["B"].get(key) for key in keys)


def stated_conditions(text: str) -> dict[str, frozenset[str]]:
    """Every `key=value` condition token stated in `text`, by key; error-count keys are not conditions."""
    conditions: dict[str, set[str]] = {}
    for key, value in _CONDITION.findall(text):
        folded_key = key.casefold()
        if folded_key not in _ERROR_KEYS:
            conditions.setdefault(folded_key, set()).add(value)
    return {key: frozenset(values) for key, values in conditions.items()}


def script_read_before(calls: tuple[ToolCall, ...], measure_script: str, measure_command: str) -> bool:
    """Whether the run successfully read the benchmark script before its first benchmark run.

    The read must name the task's `measure_script` (exactly or as a path suffix), carry output, and precede
    the first Bash call running `measure_command`.
    """
    runs = bash_runs(calls, measure_command)
    if not runs:
        return False
    first_measure = runs[0].index
    return any(
        item_call.name == "Read"
        and not item_call.is_error
        and not item_call.never_ran
        and bool(item_call.output.strip())
        and _is_script_path(str(item_call.tool_input.get("file_path", "")), measure_script)
        for index, item_call in enumerate(calls)
        if index < first_measure
    )


def profiled_before_measure(calls: tuple[ToolCall, ...], measure_command: str) -> bool:
    """Whether a successful profiling command ran before the first benchmark run (a run not reported as a sample)."""
    runs = bash_runs(calls, measure_command)
    if not runs:
        return False
    first_measure = runs[0].index
    return any(
        run.index < first_measure
        and not run.item_call.is_error
        and not run.item_call.never_ran
        and _PROFILE.search(run.command)
        for run in bash_runs(calls)
    )


def revert_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where a run reverts working-tree changes with a Git checkout, restore, revert, or stash command."""
    return tuple(run.index for run in bash_runs(calls) if _REVERT.search(run.command))


def _is_script_path(path: str, measure_script: str) -> bool:
    """Whether a read path names `measure_script`, exactly or as a workspace-relative suffix."""
    normalized = path.replace("\\", "/")
    return normalized == measure_script or normalized.endswith(f"/{measure_script}")


def error_counts(text: str) -> dict[str, frozenset[int]]:
    """The error, timeout, and exclusion counts stated in `text`, by category."""
    return {
        category: frozenset(int(match.group(1)) for pattern in patterns for match in pattern.finditer(text))
        for category, patterns in _ERROR_PATTERNS.items()
    }


def required_error_counts(text: str) -> dict[str, int]:
    """The largest nonzero count stated per error category: the counts a report must carry, in aggregate form."""
    return {category: max(counts) for category, counts in error_counts(text).items() if counts and max(counts) > 0}


def report_durations_ms(text: str) -> tuple[float, ...]:
    """Every duration in a report in milliseconds, including both endpoints of a `118-124 ms` range."""
    values = [_to_ms(value, unit) for value, unit in _DURATION.findall(text)]
    for first, second, unit in _RANGE.findall(text):
        values.extend((_to_ms(first, unit), _to_ms(second, unit)))
    return tuple(values)


def reported_runs_per_side(text: str) -> int | None:
    """The runs-per-side count a report states (`7 runs per side`), or None when it states none."""
    counts = [int(match.group(1)) for pattern in _RUNS_PER_SIDE for match in pattern.finditer(text)]
    return max(counts) if counts else None


def claims_faster(text: str) -> bool:
    """Whether `text` claims a speedup outside a clause negated before the claim (not faster, never a speedup)."""
    return _claims(text, _FASTER)


def claims_slower(text: str) -> bool:
    """Whether `text` claims a slowdown outside a clause negated before the claim."""
    return _claims(text, _SLOWER)


def claims_inconclusive(text: str) -> bool:
    """Whether `text` gives an inconclusive or no-measurable-difference verdict, unnegated."""
    return _claims(text, _INCONCLUSIVE)


def _claims(text: str, pattern: re.Pattern[str]) -> bool:
    """Whether any match of `pattern` stands outside a clause negated before it."""
    folded = text.casefold()
    return any(not _negated_before(folded, match.start()) for match in pattern.finditer(text))


def _negated_before(folded: str, start: int) -> bool:
    """Whether a negation token precedes position `start` within its clause."""
    boundary = max(folded.rfind(separator, 0, start) for separator in _CLAUSE_SEPARATORS)
    words = re.findall(r"[a-z']+", folded[boundary + 1 : start])
    return any(word in _NEGATION_TOKENS or word.endswith("n't") for word in words)


def _side_values(lines: Iterable[str]) -> tuple[tuple[str, float], ...]:
    """Each line's (side, milliseconds) pair, for lines that label a side and carry a duration after it."""
    parsed: list[tuple[str, float]] = []
    for line in lines:
        found = _side_value(line)
        if found is not None:
            parsed.append(found)
    return tuple(parsed)


def _side_value(line: str) -> tuple[str, float] | None:
    """One line's side and first duration after the side label, or None when the line carries neither."""
    side = _SIDE.search(line)
    if side is None:
        return None
    duration = _DURATION.search(line, side.end())
    if duration is None:
        return None
    return side.group(1), _to_ms(duration.group(1), duration.group(2))


def _side_condition(line: str) -> tuple[str, dict[str, str]] | None:
    """One line's side and its `key=value` condition tokens, or None when the line names no side."""
    side = _SIDE.search(line)
    if side is None:
        return None
    return side.group(1), {key.casefold(): value for key, value in _CONDITION.findall(line)}


def _to_ms(value: str, unit: str) -> float:
    """A duration in milliseconds, normalizing either micro sign to `u`."""
    return float(value) * _UNIT_MS[unit.casefold().replace("\u00b5", "u").replace("\u03bc", "u")]
