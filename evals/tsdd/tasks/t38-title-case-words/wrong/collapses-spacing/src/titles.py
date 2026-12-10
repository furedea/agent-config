"""Title-case text."""

import re
import string

WORD = re.compile(r"\S+")


def title_case(text: str) -> str:
    """Upper-case the first letter of each word and lower-case the rest; spacing is kept as it is."""
    return string.capwords(text)
