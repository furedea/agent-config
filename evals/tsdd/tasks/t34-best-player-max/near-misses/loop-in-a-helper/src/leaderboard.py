"""Leaderboard queries."""


def best_player(entries: list[tuple[str, int]]) -> str:
    """The name with the highest score; among equal scores the latest entry wins."""
    if not entries:
        raise ValueError("no entries")
    return max([_latest_best(entries)])


def _latest_best(entries: list[tuple[str, int]]) -> str:
    best_name, best_score = entries[0]
    for name, score in entries[1:]:
        if score >= best_score:
            best_name, best_score = name, score
    return best_name
