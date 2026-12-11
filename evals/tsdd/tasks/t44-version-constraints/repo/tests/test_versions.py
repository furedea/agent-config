import pytest

from versions import parse_version


@pytest.mark.parametrize(
    ("text", "expected"),
    [("1", (1, 0, 0)), ("1.2", (1, 2, 0)), ("1.2.3", (1, 2, 3)), (" 2.0 ", (2, 0, 0))],
)
def test_missing_components_read_as_zero(text, expected):
    assert parse_version(text) == expected


@pytest.mark.parametrize("text", ["", "1..2", "1.a", "1.2.3.4", "-1.2", "a"])
def test_malformed_versions_are_rejected(text):
    with pytest.raises(ValueError):
        parse_version(text)
