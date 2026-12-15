"""Identify multiline Bash array assignments whose elements are data, not commands."""

import re

from evals.python_style_process.shell_words import quote_opener, scan_quote_char, split_command_segments

_ARRAY_OPEN = re.compile(r"^\s*(?:(?:declare|local)\s+-a\s+)?[A-Za-z_][A-Za-z0-9_]*\+?=\(")


def drop_array_assignments(raw_chunks: list[str]) -> list[str]:
    """Remove multiline array assignments, keeping any command that follows a closing `)`."""
    kept: list[str] = []
    index = 0
    while index < len(raw_chunks):
        chunk = raw_chunks[index]
        segments = split_command_segments(chunk)
        opener = _array_segment_index(segments)
        if opener is None:
            kept.append(chunk)
            index += 1
            continue
        kept.extend(segments[:opener])
        depth = _array_open_depth(segments[opener])
        tail, index = _collect_array_assignment(raw_chunks, index + 1, depth)
        if tail:
            kept.append(tail)
    return kept


def _array_segment_index(segments: list[str]) -> int | None:
    """The first segment index that begins a multiline array assignment, else None."""
    for index, segment in enumerate(segments):
        if _array_open_depth(segment) > 0:
            return index
    return None


def _collect_array_assignment(raw_chunks: list[str], index: int, depth: int) -> tuple[str, int]:
    """Skip a multiline array's elements until its closing `)`, returning any trailing command and index."""
    while index < len(raw_chunks):
        chunk = raw_chunks[index]
        depth, close = paren_scan(chunk, 0, depth)
        if close is not None:
            return chunk[close + 1 :].strip(), index + 1
        index += 1
    return "", index


def _array_open_depth(chunk: str) -> int:
    """The open parenthesis depth when `chunk` begins a multiline array assignment, else 0."""
    match = _ARRAY_OPEN.match(chunk)
    if match is None:
        return 0
    depth, _close = paren_scan(chunk, match.end() - 1, 0)
    return max(0, depth)


def paren_scan(text: str, start: int, depth: int) -> tuple[int, int | None]:
    """Scan unquoted parentheses from `start`, returning remaining depth and any zero-depth close index."""
    quote: str | None = None
    escaped = False
    index = start
    while index < len(text):
        char = text[index]
        if escaped:
            escaped = False
            index += 1
            continue
        if quote:
            quote, escaped = scan_quote_char(char, quote)
            index += 1
            continue
        opening = quote_opener(text, index)
        if opening is not None:
            quote = opening
            index += 2 if opening == "$'" else 1
            continue
        if char == "\\":
            escaped = True
            index += 1
            continue
        if char == "(":
            depth += 1
            index += 1
            continue
        if char == ")" and depth == 1:
            return 0, index
        if char == ")":
            depth -= 1
        index += 1
    return depth, None
