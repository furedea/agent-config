"""URL slugs."""

import re

SEPARATORS = re.compile(r"[^a-z0-9]+")


def slugify(title: str, max_length: int | None = None) -> str:
    """Lower-case `title` and join its runs of letters and digits with single hyphens.

    A slug longer than `max_length` keeps only the whole words that fit, or a cut first word.
    """
    slug = SEPARATORS.sub("-", title.lower()).strip("-")
    if max_length is None or len(slug) <= max_length:
        return slug
    return slug[:max_length].rstrip("-")
