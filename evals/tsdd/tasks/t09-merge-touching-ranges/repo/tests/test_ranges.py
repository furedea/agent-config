from ranges import merge_ranges


def test_overlapping_ranges_are_merged():
    assert merge_ranges([(5, 8), (1, 4), (3, 6)]) == [(1, 8)]


def test_an_empty_list_stays_empty():
    assert merge_ranges([]) == []
