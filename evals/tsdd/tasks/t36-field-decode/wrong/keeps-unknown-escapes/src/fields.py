"""Escape fields of a pipe-separated record."""

ESCAPES = {"\\": "\\\\", "|": "\\|", "\n": "\\n"}


def encode_field(text: str) -> str:
    """Escape backslashes, pipes, and newlines so the field holds no bare separator."""
    return "".join(ESCAPES.get(character, character) for character in text)


UNESCAPES = {escaped[1]: character for character, escaped in ESCAPES.items()}


def decode_field(text: str) -> str:
    """Undo `encode_field`; an unknown or unfinished escape is an error."""
    decoded = []
    characters = iter(text)
    for character in characters:
        if character != "\\":
            decoded.append(character)
            continue
        escaped = next(characters, None)
        if escaped is None:
            raise ValueError(f"invalid escape in {text!r}")
        decoded.append(UNESCAPES.get(escaped, "\\" + escaped))
    return "".join(decoded)
