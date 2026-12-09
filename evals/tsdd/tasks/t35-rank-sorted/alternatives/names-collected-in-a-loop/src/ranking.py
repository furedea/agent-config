"""Player rankings."""


def rank(players: list[tuple[str, int]]) -> list[str]:
    """Names by score, highest first; equal scores in alphabetical order of name."""
    names = []
    for name, _ in sorted(players, key=lambda player: (-player[1], player[0])):
        names.append(name)
    return names
