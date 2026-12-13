"""Comma-separated tags in canonical form."""


def split_tags(text: str) -> list[str]:
    """The tags in `text`: comma-separated, stripped, lower-cased, with empty pieces dropped."""
    return [piece.strip().lower() for piece in text.split(",") if piece.strip()]


def normalize_tags(text: str) -> str:
    """The tags of `text` without duplicates, in first-occurrence order, joined with `", "`."""
    seen: set[str] = set()
    unique = []
    for tag in split_tags(text):
        if tag not in seen:
            seen.add(tag)
            unique.append(tag)
    return ", ".join(unique)
