"""Counts of values in equal-width buckets."""


class Histogram:
    """Counts of values in `buckets` equal-width buckets over [low, high]."""

    def __init__(self, low: float, high: float, buckets: int) -> None:
        if not low < high:
            raise ValueError("low must be below high")
        if buckets < 1:
            raise ValueError("need at least one bucket")
        self.low = low
        self.high = high
        self.buckets = buckets
        self.counts = [0] * buckets
