import pytest

from discounts import discount_percent


@pytest.mark.parametrize(
    ("member", "employee", "cents", "percent"),
    [
        (False, True, 500, 30),
        (True, True, 500, 30),
        (True, True, 50_000, 30),
        (True, False, 500, 10),
        (True, False, 9_999, 10),
        (True, False, 10_000, 15),
        (False, False, 9_999, 0),
        (False, False, 10_000, 5),
        (False, False, 0, 0),
    ],
)
def test_every_customer_keeps_their_discount(member, employee, cents, percent):
    assert discount_percent(is_member=member, is_employee=employee, order_cents=cents) == percent
