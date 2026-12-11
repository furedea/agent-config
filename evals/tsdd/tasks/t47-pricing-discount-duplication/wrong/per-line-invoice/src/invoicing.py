"""An invoice's total in whole cents, applying the discount and tax to each line."""

from pricing import line_total_cents


def invoice_total_cents(lines: list[tuple[int, int]], discount_percent: int, tax_percent: int) -> int:
    """All lines, each with its own discounted and taxed total, summed."""
    return sum(
        line_total_cents(unit_price, quantity, discount_percent, tax_percent) for unit_price, quantity in lines
    )
