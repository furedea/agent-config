from discounts import discount_percent


def test_employees_get_thirty_percent():
    assert discount_percent(is_member=False, is_employee=True, order_cents=500) == 30


def test_members_get_ten_percent_on_small_orders():
    assert discount_percent(is_member=True, is_employee=False, order_cents=500) == 10


def test_large_orders_get_five_percent():
    assert discount_percent(is_member=False, is_employee=False, order_cents=20_000) == 5
