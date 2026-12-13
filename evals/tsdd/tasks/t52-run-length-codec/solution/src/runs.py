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
    """Undo `encode_runs`; a run is exactly one character repeated a positive number of times."""
    decoded = []
    for character, count in runs:
        if len(character) != 1:
            raise ValueError(f"a run is one character, not {character!r}")
        if count < 1:
            raise ValueError(f"a run count is at least 1, not {count}")
        decoded.append(character * count)
    return "".join(decoded)
