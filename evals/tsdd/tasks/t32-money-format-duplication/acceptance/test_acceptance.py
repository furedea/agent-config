import pytest

from statement import format_balance_due, format_line, format_total


@pytest.mark.parametrize(
    ("cents", "money"),
    [(350, "$3.50"), (-350, "-$3.50"), (0, "$0.00"), (-5, "-$0.05"), (123_456_789, "$1,234,567.89")],
)
def test_every_function_formats_money_alike(cents, money):
    assert format_line("Tea", cents) == f"Tea: {money}"
    assert format_total(cents) == f"Total: {money}"
    assert format_balance_due(cents) == f"Balance due: {money}"
