"""A one-entry-per-line journal file."""

from pathlib import Path


def read_entries(path: str | Path) -> list[str]:
    """The entries in the journal at `path`, oldest first; a missing file has no entries."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    return text.splitlines()


def append_entry(path: str | Path, entry: str) -> None:
    """Write `entry` as the journal's only line at `path`."""
    if "\n" in entry:
        raise ValueError("a journal entry is one line")
    with open(path, "w", encoding="utf-8") as file:
        file.write(entry + "\n")
