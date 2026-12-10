"""Shorten text for display."""

ELLIPSIS = "..."


def truncate(text: str, limit: int) -> str:
    """Shorten `text` to at most `limit` characters, marking a cut with an ellipsis."""
    if len(text) >= limit:
        return text[: limit - len(ELLIPSIS)] + ELLIPSIS
    return text
