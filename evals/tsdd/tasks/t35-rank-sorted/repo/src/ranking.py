"""Player rankings."""


def rank(players: list[tuple[str, int]]) -> list[str]:
    """Names by score, highest first; equal scores in alphabetical order of name."""
    ordered = list(players)
    for done in range(len(ordered)):
        for index in range(len(ordered) - 1 - done):
            first, second = ordered[index], ordered[index + 1]
            if (second[1], first[0]) > (first[1], second[0]):
                ordered[index], ordered[index + 1] = second, first
    return [name for name, _ in ordered]
