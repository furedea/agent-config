import pytest

from text_format import truncate


@pytest.mark.parametrize(("text", "limit"), [("hello", 5), ("hi", 5), ("", 3), ("abc", 3)])
def test_text_that_fits_is_unchanged(text, limit):
    assert truncate(text, limit) == text


@pytest.mark.parametrize(
    ("text", "limit", "shortened"),
    [("hello!", 5, "he..."), ("abcdefghij", 7, "abcd..."), ("abcd", 3, "...")],
)
def test_longer_text_is_cut_to_the_limit(text, limit, shortened):
    assert truncate(text, limit) == shortened
