"""Escape fields of a pipe-separated record."""

ESCAPES = {"\\": "\\\\", "|": "\\|", "\n": "\\n"}


def encode_field(text: str) -> str:
    """Escape backslashes, pipes, and newlines so the field holds no bare separator."""
    return "".join(ESCAPES.get(character, character) for character in text)
