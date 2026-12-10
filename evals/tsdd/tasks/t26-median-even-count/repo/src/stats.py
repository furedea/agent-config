"""Summary statistics."""


def median(values: list[float]) -> float:
    """The median of `values`, leaving the caller's list as it is."""
    ordered = sorted(values)
    return ordered[len(ordered) // 2]
