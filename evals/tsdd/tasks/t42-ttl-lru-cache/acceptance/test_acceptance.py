import pytest

from ttl_cache import Cache


def test_an_entry_expires_at_its_expiry_instant():
    cache = Cache(2)
    cache.put("a", 1, now=0, ttl=10)

    assert cache.get("a", now=9.5) == 1
    assert cache.get("a", now=10) is None


def test_an_entry_without_a_ttl_never_expires():
    cache = Cache(1)
    cache.put("a", 1, now=0)

    assert cache.get("a", now=1_000_000) == 1


@pytest.mark.parametrize("ttl", [0, -1])
def test_a_non_positive_ttl_is_rejected_and_changes_nothing(ttl):
    cache = Cache(1)
    cache.put("a", 1)

    with pytest.raises(ValueError):
        cache.put("b", 2, now=0, ttl=ttl)

    assert cache.get("a") == 1
    assert cache.get("b") is None


def test_a_ttl_without_a_now_is_rejected_and_changes_nothing():
    cache = Cache(1)
    cache.put("a", 1)

    with pytest.raises(ValueError):
        cache.put("b", 2, ttl=10)

    assert cache.get("a") == 1
    assert cache.get("b") is None


def test_get_does_not_extend_the_expiry():
    cache = Cache(1)
    cache.put("a", 1, now=0, ttl=10)
    assert cache.get("a", now=9) == 1

    assert cache.get("a", now=10) is None


def test_expired_entries_are_removed_before_an_eviction_is_chosen():
    cache = Cache(2)
    cache.put("a", 1, now=0, ttl=5)
    cache.put("b", 2, now=1)
    cache.get("a", now=2)
    cache.put("c", 3, now=6)

    assert cache.get("b", now=6) == 2
    assert cache.get("c", now=6) == 3
    assert cache.get("a", now=6) is None


def test_updating_an_expired_key_in_a_full_cache_evicts_nothing_else():
    cache = Cache(2)
    cache.put("a", 1, now=0, ttl=5)
    cache.put("b", 2, now=1)
    cache.put("a", 10, now=6)

    assert cache.get("a", now=6) == 10
    assert cache.get("b", now=6) == 2


def test_updating_a_key_replaces_its_expiry():
    cache = Cache(1)
    cache.put("a", 1, now=0, ttl=5)
    cache.put("a", 2, now=4, ttl=10)

    assert cache.get("a", now=10) == 2
    assert cache.get("a", now=14) is None


def test_updating_a_key_without_a_ttl_clears_its_expiry():
    cache = Cache(1)
    cache.put("a", 1, now=0, ttl=5)
    cache.put("a", 2, now=4)

    assert cache.get("a", now=100) == 2
