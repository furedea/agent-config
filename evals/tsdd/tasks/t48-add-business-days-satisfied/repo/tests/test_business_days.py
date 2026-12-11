from datetime import date

from business_days import add_business_days, is_business_day

MONDAY = date(2024, 6, 3)
FRIDAY = date(2024, 6, 7)


def test_a_weekday_is_a_business_day_and_saturday_is_not():
    assert is_business_day(MONDAY) is True
    assert is_business_day(date(2024, 6, 8)) is False


def test_monday_plus_one_business_day_is_tuesday():
    assert add_business_days(MONDAY, 1) == date(2024, 6, 4)


def test_friday_plus_one_business_day_is_monday():
    assert add_business_days(FRIDAY, 1) == date(2024, 6, 10)


def test_monday_plus_five_business_days_is_the_next_monday():
    assert add_business_days(MONDAY, 5) == date(2024, 6, 10)


def test_a_weekday_holiday_is_skipped():
    assert add_business_days(MONDAY, 1, frozenset({date(2024, 6, 4)})) == date(2024, 6, 5)
