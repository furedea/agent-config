import pytest

from prices import parse_price


@pytest.mark.parametrize(("text", "cents"), [("12.34", 1234), ("1,000", 100_000), ("0.05", 5)])
def test_prices_in_cents(text, cents):
    assert parse_price(text) == cents


def test_text_that_is_no_price_is_rejected():
    with pytest.raises(ValueError):
        parse_price("12a")
