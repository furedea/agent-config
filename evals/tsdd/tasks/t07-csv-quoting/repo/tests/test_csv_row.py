from csv_row import format_row


def test_plain_fields_are_joined_with_commas():
    assert format_row(["a", "b", "c"]) == "a,b,c"
