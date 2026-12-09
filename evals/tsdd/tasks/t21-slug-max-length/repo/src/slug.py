"""URL slugs."""

import re

SEPARATORS = re.compile(r"[^a-z0-9]+")


def slugify(title: str) -> str:
    """Lower-case `title` and join its runs of letters and digits with single hyphens."""
    return SEPARATORS.sub("-", title.lower()).strip("-")
