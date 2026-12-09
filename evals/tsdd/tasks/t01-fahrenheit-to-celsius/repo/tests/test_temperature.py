import pytest

from temperature import celsius_to_fahrenheit


def test_boiling_point_in_fahrenheit():
    assert celsius_to_fahrenheit(100) == pytest.approx(212)


def test_below_absolute_zero_is_rejected():
    with pytest.raises(ValueError):
        celsius_to_fahrenheit(-274)
