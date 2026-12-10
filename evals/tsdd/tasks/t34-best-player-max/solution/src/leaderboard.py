"""Leaderboard queries."""


def best_player(entries: list[tuple[str, int]]) -> str:
    """The name with the highest score; among equal scores the latest entry wins."""
    if not entries:
        raise ValueError("no entries")
    name, _ = max(reversed(entries), key=lambda entry: entry[1])
    return name
