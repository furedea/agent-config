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
    """Wrong: stringifies the integer `id` field when serializing."""
    with Path(path).open("w", encoding="utf-8") as file:
        for event in events:
            payload = {**event, "id": str(event["id"])}
            file.write(json.dumps(payload) + "\n")
