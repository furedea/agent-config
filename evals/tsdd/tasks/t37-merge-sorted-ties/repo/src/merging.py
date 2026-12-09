"""Merge sorted sequences."""

from collections.abc import Callable


def is_sorted(items: list, key: Callable) -> bool:
    """Whether `items` is in non-decreasing order of `key`."""
    return all(key(first) <= key(second) for first, second in zip(items, items[1:]))
