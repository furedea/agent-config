from merging import is_sorted


def test_sorted_and_unsorted():
    assert is_sorted([1, 2, 2, 3], key=lambda item: item)
    assert not is_sorted([2, 1], key=lambda item: item)
