import pytest

from inventory import Inventory


def test_added_stock_accumulates():
    inventory = Inventory()
    inventory.add("apple", 2)
    inventory.add("apple", 3)
    assert inventory.quantity("apple") == 5
    assert inventory.skus() == ["apple"]


def test_quantity_must_be_positive():
    with pytest.raises(ValueError):
        Inventory().add("apple", 0)
