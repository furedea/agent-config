"""Retry timing."""


def backoff_delays(attempts: int, base_seconds: float) -> list[float]:
    """The delay before each retry: base, twice the base, four times the base, and so on."""
    return [base_seconds * 2**attempt for attempt in range(attempts)]
