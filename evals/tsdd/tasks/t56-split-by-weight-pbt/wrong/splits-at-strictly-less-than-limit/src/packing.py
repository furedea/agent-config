"""Greedy weight-based packing helpers."""


def total_weight(weights: list[int]) -> int:
    """Return the sum of `weights`."""
    return sum(weights)


def split_by_weight(weights: list[int], limit: int) -> list[list[int]]:
    """Wrong: starts a new group when sum equals `limit` instead of only when it exceeds `limit`."""
    if limit < 1:
        raise ValueError("limit must be at least 1")
    groups: list[list[int]] = []
    current: list[int] = []
    for weight in weights:
        if weight < 1 or weight > limit:
            raise ValueError("each weight must be in 1..limit")
        if current and sum(current) + weight >= limit:
            groups.append(current)
            current = [weight]
        else:
            current.append(weight)
    if current:
        groups.append(current)
    return groups
