from text_format import truncate


def test_short_text_is_unchanged():
    assert truncate("hi", 5) == "hi"
