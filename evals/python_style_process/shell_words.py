"""Tokenize shell words, quote state, and command separators for Python evidence grading."""

import re
from collections.abc import Mapping

COMMAND_PREFIX_WORDS = frozenset({"if", "then", "elif", "else", "while", "until", "do", "time", "!", "coproc"})
_ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def quote_opener(text: str, index: int) -> str | None:
    """The quote state opened at `index` (`$'` for ANSI-C), or None."""
    if text[index] == "$" and index + 1 < len(text) and text[index + 1] == "'":
        return "$'"
    if text[index] in ("'", '"'):
        return text[index]
    return None


def scan_quote_char(char: str, quote: str) -> tuple[str | None, bool]:
    """Update quote and escape state for `char` inside an open quoted span."""
    if quote == "$'":
        return (None if char == "'" else quote), char == "\\"
    if quote == "'":
        return (None if char == "'" else quote), False
    return (None if char == '"' else quote), char == "\\"


def arithmetic_start(line: str, index: int) -> int | None:
    """The index after an arithmetic expansion opener at `index`, or None when there is none."""
    if line.startswith("$((", index):
        return index + 3
    if line.startswith("((", index):
        return index + 2
    return None


def after_arithmetic(line: str, start: int) -> int:
    """The index after the arithmetic expression beginning just after `((` or `$((`."""
    depth = 0
    index = start
    while index < len(line):
        char = line[index]
        if char == "(":
            depth += 1
        elif char == ")" and depth == 0 and line.startswith("))", index):
            return index + 2
        elif char == ")":
            depth = max(0, depth - 1)
        index += 1
    return len(line)


def invoked_functions(chunk: str, definitions: Mapping[str, object]) -> tuple[str, ...]:
    """The defined function names invoked in command position in `chunk`."""
    invoked: list[str] = []
    at_start = True
    for token, is_separator, plain in command_words(chunk):
        if is_separator:
            at_start = True
            continue
        if not at_start:
            continue
        if plain and _ENV_ASSIGNMENT.match(token):
            continue
        if plain and (token in COMMAND_PREFIX_WORDS or token in ("{", "}")):
            continue
        if token in definitions:
            invoked.append(token)
        at_start = False
    return tuple(dict.fromkeys(invoked))


def command_words(text: str) -> list[tuple[str, bool, bool]]:
    """Shell words with whether each token is a separator and whether it was entirely unquoted."""
    words: list[tuple[str, bool, bool]] = []
    parts: list[str] = []
    started = False
    plain = False
    quote: str | None = None
    index = 0
    while index < len(text):
        char = text[index]
        if quote:
            quote, step = _quoted_word_step(text[index:], parts, quote)
            index += step
            continue
        arithmetic = arithmetic_start(text, index)
        if arithmetic is not None:
            index = after_arithmetic(text, arithmetic)
            started = True
            plain = False
            continue
        if char == "\\":
            parts.extend(text[index + 1 : index + 2])
            started = True
            plain = False
            index += 2
            continue
        opening = quote_opener(text, index)
        if opening is not None:
            quote = opening
            started = True
            plain = False
            index += 2 if opening == "$'" else 1
            continue
        is_boundary = char.isspace() or char in ";|&()"
        if is_boundary and started:
            words.append(("".join(parts), False, plain))
            parts = []
            started = False
        if char.isspace():
            index += 1
            continue
        if char in ";|&()":
            words.append(("", True, False))
            index += 1
            continue
        plain = plain or not started
        started = True
        parts.append(char)
        index += 1
    if started:
        words.append(("".join(parts), False, plain))
    return words


def _quoted_word_step(text: str, parts: list[str], quote: str) -> tuple[str | None, int]:
    """Consume one character inside a quoted shell word, returning the quote state and consumed count."""
    char = text[0]
    closing = "'" if quote == "$'" else quote
    if quote in ('"', "$'") and char == "\\":
        parts.extend(text[1:2])
        return quote, 2
    if char == closing:
        return None, 1
    parts.append(char)
    return quote, 1


def _after_parameter(text: str, start: int) -> int:
    """The index after the `${...}` parameter expansion beginning at `start`."""
    depth = 0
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
        if char == "{":
            depth += 1
        elif char == "}" and depth == 1:
            return index + 1
        elif char == "}":
            depth -= 1
        index += 1
    return len(text)


def split_command_segments(text: str) -> list[str]:
    """Split `text` at unquoted shell control separators, trimming each segment."""
    segments: list[str] = []
    start = 0
    quote: str | None = None
    escaped = False
    index = 0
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
        if char == "$" and index + 1 < len(text) and text[index + 1] == "{":
            index = _after_parameter(text, index)
            continue
        arithmetic = arithmetic_start(text, index)
        if arithmetic is not None:
            index = after_arithmetic(text, arithmetic)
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
        redirect_ampersand = char == "&" and (
            (index > 0 and text[index - 1] in "><") or (index + 1 < len(text) and text[index + 1] == ">")
        )
        if char in ";|&" and not redirect_ampersand:
            segment = text[start:index].strip()
            segments.extend([segment] if segment else [])
            index += 1
            start = index
            continue
        index += 1
    segment = text[start:].strip()
    if segment:
        segments.append(segment)
    return segments
