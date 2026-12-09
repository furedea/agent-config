"""Calendar rules."""


def is_leap_year(year: int) -> bool:
    """Whether `year` has a 29 February."""
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def days_in_february(year: int) -> int:
    """The number of days in February of `year`."""
    return 29 if is_leap_year(year) else 28
