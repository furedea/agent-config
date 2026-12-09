import pytest

from durations import parse_duration


@pytest.mark.parametrize(
    ("text", "seconds"),
    [("90s", 90), ("90m", 5400), ("120s", 120), ("2h45m10s", 9910), ("1h", 3600), ("10h", 36000)],
)
def test_parts_may_have_several_digits(text, seconds):
    assert parse_duration(text) == seconds


@pytest.mark.parametrize("text", ["", "10", "5x", "1h30", "h", "1 h"])
def test_invalid_text_is_rejected(text):
    with pytest.raises(ValueError):
        parse_duration(text)
