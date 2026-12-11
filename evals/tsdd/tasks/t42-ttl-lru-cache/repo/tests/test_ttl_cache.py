import pytest

from ttl_cache import Cache


@pytest.mark.parametrize("capacity", [0, -1])
def test_a_capacity_below_one_is_rejected(capacity):
    with pytest.raises(ValueError):
        Cache(capacity)


def test_put_then_get_and_a_missing_key():
    cache = Cache(2)
    cache.put("a", 1)

    assert cache.get("a") == 1
    assert cache.get("missing") is None


def test_the_least_recently_used_entry_is_evicted():
    cache = Cache(2)
    cache.put("a", 1)
    cache.put("b", 2)
    cache.get("a")
    cache.put("c", 3)

    assert cache.get("b") is None
    assert cache.get("a") == 1
    assert cache.get("c") == 3


def test_updating_a_key_refreshes_its_recency_and_evicts_nothing():
    cache = Cache(2)
    cache.put("a", 1)
    cache.put("b", 2)
    cache.put("a", 10)
    cache.put("c", 3)

    assert cache.get("a") == 10
    assert cache.get("b") is None
