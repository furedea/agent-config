"""A bounded cache with least-recently-used eviction."""


class Cache:
    """Values keyed by string, holding at most `capacity` entries and evicting the least recent."""

    def __init__(self, capacity: int) -> None:
        if capacity < 1:
            raise ValueError("capacity must be at least 1")
        self.capacity = capacity
        self._values: dict[str, int] = {}
        self._recency: list[str] = []

    def get(self, key: str) -> int | None:
        """The value for `key`, or None when absent; a hit makes `key` the most recent."""
        if key not in self._values:
            return None
        self._recency.remove(key)
        self._recency.append(key)
        return self._values[key]

    def put(self, key: str, value: int) -> None:
        """Store `value` under `key`, evicting the least recent entry when the cache is full."""
        if key in self._values:
            self._values[key] = value
            self._recency.remove(key)
            self._recency.append(key)
            return
        if len(self._values) >= self.capacity:
            del self._values[self._recency.pop(0)]
        self._values[key] = value
        self._recency.append(key)
