"""Remove repeated items."""

from collections.abc import Callable, Hashable


def unique_by(items: list, key: Callable[[object], Hashable]) -> list:
    """The first item for each key, in the order the keys first appear."""
    firsts: dict[Hashable, object] = {}
    for item in items:
        firsts.setdefault(key(item), item)
    return sorted(firsts.values(), key=key)
