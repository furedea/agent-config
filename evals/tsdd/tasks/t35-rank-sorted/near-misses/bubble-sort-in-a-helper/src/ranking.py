"""Player rankings."""


def rank(players: list[tuple[str, int]]) -> list[str]:
    """Names by score, highest first; equal scores in alphabetical order of name."""
    return [name for name, _ in _bubble_sorted(players)]


def _bubble_sorted(players: list[tuple[str, int]]) -> list[tuple[str, int]]:
    ordered = list(players)
    for done in range(len(ordered)):
        for index in range(len(ordered) - 1 - done):
            first, second = ordered[index], ordered[index + 1]
            if (second[1], first[0]) > (first[1], second[0]):
                ordered[index], ordered[index + 1] = second, first
    return ordered
