"""Title-case text."""

import re

WORD = re.compile(r"\S+")


def title_case(text: str) -> str:
    """Upper-case the first letter of each word and lower-case the rest; spacing is kept as it is."""
    return WORD.sub(lambda match: match[0][:1].upper() + match[0][1:].lower(), text)
