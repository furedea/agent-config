from datetime import date

from business_days import next_business_day


def test_monday_is_followed_by_tuesday():
    assert next_business_day(date(2024, 6, 3)) == date(2024, 6, 4)


def test_a_midweek_holiday_is_skipped():
    assert next_business_day(date(2024, 6, 4), frozenset({date(2024, 6, 5)})) == date(2024, 6, 6)
