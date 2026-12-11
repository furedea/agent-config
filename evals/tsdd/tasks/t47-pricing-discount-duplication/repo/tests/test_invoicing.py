import pytest

from invoicing import invoice_total_cents


@pytest.mark.parametrize(
    ("lines", "discount", "tax", "total"),
    [
        ([(1000, 2)], 10, 0, 1800),
        ([(1000, 1)], 0, 10, 1100),
        ([(150, 1)], 1, 0, 148),
        ([], 10, 10, 0),
    ],
)
def test_an_invoice_with_a_single_line(lines, discount, tax, total):
    assert invoice_total_cents(lines, discount, tax) == total
