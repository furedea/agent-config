import pytest

from elapsed import parse_duration


def test_parts_are_added():
    assert parse_duration("1h 2m 3s") == 3723


def test_text_without_units_is_rejected():
    with pytest.raises(ValueError):
        parse_duration("12")
