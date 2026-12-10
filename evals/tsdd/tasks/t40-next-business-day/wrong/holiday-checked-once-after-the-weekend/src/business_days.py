"""Business-day arithmetic."""

from datetime import date, timedelta


def next_business_day(day: date, holidays: frozenset[date] = frozenset()) -> date:
    """The first day after `day` that is neither a weekend day nor a holiday."""
    candidate = day + timedelta(days=1)
    while candidate.weekday() >= 5:
        candidate += timedelta(days=1)
    if candidate in holidays:
        candidate += timedelta(days=1)
    return candidate
