from receipt import format_receipt
from summary import format_summary


def test_format_receipt_handles_positive_zero_and_refunds():
    assert format_receipt([("Item", 1000), ("Refund", -250)]) == "Item: $10.00\nRefund: -$2.50\nTotal: $7.50"
    assert format_receipt([]) == "Total: $0.00"


def test_format_summary_handles_negative_balance():
    assert format_summary("Balance", -99) == "Balance = -$0.99"
    assert format_summary("Balance", 0) == "Balance = $0.00"
