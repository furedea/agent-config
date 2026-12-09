from calendar_rules import days_in_february, is_leap_year


def test_years_divisible_by_four_are_leap_years():
    assert is_leap_year(2024)
    assert not is_leap_year(2023)


def test_february_has_29_days_in_a_leap_year():
    assert days_in_february(2024) == 29
