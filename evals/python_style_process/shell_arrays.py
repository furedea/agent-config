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
        body, tail, index = _collect_array_assignment(raw_chunks, index + 1, depth)
        array_text = "\n".join([segments[opener], *body])
        kept.extend(command_substitutions(array_text))
        if tail:
            kept.append(tail)
    return kept


def _array_segment_index(segments: list[str]) -> int | None:
    """The first segment index that begins a multiline array assignment, else None."""
    for index, segment in enumerate(segments):
        if _array_open_depth(segment) > 0:
            return index
    return None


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
        if quote == '"' and char == "$" and _is_substitution_start(text, index):
            inner, index = _substitution_inner(text, index + 2)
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
        if char == "$" and _is_substitution_start(text, index):
            inner, index = _substitution_inner(text, index + 2)
            substitutions.append(inner.strip())
            continue
        if char == "\\":
            escaped = True
        index += 1
    return [substitution for substitution in substitutions if substitution]


def _is_substitution_start(text: str, index: int) -> bool:
    """Whether `$(` at `index` begins a command substitution rather than arithmetic `$((`."""
    return (
        index + 1 < len(text) and text[index] == "$" and text[index + 1] == "(" and not text.startswith("$((", index)
    )


def _substitution_inner(text: str, start: int) -> tuple[str, int]:
    """The command text inside one `$(` substitution beginning body at `start`, and the next index."""
    parts: list[str] = []
    quote: str | None = None
    escaped = False
    depth = 1
    index = start
    while index < len(text):
        char = text[index]
        if escaped:
            parts.append(char)
            escaped = False
            index += 1
            continue
        if quote in ("'", "$'"):
            quote, escaped = scan_quote_char(char, quote)
            parts.append(char)
            index += 1
            continue
        if quote == '"':
            escaped = char == "\\"
            quote = None if char == '"' else quote
            parts.append(char)
            index += 1
            continue
        opening = quote_opener(text, index)
        if opening is not None:
            quote = opening
            step = 2 if opening == "$'" else 1
            parts.append(text[index : index + step])
            index += step
            continue
        if char == "(":
            depth += 1
        elif char == ")" and depth == 1:
            return "".join(parts), index + 1
        elif char == ")":
            depth -= 1
        parts.append(char)
        index += 1
    return "".join(parts), index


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
