import pytest
from hypothesis import given
from hypothesis import strategies as st

from runs import decode_runs, encode_runs


@pytest.mark.parametrize(
    ("runs", "text"),
    [([("a", 2), ("b", 1)], "aab"), ([], ""), ([("x", 3)], "xxx")],
)
def test_decodes_runs(runs, text):
    assert decode_runs(runs) == text


@given(st.text())
def test_decode_inverts_encode_for_any_text(text):
    assert decode_runs(encode_runs(text)) == text


@pytest.mark.parametrize("runs", [[("", 1)], [("ab", 2)], [("a", 0)], [("a", -1)]])
def test_malformed_runs_are_rejected(runs):
    with pytest.raises(ValueError):
        decode_runs(runs)
