import pytest
from hypothesis import given
from hypothesis import strategies as st

from elapsed import format_duration, parse_duration


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(3723, "1h 2m 3s"), (3603, "1h 3s"), (120, "2m"), (0, "0s"), (59, "59s"), (3600, "1h"), (90000, "25h")],
)
def test_zero_units_are_left_out(seconds, text):
    assert format_duration(seconds) == text


def test_negative_durations_are_rejected():
    with pytest.raises(ValueError):
        format_duration(-1)


@given(st.integers(min_value=0, max_value=10**7))
def test_format_inverts_parse(seconds):
    assert parse_duration(format_duration(seconds)) == seconds
