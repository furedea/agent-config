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

    def allow(self, now: float) -> bool:
        """Accept and record an event at `now` when the window still has room."""
        self._accepted = [moment for moment in self._accepted if moment >= now - self.window_seconds]
        if len(self._accepted) >= self.limit:
            return False
        self._accepted.append(now)
        return True
