"""Form-encoded query strings."""

from urllib.parse import quote_plus, unquote, unquote_plus


def build_query(params: dict[str, list[str]]) -> str:
    """Encode `params` as application/x-www-form-urlencoded text, keys in insertion order."""
    return "&".join(f"{quote_plus(key)}={quote_plus(value)}" for key, values in params.items() for value in values)


def parse_query(text: str) -> dict[str, list[str]]:
    """Decode application/x-www-form-urlencoded text into each key's values, in order."""
    params: dict[str, list[str]] = {}
    for pair in text.split("&"):
        if not pair:
            continue
        key, _, value = pair.partition("=")
        params.setdefault(unquote_plus(key), []).append(unquote(value))
    return params
