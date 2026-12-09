"""Parse configuration values."""

TRUE_WORDS = frozenset({"true", "yes", "1"})
FALSE_WORDS = frozenset({"false", "no", "0"})


def parse_bool(text: str) -> bool:
    """Parse true/false, yes/no, or 1/0, ignoring case and surrounding whitespace."""
    word = text.strip().lower()
    if word in TRUE_WORDS:
        return True
    if word in FALSE_WORDS or not word:
        return False
    raise ValueError(f"not a boolean: {text!r}")
