from unique import unique_by


def test_the_first_item_of_each_key_is_kept():
    assert unique_by(["apple", "avocado", "banana"], key=lambda word: word[0]) == ["apple", "banana"]


def test_keys_keep_the_order_they_first_appear_in():
    words = ["kiwi", "banana", "kale", "apple", "blueberry"]
    assert unique_by(words, key=lambda word: word[0]) == ["kiwi", "banana", "apple"]


def test_no_items_no_result():
    assert unique_by([], key=len) == []
