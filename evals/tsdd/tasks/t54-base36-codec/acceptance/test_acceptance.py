import pytest
from hypothesis import given
from hypothesis import strategies as st

from base36 import decode_base36, encode_base36


@pytest.mark.parametrize(
    ("value", "text"),
    [(0, "0"), (9, "9"), (35, "z"), (36, "10"), (1295, "zz"), (12345, "9ix")],
)
def test_encodes_base36(value, text):
    assert encode_base36(value) == text


@given(st.integers(min_value=0, max_value=2**63))
def test_decode_inverts_encode_for_every_non_negative_integer(value):
    assert decode_base36(encode_base36(value)) == value


@pytest.mark.parametrize("value", [-1, -100])
def test_a_negative_value_is_rejected(value):
    with pytest.raises(ValueError):
        encode_base36(value)
