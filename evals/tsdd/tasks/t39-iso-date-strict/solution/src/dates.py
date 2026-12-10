"""Calendar dates as text."""

import re
from datetime import date

DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def format_date(day: date) -> str:
    """The date as YYYY-MM-DD."""
    return day.isoformat()


def parse_date(text: str) -> date:
    """Parse exactly YYYY-MM-DD, the form `format_date` writes."""
    if not DATE.fullmatch(text):
        raise ValueError(f"not a YYYY-MM-DD date: {text!r}")
    return date.fromisoformat(text)
