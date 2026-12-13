from runner import word_counts


def test_counts_each_word():
    assert word_counts("a b a") == {"a": 2, "b": 1}


def test_empty_text_has_no_words():
    assert word_counts("  \n") == {}
