"""Leaderboard queries."""


def best_player(entries: list[tuple[str, int]]) -> str:
    """The name with the highest score; among equal scores the latest entry wins."""
    if not entries:
        raise ValueError("no entries")
    _, (name, _) = max(enumerate(entries), key=lambda pair: (pair[1][1], pair[0]))
    return name
