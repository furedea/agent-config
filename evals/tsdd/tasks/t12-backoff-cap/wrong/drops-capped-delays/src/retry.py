"""Retry timing."""


def backoff_delays(attempts: int, base_seconds: float, max_seconds: float = 60) -> list[float]:
    """The delay before each retry: base, twice the base, and so on, none longer than `max_seconds`."""
    delays = [base_seconds * 2**attempt for attempt in range(attempts)]
    return [delay for delay in delays if delay <= max_seconds]
