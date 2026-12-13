import json

from event_store import load_events


def test_loading_a_missing_file_returns_an_empty_list(tmp_path):
    assert load_events(tmp_path / "missing.ndjson") == []


def test_loading_reads_each_json_line(tmp_path):
    path = tmp_path / "events.ndjson"
    path.write_text(json.dumps({"id": 1, "name": "login", "tags": ["auth"]}) + "\n", encoding="utf-8")

    assert load_events(path) == [{"id": 1, "name": "login", "tags": ["auth"]}]
