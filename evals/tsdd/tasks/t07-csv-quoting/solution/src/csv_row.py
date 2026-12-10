"""Format rows of a CSV export."""


def format_row(fields: list[str]) -> str:
    """Join `fields` into one CSV line."""
    return ",".join(_field(field) for field in fields)


def _field(field: str) -> str:
    if any(character in field for character in ',"\r\n'):
        return '"' + field.replace('"', '""') + '"'
    return field
