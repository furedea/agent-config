from journal import read_entries


def test_a_missing_file_has_no_entries(tmp_path):
    assert read_entries(tmp_path / "journal.txt") == []


def test_entries_come_back_in_the_order_written(tmp_path):
    path = tmp_path / "journal.txt"
    path.write_text("first\nsecond\n", encoding="utf-8")

    assert read_entries(path) == ["first", "second"]
