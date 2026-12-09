from datetime import date

import pytest

from business_days import next_business_day

FRIDAY = date(2024, 6, 7)
MONDAY = date(2024, 6, 10)
TUESDAY = date(2024, 6, 11)


@pytest.mark.parametrize(
    ("day", "holidays", "expected"),
    [
        (FRIDAY, frozenset(), MONDAY),
        (date(2024, 6, 8), frozenset(), MONDAY),
        (FRIDAY, frozenset({MONDAY}), TUESDAY),
        (FRIDAY, frozenset({MONDAY, TUESDAY}), date(2024, 6, 12)),
        (date(2024, 6, 6), frozenset({FRIDAY}), MONDAY),
        (date(2024, 6, 3), frozenset(), date(2024, 6, 4)),
    ],
)
def test_weekends_and_holidays_are_skipped_in_any_order(day, holidays, expected):
    assert next_business_day(day, holidays) == expected
