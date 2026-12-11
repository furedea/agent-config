"""One line's total in whole cents, after a percentage discount and a percentage tax."""


def line_total_cents(unit_price_cents: int, quantity: int, discount_percent: int, tax_percent: int) -> int:
    """One line with its discount deducted and its tax added, each rounded half up to a whole cent."""
    net = unit_price_cents * quantity
    return discounted_total_cents(net, discount_percent, tax_percent)


def discounted_total_cents(net_cents: int, discount_percent: int, tax_percent: int) -> int:
    """A net amount with its discount deducted, then tax on the result, each rounded half up to a whole cent."""
    discount = (net_cents * discount_percent + 50) // 100
    discounted = net_cents - discount
    tax = (discounted * tax_percent + 50) // 100
    return discounted + tax
