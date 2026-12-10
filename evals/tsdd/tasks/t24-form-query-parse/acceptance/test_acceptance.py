from hypothesis import given
from hypothesis import strategies as st

from query import build_query, parse_query


def test_values_keep_their_order_per_key():
    assert parse_query("a=1&b=2&a=3") == {"a": ["1", "3"], "b": ["2"]}


def test_spaces_and_escapes_are_decoded():
    assert parse_query("q=a+b&s=%2B%26%3D") == {"q": ["a b"], "s": ["+&="]}


def test_a_key_without_a_value_maps_to_the_empty_string():
    assert parse_query("flag&a=") == {"flag": [""], "a": [""]}


def test_empty_pairs_are_skipped():
    assert parse_query("a=1&&b=2&") == {"a": ["1"], "b": ["2"]}


@given(st.dictionaries(st.text(), st.lists(st.text(), min_size=1), max_size=4))
def test_parse_inverts_build(params):
    assert parse_query(build_query(params)) == params
