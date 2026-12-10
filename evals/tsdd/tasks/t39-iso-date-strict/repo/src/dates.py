"""Calendar dates as text."""

from datetime import date


def format_date(day: date) -> str:
    """The date as YYYY-MM-DD."""
    return day.isoformat()
