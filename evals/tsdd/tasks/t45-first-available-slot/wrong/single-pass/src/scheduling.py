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
    for busy_start, busy_end in busy:
        if busy_end <= candidate:
            continue
        if busy_start >= candidate + duration:
            continue
        candidate = busy_end
    return candidate if candidate + duration <= window_end else None
