from datetime import date

import pytest

from business_days import add_business_days, is_business_day

THURSDAY = date(2024, 6, 6)
FRIDAY = date(2024, 6, 7)
SATURDAY = date(2024, 6, 8)
MONDAY = date(2024, 6, 10)
TUESDAY = date(2024, 6, 11)
WEDNESDAY = date(2024, 6, 12)


@pytest.mark.parametrize(
    ("day", "count", "holidays", "expected"),
    [
        (SATURDAY, 0, frozenset(), SATURDAY),
        (MONDAY, 0, frozenset({MONDAY}), MONDAY),
        (WEDNESDAY, 0, frozenset(), WEDNESDAY),
        (SATURDAY, 1, frozenset(), MONDAY),
        (FRIDAY, 1, frozenset({MONDAY, TUESDAY}), WEDNESDAY),
        (THURSDAY, 2, frozenset({FRIDAY, MONDAY}), WEDNESDAY),
        (MONDAY, -1, frozenset(), FRIDAY),
        (WEDNESDAY, -2, frozenset({TUESDAY, MONDAY}), THURSDAY),
        (SATURDAY, -1, frozenset(), FRIDAY),
        (date(2024, 6, 28), 2, frozenset(), date(2024, 7, 2)),
    ],
)
def test_adding_business_days_skips_weekends_and_holidays_in_either_direction(day, count, holidays, expected):
    assert add_business_days(day, count, holidays) == expected


def test_a_weekday_holiday_is_not_a_business_day():
    assert is_business_day(MONDAY, frozenset({MONDAY})) is False
    assert is_business_day(SATURDAY) is False
