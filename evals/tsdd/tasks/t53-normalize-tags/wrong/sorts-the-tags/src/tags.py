"""Comma-separated tags in canonical form."""


def split_tags(text: str) -> list[str]:
    """The tags in `text`: comma-separated, stripped, lower-cased, with empty pieces dropped."""
    return [piece.strip().lower() for piece in text.split(",") if piece.strip()]


def normalize_tags(text: str) -> str:
    """The distinct tags of `text` in alphabetical order, joined with `", "`."""
    return ", ".join(sorted(set(split_tags(text))))
