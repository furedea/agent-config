from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from dates import format_date, parse_date


def test_a_date():
    assert parse_date("2024-02-29") == date(2024, 2, 29)


@pytest.mark.parametrize(
    "text", ["2023-02-29", "20240229", "2024-2-9", "2024-W09-4", "2024-060", " 2024-02-29", "2024-02-29T00:00", ""]
)
def test_anything_but_yyyy_mm_dd_is_rejected(text):
    with pytest.raises(ValueError):
        parse_date(text)


@given(st.dates(min_value=date(1000, 1, 1)))
def test_parse_inverts_format(day):
    assert parse_date(format_date(day)) == day
