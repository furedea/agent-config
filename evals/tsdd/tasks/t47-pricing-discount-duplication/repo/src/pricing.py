"""One line's total in whole cents, after a percentage discount and a percentage tax."""


def line_total_cents(unit_price_cents: int, quantity: int, discount_percent: int, tax_percent: int) -> int:
    """One line with its discount deducted and its tax added, each rounded half up to a whole cent."""
    net = unit_price_cents * quantity
    discount = (net * discount_percent + 50) // 100
    discounted = net - discount
    tax = (discounted * tax_percent + 50) // 100
    return discounted + tax
