import pytest

from durations import parse_duration


def test_single_digit_parts():
    assert parse_duration("1h5m3s") == 3903


def test_text_without_units_is_rejected():
    with pytest.raises(ValueError):
        parse_duration("7")
