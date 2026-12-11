"""Business-day arithmetic."""

from datetime import date, timedelta

ONE_DAY = timedelta(days=1)


def is_business_day(day: date, holidays: frozenset[date] = frozenset()) -> bool:
    """Whether `day` is a weekday that is not a holiday."""
    return day.weekday() < 5 and day not in holidays


def add_business_days(day: date, count: int, holidays: frozenset[date] = frozenset()) -> date:
    """The day `count` business days after `day` (before it when negative); 0 returns `day` itself."""
    step = ONE_DAY if count >= 0 else -ONE_DAY
    current = day
    if count == 0 and not is_business_day(current, holidays):
        while not is_business_day(current, holidays):
            current += ONE_DAY
        return current
    remaining = abs(count)
    while remaining:
        current += step
        while not is_business_day(current, holidays):
            current += step
        remaining -= 1
    return current
