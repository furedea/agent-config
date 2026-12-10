"""Remove repeated items."""

from collections.abc import Callable, Hashable


def unique_by(items: list, key: Callable[[object], Hashable]) -> list:
    """The first item for each key, in the order the keys first appear."""
    return list({key(item): item for item in items}.values())
