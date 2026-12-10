"""Word statistics."""

import re

WORD = re.compile(r"[A-Za-z']+")


def words(text: str) -> list[str]:
    """The words of `text`, lower-cased, in order."""
    return [word.lower() for word in WORD.findall(text)]


def word_count(text: str) -> int:
    """The number of words in `text`."""
    return len(words(text))
