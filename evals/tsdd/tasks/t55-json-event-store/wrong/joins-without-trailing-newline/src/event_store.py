"""NDJSON event storage."""

import json
from pathlib import Path
from typing import Any


def load_events(path: str | Path) -> list[dict[str, Any]]:
    """Read newline-delimited JSON event objects from `path`; a missing file has no events."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def save_events(path: str | Path, events: list[dict[str, Any]]) -> None:
    """Write `events` to `path` as UTF-8 NDJSON, one JSON object per line."""
    content = "\n".join(json.dumps(event, ensure_ascii=False) for event in events)
    Path(path).write_text(content, encoding="utf-8")
