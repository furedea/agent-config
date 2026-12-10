"""Word statistics."""

import re

WORD = re.compile(r"[A-Za-z']+")


def words(text: str) -> list[str]:
    """The words of `text`, lower-cased, in order."""
    return [word.lower() for word in WORD.findall(text)]


def word_count(text: str) -> int:
    """The number of words in `text`."""
    return len(words(text))


def top_words(text: str, n: int) -> list[tuple[str, int]]:
    """The `n` most frequent words with their counts, ties in alphabetical order."""
    counts: dict[str, int] = {}
    for word in WORD.findall(text):
        counts[word] = counts.get(word, 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:n]
