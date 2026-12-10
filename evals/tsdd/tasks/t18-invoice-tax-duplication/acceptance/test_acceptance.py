import pytest

from invoice import invoice_total_cents, line_total_cents


@pytest.mark.parametrize(
    ("price", "quantity", "percent", "total"),
    [(1000, 2, 10, 2200), (150, 1, 1, 152), (149, 1, 1, 150), (50, 1, 1, 51), (0, 3, 20, 0)],
)
def test_line_tax_rounds_half_up(price, quantity, percent, total):
    assert line_total_cents(price, quantity, percent) == total


def test_invoice_tax_is_rounded_once_on_the_sum():
    assert invoice_total_cents([(149, 1), (149, 1)], 1) == 301
    assert invoice_total_cents([(1000, 1), (500, 2)], 10) == 2200
    assert invoice_total_cents([], 10) == 0
