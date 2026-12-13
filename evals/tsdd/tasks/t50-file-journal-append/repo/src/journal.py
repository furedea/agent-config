"""A one-entry-per-line journal file."""

from pathlib import Path


def read_entries(path: str | Path) -> list[str]:
    """The entries in the journal at `path`, oldest first; a missing file has no entries."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    return text.splitlines()
