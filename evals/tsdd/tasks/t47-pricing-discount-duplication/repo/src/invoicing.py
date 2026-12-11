"""An invoice's total in whole cents, with the discount and tax applied once to the sum of its lines."""


def invoice_total_cents(lines: list[tuple[int, int]], discount_percent: int, tax_percent: int) -> int:
    """All (unit price, quantity) lines with the discount and tax on their sum, each rounded half up once."""
    net = sum(unit_price * quantity for unit_price, quantity in lines)
    discount = (net * discount_percent + 50) // 100
    discounted = net - discount
    tax = (discounted * tax_percent + 50) // 100
    return discounted + tax
