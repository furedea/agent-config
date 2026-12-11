import pytest

from pricing import line_total_cents


@pytest.mark.parametrize(
    ("price", "quantity", "discount", "tax", "total"),
    [
        (1000, 2, 10, 0, 1800),
        (1000, 1, 0, 10, 1100),
        (100, 2, 0, 0, 200),
        (150, 1, 1, 0, 148),
        (0, 3, 10, 10, 0),
    ],
)
def test_a_line_with_only_a_discount_or_only_a_tax(price, quantity, discount, tax, total):
    assert line_total_cents(price, quantity, discount, tax) == total
