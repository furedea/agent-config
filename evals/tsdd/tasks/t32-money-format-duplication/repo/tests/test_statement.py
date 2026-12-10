from statement import format_balance_due, format_line, format_total


def test_a_line():
    assert format_line("Tea", 350) == "Tea: $3.50"


def test_the_total_groups_thousands():
    assert format_total(123_456) == "Total: $1,234.56"


def test_the_balance_due():
    assert format_balance_due(5) == "Balance due: $0.05"
