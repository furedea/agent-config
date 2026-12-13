import pytest

from base36 import decode_base36


@pytest.mark.parametrize(("text", "value"), [("0", 0), ("z", 35), ("10", 36), ("zz", 1295)])
def test_decodes_base36(text, value):
    assert decode_base36(text) == value


@pytest.mark.parametrize("text", ["", "!", "A"])
def test_malformed_numbers_are_rejected(text):
    with pytest.raises(ValueError):
        decode_base36(text)
