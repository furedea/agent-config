import pytest
from hypothesis import given
from hypothesis import strategies as st

from tags import normalize_tags


@pytest.mark.parametrize(
    ("text", "normalized"),
    [
        (" B, a ,B,, A ", "b, a"),
        ("", ""),
        (" , ,", ""),
        ("One, oNE, one", "one"),
        ("b, a", "b, a"),
        ("a,,b,", "a, b"),
    ],
)
def test_normalizes_to_first_occurrence_order_without_duplicates(text, normalized):
    assert normalize_tags(text) == normalized


@given(st.text(alphabet="abAB ,"))
def test_normalizing_is_idempotent(text):
    assert normalize_tags(normalize_tags(text)) == normalize_tags(text)
