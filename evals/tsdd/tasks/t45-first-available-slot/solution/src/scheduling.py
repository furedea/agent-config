"""Find a free slot within a window, in minutes from an arbitrary origin."""

from collections.abc import Sequence


def first_available(
    start: int, duration: int, busy: Sequence[tuple[int, int]], window_end: int
) -> int | None:
    """The earliest start for a `duration` slot after `start` that overlaps no busy interval, or None."""
    if duration <= 0:
        raise ValueError("duration must be positive")
    if window_end <= start:
        raise ValueError("window_end must be after start")
    candidate = start
    for busy_start, busy_end in _merged(busy):
        if busy_end <= candidate:
            continue
        if busy_start >= candidate + duration:
            break
        candidate = max(candidate, busy_end)
    return candidate if candidate + duration <= window_end else None


def _merged(busy: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for busy_start, busy_end in sorted(busy):
        if merged and busy_start <= merged[-1][1]:
            last_start, last_end = merged[-1]
            merged[-1] = (last_start, max(last_end, busy_end))
        else:
            merged.append((busy_start, busy_end))
    return merged
