from hypothesis import given
from hypothesis import strategies as st

from merging import merge_sorted


def key(item):
    return item[0]


def test_left_comes_first_on_equal_keys():
    left = [(1, "l1"), (2, "l2")]
    right = [(1, "r1"), (2, "r2"), (3, "r3")]
    assert merge_sorted(left, right, key) == [(1, "l1"), (1, "r1"), (2, "l2"), (2, "r2"), (3, "r3")]


def test_an_empty_side():
    assert merge_sorted([], [(1, "r")], key) == [(1, "r")]
    assert merge_sorted([(1, "l")], [], key) == [(1, "l")]


items = st.lists(st.tuples(st.integers(0, 5), st.text(max_size=2)))


@given(items, items)
def test_merge_equals_a_stable_sort_of_left_then_right(left, right):
    left, right = sorted(left, key=key), sorted(right, key=key)
    assert merge_sorted(left, right, key) == sorted(left + right, key=key)
