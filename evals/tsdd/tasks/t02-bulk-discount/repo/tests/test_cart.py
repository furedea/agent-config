import pytest

from cart import Cart


def test_subtotal_sums_every_line():
    cart = Cart()
    cart.add(250, 2)
    cart.add(100, 1)
    assert cart.subtotal_cents() == 600


def test_quantity_must_be_positive():
    with pytest.raises(ValueError):
        Cart().add(100, 0)
