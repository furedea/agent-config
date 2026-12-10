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

    def add(self, value: float) -> None:
        """Count `value` in its bucket; the top edge belongs to the last bucket."""
        if not self.low <= value <= self.high:
            raise ValueError(f"{value} is outside [{self.low}, {self.high}]")
        width = (self.high - self.low) / self.buckets
        index = min(int((value - self.low) // width), self.buckets - 1)
        self.counts[index] += 1
