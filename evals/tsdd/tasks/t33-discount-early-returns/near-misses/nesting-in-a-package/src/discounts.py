"""Order discounts."""

from rates.impl import rate


def discount_percent(is_member: bool, is_employee: bool, order_cents: int) -> int:
    """The discount, in percent, for a customer and an order total."""
    return rate(is_member, is_employee, order_cents)
