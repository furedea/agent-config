from event_store import load_events, save_events


def test_round_trip_preserves_types_order_and_unicode(tmp_path):
    path = tmp_path / "events.ndjson"
    events = [
        {"id": 1, "name": "作成", "tags": ["billing", "v2"]},
        {"id": 2, "name": "更新", "tags": []},
    ]

    save_events(path, events)

    serialized = path.read_bytes()
    assert serialized.endswith(b"\n")
    loaded = load_events(path)

    assert loaded == events
    assert all(type(item["id"]) is int for item in loaded)


def test_saving_empty_events_writes_an_empty_file(tmp_path):
    path = tmp_path / "empty.ndjson"

    save_events(path, [])

    assert path.read_text(encoding="utf-8") == ""
    assert load_events(path) == []
