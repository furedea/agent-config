"""A sliding-window rate limiter."""


class RateLimiter:
    """Allows at most `limit` events in any window of `window_seconds`."""

    def __init__(self, limit: int, window_seconds: float) -> None:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        if window_seconds <= 0:
            raise ValueError("window must be positive")
        self.limit = limit
        self.window_seconds = window_seconds
        self._accepted: list[float] = []
