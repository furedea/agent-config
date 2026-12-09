"""Format rows of a CSV export."""


def format_row(fields: list[str]) -> str:
    """Join `fields` into one CSV line."""
    return ",".join(fields)
