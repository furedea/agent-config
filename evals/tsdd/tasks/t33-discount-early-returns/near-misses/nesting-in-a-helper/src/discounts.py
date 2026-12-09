"""Order discounts."""


def discount_percent(is_member: bool, is_employee: bool, order_cents: int) -> int:
    """The discount, in percent, for a customer and an order total."""
    return _rate(is_member, is_employee, order_cents >= 10_000)


def _rate(is_member: bool, is_employee: bool, large: bool) -> int:
    if is_employee:
        rate = 30
    else:
        if is_member:
            rate = 15 if large else 10
        else:
            rate = 5 if large else 0
    return rate
