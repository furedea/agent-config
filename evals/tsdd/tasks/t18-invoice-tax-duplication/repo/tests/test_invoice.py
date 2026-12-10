from invoice import invoice_total_cents, line_total_cents


def test_line_total_includes_tax():
    assert line_total_cents(1000, 2, 10) == 2200


def test_invoice_total_includes_tax():
    assert invoice_total_cents([(1000, 1), (500, 2)], 10) == 2200
