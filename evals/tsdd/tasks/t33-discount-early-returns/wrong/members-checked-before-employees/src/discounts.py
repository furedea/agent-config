"""Order discounts."""


def discount_percent(is_member: bool, is_employee: bool, order_cents: int) -> int:
    """The discount, in percent, for a customer and an order total."""
    large = order_cents >= 10_000
    if is_member:
        return 15 if large else 10
    if is_employee:
        return 30
    return 5 if large else 0
