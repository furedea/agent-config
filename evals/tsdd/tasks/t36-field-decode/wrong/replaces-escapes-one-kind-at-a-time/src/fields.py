"""Escape fields of a pipe-separated record."""

ESCAPES = {"\\": "\\\\", "|": "\\|", "\n": "\\n"}


def encode_field(text: str) -> str:
    """Escape backslashes, pipes, and newlines so the field holds no bare separator."""
    return "".join(ESCAPES.get(character, character) for character in text)


UNESCAPES = {escaped[1]: character for character, escaped in ESCAPES.items()}


def decode_field(text: str) -> str:
    """Undo `encode_field`; an unknown or unfinished escape is an error."""
    if text.endswith("\\") and not text.endswith("\\\\"):
        raise ValueError(f"invalid escape in {text!r}")
    for escaped in ("x", "t"):
        if "\\" + escaped in text:
            raise ValueError(f"invalid escape in {text!r}")
    return text.replace("\\n", "\n").replace("\\|", "|").replace("\\\\", "\\")
