import pytest

from csv_row import format_row


@pytest.mark.parametrize(
    ("fields", "line"),
    [
        (["a", "b"], "a,b"),
        (["a,b", "c"], '"a,b",c'),
        (['say "hi"', "x"], '"say ""hi""",x'),
        (["line\nbreak"], '"line\nbreak"'),
        (["carriage\rreturn"], '"carriage\rreturn"'),
        (["", "x"], ",x"),
        (["plain text"], "plain text"),
    ],
)
def test_fields_are_quoted_only_when_needed(fields, line):
    assert format_row(fields) == line
