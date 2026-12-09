from fields import encode_field


def test_separators_are_escaped():
    assert encode_field("a|b\nc\\d") == "a\\|b\\nc\\\\d"


def test_plain_text_is_unchanged():
    assert encode_field("plain") == "plain"
