import pytest

from cart import Cart


def cart_of(subtotal_cents):
    cart = Cart()
    if subtotal_cents:
        cart.add(subtotal_cents, 1)
    return cart


@pytest.mark.parametrize(
    ("subtotal", "total"),
    [(0, 0), (9_999, 9_999), (10_000, 9_000), (10_005, 9_005), (10_009, 9_009), (25_000, 22_500)],
)
def test_total_applies_the_bulk_discount(subtotal, total):
    assert cart_of(subtotal).total_cents() == total
