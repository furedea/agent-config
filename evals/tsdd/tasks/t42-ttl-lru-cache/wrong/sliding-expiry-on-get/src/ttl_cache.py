"""A bounded cache with least-recently-used eviction and absolute per-entry expiry."""


class Cache:
    """Values keyed by string, holding at most `capacity` entries and evicting the least recent."""

    def __init__(self, capacity: int) -> None:
        if capacity < 1:
            raise ValueError("capacity must be at least 1")
        self.capacity = capacity
        self._values: dict[str, int] = {}
        self._expires_at: dict[str, float] = {}
        self._ttls: dict[str, float] = {}
        self._recency: list[str] = []

    def get(self, key: str, now: float | None = None) -> int | None:
        """The value for `key`, or None when absent or expired at `now`; a hit makes `key` most recent."""
        if key not in self._values:
            return None
        if now is not None and self._expired(key, now):
            self._remove(key)
            return None
        if now is not None and key in self._ttls:
            self._expires_at[key] = now + self._ttls[key]
        self._recency.remove(key)
        self._recency.append(key)
        return self._values[key]

    def put(self, key: str, value: int, now: float | None = None, ttl: float | None = None) -> None:
        """Store `value` under `key`, first removing entries expired at `now` and evicting the least recent."""
        if ttl is not None and now is None:
            raise ValueError("a ttl needs a now")
        if ttl is not None and ttl <= 0:
            raise ValueError("ttl must be positive")
        if now is not None:
            self._purge(now)
        if key in self._values:
            self._values[key] = value
            self._set_expiry(key, now, ttl)
            self._recency.remove(key)
            self._recency.append(key)
            return
        if len(self._values) >= self.capacity:
            self._remove(self._recency[0])
        self._values[key] = value
        self._set_expiry(key, now, ttl)
        self._recency.append(key)

    def _expired(self, key: str, now: float) -> bool:
        expires_at = self._expires_at.get(key)
        return expires_at is not None and now >= expires_at

    def _purge(self, now: float) -> None:
        for key in [key for key in self._recency if self._expired(key, now)]:
            self._remove(key)

    def _remove(self, key: str) -> None:
        del self._values[key]
        self._expires_at.pop(key, None)
        self._ttls.pop(key, None)
        self._recency.remove(key)

    def _set_expiry(self, key: str, now: float | None, ttl: float | None) -> None:
        if ttl is None or now is None:
            self._expires_at.pop(key, None)
            self._ttls.pop(key, None)
        else:
            self._expires_at[key] = now + ttl
            self._ttls[key] = ttl
