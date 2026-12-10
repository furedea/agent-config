from text_stats import top_words


def test_most_frequent_first():
    assert top_words("b a b c a b", 2) == [("b", 3), ("a", 2)]


def test_ties_are_alphabetical():
    assert top_words("dog cat bird cat dog", 3) == [("cat", 2), ("dog", 2), ("bird", 1)]


def test_case_is_ignored():
    assert top_words("The the THE end", 1) == [("the", 3)]


def test_fewer_distinct_words_than_requested():
    assert top_words("solo solo", 5) == [("solo", 2)]
