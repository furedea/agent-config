"""Tax arithmetic in whole cents."""


def tax_cents(net_cents: int, tax_percent: int) -> int:
    """The tax on `net_cents`, rounded half up to a whole cent."""
    return (net_cents * tax_percent + 50) // 100
