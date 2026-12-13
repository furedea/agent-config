from receipt import format_receipt
from summary import format_summary


def test_format_receipt_lists_items_and_total():
    assert format_receipt([("Coffee", 350), ("Muffin", 275)]) == "Coffee: $3.50\nMuffin: $2.75\nTotal: $6.25"


def test_format_summary_formats_label_and_amount():
    assert format_summary("Daily sales", 1205) == "Daily sales = $12.05"
