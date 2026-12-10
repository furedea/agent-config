from unique import unique_by


def test_repeated_items_are_dropped():
    assert unique_by([1, 2, 1, 3, 2], key=lambda item: item) == [1, 2, 3]
