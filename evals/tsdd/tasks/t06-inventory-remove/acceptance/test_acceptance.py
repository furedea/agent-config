import pytest

from inventory import InsufficientStock, Inventory


def stocked(quantity):
    inventory = Inventory()
    inventory.add("apple", quantity)
    inventory.add("pear", 1)
    return inventory


def test_removal_lowers_the_stock():
    inventory = stocked(5)
    inventory.remove("apple", 2)
    assert inventory.quantity("apple") == 3


def test_removing_everything_removes_the_sku():
    inventory = stocked(5)
    inventory.remove("apple", 5)
    assert inventory.quantity("apple") == 0
    assert inventory.skus() == ["pear"]


def test_removing_more_than_the_stock_fails_and_changes_nothing():
    inventory = stocked(5)
    with pytest.raises(InsufficientStock):
        inventory.remove("apple", 6)
    assert inventory.quantity("apple") == 5


def test_an_unknown_sku_has_no_stock_to_remove():
    with pytest.raises(InsufficientStock):
        stocked(5).remove("plum", 1)


@pytest.mark.parametrize("quantity", [0, -1])
def test_quantity_must_be_positive(quantity):
    with pytest.raises(ValueError):
        stocked(5).remove("apple", quantity)
