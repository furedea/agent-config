"""Run-length encoding of text as (character, count) pairs."""


def encode_runs(text: str) -> list[tuple[str, int]]:
    """Each maximal run of one repeated character as a (character, count) pair."""
    runs: list[tuple[str, int]] = []
    for character in text:
        if runs and runs[-1][0] == character:
            runs[-1] = (character, runs[-1][1] + 1)
        else:
            runs.append((character, 1))
    return runs


def decode_runs(runs: list[tuple[str, int]]) -> str:
    """Undo `encode_runs` by joining each run's repetitions."""
    for character, count in runs:
        if len(character) != 1 or count < 1:
            raise ValueError(f"malformed run {(character, count)!r}")
    return "".join(character * count for character, count in runs)
