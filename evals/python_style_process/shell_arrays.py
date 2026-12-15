"""Identify multiline Bash array assignments whose elements are data, not commands."""

import re

from evals.python_style_process.shell_words import (
    is_substitution_start,
    quote_opener,
    scan_quote_char,
    split_command_segments,
    substitution_inner,
)

_ARRAY_OPEN = re.compile(r"^\s*(?:(?:declare|local|typeset)\s+-[A-Za-z]*a[A-Za-z]*\s+)?[A-Za-z_][A-Za-z0-9_]*\+?=\(")


def drop_array_assignments(raw_chunks: list[str]) -> list[str]:
    """Remove single-line and multiline array assignments while keeping executed commands around them."""
    kept: list[str] = []
    remaining = list(raw_chunks)
    index = 0
    while index < len(remaining):
        chunk = remaining[index]
        segments = split_command_segments(chunk)
        opener = _array_segment_index(segments)
        if opener is None:
            kept.append(chunk)
            index += 1
            continue
        kept.extend(segments[:opener])
        segment = segments[opener]
        close = _array_close_index(segment)
        if close is not None:
            kept.extend(f"$({item})" for item in command_substitutions(segment[: close + 1]))
            tail = segment[close + 1 :].strip()
            replacements = ([tail] if tail else []) + segments[opener + 1 :]
            remaining[index : index + 1] = replacements
            continue
        depth = _array_open_depth(segment)
        body, tail, next_index = _collect_array_assignment(remaining, index + 1, depth)
        kept.extend(f"$({item})" for item in command_substitutions("\n".join([segment, *body])))
        replacements = ([tail] if tail else []) + segments[opener + 1 :]
        remaining[next_index:next_index] = replacements
        index = next_index
    return kept


def _array_segment_index(segments: list[str]) -> int | None:
    """The first segment index that begins an array assignment, else None."""
    for index, segment in enumerate(segments):
        if _ARRAY_OPEN.match(segment) is not None:
            return index
    return None


def _array_close_index(segment: str) -> int | None:
    """The closing `)` index when `segment` is a complete single-line array assignment, else None."""
    match = _ARRAY_OPEN.match(segment)
    if match is None:
        return None
    _depth, close = paren_scan(segment, match.end() - 1, 0)
    return close


def _collect_array_assignment(raw_chunks: list[str], index: int, depth: int) -> tuple[list[str], str, int]:
    """Collect a multiline array body until `)`, returning its body chunks, trailing text, and index."""
    body: list[str] = []
    while index < len(raw_chunks):
        chunk = raw_chunks[index]
        depth, close = paren_scan(chunk, 0, depth)
        if close is not None:
            body.append(chunk[:close])
            return body, chunk[close + 1 :].strip(), index + 1
        body.append(chunk)
        index += 1
    return body, "", index


def command_substitutions(text: str) -> list[str]:
    """The command substitutions executed inside shell text."""
    substitutions: list[str] = []
    quote: str | None = None
    escaped = False
    index = 0
    while index < len(text):
        char = text[index]
        if escaped:
            escaped = False
            index += 1
            continue
        if quote in ("'", "$'"):
            quote, escaped = scan_quote_char(char, quote)
            index += 1
            continue
        if quote == '"' and char == "\\":
            escaped = True
            index += 1
            continue
        if quote == '"' and char == "$" and is_substitution_start(text, index):
            inner, index = substitution_inner(text, index + 2)
            substitutions.append(inner.strip())
            continue
        if quote == '"':
            quote = None if char == '"' else quote
            index += 1
            continue
        if (opening := quote_opener(text, index)) is not None:
            quote = opening
            index += 2 if opening == "$'" else 1
            continue
        if char == "$" and is_substitution_start(text, index):
            inner, index = substitution_inner(text, index + 2)
            substitutions.append(inner.strip())
            continue
        if char == "\\":
            escaped = True
        index += 1
    return [substitution for substitution in substitutions if substitution]


def _array_open_depth(chunk: str) -> int:
    """The open parenthesis depth when `chunk` begins a multiline array assignment, else 0."""
    match = _ARRAY_OPEN.match(chunk)
    if match is None:
        return 0
    depth, _close = paren_scan(chunk, match.end() - 1, 0)
    return max(0, depth)


def heredoc_substitutions(text: str) -> list[str]:
    """Command substitutions executed in an unquoted heredoc body, where quotes are literal."""
    substitutions: list[str] = []
    escaped = False
    index = 0
    while index < len(text):
        char = text[index]
        if escaped:
            escaped = False
            index += 1
            continue
        if char == "\\":
            escaped = True
            index += 1
            continue
        if is_substitution_start(text, index):
            inner, index = substitution_inner(text, index + 2)
            substitutions.append(inner.strip())
            continue
        index += 1
    return [substitution for substitution in substitutions if substitution]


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
