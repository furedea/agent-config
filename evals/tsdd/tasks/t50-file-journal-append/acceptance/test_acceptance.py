import pytest

from journal import append_entry, read_entries


def test_appending_creates_the_file(tmp_path):
    path = tmp_path / "journal.txt"

    append_entry(path, "first")

    assert read_entries(path) == ["first"]


def test_entries_accumulate_in_the_order_appended(tmp_path):
    path = tmp_path / "journal.txt"

    append_entry(path, "first")
    append_entry(path, "second")

    assert read_entries(path) == ["first", "second"]


def test_appending_leaves_earlier_entries_untouched(tmp_path):
    path = tmp_path / "journal.txt"
    path.write_text("kept\n", encoding="utf-8")

    append_entry(path, "added")

    assert read_entries(path) == ["kept", "added"]


def test_an_empty_entry_appends_a_blank_line(tmp_path):
    path = tmp_path / "journal.txt"

    append_entry(path, "first")
    append_entry(path, "")

    assert read_entries(path) == ["first", ""]


def test_a_multiline_entry_is_rejected_and_the_file_is_unchanged(tmp_path):
    path = tmp_path / "journal.txt"
    path.write_text("kept\n", encoding="utf-8")

    with pytest.raises(ValueError):
        append_entry(path, "one\ntwo")

    assert read_entries(path) == ["kept"]
