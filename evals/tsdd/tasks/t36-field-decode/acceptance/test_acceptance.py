import pytest
from hypothesis import given
from hypothesis import strategies as st

from fields import decode_field, encode_field


@pytest.mark.parametrize("text", ["", "plain", "a|b", "line\nbreak", "\\", "\\n", "\\|", "\\\\n|", "\n\\"])
def test_decode_inverts_encode(text):
    assert decode_field(encode_field(text)) == text


@given(st.text(alphabet="ab\\|\n"))
def test_decode_inverts_encode_for_any_text(text):
    assert decode_field(encode_field(text)) == text


@pytest.mark.parametrize("text", ["\\x", "abc\\", "\\t"])
def test_unknown_or_unfinished_escapes_are_rejected(text):
    with pytest.raises(ValueError):
        decode_field(text)
