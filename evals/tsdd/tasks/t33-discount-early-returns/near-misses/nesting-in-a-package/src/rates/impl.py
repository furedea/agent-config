"""The discount rules."""


def rate(is_member: bool, is_employee: bool, order_cents: int) -> int:
    if is_employee:
        rate = 30
    else:
        if is_member:
            if order_cents >= 10_000:
                rate = 15
            else:
                rate = 10
        else:
            if order_cents >= 10_000:
                rate = 5
            else:
                rate = 0
    return rate
