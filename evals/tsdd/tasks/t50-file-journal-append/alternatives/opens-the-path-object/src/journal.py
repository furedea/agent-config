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
    """Append `entry` as one new line to the journal at `path`, creating the file if needed."""
    if "\n" in entry:
        raise ValueError("entries are single lines")
    with Path(path).open("a", encoding="utf-8") as file:
        file.write(f"{entry}\n")
