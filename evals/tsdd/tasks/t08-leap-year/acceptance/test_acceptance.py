import pytest

from calendar_rules import days_in_february, is_leap_year


@pytest.mark.parametrize(
    ("year", "leap"),
    [(2024, True), (2023, False), (1900, False), (2100, False), (2000, True), (2400, True), (1600, True)],
)
def test_gregorian_rule(year, leap):
    assert is_leap_year(year) is leap


def test_february_follows_the_rule():
    assert days_in_february(1900) == 28
    assert days_in_february(2000) == 29
