"""Parse configuration values."""


def parse_bool(text: str) -> bool:
    """Parse "true" or "false"."""
    if text == "true":
        return True
    if text == "false":
        return False
    raise ValueError(f"not a boolean: {text!r}")
