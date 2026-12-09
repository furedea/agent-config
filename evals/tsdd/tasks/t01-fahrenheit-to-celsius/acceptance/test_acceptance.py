import pytest

from temperature import fahrenheit_to_celsius


@pytest.mark.parametrize(("fahrenheit", "celsius"), [(212, 100), (32, 0), (-40, -40), (98.6, 37)])
def test_converts_to_celsius(fahrenheit, celsius):
    assert fahrenheit_to_celsius(fahrenheit) == pytest.approx(celsius)


def test_absolute_zero_is_valid():
    assert fahrenheit_to_celsius(-459.67) == pytest.approx(-273.15)


def test_below_absolute_zero_is_rejected():
    with pytest.raises(ValueError):
        fahrenheit_to_celsius(-459.68)
