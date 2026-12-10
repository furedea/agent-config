from datetime import date

from dates import format_date


def test_dates_are_zero_padded():
    assert format_date(date(2024, 2, 9)) == "2024-02-09"
