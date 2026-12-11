import pytest

from invoicing import invoice_total_cents
from pricing import line_total_cents


@pytest.mark.parametrize(
    ("price", "quantity", "discount", "tax", "total"),
    [
        (1000, 2, 10, 10, 1980),
        (150, 1, 1, 1, 149),
        (299, 1, 10, 10, 296),
        (50, 1, 1, 1, 49),
    ],
)
def test_a_line_discounts_first_and_taxes_the_discounted_amount(price, quantity, discount, tax, total):
    assert line_total_cents(price, quantity, discount, tax) == total


@pytest.mark.parametrize(
    ("lines", "discount", "tax", "total"),
    [
        ([(149, 1), (149, 1)], 0, 1, 301),
        ([(149, 1), (149, 1)], 1, 0, 295),
        ([(1000, 2), (500, 1)], 10, 10, 2475),
    ],
)
def test_an_invoice_applies_the_discount_and_tax_once_to_the_sum(lines, discount, tax, total):
    assert invoice_total_cents(lines, discount, tax) == total
