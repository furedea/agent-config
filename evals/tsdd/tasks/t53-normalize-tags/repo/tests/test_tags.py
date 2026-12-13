from tags import split_tags


def test_splits_strips_and_lower_cases():
    assert split_tags(" A, b,,C ") == ["a", "b", "c"]


def test_empty_text_has_no_tags():
    assert split_tags("") == []
