from runs import encode_runs


def test_a_run_is_one_pair_per_character():
    assert encode_runs("aabbb") == [("a", 2), ("b", 3)]


def test_every_character_starts_a_new_run_when_none_repeat():
    assert encode_runs("abc") == [("a", 1), ("b", 1), ("c", 1)]


def test_empty_text_has_no_runs():
    assert encode_runs("") == []
