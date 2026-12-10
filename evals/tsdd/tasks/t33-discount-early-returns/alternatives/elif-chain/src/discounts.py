"""Order discounts."""


def discount_percent(is_member: bool, is_employee: bool, order_cents: int) -> int:
    """The discount, in percent, for a customer and an order total."""
    if is_employee:
        return 30
    elif is_member and order_cents >= 10_000:
        return 15
    elif is_member:
        return 10
    elif order_cents >= 10_000:
        return 5
    return 0
