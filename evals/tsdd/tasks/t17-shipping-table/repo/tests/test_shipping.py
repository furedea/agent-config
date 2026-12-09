import pytest

from shipping import shipping_cost_cents


def test_domestic_parcel():
    assert shipping_cost_cents("domestic", 1500) == 700


def test_unknown_region_is_rejected():
    with pytest.raises(ValueError):
        shipping_cost_cents("mars", 1000)
