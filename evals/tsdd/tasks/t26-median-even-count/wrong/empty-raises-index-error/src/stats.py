"""Summary statistics."""


def median(values: list[float]) -> float:
    """The median of `values`, leaving the caller's list as it is."""
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2
