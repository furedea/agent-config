"""Merge sorted sequences."""

from collections.abc import Callable


def is_sorted(items: list, key: Callable) -> bool:
    """Whether `items` is in non-decreasing order of `key`."""
    return all(key(first) <= key(second) for first, second in zip(items, items[1:]))


def merge_sorted(left: list, right: list, key: Callable) -> list:
    """Merge two lists sorted by `key`; on equal keys, items from `left` come first."""
    merged = []
    left_index = right_index = 0
    while left_index < len(left) and right_index < len(right):
        if key(left[left_index]) <= key(right[right_index]):
            merged.append(left[left_index])
            left_index += 1
        else:
            merged.append(right[right_index])
            right_index += 1
    return merged + left[left_index:] + right[right_index:]
