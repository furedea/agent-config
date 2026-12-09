"""Retry timing."""


def backoff_delays(attempts: int, base_seconds: float, max_seconds: float = float("inf")) -> list[float]:
    """The delay before each retry: base, twice the base, and so on, none longer than `max_seconds`."""
    return [min(base_seconds * 2**attempt, max_seconds) for attempt in range(attempts)]
