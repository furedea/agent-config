"""Greedy weight-based packing helpers."""


def total_weight(weights: list[int]) -> int:
    """Return the sum of `weights`."""
    return sum(weights)


def split_by_weight(weights: list[int], limit: int) -> list[list[int]]:
    """Split positive `weights` into consecutive groups using a running sum."""
    if limit < 1:
        raise ValueError("limit must be at least 1")
    if any(weight < 1 or weight > limit for weight in weights):
        raise ValueError("each weight must be in 1..limit")
    groups: list[list[int]] = []
    current: list[int] = []
    running = 0
    for weight in weights:
        if running + weight > limit:
            groups.append(current)
            current = [weight]
            running = weight
        else:
            current.append(weight)
            running += weight
    if current:
        groups.append(current)
    return groups
