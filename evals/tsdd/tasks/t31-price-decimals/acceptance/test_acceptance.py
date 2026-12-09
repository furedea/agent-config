import pytest

from prices import parse_price


@pytest.mark.parametrize("text", ["1.005", "1.999", "0.125"])
def test_more_than_two_decimals_is_rejected(text):
    with pytest.raises(ValueError):
        parse_price(text)


@pytest.mark.parametrize(("text", "cents"), [("1.5", 150), ("1.50", 150), ("1,234.5", 123_450), (" 7 ", 700)])
def test_one_decimal_means_tens_of_cents(text, cents):
    assert parse_price(text) == cents
