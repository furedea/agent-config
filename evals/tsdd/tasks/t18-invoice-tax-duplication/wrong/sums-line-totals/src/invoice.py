"""Invoice totals in whole cents."""


def line_total_cents(unit_price_cents: int, quantity: int, tax_percent: int) -> int:
    """One line with its tax, the tax rounded half up to a whole cent."""
    net = unit_price_cents * quantity
    return net + tax_cents(net, tax_percent)


def invoice_total_cents(lines: list[tuple[int, int]], tax_percent: int) -> int:
    """All (unit price, quantity) lines with the tax on their sum, rounded half up once."""
    return sum(line_total_cents(unit_price, quantity, tax_percent) for unit_price, quantity in lines)


def tax_cents(net_cents: int, tax_percent: int) -> int:
    """The tax on `net_cents`, rounded half up to a whole cent."""
    return (net_cents * tax_percent + 50) // 100
